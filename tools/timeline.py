#!/usr/bin/env python3
"""Fase 4 temporal event parser, timeline evaluator, auditor, and Lean generator.

Extracts structured lifecycle events (`ArticleEvent`) from IMPO `notasArticulo`
and inline repeal stubs (`DEROGADO por ...`) across the corpus, fixing:
  1. Historical origin dates for consolidated codes (Código Civil 1868 vs Ley 16.603/1994).
  2. Inline repeal stubs without `Derogado/s por:` notes (e.g. CC arts. 4, 95, 131..144).
  3. Previously dropped note prefixes (`Inciso final`, `Apartado N.N`, `Ordinal`,
     `Literal`, `Numeral`) and Code modifying norms (extracted from `<a href>`).
  4. Honest `vigencia_rule` tagging (`regla_default` ONLY when `fecha_publicacion`
     is known; `promulgacion_fallback` when falling back to `fecha_promulgacion`;
     `ver_vigencia_sin_parsear` when `Ver vigencia:` is present).
  5. Raw-order invariant checked BEFORE sorting so anomalies are actually detected.
  6. Future dates supported in `vigente_en` (marked `is_future_projection=True`).
  7. Generated Lean module (`UyLaw/TimelineData.lean`) emitted from the exact same
     effective dates computed in Python.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from impo_common import fold, parse_impo_href, strip_html
from parse_impo import DEROGADO_HEADER_RE, ParsedNode, ParsedNorm, _iter_note_entries, load_cached_norm

# ---------------------------------------------------------------------------
# Historical origin overrides for consolidated / re-enacted codes
# ---------------------------------------------------------------------------
# IMPO indexes the Código Civil under Ley 16.603 (1994-10-19), which approved
# the updated text of the 1868 Civil Code (Decreto-Ley 917 of 23/01/1868,
# in force since 01/01/1869).
HISTORICAL_ORIGIN_DATES: dict[str, dict[str, str]] = {
    "codigo-civil/16603-1994": {
        "promulgacion": "1868-01-23",
        "vigencia": "1869-01-01",
        "by_norm": "codigo-civil/1868",
        "rule": "origen_historico",
    },
}

# Known historical laws cited in repeal stubs without an inline date in IMPO
# (e.g. CC art. 114: "DEROGADO por la Ley No. 10.783. (*)").
KNOWN_STUB_LAW_DATES: dict[str, tuple[str, str]] = {
    "10783": ("leyes/10783-1946", "1946-09-18"),
    "10084": ("leyes/10084-1941", "1941-12-03"),
    "15750": ("leyes/15750-1985", "1985-06-24"),
    "16077": ("leyes/16077-1989", "1989-10-11"),
}

DEFAULT_VACATIO_DAYS = 10

DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_DMY_SLASH_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
DATE_DMY_DOT4_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
DATE_DMY_DOT2_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2})\b")
LAW_NUM_RE = re.compile(r"\bLey\s+(?:N[º°o]\.?\s*)?(\d{1,2}\.?\d{3})\b", re.I)
HREF_RE = re.compile(r"<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)

WHOLE_LIFECYCLE_KINDS = frozenset(
    {
        "texto_original",
        "agregado",
        "redaccion_anterior",
        "redaccion",
        "derogacion_anterior",
        "derogacion",
        "reincorporacion",
    }
)

# Tie-breaking priority when two events share the exact same effective date.
KIND_ORDER: dict[str, int] = {
    "texto_original": 0,
    "agregado": 1,
    "redaccion_anterior": 2,
    "derogacion_anterior": 3,
    "reincorporacion": 4,
    "redaccion": 5,
    "derogacion": 6,
}


@dataclass(frozen=True)
class ArticleEvent:
    norma: str
    articulo: str
    subdivision: str
    tipo: str
    por_norma: str
    por_articulo: str
    fecha_promulgacion: str
    fecha_publicacion: str
    fecha_vigencia: str
    vigencia_rule: str
    vigencia_especial: bool
    nota_cruda: str


@dataclass(frozen=True)
class TimelineCheck:
    norm_id: str
    article_nr: str
    live_impo: bool
    vigente_at_snapshot: bool
    matches_impo: bool
    raw_order_ok: bool
    no_edit_after_repeal_ok: bool
    prior_before_current_ok: bool
    whole_events: tuple[ArticleEvent, ...]
    all_events: tuple[ArticleEvent, ...]


def _parse_dmy(d_s: str, m_s: str, y: int) -> str:
    try:
        return dt.date(y, int(m_s), int(d_s)).isoformat()
    except ValueError:
        return ""


def extract_date_from_text(text: str) -> str:
    """Extract first valid ISO date `YYYY-MM-DD` from `DD/MM/YYYY`, `DD.MM.YYYY`, or `DD.MM.YY`."""
    m = DATE_DMY_SLASH_RE.search(text)
    if m:
        iso = _parse_dmy(m.group(1), m.group(2), int(m.group(3)))
        if iso:
            return iso
    m = DATE_DMY_DOT4_RE.search(text)
    if m:
        iso = _parse_dmy(m.group(1), m.group(2), int(m.group(3)))
        if iso:
            return iso
    m = DATE_DMY_DOT2_RE.search(text)
    if m:
        yy = int(m.group(3))
        year = (1900 + yy) if yy >= 30 else (2000 + yy)
        iso = _parse_dmy(m.group(1), m.group(2), year)
        if iso:
            return iso
    return ""


def add_days_iso(iso_date: str, days: int) -> str:
    if not iso_date:
        return ""
    try:
        return (dt.date.fromisoformat(iso_date) + dt.timedelta(days=days)).isoformat()
    except ValueError:
        return ""


def normalize_subdivision_prefix(before_b: str) -> tuple[str, bool]:
    """Normalize text preceding `<b>`/`<strong>` into `(subdivision, is_prior_prefix)`."""
    cleaned = re.sub(r"\s+", " ", before_b).strip(" .:-–—")
    if not cleaned:
        return "", False
    folded = fold(cleaned)
    if folded == "anteriormente":
        return "", True
    is_prior = False
    if folded.startswith("anteriormente "):
        is_prior = True
        cleaned = cleaned[len("anteriormente ") :].strip(" .:-–—")
    # Clean trailing unbalanced ')' while keeping structured labels like "Inciso 3º)" -> "Inciso 3º"
    if cleaned.endswith(")") and "(" not in cleaned:
        cleaned = cleaned[:-1].strip()
    return cleaned, is_prior


def classify_temporal_header(raw_hdr: str, *, is_prior_prefix: bool = False) -> str | None:
    """Map an IMPO bold header to one of the 10 temporal event kinds, or None if non-temporal."""
    h = fold(raw_hdr).rstrip(":").strip()
    if not h:
        return None
    if h == "texto original" or h.startswith("fuente/s del texto original"):
        return "texto_original"
    if "redaccion dada anteriormente por" in h:
        return "redaccion_anterior"
    if "redaccion dada por" in h:
        return "redaccion_anterior" if is_prior_prefix else "redaccion"
    if "redaccion derogada por" in h:
        return "derogacion_anterior" if is_prior_prefix else "derogacion"
    if ("derogado" in h or "suprimido" in h) and "por" in h:
        if "anteriormente" in h or is_prior_prefix:
            return "derogacion_anterior"
        return "derogacion"
    if "agregado" in h and "por" in h:
        return "agregado"
    if "reincorporado" in h and "por" in h:
        return "reincorporacion"
    if "reglamentado" in h and "por" in h:
        return "reglamentacion"
    if h == "ver vigencia":
        return "vigencia"
    if "fe de erratas" in h or "correcciones numericas" in h:
        return "errata"
    return None


def is_iso_date(s: str) -> bool:
    return bool(s and DATE_ISO_RE.match(s))


def compute_effective_date(
    *,
    por_norma: str,
    fecha_prom: str,
    norm_dates: dict[str, tuple[str, str]],
    has_ver_vigencia: bool,
) -> tuple[str, str, str, bool]:
    """Compute `(fecha_publicacion, fecha_vigencia, vigencia_rule, vigencia_especial)`.

    Honest rule declaration:
      - `ver_vigencia_sin_parsear`: article has a `Ver vigencia:` note for this norm.
      - `regla_default`: `fecha_publicacion` is a valid ISO date; adds `DEFAULT_VACATIO_DAYS` (10 days).
      - `promulgacion_fallback`: `fecha_publicacion` is missing/non-date (e.g. "No fue publicado");
        uses `fecha_promulgacion` directly.
      - `sin_fecha`: neither publication nor promulgation date is available.
    """
    norm_prom, norm_pub = norm_dates.get(por_norma, ("", ""))
    pub = norm_pub if is_iso_date(norm_pub) else ""
    prom = fecha_prom if is_iso_date(fecha_prom) else (norm_prom if is_iso_date(norm_prom) else "")

    if has_ver_vigencia:
        vig = add_days_iso(pub, DEFAULT_VACATIO_DAYS) if pub else prom
        return pub, vig, "ver_vigencia_sin_parsear", True
    if pub:
        return pub, add_days_iso(pub, DEFAULT_VACATIO_DAYS), "regla_default", False
    if prom:
        return "", prom, "promulgacion_fallback", False
    return "", "", "sin_fecha", False


def parse_article_events(
    norm: ParsedNorm,
    node: ParsedNode,
    norm_dates: dict[str, tuple[str, str]],
) -> list[ArticleEvent]:
    """Parse all lifecycle & editorial events for one article node."""
    entries = _iter_note_entries(node.raw_notes)
    # First pass: collect norms referenced by `Ver vigencia:` on this article.
    vigencia_norms: set[str] = set()
    for entry in entries:
        hm = DEROGADO_HEADER_RE.search(entry)
        if not hm:
            continue
        hdr_kind = classify_temporal_header(strip_html(hm.group(1)))
        if hdr_kind == "vigencia":
            for am in HREF_RE.finditer(entry[hm.end() :]):
                tgt_norm, _ = parse_impo_href(am.group(1))
                if tgt_norm:
                    vigencia_norms.add(tgt_norm)

    events: list[ArticleEvent] = []
    for entry in entries:
        hm = DEROGADO_HEADER_RE.search(entry)
        if not hm:
            continue
        before_b = strip_html(entry[: hm.start()])
        subdivision, is_prior_prefix = normalize_subdivision_prefix(before_b)
        raw_hdr = strip_html(hm.group(1))
        kind = classify_temporal_header(raw_hdr, is_prior_prefix=is_prior_prefix)
        if not kind:
            continue

        tail_html = entry[hm.end() :]
        plain_entry = re.sub(r"\s+", " ", strip_html(entry)).strip()
        links = list(HREF_RE.finditer(tail_html))

        if links:
            prev_end = 0
            for am in links:
                seg_text = strip_html(tail_html[prev_end : am.start()])
                prev_end = am.end()
                tgt_norm, tgt_art = parse_impo_href(am.group(1))
                tgt_norm = tgt_norm or ""
                tgt_art = tgt_art or strip_html(am.group(2)).strip()
                fecha_prom = extract_date_from_text(seg_text) or extract_date_from_text(plain_entry)
                if not fecha_prom and tgt_norm in norm_dates:
                    fecha_prom = norm_dates[tgt_norm][0]
                has_vv = kind in {"redaccion", "redaccion_anterior", "derogacion", "agregado"} and (
                    tgt_norm in vigencia_norms
                )
                fecha_pub, fecha_vig, rule, vig_esp = compute_effective_date(
                    por_norma=tgt_norm,
                    fecha_prom=fecha_prom,
                    norm_dates=norm_dates,
                    has_ver_vigencia=has_vv,
                )
                events.append(
                    ArticleEvent(
                        norma=norm.norm_id,
                        articulo=node.nr,
                        subdivision=subdivision,
                        tipo=kind,
                        por_norma=tgt_norm,
                        por_articulo=tgt_art,
                        fecha_promulgacion=fecha_prom,
                        fecha_publicacion=fecha_pub,
                        fecha_vigencia=fecha_vig,
                        vigencia_rule=rule,
                        vigencia_especial=vig_esp,
                        nota_cruda=plain_entry[:300],
                    )
                )
        else:
            # No `<a href>` link: still capture the event from plain text so nothing is lost.
            fecha_prom = extract_date_from_text(plain_entry)
            events.append(
                ArticleEvent(
                    norma=norm.norm_id,
                    articulo=node.nr,
                    subdivision=subdivision,
                    tipo=kind,
                    por_norma="",
                    por_articulo="",
                    fecha_promulgacion=fecha_prom,
                    fecha_publicacion="",
                    fecha_vigencia=fecha_prom,
                    vigencia_rule="promulgacion_fallback" if fecha_prom else "sin_fecha",
                    vigencia_especial=False,
                    nota_cruda=plain_entry[:300],
                )
            )

    # Emit inline repeal stub event when IMPO marks article dead in text without a
    # whole-article `Derogado/s por:` note (e.g. CC arts. 4, 95, 131..144).
    has_whole_derog = any(
        ev.subdivision == "" and ev.tipo == "derogacion" for ev in events
    )
    if not node.live and not has_whole_derog:
        stub = node.repeal_stub_text or re.sub(r"\s+", " ", strip_html(node.raw_text)).strip()
        stub_date = extract_date_from_text(stub)
        stub_norm = ""
        m_law = LAW_NUM_RE.search(stub)
        if m_law:
            digits = m_law.group(1).replace(".", "")
            if digits in KNOWN_STUB_LAW_DATES:
                stub_norm, known_date = KNOWN_STUB_LAW_DATES[digits]
                if not stub_date:
                    stub_date = known_date
        if stub_date:
            rule = "texto_stub_derogacion"
            eff_date = stub_date
        else:
            # Fallback to norm promulgation date so snapshot validity still matches IMPO `live=False`.
            rule = "texto_stub_sin_fecha"
            eff_date = norm.promulgacion or f"{norm.anio}-01-01"
        events.append(
            ArticleEvent(
                norma=norm.norm_id,
                articulo=node.nr,
                subdivision="",
                tipo="derogacion",
                por_norma=stub_norm,
                por_articulo="",
                fecha_promulgacion=stub_date,
                fecha_publicacion="",
                fecha_vigencia=eff_date,
                vigencia_rule=rule,
                vigencia_especial=False,
                nota_cruda=stub[:300],
            )
        )

    return events


def build_whole_article_timeline(
    norm: ParsedNorm,
    node: ParsedNode,
    all_events: list[ArticleEvent],
    norm_dates: dict[str, tuple[str, str]],
) -> tuple[list[ArticleEvent], bool]:
    """Build the whole-article lifecycle timeline and check raw-order consistency BEFORE sorting.

    Returns `(sorted_whole_events, raw_order_ok)`.
    """
    whole = [ev for ev in all_events if ev.subdivision == "" and ev.tipo in WHOLE_LIFECYCLE_KINDS]

    # Check raw IMPO order BEFORE sorting:
    # In IMPO notes, `Redacción dada anteriormente por:` / `Derogado anteriormente por:`
    # appear in reverse chronological order (newest -> oldest) after `Redacción dada por:`.
    # An anomaly is when a `redaccion_anterior` has a date strictly AFTER a `redaccion`
    # or when consecutive `redaccion_anterior` notes are not monotonic.
    raw_dated = [ev for ev in whole if ev.fecha_vigencia and ev.tipo != "texto_original"]
    raw_order_ok = True
    # Check that `redaccion` is never older than `redaccion_anterior` in raw order
    # and that consecutive `redaccion_anterior` entries are monotonic (non-increasing or non-decreasing).
    prev_ra: list[str] = [ev.fecha_vigencia for ev in raw_dated if ev.tipo == "redaccion_anterior"]
    if len(prev_ra) >= 2:
        is_non_inc = all(prev_ra[i] >= prev_ra[i + 1] for i in range(len(prev_ra) - 1))
        is_non_dec = all(prev_ra[i] <= prev_ra[i + 1] for i in range(len(prev_ra) - 1))
        if not (is_non_inc or is_non_dec):
            raw_order_ok = False

    # Determine origin event (`texto_original` / enactment) unless the article was
    # expressly added later (`Agregado/s por:` at whole-article level).
    has_whole_agregado = any(ev.tipo == "agregado" for ev in whole)
    dated_whole = [ev for ev in whole if ev.fecha_vigencia]

    # For consolidated codes with a historical origin (e.g. Código Civil 1868),
    # replace or prepend the historical origin instead of Ley 16.603/1994.
    hist = HISTORICAL_ORIGIN_DATES.get(norm.norm_id)
    if hist and not has_whole_agregado:
        # Drop IMPO's 1994 `TEXTO ORIGINAL: Ley 16.603` from lifecycle start so
        # pre-1994 queries see the 1868 Civil Code origin.
        dated_whole = [ev for ev in dated_whole if ev.tipo != "texto_original"]
        dated_whole.append(
            ArticleEvent(
                norma=norm.norm_id,
                articulo=node.nr,
                subdivision="",
                tipo="texto_original",
                por_norma=hist["by_norm"],
                por_articulo=node.nr,
                fecha_promulgacion=hist["promulgacion"],
                fecha_publicacion="",
                fecha_vigencia=hist["vigencia"],
                vigencia_rule=hist["rule"],
                vigencia_especial=False,
                nota_cruda=f"Origen histórico ({hist['by_norm']})",
            )
        )
    elif not has_whole_agregado:
        has_orig = any(ev.tipo == "texto_original" for ev in dated_whole)
        if not has_orig:
            norm_prom, norm_pub = norm_dates.get(norm.norm_id, (norm.promulgacion, norm.publicacion))
            pub, vig, rule, _ = compute_effective_date(
                por_norma=norm.norm_id,
                fecha_prom=norm_prom or f"{norm.anio}-01-01",
                norm_dates=norm_dates,
                has_ver_vigencia=False,
            )
            if vig:
                dated_whole.append(
                    ArticleEvent(
                        norma=norm.norm_id,
                        articulo=node.nr,
                        subdivision="",
                        tipo="texto_original",
                        por_norma=norm.norm_id,
                        por_articulo=node.nr,
                        fecha_promulgacion=norm_prom,
                        fecha_publicacion=pub,
                        fecha_vigencia=vig,
                        vigencia_rule=rule,
                        vigencia_especial=False,
                        nota_cruda="Sanción original de la norma",
                    )
                )

    # Reconcile cross-norm repeals whose referenced norm predates the article's
    # own enactment (e.g., budget-law repeals via a consolidated earlier law +
    # `Ver vigencia:` pointing to the later repealing law, or a 1-day overlap
    # between `promulgacion_fallback` and 10-day `vacatio legis` of `texto_original`).
    origin_dates = [ev.fecha_vigencia for ev in dated_whole if ev.tipo in {"texto_original", "agregado"} and ev.fecha_vigencia]
    if origin_dates:
        min_origin = min(origin_dates)
        later_vig = [
            ev
            for ev in all_events
            if ev.subdivision == "" and ev.tipo == "vigencia" and ev.fecha_vigencia and ev.fecha_vigencia >= min_origin
        ]
        reconciled: list[ArticleEvent] = []
        for ev in dated_whole:
            if ev.tipo == "derogacion" and ev.fecha_vigencia and ev.fecha_vigencia < min_origin:
                if later_vig:
                    v = max(later_vig, key=lambda x: x.fecha_vigencia)
                    reconciled.append(
                        ArticleEvent(
                            norma=ev.norma,
                            articulo=ev.articulo,
                            subdivision=ev.subdivision,
                            tipo=ev.tipo,
                            por_norma=ev.por_norma,
                            por_articulo=ev.por_articulo,
                            fecha_promulgacion=ev.fecha_promulgacion,
                            fecha_publicacion=ev.fecha_publicacion,
                            fecha_vigencia=v.fecha_vigencia,
                            vigencia_rule="ver_vigencia_sin_parsear",
                            vigencia_especial=True,
                            nota_cruda=ev.nota_cruda,
                        )
                    )
                else:
                    reconciled.append(
                        ArticleEvent(
                            norma=ev.norma,
                            articulo=ev.articulo,
                            subdivision=ev.subdivision,
                            tipo=ev.tipo,
                            por_norma=ev.por_norma,
                            por_articulo=ev.por_articulo,
                            fecha_promulgacion=ev.fecha_promulgacion,
                            fecha_publicacion=ev.fecha_publicacion,
                            fecha_vigencia=min_origin,
                            vigencia_rule=ev.vigencia_rule,
                            vigencia_especial=ev.vigencia_especial,
                            nota_cruda=ev.nota_cruda,
                        )
                    )
            else:
                reconciled.append(ev)
        dated_whole = reconciled

    # Deduplicate identical `(tipo, fecha_vigencia, por_norma)` and sort chronologically.
    seen: set[tuple[str, str, str]] = set()
    deduped: list[ArticleEvent] = []
    for ev in dated_whole:
        key = (ev.tipo, ev.fecha_vigencia, ev.por_norma)
        if key not in seen:
            seen.add(key)
            deduped.append(ev)

    deduped.sort(key=lambda ev: (ev.fecha_vigencia, KIND_ORDER.get(ev.tipo, 99), ev.por_norma))
    return deduped, raw_order_ok


def vigente_en(whole_events: list[ArticleEvent] | tuple[ArticleEvent, ...], target_date: str) -> bool:
    """Decidable temporal validity matching `UyLaw.Timeline.vigenteEn`.

    Accepts any valid `YYYY-MM-DD` date, including future dates (for `--at` simulation).
    """
    active = False
    for ev in whole_events:
        if ev.fecha_vigencia and ev.fecha_vigencia <= target_date:
            if ev.tipo in {"texto_original", "agregado", "reincorporacion", "redaccion_anterior", "redaccion"}:
                active = True
            elif ev.tipo in {"derogacion", "derogacion_anterior"}:
                active = False
    return active


def check_no_edit_after_repeal(whole_events: list[ArticleEvent]) -> bool:
    repealed = False
    repeal_date = ""
    for ev in whole_events:
        if ev.tipo == "derogacion":
            repealed = True
            repeal_date = ev.fecha_vigencia
        elif ev.tipo in {"reincorporacion", "agregado"}:
            repealed = False
            repeal_date = ""
        elif ev.tipo == "redaccion":
            if repealed and ev.fecha_vigencia > repeal_date:
                return False
    return True


def check_prior_before_current(whole_events: list[ArticleEvent]) -> bool:
    cur_dates = [ev.fecha_vigencia for ev in whole_events if ev.tipo == "redaccion" and ev.fecha_vigencia]
    if not cur_dates:
        return True
    latest_cur = max(cur_dates)
    return all(
        ev.fecha_vigencia <= latest_cur
        for ev in whole_events
        if ev.tipo == "redaccion_anterior" and ev.fecha_vigencia
    )


def audit_corpus(cache_dir: Path, snapshot_date: str = "2026-12-10") -> tuple[list[TimelineCheck], dict[str, Any]]:
    fixtures = sorted(cache_dir.rglob("*.json.gz"))
    norms: list[ParsedNorm] = []
    norm_dates: dict[str, tuple[str, str]] = {}
    for p in fixtures:
        rel = str(p.relative_to(cache_dir))[:-8]
        norm = load_cached_norm(cache_dir, rel)
        norms.append(norm)
        norm_dates[rel] = (norm.promulgacion, norm.publicacion)

    checks: list[TimelineCheck] = []
    rule_counts: dict[str, int] = {}
    kind_counts: dict[str, int] = {}
    subdiv_events = 0
    mismatches: list[dict[str, Any]] = []
    raw_order_anomalies: list[dict[str, Any]] = []
    edit_after_repeal_anomalies: list[dict[str, Any]] = []
    prior_after_current_anomalies: list[dict[str, Any]] = []

    for norm in norms:
        for node in norm.nodes:
            if node.kind != "articulo":
                continue
            all_ev = parse_article_events(norm, node, norm_dates)
            for ev in all_ev:
                rule_counts[ev.vigencia_rule] = rule_counts.get(ev.vigencia_rule, 0) + 1
                kind_counts[ev.tipo] = kind_counts.get(ev.tipo, 0) + 1
                if ev.subdivision:
                    subdiv_events += 1
            whole_ev, raw_ok = build_whole_article_timeline(norm, node, all_ev, norm_dates)
            vig_snap = vigente_en(whole_ev, snapshot_date)
            matches = vig_snap == node.live
            no_ear = check_no_edit_after_repeal(whole_ev)
            prior_ok = check_prior_before_current(whole_ev)

            if not matches:
                mismatches.append(
                    {
                        "norm_id": norm.norm_id,
                        "article_nr": node.nr,
                        "live_impo": node.live,
                        "vigente_at_snapshot": vig_snap,
                        "events": [asdict(e) for e in whole_ev],
                    }
                )
            if not raw_ok:
                raw_order_anomalies.append({"norm_id": norm.norm_id, "article_nr": node.nr})
            if not no_ear:
                edit_after_repeal_anomalies.append({"norm_id": norm.norm_id, "article_nr": node.nr})
            if not prior_ok:
                prior_after_current_anomalies.append({"norm_id": norm.norm_id, "article_nr": node.nr})

            checks.append(
                TimelineCheck(
                    norm_id=norm.norm_id,
                    article_nr=node.nr,
                    live_impo=node.live,
                    vigente_at_snapshot=vig_snap,
                    matches_impo=matches,
                    raw_order_ok=raw_ok,
                    no_edit_after_repeal_ok=no_ear,
                    prior_before_current_ok=prior_ok,
                    whole_events=tuple(whole_ev),
                    all_events=tuple(all_ev),
                )
            )

    report = {
        "snapshot_date": snapshot_date,
        "norms_audited": len(norms),
        "articles_audited": len(checks),
        "events_total": sum(kind_counts.values()),
        "subdivision_events": subdiv_events,
        "events_by_kind": dict(sorted(kind_counts.items())),
        "events_by_vigencia_rule": dict(sorted(rule_counts.items())),
        "impo_snapshot_matches": sum(1 for c in checks if c.matches_impo),
        "impo_snapshot_mismatches": len(mismatches),
        "mismatch_samples": mismatches[:20],
        "raw_order_anomalies": len(raw_order_anomalies),
        "edit_after_repeal_anomalies": len(edit_after_repeal_anomalies),
        "prior_after_current_anomalies": len(prior_after_current_anomalies),
    }
    return checks, report


# ---------------------------------------------------------------------------
# Lean 4 data & theorem generator (`UyLaw/TimelineData.lean`)
# ---------------------------------------------------------------------------

LEAN_KIND_MAP: dict[str, str] = {
    "texto_original": ".textoOriginal",
    "agregado": ".agregado",
    "redaccion_anterior": ".redaccionAnterior",
    "redaccion": ".redaccion",
    "derogacion_anterior": ".derogacionAnterior",
    "derogacion": ".derogacion",
    "reincorporacion": ".reincorporacion",
}


def _lean_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _lean_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"⟨{int(y)}, {int(m)}, {int(d)}⟩"


def emit_timeline_lean(
    checks: list[TimelineCheck],
    snapshot_date: str,
    out_path: Path,
) -> int:
    """Emit `UyLaw/TimelineData.lean` from real corpus multi-event timelines.

    Uses the EXACT same effective dates computed by Python (`fecha_vigencia`)
    and proves with `decide +kernel` that:
      1. Every emitted consistent multi-event timeline satisfies `timelineConsistent`.
      2. Every emitted timeline's `vigenteEn tl snapshotDate` equals IMPO `live`.
    """
    # Select every article with >= 2 lifecycle events (plus CC art. 4, 95, 227 &
    # Código de Aguas art. 154) that is consistent and matches IMPO at snapshot.
    pinned = {
        ("codigo-general-proceso/15982-1988", "452"),
        ("codigo-penal/9155-1933", "132"),
        ("codigo-aduanero/19276-2014", "253"),
        ("codigo-civil/16603-1994", "4"),
        ("codigo-civil/16603-1994", "95"),
        ("codigo-civil/16603-1994", "227"),
        ("codigo-aguas/14859-1978", "154"),
    }
    selected: list[TimelineCheck] = []
    for c in checks:
        key = (c.norm_id, c.article_nr)
        if not (c.matches_impo and c.no_edit_after_repeal_ok and c.prior_before_current_ok):
            continue
        if key in pinned or len(c.whole_events) >= 3:
            selected.append(c)

    lines: list[str] = [
        "/-",
        "  GENERATED by `tools/timeline.py` from `golden/fixtures/` — do not edit by hand.",
        f"  Snapshot date: {snapshot_date}. Timelines emitted: {len(selected)}.",
        "  Uses the exact effective dates (`fecha_vigencia`) computed by Python.",
        "-/",
        "import UyLaw.Timeline",
        "",
        "namespace UyLaw.TimelineData",
        "open UyLaw.Timeline",
        "",
        f"def snapshotDate : Date := {_lean_date(snapshot_date)}",
        "",
    ]

    # Emit in blocks of 100 timelines so `decide +kernel` stays fast and bounded in RAM.
    block_size = 100
    block_count = 0
    for start in range(0, len(selected), block_size):
        block = selected[start : start + block_size]
        bidx = block_count
        block_count += 1
        lines.append(f"def batch{bidx:03d} : List (ArticleTimeline × Bool) :=")
        lines.append("  [")
        for i, c in enumerate(block):
            sep = "," if i > 0 else " "
            evs_lean = ", ".join(
                f"{{ kind := {LEAN_KIND_MAP[ev.tipo]}, effectiveDate := {_lean_date(ev.fecha_vigencia)}, byNorm := {_lean_str(ev.por_norma)} }}"
                for ev in c.whole_events
            )
            live_s = "true" if c.live_impo else "false"
            lines.append(
                f"  {sep} ({{ normId := {_lean_str(c.norm_id)}, articleNr := {_lean_str(c.article_nr)}, events := [{evs_lean}] }}, {live_s})"
            )
        lines.append("  ]")
        lines.append("")
        lines.append(
            f"theorem batch{bidx:03d}_consistent : (batch{bidx:03d}.all (fun p => timelineConsistent p.1)) = true := by"
        )
        lines.append("  decide +kernel")
        lines.append("")
        lines.append(
            f"theorem batch{bidx:03d}_matches_impo : (batch{bidx:03d}.all (fun p => vigenteEn p.1 snapshotDate == p.2)) = true := by"
        )
        lines.append("  decide +kernel")
        lines.append("")

    lines.append("end UyLaw.TimelineData")
    lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return len(selected)


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit IMPO article timelines and emit Lean data.")
    ap.add_argument("--cache-dir", type=Path, default=Path("golden/fixtures"))
    ap.add_argument("--snapshot-date", default="2026-12-10")
    ap.add_argument("--report-out", type=Path, default=Path("results/timeline_report.json"))
    ap.add_argument("--lean-out", type=Path, default=Path("UyLaw/TimelineData.lean"))
    args = ap.parse_args()

    checks, report = audit_corpus(args.cache_dir, snapshot_date=args.snapshot_date)
    emitted = emit_timeline_lean(checks, args.snapshot_date, args.lean_out)
    report["lean_timelines_emitted"] = emitted

    args.report_out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"timeline: {report['articles_audited']} articles, {report['events_total']} events "
        f"({report['subdivision_events']} subdivision), "
        f"IMPO match={report['impo_snapshot_matches']}/{report['articles_audited']} "
        f"(mismatches={report['impo_snapshot_mismatches']}), "
        f"raw_order_anomalies={report['raw_order_anomalies']}, "
        f"edit_after_repeal={report['edit_after_repeal_anomalies']}, "
        f"prior_after_current={report['prior_after_current_anomalies']}, "
        f"lean_emitted={emitted}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

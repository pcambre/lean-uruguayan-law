#!/usr/bin/env python3
"""Shared normalization, IMPO ID, and LSB-first balanced-tree helpers for UyLaw."""

from __future__ import annotations

import html
import json
import re
import unicodedata
from pathlib import Path
from typing import Callable, Sequence, TypeVar

T = TypeVar("T")

IMPO_BASE_URL = "https://www.impo.com.uy/bases"

PILOT_NORMS: list[str] = [
    "constitucion/1967-1967",
    "disposiciones-transitorias-especiales-constitucion/1967-1967",
]

PHASE2_NORMS: list[str] = [
    *PILOT_NORMS,
    # National Codes (13) + TOCAF
    "codigo-civil/16603-1994",
    "codigo-penal/9155-1933",
    "codigo-general-proceso/15982-1988",
    "codigo-proceso-penal-2017/19293-2014",
    "codigo-tributario/14306-1974",
    "codigo-comercio/817-1865",
    "codigo-ninez-adolescencia/17823-2004",
    "codigo-aduanero/19276-2014",
    "codigo-rural/10024-1941",
    "codigo-aguas/14859-1978",
    "codigo-mineria/15242-1982",
    "codigo-aeronautico/14305-1974",
    "codigo-contencioso-administrativo/20333-2024",
    "tocaf2012/150-2012",
    # Flagship omnibus & transparency laws
    "leyes/19889-2020",
    "leyes/18331-2008",
    "leyes/18381-2008",
]

PHASE4_DECREES: list[str] = [
    "decretos/414-2009",   # Reglamentación Ley 18.331 (Protección de Datos Personales)
    "decretos/232-2010",   # Reglamentación Ley 18.381 (Acceso a la Información Pública)
    "decretos/96-2015",    # Reglamentación Código Aduanero (CAROU)
    "decretos/146-2009",   # Reglamentación Ley 18.387 (Concursos)
    "decretos/327-2020",   # Reglamentación Ley 19.889 (LUC)
    "decretos/64-2020",    # Actualización reglamentaria Ley 18.331
]

PHASE_NORMS: dict[int, list[str]] = {
    1: PILOT_NORMS,
    2: PHASE2_NORMS,
}

PHASE_IN_SCOPE_BASES: dict[int, set[str]] = {
    1: {"constitucion", "disposiciones-transitorias-especiales-constitucion"},
    2: {
        "constitucion",
        "disposiciones-transitorias-especiales-constitucion",
        "codigo-civil",
        "codigo-penal",
        "codigo-general-proceso",
        "codigo-proceso-penal-2017",
        "codigo-comercio",
        "codigo-tributario",
        "codigo-ninez-adolescencia",
        "codigo-aduanero",
        "codigo-rural",
        "codigo-aguas",
        "codigo-mineria",
        "codigo-aeronautico",
        "codigo-contencioso-administrativo",
        "tocaf2012",
    },
    3: {
        "constitucion",
        "disposiciones-transitorias-especiales-constitucion",
        "leyes",
        "decretos-ley",
        "codigo-civil",
        "codigo-penal",
        "codigo-general-proceso",
        "codigo-proceso-penal-2017",
        "codigo-comercio",
        "codigo-tributario",
        "codigo-ninez-adolescencia",
        "codigo-aduanero",
        "codigo-rural",
        "codigo-aguas",
        "codigo-mineria",
        "codigo-aeronautico",
        "codigo-contencioso-administrativo",
        "tocaf2012",
        "texto-ordenado-1996",
    },
    4: {
        "constitucion",
        "disposiciones-transitorias-especiales-constitucion",
        "leyes",
        "decretos-ley",
        "decretos",
        "codigo-civil",
        "codigo-penal",
        "codigo-general-proceso",
        "codigo-proceso-penal-2017",
        "codigo-comercio",
        "codigo-tributario",
        "codigo-ninez-adolescencia",
        "codigo-aduanero",
        "codigo-rural",
        "codigo-aguas",
        "codigo-mineria",
        "codigo-aeronautico",
        "codigo-contencioso-administrativo",
        "tocaf2012",
        "texto-ordenado-1996",
    },
}

ROMAN_SEQ = [
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX",
    "XXI", "XXII", "XXIII", "XXIV", "XXV", "XXVI", "XXVII", "XXVIII", "XXIX", "XXX",
]
ROMAN_INDEX = {r: i for i, r in enumerate(ROMAN_SEQ)}


ROMAN_RE = re.compile(r"^[IVXLCDM]+$", re.I)

LATIN_SUFFIXES = (
    "BIS",
    "TER",
    "QUATER",
    "CUATER",
    "QUINQUIES",
    "SEXIES",
    "SEPTIES",
    "OCTIES",
    "NONIES",
    "DECIES",
)

SPANISH_ORDINALS: dict[str, str] = {
    "PRIMERO": "I",
    "PRIMERA": "I",
    "SEGUNDO": "II",
    "SEGUNDA": "II",
    "TERCERO": "III",
    "TERCERA": "III",
    "CUARTO": "IV",
    "CUARTA": "IV",
    "QUINTO": "V",
    "QUINTA": "V",
    "SEXTO": "VI",
    "SEXTA": "VI",
    "SEPTIMO": "VII",
    "SEPTIMA": "VII",
    "OCTAVO": "VIII",
    "OCTAVA": "VIII",
    "NOVENO": "IX",
    "NOVENA": "IX",
    "DECIMO": "X",
    "DECIMA": "X",
    "UNICO": "UNICO",
    "UNICA": "UNICO",
    "PRELIMINAR": "PRELIMINAR",
    "FINAL": "FINAL",
    "1": "I",
    "2": "II",
    "3": "III",
    "4": "IV",
    "5": "V",
    "6": "VI",
    "7": "VII",
    "8": "VIII",
    "9": "IX",
    "10": "X",
    "11": "XI",
    "12": "XII",
    "13": "XIII",
    "14": "XIV",
    "15": "XV",
    "16": "XVI",
    "17": "XVII",
    "18": "XVIII",
    "19": "XIX",
    "20": "XX",
}


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def fold(text: str) -> str:
    """M-19 folded form for matching: NFC, lowercase, no accents, no º/°/ª, collapsed spaces."""
    s = unicodedata.normalize("NFD", nfc(text))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.lower()
    s = re.sub(r"[º°ª]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def strip_html(text: str) -> str:
    """Strip HTML tags and unescape HTML entities, keeping line breaks from <br>."""
    s = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s)


def norm_base(norm_id: str) -> str:
    return norm_id.split("/", 1)[0].lower()


def norm_lean_ident(norm_id: str) -> str:
    """Valid Lean identifier fragment derived from a canonical NormId."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", norm_id).strip("_")
    return f"n_{cleaned}"


def normalize_article_nr(raw: str) -> str:
    """M-11 article / provision label normalization.

    Examples:
      '14'       -> '14'
      '14.'      -> '14'
      '14°'      -> '14'
      '14 BIS'   -> '14-BIS'
      '14_BIS'   -> '14-BIS'
      '14bis'    -> '14-BIS'
      '120_6'    -> '120-6'
      '176_A'    -> '176-A'
      '26_BIS-A' -> '26-BIS-A'
      'V´'       -> "V'"
      'Z\"'      -> "Z''"
    """
    s = nfc(raw).strip()
    s = s.replace("\u00b4", "'").replace("\u2019", "'").replace("\u2018", "'").replace('"', "''")
    s = re.sub(r"[º°ª]", "", s)
    s = s.rstrip(".)").strip()
    # Normalize "14 BIS", "14_BIS", "14-bis", "14bis" -> "14-BIS"
    m = re.match(
        r"^(\d+)[\s\-_]*(" + "|".join(LATIN_SUFFIXES) + r")$",
        s,
        flags=re.I,
    )
    if m:
        return f"{m.group(1)}-{m.group(2).upper()}"
    # Compound suffix inserted after a Latin one: "26_BIS-A", "26 BIS A" -> "26-BIS-A" (Ley 19.824, P2)
    mc = re.match(
        r"^(\d+)[\s\-_]*(" + "|".join(LATIN_SUFFIXES) + r")[\s\-_]+([A-Za-z0-9]+)$",
        s,
        flags=re.I,
    )
    if mc:
        return f"{mc.group(1)}-{mc.group(2).upper()}-{mc.group(3).upper()}"
    # Normalize IMPO sub-article suffixes like "120_6", "120 - 6", "176_A", "176-A"
    m2 = re.match(r"^(\d+)\s*[_\-]\s*([A-Za-z0-9]+)$", s)
    if m2:
        return f"{m2.group(1)}-{m2.group(2).upper()}"
    if re.match(r"^[A-Za-z][']+$", s) or re.match(r"^[A-Za-z]$", s):
        return s[0].upper() + s[1:]
    return re.sub(r"\s+", " ", s)


def parse_impo_href(href: str) -> tuple[str | None, str]:
    """Parse an IMPO /bases/... href into `(norm_id, article_nr)`.

    Returns `(None, "")` if the href does not point to `/bases/...`.
    If the link targets a whole norm (no article segment), `article_nr` is `""`.
    """
    s = html.unescape(href).strip()
    # Strip scheme + host if present
    s = re.sub(r"^https?://[^/]+", "", s, flags=re.I)
    # Strip query string and fragment
    s = s.split("#", 1)[0].split("?", 1)[0].strip()
    if not s.lower().startswith("/bases/"):
        return None, ""
    rest = s[len("/bases/") :].strip("/")
    parts = [p for p in rest.split("/") if p]
    if len(parts) < 2:
        return None, ""
    base = parts[0].lower()
    doc = parts[1]
    norm_id = f"{base}/{doc}"
    if len(parts) >= 3:
        return norm_id, normalize_article_nr(parts[2])
    return norm_id, ""


# ---------------------------------------------------------------------------
# LSB-first balanced binary tree addressing (mirrors UyLaw.Basic.T.get)
# ---------------------------------------------------------------------------


def code_child(code: int, depth: int, bit: int) -> int:
    """Child heap code for LSB-first traversal (bit 0 = left, bit 1 = right)."""
    path = code - (1 << depth)
    return path + (bit << depth) + (1 << (depth + 1))


def heap_codes(n: int) -> list[int]:
    """Return the LSB-first heap code for every index `0..n-1` in a midpoint-balanced
    document-order tree matching `UyLaw.Basic.T.get` and `UyLaw.Basic.T.ofList`."""
    codes = [0] * n

    def rec(lo: int, hi: int, code: int, depth: int) -> None:
        if lo >= hi:
            return
        m = (lo + hi) // 2
        codes[m] = code
        rec(lo, m, code_child(code, depth, 0), depth + 1)
        rec(m + 1, hi, code_child(code, depth, 1), depth + 1)

    rec(0, n, 1, 0)
    return codes


def emit_balanced_tree(
    name: str,
    type_name: str,
    items: Sequence[T],
    render_item: Callable[[T], str],
    chunk: int = 256,
) -> list[str]:
    """Emit Lean definitions for `def <name> : T <type_name> := ...` matching `heap_codes`.

    Large trees are split into `chunk`-sized helper `def`s so Lean elaborates them
    with shallow AST depth and low memory usage.
    """
    lines: list[str] = []
    counter = [0]

    def inner(lo: int, hi: int) -> str:
        if lo >= hi:
            return ".leaf"
        m = (lo + hi) // 2
        return f"(.node {inner(lo, m)} {render_item(items[m])} {inner(m + 1, hi)})"

    def rec(lo: int, hi: int) -> str:
        if lo >= hi:
            return ".leaf"
        if hi - lo <= chunk and hi - lo < len(items):
            sub = f"{name}_{counter[0]}"
            counter[0] += 1
            lines.append(f"def {sub} : T {type_name} := {inner(lo, hi)}")
            return sub
        m = (lo + hi) // 2
        return f"(.node {rec(lo, m)} {render_item(items[m])} {rec(m + 1, hi)})"

    root_expr = rec(0, len(items))
    lines.append(f"def {name} : T {type_name} := {root_expr}")
    return lines


def lean_str(value: str) -> str:
    """Escape a Python string as a Lean 4 string literal."""
    s = (
        nfc(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{s}"'


def load_law_index(catalog_dir: Path) -> dict[str, str]:
    """Load unique `(tipo, numero) -> norm_id` lookup table from `catalog/law_number_index.json`."""
    idx_path = catalog_dir / "law_number_index.json"
    if not idx_path.exists():
        return {}
    doc = json.loads(idx_path.read_text(encoding="utf-8"))
    return dict(doc.get("unique", {}))


def resolve_phase_norms(
    phase: int,
    cache_dir: Path,
    *,
    fallback_cache_dir: Path | None = None,
    catalog_path: Path | None = None,
    explicit_ids: Sequence[str] = (),
) -> tuple[list[str], dict[str, Path]]:
    """Return `(sorted_norm_ids, norm_id -> cache_dir)` for Phases 1, 2, or 3.

    In Phases 1–2, uses the fixed `PHASE_NORMS[phase]` list (unless `explicit_ids`
    is passed). In Phase 3, collects every cached norm whose base is in
    `PHASE_IN_SCOPE_BASES[3]` (optionally filtered/ordered by `catalog/norms.json`),
    falling back to `fallback_cache_dir` (e.g. `golden/fixtures`) when a file is
    not yet copied into `cache_dir`.
    """
    dirs = [d for d in (fallback_cache_dir, cache_dir) if d is not None and d.exists()]
    cached_loc: dict[str, Path] = {}
    for d in dirs:
        for p in sorted(d.rglob("*.json.gz")):
            rel = p.relative_to(d).as_posix()
            nid = rel[: -len(".json.gz")]
            if "/" in nid:
                cached_loc[nid] = d

    if explicit_ids:
        nids = sorted(dict.fromkeys(explicit_ids))
    elif phase in PHASE_NORMS:
        nids = sorted(dict.fromkeys(PHASE_NORMS[phase]))
    else:
        allowed = PHASE_IN_SCOPE_BASES[phase]
        found: set[str] = set()
        if catalog_path and catalog_path.exists():
            cat = json.loads(catalog_path.read_text(encoding="utf-8"))
            for item in cat.get("entries", []):
                nid = item["norm_id"]
                if nid in cached_loc and norm_base(nid) in allowed:
                    found.add(nid)
        for nid in cached_loc:
            if norm_base(nid) in allowed:
                found.add(nid)
        nids = sorted(found)

    loc_map = {nid: cached_loc.get(nid, cache_dir) for nid in nids}
    return nids, loc_map

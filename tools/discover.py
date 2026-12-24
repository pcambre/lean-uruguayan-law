#!/usr/bin/env python3
"""Catalog builder & graph-guided norm discovery for UyLaw Phase 3.

Combines three authoritative sources into `catalog/norms.json` and
`catalog/law_number_index.json`:
  1. Graph-guided discovery from cached IMPO norms (`notasArticulo`,
     `referenciasNorma`, `urlReferenciasTodaLaNorma`).
  2. Parlamento del Uruguay *Leyes Promulgadas* CSV/JSON export
     (`--parlamento-csv` / `--parlamento-json`, columns `Numero_de_Ley`,
     `Fecha`, `Texto_Actualizado`, `Titulo`).
  3. Optional bulk IMPO JSON snapshot directory (`--bulk-dir`).

Usage:
  python3 -I tools/discover.py --cache-dir .cache/impo
  python3 -I tools/discover.py --cache-dir golden/fixtures --parlamento-csv src-data/leyes-promulgadas.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_refs import extract_track_a
from impo_common import PHASE2_NORMS, PHASE4_DECREES, PHASE_IN_SCOPE_BASES, norm_base, parse_impo_href
from parse_impo import load_cached_norm

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = ROOT / ".cache" / "impo"
DEFAULT_CATALOG_DIR = ROOT / "catalog"

HREF_RE = re.compile(r'href=["\']([^"\']+)["\']', re.I)
LAW_NUM_YEAR_RE = re.compile(r"^(leyes|decretos-ley|decretos|codigo-[a-z0-9\-]+)/(\d+)-(\d{4})$")


def _iter_cached_norm_ids(cache_dir: Path) -> list[str]:
    if not cache_dir.exists():
        return []
    found: list[str] = []
    for p in sorted(cache_dir.rglob("*.json.gz")):
        rel = p.relative_to(cache_dir).as_posix()
        norm_id = rel[: -len(".json.gz")]
        if "/" in norm_id:
            found.append(norm_id)
    return found


def _extract_year(fecha: str) -> str | None:
    m = re.search(r"\b(18\d{2}|19\d{2}|20\d{2})\b", fecha or "")
    return m.group(1) if m else None


def _ingest_parlamento_csv(
    path: Path,
    allowed_bases: set[str],
    entries: dict[str, dict[str, Any]],
) -> int:
    added = 0
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            norm_id: str | None = None
            for col in ("Texto_Actualizado", "texto_actualizado", "IMPO", "url", "URL"):
                val = (row.get(col) or "").strip()
                if val:
                    tid, _ = parse_impo_href(val)
                    if tid and norm_base(tid) in allowed_bases:
                        norm_id = tid
                        break
            if not norm_id:
                num_raw = (row.get("Numero_de_Ley") or row.get("numero") or "").strip()
                num = re.sub(r"[^\d]", "", num_raw)
                yr = _extract_year(row.get("Fecha") or row.get("fecha") or "")
                if num and yr:
                    # 1973-1985 dictatorship norms (14.173..15.738) live under decretos-ley/ on IMPO
                    n_int = int(num)
                    base = "decretos-ley" if 14173 <= n_int <= 15738 else "leyes"
                    norm_id = f"{base}/{num}-{yr}"
            if not norm_id:
                continue
            rec = entries.setdefault(
                norm_id,
                {
                    "norm_id": norm_id,
                    "base": norm_base(norm_id),
                    "origins": [],
                    "ver_refs": 0,
                    "mod_refs": 0,
                    "norm_refs": 0,
                    "total_refs": 0,
                    "cited_by": [],
                },
            )
            if "parlamento" not in rec["origins"]:
                rec["origins"].append("parlamento")
                added += 1
            title = (row.get("Titulo") or row.get("Asunto") or "").strip()
            if title and not rec.get("title"):
                rec["title"] = title[:240]
    return added


def _ingest_parlamento_json(
    path: Path,
    allowed_bases: set[str],
    entries: dict[str, dict[str, Any]],
) -> int:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data if isinstance(data, list) else data.get("items") or data.get("leyes") or data.get("data") or []
    added = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        norm_id: str | None = None
        for col in ("Texto_Actualizado", "texto_actualizado", "impoUrl", "url"):
            val = str(row.get(col) or "").strip()
            if val:
                tid, _ = parse_impo_href(val)
                if tid and norm_base(tid) in allowed_bases:
                    norm_id = tid
                    break
        if not norm_id:
            num = re.sub(r"[^\d]", "", str(row.get("Numero_de_Ley") or row.get("numero") or ""))
            yr = _extract_year(str(row.get("Fecha") or row.get("fecha") or ""))
            if num and yr:
                n_int = int(num)
                base = "decretos-ley" if 14173 <= n_int <= 15738 else "leyes"
                norm_id = f"{base}/{num}-{yr}"
        if not norm_id:
            continue
        rec = entries.setdefault(
            norm_id,
            {
                "norm_id": norm_id,
                "base": norm_base(norm_id),
                "origins": [],
                "ver_refs": 0,
                "mod_refs": 0,
                "norm_refs": 0,
                "total_refs": 0,
                "cited_by": [],
            },
        )
        if "parlamento" not in rec["origins"]:
            rec["origins"].append("parlamento")
            added += 1
        title = str(row.get("Titulo") or row.get("Asunto") or "").strip()
        if title and not rec.get("title"):
            rec["title"] = title[:240]
    return added


def _ingest_bulk_dir(
    bulk_dir: Path,
    allowed_bases: set[str],
    entries: dict[str, dict[str, Any]],
) -> int:
    added = 0
    for pat in ("*.json.gz", "*.json"):
        for p in sorted(bulk_dir.rglob(pat)):
            rel = p.relative_to(bulk_dir).as_posix()
            if rel.endswith(".json.gz"):
                norm_id = rel[: -len(".json.gz")]
            else:
                norm_id = rel[: -len(".json")]
            if "/" not in norm_id or norm_base(norm_id) not in allowed_bases:
                continue
            rec = entries.setdefault(
                norm_id,
                {
                    "norm_id": norm_id,
                    "base": norm_base(norm_id),
                    "origins": [],
                    "ver_refs": 0,
                    "mod_refs": 0,
                    "norm_refs": 0,
                    "total_refs": 0,
                    "cited_by": [],
                },
            )
            if "bulk" not in rec["origins"]:
                rec["origins"].append("bulk")
                added += 1
    return added


def build_law_number_index(norm_ids: list[str]) -> tuple[dict[str, Any], dict[str, str]]:
    """Map `(tipo, numero)` -> canonical NormId with explicit collision & alias tracking (M-10, M-15).

    Keys are `"ley:<num>"`, `"decreto-ley:<num>"`, and `"any:<num>"`.
    When both a Code (`codigo-*/<num>-<year>`) and its enactment wrapper
    (`leyes/<num>-<year>` or `decretos-ley/<num>-<year>`) exist, the Code is
    preferred as the canonical target and the wrapper -> Code alias is recorded
    in `aliases` (MODEL.md M-10).
    """
    # Detect enactment-wrapper -> Code aliases (e.g. leyes/19293-2014 -> codigo-proceso-penal-2017/19293-2014)
    code_by_doc: dict[str, str] = {}
    for nid in norm_ids:
        m = LAW_NUM_YEAR_RE.match(nid)
        if m and m.group(1).startswith("codigo-"):
            code_by_doc[f"{m.group(2)}-{m.group(3)}"] = nid

    aliases: dict[str, str] = {}
    for nid in norm_ids:
        m = LAW_NUM_YEAR_RE.match(nid)
        if m and m.group(1) in ("leyes", "decretos-ley"):
            doc_key = f"{m.group(2)}-{m.group(3)}"
            if doc_key in code_by_doc:
                aliases[nid] = code_by_doc[doc_key]

    by_key: dict[str, set[str]] = defaultdict(set)
    for nid in norm_ids:
        m = LAW_NUM_YEAR_RE.match(nid)
        if not m:
            continue
        base, num, _yr = m.groups()
        canonical = aliases.get(nid, nid)
        if base.startswith("codigo-"):
            by_key[f"any:{int(num)}"].add(canonical)
            # Codes enacted 1973-1985 (14.173..15.738) were enacted as Decretos-Ley
            n_int = int(num)
            tipo = "decreto-ley" if 14173 <= n_int <= 15738 else "ley"
            by_key[f"{tipo}:{int(num)}"].add(canonical)
        elif base == "decretos":
            # Decrees are numbered per year (`Decreto 414/009` -> `decretos/414-2009`)
            by_key[f"decreto:{int(num)}-{_yr}"].add(canonical)
            by_key[f"decreto:{int(num)}-{_yr[1:]}"].add(canonical)
            by_key[f"decreto:{int(num)}-{_yr[2:]}"].add(canonical)
        else:
            tipo = "ley" if base == "leyes" else "decreto-ley"
            by_key[f"{tipo}:{int(num)}"].add(canonical)
            by_key[f"any:{int(num)}"].add(canonical)

    unique: dict[str, str] = {}
    collisions: dict[str, list[str]] = {}
    for k, vals in sorted(by_key.items()):
        if len(vals) == 1:
            unique[k] = next(iter(vals))
        else:
            collisions[k] = sorted(vals)

    index_doc = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "unique_count": len(unique),
        "collision_count": len(collisions),
        "alias_count": len(aliases),
        "unique": unique,
        "collisions": collisions,
    }
    return index_doc, dict(sorted(aliases.items()))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    ap.add_argument("--fallback-cache-dir", type=Path, default=ROOT / "golden" / "fixtures")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_CATALOG_DIR)
    ap.add_argument("--parlamento-csv", type=Path, default=None)
    ap.add_argument("--parlamento-json", type=Path, default=None)
    ap.add_argument("--bulk-dir", type=Path, default=None)
    ap.add_argument("--include-decrees", action="store_true", help="Include Phase 4 executive decrees (`decretos/`)")
    args = ap.parse_args()

    allowed_bases = PHASE_IN_SCOPE_BASES[4] if args.include_decrees else PHASE_IN_SCOPE_BASES[3]
    entries: dict[str, dict[str, Any]] = {}

    def ensure_entry(nid: str, origin: str) -> dict[str, Any]:
        rec = entries.setdefault(
            nid,
            {
                "norm_id": nid,
                "base": norm_base(nid),
                "origins": [],
                "ver_refs": 0,
                "mod_refs": 0,
                "norm_refs": 0,
                "total_refs": 0,
                "cited_by": [],
            },
        )
        if origin not in rec["origins"]:
            rec["origins"].append(origin)
        return rec

    # 1. Seed with Phase 2 norms (and landmark Phase 4 decrees when enabled)
    for nid in PHASE2_NORMS:
        ensure_entry(nid, "phase2_seed")
    if args.include_decrees:
        for nid in PHASE4_DECREES:
            ensure_entry(nid, "phase4_decree_seed")

    # 2. Scan cached IMPO norms (primary cache-dir + fallback fixtures)
    cached_map: dict[str, Path] = {}
    for d in (args.fallback_cache_dir, args.cache_dir):
        if d and d.exists():
            for nid in _iter_cached_norm_ids(d):
                if norm_base(nid) in allowed_bases:
                    cached_map[nid] = d

    for nid in sorted(cached_map):
        ensure_entry(nid, "cached")

    # Extract 1-hop graph links from every cached norm
    for nid in sorted(cached_map):
        norm = load_cached_norm(cached_map[nid], nid)
        rec_self = entries[nid]
        if norm.nombre and not rec_self.get("title"):
            rec_self["title"] = norm.nombre[:240]

        ta = extract_track_a(norm, allowed_bases, set(cached_map))
        for r in ta.external_ver:
            if norm_base(r.target_norm_id) not in allowed_bases:
                continue
            tgt = ensure_entry(r.target_norm_id, "graph_ver")
            tgt["ver_refs"] += 1
            tgt["total_refs"] += 1
            if nid not in tgt["cited_by"]:
                tgt["cited_by"].append(nid)
        for r in ta.mod_refs:
            if r.is_internal or norm_base(r.target_norm_id) not in allowed_bases:
                continue
            tgt = ensure_entry(r.target_norm_id, "graph_mod")
            tgt["mod_refs"] += 1
            tgt["total_refs"] += 1
            if nid not in tgt["cited_by"]:
                tgt["cited_by"].append(nid)
        for href in HREF_RE.findall(norm.norm_refs_html or ""):
            tid, _ = parse_impo_href(href)
            if tid and tid != nid and norm_base(tid) in allowed_bases:
                tgt = ensure_entry(tid, "graph_norm_refs")
                tgt["norm_refs"] += 1
                tgt["total_refs"] += 1
                if nid not in tgt["cited_by"]:
                    tgt["cited_by"].append(nid)

    # 3. Optional Parlamento CSV / JSON and Bulk directory
    parl_added = 0
    if args.parlamento_csv:
        parl_added += _ingest_parlamento_csv(args.parlamento_csv, allowed_bases, entries)
    if args.parlamento_json:
        parl_added += _ingest_parlamento_json(args.parlamento_json, allowed_bases, entries)
    bulk_added = 0
    if args.bulk_dir:
        bulk_added += _ingest_bulk_dir(args.bulk_dir, allowed_bases, entries)

    # Sort deterministically by priority: Phase 2 seeds first, then ver_refs desc, total_refs desc, norm_id asc
    for rec in entries.values():
        rec["origins"] = sorted(rec["origins"])
        rec["cited_by"] = sorted(rec["cited_by"])
        rec["cached"] = rec["norm_id"] in cached_map

    ordered = sorted(
        entries.values(),
        key=lambda r: (
            0 if "phase2_seed" in r["origins"] else 1,
            0 if r["ver_refs"] > 0 else 1,
            -r["ver_refs"],
            -r["total_refs"],
            r["norm_id"],
        ),
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    catalog_doc = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scanned_cached_norms": len(cached_map),
        "total_norms": len(ordered),
        "cached_norms": sum(1 for r in ordered if r["cached"]),
        "missing_norms": sum(1 for r in ordered if not r["cached"]),
        "parlamento_added": parl_added,
        "bulk_added": bulk_added,
        "entries": ordered,
    }
    norms_path = args.out_dir / "norms.json"
    norms_path.write_text(json.dumps(catalog_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    law_idx, aliases = build_law_number_index([r["norm_id"] for r in ordered])
    idx_path = args.out_dir / "law_number_index.json"
    idx_path.write_text(json.dumps(law_idx, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    aliases_path = args.out_dir / "aliases.json"
    aliases_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "description": "Enactment wrapper law -> canonical Code aliases (MODEL.md M-10).",
                "aliases": aliases,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    print(
        f"discover: OK -> {norms_path.relative_to(ROOT)} "
        f"(total={catalog_doc['total_norms']}, cached={catalog_doc['cached_norms']}, "
        f"missing={catalog_doc['missing_norms']}, law_index_unique={law_idx['unique_count']}, "
        f"aliases={len(aliases)}, collisions={law_idx['collision_count']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

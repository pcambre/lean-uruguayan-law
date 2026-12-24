"""Muestra independiente de citas Track B (600 = 200 por estrato).
Uso: python3 -I sample_eval.py REFS.tsv DEV_SAMPLE.csv SEED OUT.csv
La semilla es el sha256 del archivo arbol.tgz del corte congelado (no elegida a mano).
Identidad de sorteo: sha256 de los campos de la cita (src_norm, src_nr, kind, target_norm, target_nr, cat, containers, occ).
Rango: sha256(seed:identity); se toman los 200 menores por estrato (bottom-k).
Se excluyen las 300 citas de la muestra de desarrollo (semilla 20261219) usando la misma
identidad y numeración de ocurrencias que tools/precision.py (incluye estrato y snippet)."""
from collections import Counter
import csv, hashlib, json, sys

refs, dev, seed, out = sys.argv[1:5]
F = ["src_norm", "src_nr", "kind", "target_norm", "target_nr", "cat", "containers", "occ"]
DEV_FIELDS = (
    "stratum", "src_norm", "src_nr", "target_norm",
    "target_kind", "target_nr", "snippet", "containers", "occurrence",
)
CAT_TO_STRATUM = {"internal": "internal", "external": "external_in_scope"}


def dev_identity(row):
    fields = DEV_FIELDS
    if row["target_kind"] == "articulo" and not row["containers"]:
        fields = tuple(k for k in fields if k != "containers")
    canon = json.dumps([str(row[k]) for k in fields], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:20]


dev_ids = {r["identity"] for r in csv.DictReader(open(dev, encoding="utf-8"))}
dev_occ = Counter()
pools = {}
excl = 0
for r in csv.DictReader(open(refs, encoding="utf-8"), delimiter="\t"):
    stratum = CAT_TO_STRATUM.get(r["cat"])
    if stratum is not None:
        base = (stratum, r["src_norm"], r["src_nr"], r["target_norm"], r["kind"], r["target_nr"], r["snippet"], r["containers"])
        dev_occ[base] += 1
        drow = {
            "stratum": stratum,
            "src_norm": r["src_norm"],
            "src_nr": r["src_nr"],
            "target_norm": r["target_norm"],
            "target_kind": r["kind"],
            "target_nr": r["target_nr"],
            "snippet": r["snippet"],
            "containers": r["containers"],
            "occurrence": str(dev_occ[base]),
        }
        if dev_identity(drow) in dev_ids:
            excl += 1
            continue
    ident = hashlib.sha256(json.dumps([r[f] for f in F], ensure_ascii=False).encode()).hexdigest()[:20]
    r["identity"] = ident
    r["rank"] = hashlib.sha256(f"{seed}:{ident}".encode()).hexdigest()
    pools.setdefault(r["cat"], []).append(r)
rows = []
i = 1
for cat in ("internal", "external", "oos"):
    for r in sorted(pools[cat], key=lambda r: r["rank"])[:200]:
        r["eval_id"] = f"E{i:03d}"
        i += 1
        rows.append(r)
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["eval_id", "identity", "cat", *F[:5], "containers", "occ", "rule", "snippet"], extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
print("excluidas por muestra de desarrollo:", excl, {c: len(p) for c, p in pools.items()})

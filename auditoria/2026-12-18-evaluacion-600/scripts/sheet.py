"""Hoja de juicio: para cada cita, ventana del texto fuente y destino. Uso: sheet.py MUESTRA.csv OUT.txt"""
import csv, re, sys, pickle, os
from pathlib import Path
ROOT = Path(os.environ["PUB"])
sys.path.insert(0, str(ROOT / "tools"))
from impo_common import resolve_phase_norms, strip_html
from parse_impo import load_cached_norm
cache = Path(os.environ.get("PMAP", "/tmp/pmap.pkl"))
if cache.exists():
    pm = pickle.load(open(cache, "rb"))
else:
    ids, loc = resolve_phase_norms(4, ROOT/".cache"/"impo", fallback_cache_dir=ROOT/"golden"/"fixtures", catalog_path=ROOT/"catalog"/"norms.json")
    pm = {}
    for n in ids:
        p = load_cached_norm(loc[n], n)
        pm[n] = {"nombre": p.nombre, "nodes": [(nd.kind, nd.nr, nd.live, re.sub(r"\s+"," ",strip_html(nd.raw_text)).strip(), re.sub(r"\s+"," ",strip_html(nd.raw_notes)).strip(), nd.parent_idx, nd.heading_title) for nd in p.nodes]}
    pickle.dump(pm, open(cache, "wb"))
def plain(s): return re.sub(r"\s+", " ", s).strip()
out = open(sys.argv[2], "w", encoding="utf-8")
W = int(os.environ.get("WIN", "350"))
for r in csv.DictReader(open(sys.argv[1], encoding="utf-8")):
    src = pm.get(r["src_norm"])
    txt = ""
    if src:
        cands = [n for n in src["nodes"] if n[1] == r["src_nr"] and n[0] in ("articulo","disposicion")]
        snip = plain(r["snippet"])[:40]
        for n in cands:
            if snip and snip in n[3]: txt = n[3]; break
        if not txt and cands: txt = cands[0][3]
    sn = plain(r["snippet"])
    pos = txt.find(sn[:40]) if sn else -1
    if pos >= 0:
        a = max(0, pos - W); b = min(len(txt), pos + len(sn) + W)
        win = ("…" if a else "") + txt[a:pos] + "⟦" + txt[pos:pos+len(sn)] + "⟧" + txt[pos+len(sn):b] + ("…" if b < len(txt) else "")
    else:
        win = "[snippet no localizado] " + txt[:2*W]
    tgt = pm.get(r["target_norm"])
    if tgt is None:
        tinfo = "fuera del corpus"
    else:
        hits = [n for n in tgt["nodes"] if n[1] == r["target_nr"] and n[0] == r["kind"]]
        tinfo = (tgt["nombre"][:70] + " | ") + ("; ".join(("VIG " if n[2] else "DER ") + (n[6] or n[3])[:110] for n in hits[:2]) if hits else "NO EXISTE ese nodo")
    out.write(f"## {r['eval_id']} [{r['cat']}] {r['src_norm']} art {r['src_nr']} -> {r['target_norm']} {r['kind']} {r['target_nr']} {r['containers']} (occ {r['occ']}, regla {r['rule']})\n")
    out.write(f"   destino: {tinfo}\n   texto: {win}\n\n")

"""Separa las fallas de Track B en tres grupos y genera defectos.csv y defectos.html.

Uso: python3 separar.py RAIZ_DEL_REPO VEREDICTOS_IMPO.csv SALIDA_DIR
Lee results/fault-verdicts.json y results/track_b_faults.csv (mismo orden: F001 = primera fila).
"""
import csv, json, sys, html, re, collections
root, vimpo, out = sys.argv[1:4]
V = json.load(open(f"{root}/results/fault-verdicts.json", encoding="utf-8"))["verdicts"]
rows = list(csv.DictReader(open(f"{root}/results/track_b_faults.csv", encoding="utf-8")))
assert len(rows) == len(V)
imp = {r["fault_id"]: r for r in csv.DictReader(open(vimpo, encoding="utf-8"))}

def sub_fuente(note):
    n = note.lower()
    if "tocaf" in n: return "Texto ordenado con numeración heredada"
    if "fusionado" in n or "errata" in n or "roto" in n: return "Texto roto o errata en IMPO"
    if "colapsad" in n or "menos artículos" in n or "solo trae" in n or "solo almacena" in n or "embebe" in n or "embebido" in n or "falta el" in n or "ausente o reestructurado" in n or "trae solo" in n or "solo llega" in n:
        return "Norma incompleta o resumida en IMPO"
    if "encabezado" in n or "capítulo" in n or "capitulo" in n or "sección" in n or "estructura" in n or "nodo" in n:
        return "Divisiones sin estructura en IMPO"
    if "nota general" in n: return "Derogación solo registrada en notas"
    return "Texto roto o errata en IMPO"

out_rows = []
for fid, r in zip(sorted(V), rows):
    v = V[fid]; cat = v["category"]; note = v["note"]
    imp_res = imp.get(fid, {}).get("resultado", "")
    if cat == "genuine_missing" and (imp_res.startswith("defecto confirmado") or imp_res.startswith("inexistente en texto consolidado")):
        g, sub = "confirmado", "Verificado en texto consolidado IMPO (sin contraste Diario Oficial)"
        note = imp[fid]["cita_textual_en_impo"] + " — " + imp[fid]["destino_segun_impo"]
        prob = imp[fid]["destino_probable"]
    elif imp_res.startswith("no es defecto") or cat == "genuine_missing":
        g, sub, prob = "extractor", "Cita histórica válida (destino derogado después)", imp.get(fid, {}).get("destino_probable", "")
        note = imp.get(fid, {}).get("destino_segun_impo", note)
    elif cat == "source_artifact":
        g, sub, prob = "fuente", sub_fuente(note), ""
    elif cat == "extraction_fp":
        g, sub, prob = "extractor", "Cita mal vinculada por el extractor", ""
    else:
        g, sub, prob = "extractor", "Cita válida con destino ambiguo", ""
    out_rows.append(dict(fault_id=fid, grupo=g, subgrupo=sub, categoria=cat, origen=f"{r['src_norm']} art. {r['src_nr']}",
        destino=f"{r['target_norm']} {r['target_kind']} {r['target_nr']}", fragmento=r["detail"], nota=note, destino_probable=prob))

with open(f"{out}/defectos.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(out_rows[0])); w.writeheader(); w.writerows(out_rows)

G = [("confirmado", "Referencias inexistentes en texto consolidado IMPO", "La norma, tal como la publica IMPO en su texto consolidado, cita un destino que no existe. Verificado en vivo el 18/12/2026; requiere contraste con el Diario Oficial y revisión normativa antes de atribuirlo como error legislativo."),
     ("fuente", "Anomalías de la fuente", "La cita probablemente es correcta, pero IMPO no trae el destino completo o con su estructura."),
     ("extractor", "Posibles errores del extractor", "La cita existe y es válida; el problema es cómo la interpretó o vinculó el extractor (o el modelo no guarda versiones históricas).")]
cnt = collections.Counter(r["grupo"] for r in out_rows)
e = lambda s: html.escape(str(s), quote=True)
def pretty(n):
    return re.sub(r"^(leyes|decretos-ley|decretos)/(\d+)-(\d{4})", lambda m: {"leyes":"Ley ","decretos-ley":"DL ","decretos":"Dec. "}[m[1]] + (m[2] if m[1]!="decretos" else m[2]+"/"+m[3][2:]), n)
total = len(out_rows)
bars = "".join(f'<div class="bar {k}" style="flex:{cnt[k]}"><b>{cnt[k]}</b><span>{e(t)}</span></div>' for k, t, _ in G)
secs = []
for k, t, d in G:
    rs = [r for r in out_rows if r["grupo"] == k]
    subs = collections.Counter(r["subgrupo"] for r in rs)
    sublist = "".join(f"<li><b>{n}</b> {e(s)}</li>" for s, n in subs.most_common())
    trs = "".join(
        f"<tr><td>{e(r['fault_id'])}</td><td>{e(pretty(r['origen']))}</td><td>{e(pretty(r['destino']))}</td><td>{e(r['subgrupo'])}</td>"
        f"<td>{e(r['nota'])}{('<br><i>Destino probable: ' + e(r['destino_probable']) + '</i>') if r['destino_probable'] else ''}</td></tr>" for r in rs)
    secs.append(f'<section id="{k}" class="{k}"><div class="head"><span class="num">{len(rs)}</span><div><h2>{e(t)}</h2><p>{e(d)}</p><ul class="subs">{sublist}</ul></div></div>'
                f'<table class="stack"><thead><tr><th>Id</th><th>Origen</th><th>Destino citado</th><th>Tipo</th><th>Qué pasa</th></tr></thead><tbody>{trs}</tbody></table></section>')
page = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fallas de Track B por origen</title>
<meta name="claude:search" content="Informe de las fallas de citas de Track B del modelo Lean del derecho uruguayo, separadas en tres grupos: referencias sin destino en el texto consolidado de IMPO, anomalías de la fuente IMPO y posibles errores del extractor. Barra de proporciones y una tabla por grupo, estilo tabla horaria suiza en blanco, negro y rojo.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@100..125,400..800&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:light dark;--bg:light-dark(#fff,#0e0e0e);--ink:light-dark(#111,#eee);--grey:light-dark(#6b6b6b,#9a9a9a);--line:light-dark(#ddd,#2a2a2a);--red:#e4002b}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Archivo,system-ui,sans-serif;overflow-x:clip}}
main{{max-width:1240px;margin:0 auto;padding:32px 20px 64px}}
header{{border-top:8px solid var(--ink);padding-top:20px}}
h1{{font-stretch:112%;font-weight:800;font-size:clamp(32px,5vw,52px);line-height:1.05;margin:0 0 12px}}
header p{{max-width:70ch;margin:0 0 24px}}
.bars{{display:flex;gap:4px;margin:24px 0 8px;min-height:120px}}
.bar{{display:flex;flex-direction:column;justify-content:flex-end;padding:12px;color:#fff;min-width:118px;overflow-wrap:anywhere}}
.bar b{{font-stretch:112%;font-size:44px;line-height:1}}.bar span{{font-size:14px}}
.bar.confirmado{{background:var(--red)}}.bar.fuente{{background:#555}}.bar.extractor{{background:light-dark(#111,#333)}}
.note{{color:var(--grey);font-size:14px}}
section{{margin-top:56px;border-top:3px solid var(--ink);padding-top:20px}}
section.confirmado{{border-color:var(--red)}}
.head{{display:grid;grid-template-columns:minmax(80px,140px) minmax(0,1fr);gap:20px}}
.num{{font-stretch:112%;font-weight:800;font-size:clamp(56px,9vw,96px);line-height:.9}}
.confirmado .num{{color:var(--red)}}
h2{{font-stretch:112%;font-weight:800;font-size:28px;margin:0 0 6px}}
.head p{{margin:0 0 10px;max-width:70ch}}
.subs{{list-style:none;padding:0;margin:0;display:flex;flex-wrap:wrap;gap:6px 18px;font-size:14px}}
.subs b{{font-weight:800}}
table{{width:100%;border-collapse:collapse;margin-top:20px;font-size:14px}}
th{{text-align:left;border-bottom:2px solid var(--ink);padding:6px 8px}}
td{{border-bottom:1px solid var(--line);padding:6px 8px;vertical-align:top}}
td:first-child{{font-weight:700;white-space:nowrap}}
nav{{display:flex;flex-wrap:wrap;gap:8px 20px;font-size:15px}}nav a{{color:var(--ink)}}
@media(max-width:600px){{table{{font-size:13px}}.stack thead{{display:none}}.stack tr{{display:grid;padding-block:10px}}.stack td{{display:flow-root;border:0;padding:3px 0;padding-inline-start:8em;text-align:start;white-space:normal}}.stack td::before{{content:attr(data-l);float:inline-start;width:7.5em;margin-inline-start:-8em;white-space:normal;color:var(--grey)}}.stack td:empty{{display:none}}.head{{grid-template-columns:1fr}}}}
</style><script>new MutationObserver(()=>{{for(const c of document.querySelectorAll('.stack td:not([data-l])')){{let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}}}).observe(document,{{childList:true,subtree:true}})</script></head><body><main>
<header><h1>De {total} fallas de Track B, {cnt['confirmado']} no tienen destino en el texto consolidado de IMPO</h1>
<p>Cada falla es una cita en prosa cuyo destino no existe en el corpus. Se separan según dónde está el problema: en el texto consolidado publicado por IMPO (aún sin contraste con el Diario Oficial ni atribución definitiva al legislador), en anomalías estructurales de la fuente IMPO, o en el extractor. Corte del 18/12/2026 (HEAD 0c50623 más cambios de los lotes A1 a A3).</p>
<nav><a href="#confirmado">Sin destino en texto consolidado IMPO</a><a href="#fuente">Anomalías de la fuente</a><a href="#extractor">Posibles errores del extractor</a></nav>
<div class="bars">{bars}</div>
<p class="note">Fuente: results/fault-verdicts.json y results/track_b_faults.csv del corte; los {cnt['confirmado']} casos del primer grupo se verificaron en vivo contra IMPO (auditoria/2026-12-18-verificacion-impo-12). F147 y F148 (citas de 1916 a una división derogada en 2008) fueron reclasificadas a ambiguous_valid y aparecen en el tercer grupo.</p>
</header>{''.join(secs)}</main></body></html>"""
open(f"{out}/defectos.html", "w", encoding="utf-8").write(page)
print(dict(cnt), total)

"""Puntúa la evaluación independiente. Uso: score_eval.py muestra600.csv veredictos.tsv poblaciones.json OUT.json
Veredictos: ok, error, parcial (norma y número correctos, contenedor ausente), sin_resolver (solo estrato oos:
cita real cuya norma está en el corpus pero quedó sin vincular). Las filas sin veredicto explícito son ok."""
import csv, json, math, sys
def wilson(k, n, z=1.959963984540054):
    if n == 0: return (0.0, 0.0)
    p = k / n; d = 1 + z*z/n
    c = (p + z*z/(2*n)) / d; h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
    return (round(max(0, c-h), 4), round(min(1, c+h), 4))
muestra, ver, pops, out = sys.argv[1:5]
v = {r["eval_id"]: r for r in csv.DictReader(open(ver, encoding="utf-8"), delimiter="\t")}
pop = json.load(open(pops))
res = {"strata": {}}
for r in csv.DictReader(open(muestra, encoding="utf-8")):
    s = res["strata"].setdefault(r["cat"], {"n": 0, "ok": 0, "error": 0, "parcial": 0, "sin_resolver": 0})
    s["n"] += 1; s[v.get(r["eval_id"], {}).get("verdict", "ok")] += 1
for cat, s in res["strata"].items():
    s["poblacion"] = pop[cat]
    s["precision_estricta"] = round(s["ok"]/s["n"], 4); s["ic95_estricta"] = wilson(s["ok"], s["n"])
    s["precision_laxa"] = round((s["ok"]+s["parcial"])/s["n"], 4); s["ic95_laxa"] = wilson(s["ok"]+s["parcial"], s["n"])
    if cat == "oos":
        s["tasa_sin_resolver"] = round(s["sin_resolver"]/s["n"], 4); s["ic95_sin_resolver"] = wilson(s["sin_resolver"], s["n"])
        s["estimacion_citas_vinculables_perdidas"] = round(pop[cat]*s["sin_resolver"]/s["n"])
ins = [c for c in ("internal", "external") if c in res["strata"]]
N = sum(pop[c] for c in ins)
pw = sum(pop[c]/N * res["strata"][c]["precision_estricta"] for c in ins)
var = sum((pop[c]/N)**2 * res["strata"][c]["precision_estricta"]*(1-res["strata"][c]["precision_estricta"])/res["strata"][c]["n"] for c in ins)
res["comprobadas_ponderada"] = {"poblacion": N, "precision": round(pw, 4), "ic95_normal": (round(pw-1.96*math.sqrt(var), 4), round(min(1, pw+1.96*math.sqrt(var)), 4)),
    "nota": "Citas internas y externas que Track B comprueba en Lean, ponderadas por población. Parcial cuenta como error."}
json.dump(res, open(out, "w"), ensure_ascii=False, indent=1); print(json.dumps(res, ensure_ascii=False, indent=1))

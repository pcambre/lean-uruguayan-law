"""Muestra de 300 artículos vigentes para medir cobertura. Uso: sample_cov.py PMAP.pkl SEED OUT.csv SHEET.txt
Universo: nodos articulo/disposicion vigentes de las 4.807 normas. Rango sha256(seed:norm|kind|nr|idx); 300 menores."""
import csv, hashlib, pickle, sys
pm = pickle.load(open(sys.argv[1], "rb")); seed = sys.argv[2]
U = []
for nid, d in pm.items():
    for i, n in enumerate(d["nodes"]):
        if n[0] in ("articulo", "disposicion") and n[2]:
            key = f"{nid}|{n[0]}|{n[1]}|{i}"
            U.append((hashlib.sha256(f"{seed}:{key}".encode()).hexdigest(), nid, n[0], n[1], i, n[3]))
U.sort()
with open(sys.argv[3], "w", newline="", encoding="utf-8") as f, open(sys.argv[4], "w", encoding="utf-8") as g:
    w = csv.writer(f); w.writerow(["cov_id", "norm_id", "kind", "nr", "node_idx", "chars"])
    for j, (_, nid, k, nr, i, t) in enumerate(U[:300], 1):
        w.writerow([f"A{j:03d}", nid, k, nr, i, len(t)])
        g.write(f"## A{j:03d} {nid} {k} {nr} | {pm[nid]['nombre'][:60]}\n{t}\n\n")
print(len(U))

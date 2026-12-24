"""Traslada la muestra de la auditoría anterior a los datos actuales.

Nodos: (norma, kind, nr). Remisiones: (pista, norma origen, nodo origen, norma destino,
kind, nr, containers). Uso:
  OLD_WORK=<work de la auditoría anterior> AUDIT_WORK=<work actual> python3 -I map_same.py
"""
import os,json,collections
OLD=os.environ['OLD_WORK']; WORK=os.environ.get('AUDIT_WORK','audit-work')
def nodemap(L):
    """(norma, code) -> ruta de ancestros (kind, nr) hasta el nodo, para distinguir contenedores homónimos."""
    out={}
    for k,v in L.items():
        by={n['code']:n for n in v['nodes']}
        for n in v['nodes']:
            path=[];m=n
            while m is not None: path.append((m['kind'],m['nr'])); m=by.get(m['parent'])
            # artículos: (kind, nr) basta y sobrevive a correcciones de jerarquía; contenedores: ruta completa
            out[(k,n['code'])]=tuple(path[:1]) if n['kind'] in ('articulo','disposicion') else tuple(path)
    return out
def refkey(r,nm):
    return (r['track'],r['host'],nm.get((r['host'],r['src'])),r['tnorm'],r['kind'],r['nr'],json.dumps(r['containers']))
oL=json.load(open(OLD+'/lean.json')); nL=json.load(open(WORK+'/lean.json'))
oR=json.load(open(OLD+'/refs.json')); nR=json.load(open(WORK+'/refs.json'))
oS=json.load(open(OLD+'/sample.json'))
onm,nnm=nodemap(oL),nodemap(nL)
inv={(k,kn):code for (k,code),kn in nnm.items()}
nodes,lost_nodes=[],[]
for norm,code in oS['node_sample']:
    kn=onm[(norm,code)]; c=inv.get((norm,kn))
    (nodes.append([norm,c]) if c is not None else lost_nodes.append([norm,code,*kn[0]]))
idx=collections.defaultdict(list)
for i,r in enumerate(nR): idx[refkey(r,nnm)].append(i)
used=collections.Counter(); refs,lost=[],[]
for i in oS['ref_sample']:
    k=refkey(oR[i],onm); c=idx.get(k,[])
    if used[k]<len(c): refs.append(c[used[k]]); used[k]+=1
    else: lost.append(i)
out=dict(node_sample=nodes,ref_sample=sorted(refs),norm_sample=oS['norm_sample'],lost_refs=lost,lost_nodes=len(lost_nodes))
json.dump(out,open(WORK+'/sample_same.json.new','w'))
print(len(nodes),len(refs),len(lost),lost_nodes)

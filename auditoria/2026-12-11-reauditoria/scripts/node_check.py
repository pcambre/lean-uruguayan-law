import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import sys,pickle,csv; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from struct_audit import *
S=json.load(open(WORK+'/sample.json'))
expmap,cache=pickle.load(open(WORK+'/align.pkl','rb'))
def plain(h): return html.unescape(re.sub(r'<[^>]+>','',h or ''))
def my_subs(text):
    labs=[]
    for line in plain(text).splitlines():
        m=re.match(r'^\s*(\d{1,2})\s*(?:[º°]|\.?o\b)?\s*\)',line) or re.match(r'^\s*(\d{1,2})\s*[º°]\s*[\.\-]?\s',line)
        if m: labs.append(m.group(1)); continue
        m=re.match(r'^\s*([A-Za-z])\s*\)\s',line)
        if m: labs.append(m.group(1))
    return labs
def norm_sub(s): return re.sub(r'[º°o]$','',s)
rows=[]
for nid,code in S['node_sample']:
    N=L[nid]; bc={n['code']:n for n in N['nodes']}; n=bc[code]
    row=dict(norm=nid,code=code,kind=n['kind'],nr=n['nr'],live=n['live'],subs=n['subs'],flags=[])
    lc=lean_chain(bc,n); row['lean_chain']=lc
    if nid.startswith('disposiciones-transitorias'):
        row['flags'].append('MANUAL_DTE'); rows.append(row); continue
    d,recs,arts,conts=cache[nid]
    if n['kind']=='articulo':
        e=expmap.get((nid,code))
        if not e: row['flags'].append('NO_ALIGN'); rows.append(row); continue
        rec=recs[e['rec']]; row['rec']=e['rec']
        ec=[c for c in e['chain'] if c[0]!='inciso']; row['exp_chain']=ec
        if ec!=[tuple(c) for c in lc] and [list(c) for c in ec]!=[list(c) for c in lc]: row['flags'].append('CHAIN')
        if any(c[0]=='inciso' for c in e['chain']): row['flags'].append('INCISO_CTX')
        if e['live']!=n['live']: row['flags'].append('LIVE')
        ms=my_subs(rec.get('textoArticulo')); ls=[norm_sub(x) for x in n['subs'].split()]
        msu=list(dict.fromkeys(ms))
        if n['live'] and set(msu)!=set(ls): row['flags'].append('SUBS'); row['my_subs']=' '.join(msu)
    else:
        cands=[c for c in conts if c['kind']==n['kind'] and c['nr']==n['nr']]
        if not cands:
            row['flags'].append('CONT_NOT_IN_IMPO')
        else:
            pk=bc[n['parent']] if n['parent'] else None
            pch=[(pk['kind'],pk['nr'])]+lean_chain(bc,pk) if pk else []
            if not any([tuple(x) for x in c['chain'] if x[0]!='inciso']==[tuple(x) for x in pch] for c in cands): row['flags'].append('CONT_PARENT'); row['exp_parents']=[c['chain'] for c in cands][:3]
            row['raw']=cands[0]['raw'][:100]
    rows.append(row)
json.dump(rows,open(WORK+'/node_rows.json','w'),ensure_ascii=False)
c=collections.Counter(); 
for r in rows:
    for f in r['flags']: c[f]+=1
print(len(rows),collections.Counter(r['kind'] for r in rows),c)

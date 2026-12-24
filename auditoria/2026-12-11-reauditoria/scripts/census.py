import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import sys; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from struct_audit import *
stats=collections.Counter(); ex=collections.defaultdict(list)
for nid,N in L.items():
    if nid.startswith('disposiciones-transitorias'): continue
    d,recs,arts,conts=build(nid)
    bc={n['code']:n for n in N['nodes']}
    la=[n for n in N['nodes'] if n['kind']=='articulo']
    a=[x['nr'] for x in arts]; b=[n['nr'] for n in la]
    sm=difflib.SequenceMatcher(None,a,b,autojunk=False)
    for tag,i1,i2,j1,j2 in sm.get_opcodes():
        if tag=='equal':
            for k in range(i2-i1):
                e=arts[i1+k]; n=la[j1+k]
                stats['aligned']+=1
                ec=[c for c in e['chain'] if c[0]!='inciso']; lc=lean_chain(bc,n)
                if ec!=lc: stats['chain_mismatch']+=1; ex['chain'].append((nid,n['nr'],ec,lc))
                if any(c[0]=='inciso' for c in e['chain']): stats['inciso_ctx']+=1
                if e['live']!=n['live']: stats['live_mismatch']+=1; ex['live'].append((nid,n['nr'],e['live'],e['why'],n['live']))
        else:
            stats['unaligned_'+tag]+=max(i2-i1,j2-j1); ex['align'].append((nid,tag,a[i1:i2][:5],b[j1:j2][:5]))
print(stats)
json.dump(ex,open(WORK+'/census_ex.json','w'),ensure_ascii=False)
for k,v in ex.items():
    print(k,len(v))
    for e in v[:12]: print('  ',e)

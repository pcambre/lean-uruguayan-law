import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import sys,random,math; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from struct_audit import *
SEED=int(os.environ.get('SEED','20261211'))
R=json.load(open(WORK+'/refs.json'))
# population of nodes
pop=[(nid,n['code']) for nid in sorted(L) for n in L[nid]['nodes']]
rng=random.Random(SEED)
ns=math.ceil(0.08*len(pop)); node_sample=sorted(rng.sample(pop,ns))
rpop=list(range(len(R))); rng2=random.Random(SEED+1)
rs=math.ceil(0.08*len(R)); ref_sample=sorted(rng2.sample(rpop,rs))
npop=sorted(L); rng3=random.Random(SEED+2); norm_sample=sorted(rng3.sample(npop,math.ceil(0.08*len(npop))))
# alignment maps
recmap={}; expmap={}; contmap={}; cache={}
for nid,N in L.items():
    if nid.startswith('disposiciones-transitorias'): continue
    d,recs,arts,conts=build(nid); cache[nid]=(d,recs,arts,conts)
    la=[n for n in N['nodes'] if n['kind']=='articulo']
    sm=difflib.SequenceMatcher(None,[x['nr'] for x in arts],[n['nr'] for n in la],autojunk=False)
    for tag,i1,i2,j1,j2 in sm.get_opcodes():
        if tag=='equal':
            for k in range(i2-i1): expmap[(nid,la[j1+k]['code'])]=arts[i1+k]
json.dump(dict(node_sample=node_sample,ref_sample=ref_sample,norm_sample=norm_sample,sizes=[len(pop),len(R),len(npop)]),open(WORK+'/sample.json','w'))
print(len(pop),ns,len(R),rs,len(npop),len(norm_sample))
import pickle; pickle.dump((expmap,cache),open(WORK+'/align.pkl','wb'))

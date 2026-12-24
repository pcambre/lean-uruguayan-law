import csv,pickle,re,json,sys,math,collections
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import oos_name_matches

E=os.environ.get('EVAL_DIR', os.path.expanduser('~/eval'))+'/'
ROOT=Path(__file__).resolve().parents[3]
if os.path.exists(E+'pmap.pkl'):
    norms=set(pickle.load(open(E+'pmap.pkl','rb')).keys())
else:
    norms=set(json.loads((ROOT/'results'/'counts.json').read_text(encoding='utf-8'))['norm_ids'])
samp={r['cov_id']:r for r in csv.DictReader(open(E+'muestra_cobertura.csv',encoding='utf-8'))}
refs=collections.defaultdict(list)
for r in csv.DictReader(open(E+'refs.tsv',encoding='utf-8'),delimiter='\t'):
    refs[(r['src_norm'],r['src_nr'])].append(r)
def nn(x): return x.upper().replace('BIS','BIS').replace('°','').replace('º','').strip()
def prefix(t,src):
    if t=='int': return src
    if t=='C': return 'constitucion/'
    m=re.fullmatch(r'L(\d+)',t)
    if m: return 'leyes/%s-'%m[1]
    m=re.fullmatch(r'DL(\d+)',t)
    if m: return 'decretos-ley/%s-'%m[1]
    m=re.fullmatch(r'D(\d+)/(\d+)',t)
    if m: return 'decretos/%s-%s'%(m[1],m[2])
    if t=='tocaf': return 'tocaf'
    if t.startswith('codigo-'): return t+'/'
    if t.startswith('X:'): return None
    raise ValueError(t)
def expand(nrs):
    out=[]
    for x in nrs.split(','):
        x=x.strip()
        m=re.fullmatch(r'(\d+)-(\d+)',x)
        if m: out+= [str(i) for i in range(int(m[1]),int(m[2])+1)]
        else: out.append(x)
    return out
def is_generic_oos(target_norm):
    s=target_norm.strip()
    return s.startswith('<') and s.endswith('>')
anot_path = E+'anotacion.txt' if os.path.exists(E+'anotacion.txt') else E+'anot.txt'
exp=[]
for line in open(anot_path, encoding='utf-8'):
    line=line.strip()
    if not line or line.startswith("#"): continue
    cid,rest=line.split(' ',1); cid=cid.rstrip(':'); rest=rest.strip()
    if not rest: continue
    src=samp[cid]['norm_id']
    for part in rest.split(';'):
        part=part.strip()
        if part.startswith('X:'):
            _,lab,nrs=part.split(':',2); t='X:'+lab
        else:
            t,nrs=part.split(':',1)
        kind='articulo'
        if nrs.startswith('div:'):
            _,kind,nr=nrs.split(':'); nrl=[nr]
        else: nrl=expand(nrs)
        for nr in nrl: exp.append((cid,src,samp[cid]['nr'],t,kind,nr))

# Match 1-to-1 per article: exact ('ok') hits claim extracted rows first,
# then fallback statuses match only among unused extracted rows (no row reuse).
by_art=collections.defaultdict(list)
for idx_e, item in enumerate(exp):
    by_art[(item[1], item[2])].append((idx_e, item))

matched={}
used=collections.defaultdict(set)
for key, items in by_art.items():
    rows=refs.get(key, [])
    # Pass 1: exact matches ('ok')
    for idx_e, (cid,src,snr,t,kind,nr) in items:
        p=prefix(t,src)
        incorpus = p is not None and (any(n.startswith(p) for n in norms) or p.startswith('codigo-'))
        for i,r in enumerate(rows):
            if i in used[key]: continue
            if r['kind']!=kind or nn(r['target_nr'])!=nn(nr): continue
            if p and r['target_norm'].startswith(p):
                matched[idx_e]=('ok',i); used[key].add(i); break
            if not incorpus and r['cat']=='oos' and oos_name_matches(t, r['target_norm'], r['containers']):
                matched[idx_e]=('ok',i); used[key].add(i); break
    # Pass 2: fallback matches on remaining unused extracted rows
    for idx_e, (cid,src,snr,t,kind,nr) in items:
        if idx_e in matched: continue
        p=prefix(t,src)
        incorpus = p is not None and (any(n.startswith(p) for n in norms) or p.startswith('codigo-'))
        hit=None
        for i,r in enumerate(rows):
            if i in used[key]: continue
            if r['kind']!=kind or nn(r['target_nr'])!=nn(nr): continue
            if not incorpus and r['cat']=='oos':
                st = 'oos_generic' if is_generic_oos(r['target_norm']) else 'oos_label'
                hit=(st,i); break
            elif r['cat']=='oos' and incorpus and hit is None:
                hit=('oos_unresolved',i)
            elif hit is None:
                hit=('wrong_target',i)
        if hit:
            matched[idx_e]=hit; used[key].add(hit[1])

res=[]
for idx_e, (cid,src,snr,t,kind,nr) in enumerate(exp):
    p=prefix(t,src); rows=refs.get((src,snr),[])
    incorpus = p is not None and (any(n.startswith(p) for n in norms) or p.startswith('codigo-'))
    hit=matched.get(idx_e)
    st=hit[0] if hit else 'miss'
    res.append(dict(cov_id=cid,src=src,src_nr=snr,target=t,kind=kind,nr=nr,incorpus=incorpus,status=st,
      got=(rows[hit[1]]['target_norm']+':'+rows[hit[1]]['target_nr']) if hit else ''))
extra=[]
for cid,r in samp.items():
    rows=refs.get((r['norm_id'],r['nr']),[])
    for i,x in enumerate(rows):
        if i not in used[(r['norm_id'],r['nr'])]:
            extra.append(dict(cov_id=cid,src=r['norm_id'],src_nr=r['nr'],**{k:x[k] for k in ('kind','target_norm','target_nr','cat','rule','snippet')}))
w=csv.DictWriter(open(E+'cobertura_match.csv','w',encoding='utf-8',newline=''),fieldnames=list(res[0]));w.writeheader();w.writerows(res)
if extra:
    w=csv.DictWriter(open(E+'cobertura_extra.csv','w',encoding='utf-8',newline=''),fieldnames=list(extra[0]));w.writeheader();w.writerows(extra)
c=collections.Counter(x['status'] for x in res);print(len(res),c,len(extra))

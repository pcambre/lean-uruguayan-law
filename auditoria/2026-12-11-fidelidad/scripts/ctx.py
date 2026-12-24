import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import sys,re,pickle,json,random; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from struct_audit import *
expmap,cache=pickle.load(open(WORK+'/align.pkl','rb'))
R=json.load(open(WORK+'/refs.json')); rows=json.load(open(WORK+'/ref_rows.json'))
def ctx(r,w=170):
    if r['host'].startswith('disposiciones'): t=load(SRC+r['host']+'.json.gz')['articulos'][0]['textoArticulo']
    else:
        e=expmap[(r['host'],r['src'])]; t=cache[r['host']][1][e['rec']]['textoArticulo']
    t=re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>',' ',t)))
    b=r['nr'].split('-')[0]
    out=[]
    for m in re.finditer(r'(?<![\d.])'+re.escape(b)+r'(?!\d)',t):
        out.append(t[max(0,m.start()-w):m.end()+60])
    if not out:
        for m in re.finditer(r'(\d+)\s*(?:[ºª°]\s*)?(?:a|al|hasta)\s+(?:el\s+)?(\d+)',t):
            if b.isdigit() and int(m.group(1))<=int(b)<=int(m.group(2)): out.append(t[max(0,m.start()-w):m.end()+60])
    return out
if __name__=='__main__':
    which=sys.argv[1]; k=int(sys.argv[2])
    pool=[r for r in rows if r['track']==which]
    sub=random.Random(7).sample(pool,k)
    for r in sub:
        c=ctx(r)
        print('###',r['idx'],r['host'],r['src_node'][1],'->',r['tnorm'],r['kind'],r['nr'],'|',' ¶ '.join(x for x in c[:2]))

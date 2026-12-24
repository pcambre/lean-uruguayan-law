import os,sys,re,json,pickle
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from struct_audit import *
WORK=os.environ['AUDIT_WORK']
expmap,cache=pickle.load(open(WORK+'/align.pkl','rb'))
R=json.load(open(WORK+'/refs.json')); S=json.load(open(sys.argv[1]))['ref_sample']
EXT=r'^[ºª°]?\s*(?:BIS\s*)?(?:,?\s*(?:INCISO|NUMERAL|LITERAL|ORDINAL)[^,]{0,25},?)?\s*(?:Y \d+\s*)?(?:DE LA LEY|DEL DECRETO|DE LA LLAMADA|DE DECRETO|DEL CODIGO|DE LA CONSTITUCION|DEL TEXTO|DE LA CITADA LEY|DE LA MENCIONADA LEY|DE DICHA LEY|DEL REFERIDO|DE LA REFERIDA|DEL MENCIONADO|DEL CITADO|DE LA MISMA)'
out=[]
for i in S:
    r=R[i]
    if r['track']!='trackB_int' or r['host'].startswith('disposiciones'): continue
    e=expmap.get((r['host'],r['src']))
    if not e: continue
    t=re.sub(r'\s+',' ',cache[r['host']][1][e['rec']]['textoArticulo'])
    b=r['nr'].split('-')[0]
    occ=list(re.finditer(r'(?<![\d.])'+re.escape(b)+r'(?![\d])',t))
    if occ and all(re.match(EXT,fold(t[m.end():m.end()+80])) for m in occ):
        out.append((i,r['host'],r['nr'],t[max(0,occ[0].start()-90):occ[0].end()+90]))
for o in out: print(o)
print('flagged',len(out))

import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import sys,json,re,difflib,collections
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from impo_model import *
L=json.load(open(WORK+'/lean.json'))
SRC=os.environ.get('IMPO_CACHE','.cache/impo').rstrip('/')+'/'
DEFRANK=['parte','libro','titulo','seccion','capitulo','subseccion','parrafo','inciso']
def label(nro,sec):
    n=fold(nro).strip().rstrip('.º° ').replace('º','').replace('°','')
    n=re.sub(r'\s+','-',n)
    s=fold(sec or '').strip()
    if not s: return [n]
    if s.isdigit() and n.isdigit() and int(s)>int(n): return [str(i) for i in range(int(n),int(s)+1)]
    if re.fullmatch(r'[A-Z]',s): return [n]
    return [n+'-'+s]
def expected_live(rec):
    notes=rec.get('notasArticulo') or ''
    for line in re.split(r'\r?\n|<br\s*/?>',notes):
        l=fold(html.unescape(re.sub('<[^>]+>','',line))).strip()
        if re.match(r'(DEROGADO|DEROGADA|DEROGADOS|DEROGADAS|DEROGADO/S|DEROGADA/S|SUPRIMIDO|SUPRIMIDO/S)( /S)?\s*POR\s*:',l): return False,'nota'
    t=fold(html.unescape(re.sub('<[^>]+>','',rec.get('textoArticulo') or ''))).strip()
    if re.match(r'^\(?\s*(DEROGAD[OA]S?|SUPRIMID[OA]S?)\b',t) and len(t)<200: return False,'stub'
    return True,''
def build(nid):
    d=load(SRC+nid+'.json.gz')
    recs=d['articulos']
    pairs=set()
    for r in recs:
        hs=[h for _,h in headings(r.get('titulosArticulo')) if h]
        for a,b in zip(hs,hs[1:]):
            if a[0]!=b[0]: pairs.add((a[0],b[0]))
    def above(a,b):
        if (a,b) in pairs and (b,a) not in pairs: return True
        if (b,a) in pairs and (a,b) not in pairs: return False
        return DEFRANK.index(a)<DEFRANK.index(b)
    stack=[]; arts=[]; conts=[]
    for i,r in enumerate(recs):
        for raw,h in headings(r.get('titulosArticulo')):
            if not h: continue
            while stack and not above(stack[-1][0],h[0]): stack.pop()
            stack.append(h); conts.append(dict(kind=h[0],nr=h[1],chain=list(reversed(stack[:-1])),raw=raw,rec=i))
        live,why=expected_live(r)
        for lab in label(r.get('nroArticulo',''),r.get('secArticulo','')):
            arts.append(dict(nr=lab,chain=list(reversed(stack)),live=live,why=why,rec=i))
    return d,recs,arts,conts
def lean_chain(nodes_by_code,n):
    ch=[];p=n['parent'];g=0
    while p and g<40:
        x=nodes_by_code[p]; ch.append((x['kind'],x['nr'])); p=x['parent']; g+=1
    return ch

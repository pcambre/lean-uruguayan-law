import json,re,html,sys
def load(n):
    raw=open(n.replace('/','_')+'.json','rb').read()
    try: s=raw.decode('utf-8')
    except: s=raw.decode('latin-1')
    return json.loads(s,strict=False)
def cl(s): return re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>',' ',s or ''))).strip()
def arts(n): return load(n)['articulos']
def art(n,nr): return [cl(a.get('textoArticulo')) for a in arts(n) if a['nroArticulo']==nr]
def grep(n,nr,pat,w=120):
    hit=False
    for t in art(n,nr):
        for m in re.finditer(pat,t): hit=True;print(f'  [{n} art {nr}] ...{t[max(0,m.start()-w):m.end()+w]}...')
    if not hit: print('  NO MATCH',n,nr,pat)

import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import re,sys,json,glob
D=sys.argv[1]; out=sys.argv[2]
defs={}; norms={}
tok=re.compile(r'\(|\)|\.node|\.leaf|⟨"((?:[^"\\]|\\.)*)", "((?:[^"\\]|\\.)*)", nat_lit (\d+), (true|false), "((?:[^"\\]|\\.)*)"⟩|[A-Za-z_][A-Za-z0-9_]*')
def parse(s):
    toks=[m for m in tok.finditer(s)]
    i=0
    def p():
        nonlocal i
        m=toks[i]; t=m.group(0)
        if t=='(':
            i+=1; r=p(); assert toks[i].group(0)==')'; i+=1; return r
        if t=='.leaf': i+=1; return None
        if t=='.node':
            i+=1; l=p(); x=toks[i]; i+=1
            node=dict(kind=x.group(1),nr=x.group(2),parent=int(x.group(3)),live=x.group(4)=='true',subs=x.group(5))
            r=p(); return ('N',l,node,r)
        i+=1; return ('REF',t)
    return p()
for f in sorted(glob.glob(D+'/*.lean')):
    for line in open(f,encoding='utf-8'):
        m=re.match(r'def (\w+) : T Node := (.*)$',line)
        if m: defs[m.group(1)]=parse(m.group(2)); continue
        m=re.match(r'def (\w+) : Norm := ⟨"([^"]*)", "([^"]*)", "([^"]*)", nat_lit (\d+), "((?:[^"\\]|\\.)*)", "([^"]*)", (\w+)⟩',line)
        if m: norms[m.group(2)]=dict(var=m.group(1),tipo=m.group(3),nro=m.group(4),anio=int(m.group(5)),nombre=m.group(6),prom=m.group(7),tree=m.group(8))
        elif line.startswith('def') and ': Norm' in line: print('UNPARSED',line[:200])
res={}
for nid,n in norms.items():
    nodes=[]
    def walk(t,path):
        if t is None: return
        if t[0]=='REF': return walk(defs[t[1]],path)
        _,l,x,r=t
        walk(l,path+[0])
        c=1
        for b in reversed(path): c=2*c+b
        nodes.append(dict(x,code=c))
        walk(r,path+[1])
    walk(defs[n['tree']],[])
    n2=dict(n); n2['nodes']=nodes; res[nid]=n2
json.dump(res,open(out,'w'),ensure_ascii=False)
print(len(res), sum(len(v['nodes']) for v in res.values()))

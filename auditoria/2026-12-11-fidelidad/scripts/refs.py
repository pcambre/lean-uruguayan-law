import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import re,sys,json,glob
L=json.load(open(sys.argv[2]))
var2id={v['var']:k for k,v in L.items()}
S=r'"((?:[^"\\]|\\.)*)"'
cont=r'\[((?:\(%s, %s\)(?:, )?)*)\]'%(S,S)
ire=re.compile(r'⟨nat_lit (\d+), %s, %s, %s, nat_lit (\d+)⟩'%(S,S,cont))
ere=re.compile(r'⟨nat_lit (\d+), nat_lit (\d+), %s, (?:D\.)?(\w+(?:\.absent)?), %s, %s, %s, nat_lit (\d+)⟩'%(S,S,S,cont))
cpair=re.compile(r'\(%s, %s\)'%(S,S))
out=[]
for f in sorted(glob.glob(sys.argv[1]+'/*.lean')):
  for line in open(f,encoding='utf-8'):
    m=re.match(r'def (n_\w+?)_(track[AB]_(?:mod_)?(?:int|ext))(?:_mod)?_(\d+) : List (IRef|ERef) := (.*)$',line)
    if not m:
      if re.match(r'def \w+ : List (IRef|ERef)',line): print('UNPARSED',line[:150])
      continue
    host=var2id[m.group(1)]; track=m.group(2); body=m.group(5)
    if m.group(4)=='IRef':
      items=ire.findall(body)
      for it in items:
        out.append(dict(host=host,track=track,src=int(it[0]),kind=it[1],nr=it[2],containers=cpair.findall(it[3]),tgt=int(it[-1]),tnorm=host))
      n=body.count('⟨nat_lit')
    else:
      items=ere.findall(body)
      for it in items:
        out.append(dict(host=host,track=track,src=int(it[0]),normPos=int(it[1]),tnorm=it[2],kind=it[4],nr=it[5],containers=cpair.findall(it[6]),tgt=int(it[-1])))
      n=len(re.findall(r'⟨nat_lit \d+, nat_lit',body))
    if n!=len(items): print('MISMATCH',m.group(1),track,n,len(items))
json.dump(out,open(sys.argv[3],'w'),ensure_ascii=False)
import collections; print(len(out), collections.Counter(r['track'] for r in out))

import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import sys,pickle; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from struct_audit import *
S=json.load(open(WORK+'/sample.json')); R=json.load(open(WORK+'/refs.json'))
expmap,cache=pickle.load(open(WORK+'/align.pkl','rb'))
def plain(h): return html.unescape(re.sub(r'<[^>]+>',' ',h or ''))
def nrnorm(s): return fold(s).replace('_','-').replace(' ','-').strip('-').upper()
dte='disposiciones-transitorias-especiales-constitucion/1967-1967'
def src_record(host,src):
    N=L[host]; bc={n['code']:n for n in N['nodes']}; n=bc.get(src)
    if n is None: return None,None
    if host==dte:
        return n,load(SRC+host+'.json.gz')['articulos'][0]
    e=expmap.get((host,src))
    if e is None: return n,None
    return n,cache[host][1][e['rec']]
rows=[]
for i in S['ref_sample']:
    r=R[i]; row=dict(r); row['idx']=i; flags=[]
    n,rec=src_record(r['host'],r['src'])
    row['src_node']=(n['kind'],n['nr']) if n else None
    if rec is None: flags.append('NO_SRC_REC')
    else:
        if r['track'].startswith('trackA'):
            notes=rec.get('notasArticulo') or ''
            hrefs=re.findall(r'href="/bases/([^"]+?)"\s*>([^<]*)<',notes)
            ok=False
            for h,txt in hrefs:
                h=h.split('?')[0].split('#')[0].rstrip('/')
                parts=h.split('/')
                hn='/'.join(parts[:2]); art=parts[2] if len(parts)>2 else ''
                if hn.lower()!=r['tnorm'].lower(): continue
                if r['kind']=='articulo' and nrnorm(art)==nrnorm(r['nr']): ok=True
                if r['kind']=='articulo' and '-' in r['nr'] and nrnorm(art).startswith(nrnorm(r['nr']).split('-')[0]): ok=ok or 'suffix'
                if r['nr']=='' and art=='': ok=True
                if r['kind'] in('seccion','capitulo','titulo') and art=='' : ok=ok or ('cont:'+txt[:40])
                if r['kind']=='disposicion' and art=='' : ok=ok or 'disp'
            if ok is not True: flags.append('A_LINK_NOT_FOUND' if not ok else 'A_CHECK:'+str(ok)); row['hrefs']=hrefs[:8]
        else:
            t=plain(rec.get('textoArticulo')); ft=fold(t)
            if r['nr']:
                base=nrnorm(r['nr']).split('-')[0]
                if not re.search(r'(?<![\d.])'+re.escape(base)+r'(?![\d])',ft.replace('.','') if len(base)>3 else ft): flags.append('B_NR_NOT_IN_TEXT')
            if r['track']=='trackB_ext':
                num=r['tnorm'].split('/')[1].split('-')[0]
                fnum=num if len(num)<4 else num[:-3]+'.'+num[-3:]
                if num not in ft and fnum not in ft and not r['tnorm'].startswith(('codigo','constitucion','tocaf')): flags.append('B_NORM_NOT_IN_TEXT')
            row['text']=t[:1500]
    # resolution
    if r['tgt']:
        T=L.get(r['tnorm'])
        bc={x['code']:x for x in T['nodes']} if T else {}
        x=bc.get(r['tgt'])
        if not x or x['kind']!=r['kind'] or x['nr']!=r['nr']: flags.append('TGT_MISMATCH')
    else:
        flags.append('UNRESOLVED')
    row['flags']=flags; rows.append(row)
json.dump(rows,open(WORK+'/ref_rows.json','w'),ensure_ascii=False)
c=collections.Counter((r['track'],f.split(':')[0]) for r in rows for f in r['flags'])
print(collections.Counter(r['track'] for r in rows)); 
for k,v in sorted(c.items()): print(k,v)

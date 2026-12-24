import csv,json,random,math,collections,os
E=os.environ.get('EVAL_DIR', os.path.expanduser('~/eval'))+'/'
rows=list(csv.DictReader(open(E+'cobertura_match.csv')))
samp=list(csv.DictReader(open(E+'muestra_cobertura.csv')))
CAUSA={('A013',):'lista tras "artículos," con coma',
 ('A184',):'2º+ elemento de lista multinorma "N de la Ley X y M de la Ley Y"',('A191',):'2º+ elemento de lista multinorma "N de la Ley X y M de la Ley Y"',('A211',):'2º+ elemento de lista multinorma "N de la Ley X y M de la Ley Y"',
 ('A129','183'):'lista intercalada con "apartado/inciso" (Constitución)',('A129','230'):'lista intercalada con "apartado/inciso" (Constitución)',
 ('A129','19'):'anáfora "ley últimamente mencionada"',
 ('A029',):'anáfora "dicha ley / norma mencionada / precitada ley" sin resolver',('A181',):'anáfora "dicha ley / norma mencionada / precitada ley" sin resolver',('A199',):'anáfora "dicha ley / norma mencionada / precitada ley" sin resolver',
 ('A060',):'errata de la fuente "Artículo l°" (ele por uno)',
 ('A231',):'Texto Ordenado 1996 identificado sin el Título 4',
 ('A111',):'destino externo genérico (<external_instrument>) sin identificar instrumento',
 ('A135',):'divisiones de tipo Título no modeladas',('A151',):'divisiones de tipo Título no modeladas',
 ('A198',):'referencia relativa "artículo anterior" (fuera del diseño)',
 ('A297',):'lista interrumpida por "(inc. G)"'}
def causa(r):
    return CAUSA.get((r['cov_id'],r['nr'])) or CAUSA.get((r['cov_id'],),'')
for r in rows:
    r['ok']= r['status'] == 'ok'
    r['detectada']= r['status']!='miss'
    r['causa']='' if r['ok'] else causa(r)
def wilson(k,n,z=1.96):
    p=k/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d;return [round(100*(c-h),1),round(100*(c+h),1)]
def boot(sel,key):
    by=collections.defaultdict(list)
    for r in sel: by[r['cov_id']].append(r[key])
    ids=list(by);rnd=random.Random(20261218);vals=[]
    for _ in range(5000):
        s=[rnd.choice(ids) for _ in ids];n=sum(len(by[i]) for i in s);k=sum(sum(by[i]) for i in s);vals.append(k/n)
    vals.sort();return [round(100*vals[124],1),round(100*vals[4874],1)]
def stats(sel,lab):
    n=len(sel);k=sum(r['ok'] for r in sel);d=sum(r['detectada'] for r in sel)
    return dict(grupo=lab,citas=n,articulos=len({r['cov_id'] for r in sel}),correctas=k,recall=round(100*k/n,1),ic_wilson=wilson(k,n),ic_bootstrap_articulo=boot(sel,'ok'),
                detectadas=d,recall_deteccion=round(100*d/n,1))
inscope=[r for r in rows if r['causa']!='referencia relativa "artículo anterior" (fuera del diseño)']
out=dict(muestra=len(samp),
 sin_texto=dict(vacios=sum(1 for s in samp if s['chars']=='0'),
   nota='artículos de la muestra sin texto o con texto "(*)" (ver README); población: 3.056 vacíos + 14.432 "(*)" de 84.738 vivos'),
 articulos_con_citas=len({r['cov_id'] for r in rows}),
 total=stats(inscope,'todas (excluida la relativa "artículo anterior")'),
 en_corpus=stats([r for r in inscope if r['incorpus']=='True'],'destino en el corpus'),
 fuera=stats([r for r in inscope if r['incorpus']!='True'],'destino fuera del corpus'),
 causas=collections.Counter(r['causa'] for r in rows if not r['ok']).most_common())
json.dump(out,open(E+'resultado_cobertura.json','w',encoding='utf-8'),ensure_ascii=False,indent=1)
w=csv.DictWriter(open(E+'cobertura_match.csv','w',encoding='utf-8',newline=''),fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
print(json.dumps(out,ensure_ascii=False,indent=1))

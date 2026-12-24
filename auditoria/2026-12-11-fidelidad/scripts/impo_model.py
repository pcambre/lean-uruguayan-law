import os
WORK=os.environ.get('AUDIT_WORK','audit-work')
import gzip,json,re,unicodedata,html
def fold(s): return ''.join(c for c in unicodedata.normalize('NFD',s) if unicodedata.category(c)!='Mn').upper()
ROM=[(1000,'M'),(900,'CM'),(500,'D'),(400,'CD'),(100,'C'),(90,'XC'),(50,'L'),(40,'XL'),(10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')]
def roman(n):
    s=''
    for v,r in ROM:
        while n>=v: s+=r; n-=v
    return s
WORDS={'PRIMERO':1,'PRIMERA':1,'SEGUNDO':2,'SEGUNDA':2,'TERCERO':3,'TERCERA':3,'CUARTO':4,'CUARTA':4,'QUINTO':5,'QUINTA':5,'SEXTO':6,'SEXTA':6,'SEPTIMO':7,'SEPTIMA':7,'SETIMO':7,'OCTAVO':8,'OCTAVA':8,'NOVENO':9,'NOVENA':9,'DECIMO':10,'DECIMA':10,'UNICO':'UNICO','UNICA':'UNICO','PRELIMINAR':'PRELIMINAR'}
def canon_ord(o):
    o=fold(o).strip(' .-º°')
    if o.isdigit(): return roman(int(o))
    if o in WORDS: w=WORDS[o]; return roman(w) if isinstance(w,int) else w
    if re.fullmatch(r'[IVXLCDM]+',o): return o
    return o
KW={'PARTE':'parte','LIBRO':'libro','TITULO':'titulo','SECCION':'seccion','CAPITULO':'capitulo','SUBSECCION':'subseccion','SUB SECCION':'subseccion','SUB-SECCION':'subseccion','INCISO':'inciso','INICISO':'inciso','PARRAFO':'parrafo'}
def parse_heading(p):
    f=fold(p).strip()
    m=re.match(r'(PRIMERA|SEGUNDA|TERCERA|CUARTA|QUINTA)\s+PARTE\b',f)
    if m: return ('parte',canon_ord(m.group(1)))
    m=re.match(r'(SUB[ -]?SECCION|SECCION|CAPITULO|TITULO|LIBRO|PARTE|INCISO|INICISO|PARRAFO)\s+([A-Z0-9]+)\b',f)
    if m:
        k=m.group(1).replace('-',' ')
        k=KW.get(k,KW.get(k.replace(' ',''),None)) or ('subseccion' if 'SUB' in k else k.lower())
        return (k,canon_ord(m.group(2)))
    return None
def headings(t):
    out=[]
    for p in re.split(r'<br\s*/?>',t or '',flags=re.I):
        p=html.unescape(re.sub('<[^>]+>','',p)).strip()
        if p: out.append((p,parse_heading(p)))
    return out
def load(path):
    return json.loads(gzip.open(path).read().decode('latin-1'),strict=False)

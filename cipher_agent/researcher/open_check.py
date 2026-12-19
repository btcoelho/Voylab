"""Triagem de alvos livres: cruza catalogue.json com PRs/issues/targets/status. uso: python3 open_check.py /tmp/cs"""
import json,re,sys,glob,collections
R=sys.argv[1] if len(sys.argv)>1 else '/tmp/cs'
E=json.load(open(R+'/catalogue.json'))['entries']
taken=collections.defaultdict(set)
def add_ids(text,why):
    for a,b in re.findall(r'(\d{3,5})\s*[–-]\s*(\d{3,5})',text):
        a,b=int(a),int(b)
        if 0<b-a<80:
            for i in range(a,b+1): taken[i].add(why)
    for n in re.findall(r'(?<![\d/])(\d{3,5})(?![\d/])',text): taken[int(n)].add(why)
for f in ('docs/_open_prs.json','docs/_claims_remote.json'):
    d=json.load(open(R+'/'+f))
    items=[]
    def walk(x):
        if isinstance(x,dict):
            if 'number' in x and 'title' in x: items.append(x)
            for v in x.values(): walk(v)
        elif isinstance(x,list):
            for v in x: walk(v)
    walk(d)
    for it in items:
        txt=it['title']+' '+(it.get('body') or '')[:600]
        add_ids(txt,'%s#%s'%(f.split('_')[1][:6],it['number']))
for p in glob.glob(R+'/targets/*/NOTES.md'):
    t=open(p,errors='ignore').read()
    for m in re.findall(r'catalogue(?: entry| no\.?| id)?\s*#?\s*(\d{1,5})',t,re.I): taken[int(m)].add('target:'+p.split('/')[-2])
bad=re.compile(r'read in part|read in full|attempted|targets/|deciphered|solved|printed|edition|key (?:rebuilt|recovered)|partial',re.I)
out=[]
for e in E:
    if e.get('access') not in('image','online'): continue
    if e.get('cls') not in('A','B'): continue
    if (e.get("solvability") or 0)<3: continue
    if e['id'] in taken: continue
    st=(e.get('status') or '')
    if bad.search(st): continue
    v=(e.get('vetting') or {}).get('verdict')
    out.append((-(e.get('importance') or 0)-(e.get('solvability') or 0),e,v))
out.sort(key=lambda x:x[0])
for _,e,v in out[:400]:
    print(e['id'],e['year'],e['cls'],'imp',e.get('importance'),'sol',e.get('solvability'),v,e.get('language'),'|',e['title'][:80],'|',e.get('shelfmark','')[:45])
print(len(out),'livres após filtros')

"""Constrói o corpus-ouro: alvos do Cyphersolver com transcrição + chave de substituição simples/homofónica.
Saída: bench/gold/<alvo>/{segments.txt,gold.tsv,meta.json}. uso: python3 build_gold.py /tmp/cs"""
import glob,json,os,re,sys,collections
R=sys.argv[1]; OUT=os.path.join(os.path.dirname(__file__),'gold'); os.makedirs(OUT,exist_ok=True)
LANG={'italian':'it','it':'it','french':'fr','fr':'fr','german':'de','de':'de','spanish':'es','dutch':'nl','english':'en','latin':'la'}
def norm(t): return re.sub(r'[{}\[\]<>?*!,;:.\'"()]','',t).strip()
kept=[]
for d in sorted(glob.glob(R+'/targets/*/')):
    kp,tp=d+'key.tsv',d+'transcription.txt'
    if not(os.path.exists(kp) and os.path.exists(tp)): continue
    key={}
    for ln in open(kp,errors='ignore'):
        if not ln.strip() or ln.startswith('#'): continue
        p=ln.rstrip('\n').split('\t')
        if len(p)>=2:
            k=norm(p[0]); v=p[1].strip().lower()
            if k and len(v)==1 and v.isalpha(): key[k]=v
    if len(key)<12: continue
    lines=[]
    for ln in open(tp,errors='ignore'):
        if not ln.strip() or ln.startswith('#'): continue
        p=ln.strip().split(None,1)
        if len(p)<2: continue
        toks=[norm(t) for t in p[1].split()]
        toks=[t for t in toks if t]
        lines.append(toks)
    allt=[t for l in lines for t in l]
    cov=sum(t in key for t in allt)
    if len(allt)<250 or cov<0.7*len(allt): continue
    # só linhas/segmentos totalmente cobertos; descarta tokens fora da chave
    segs=[[t for t in l if t in key] for l in lines]; segs=[s for s in segs if s]
    n=sum(map(len,segs))
    lang='?'
    try:
        pj=json.load(open(d+'profile.json')); lang=(pj.get('documents') or [{}])[0].get('language') or pj.get('language') or '?'
    except Exception: pass
    lg=LANG.get(str(lang).split()[0].lower().strip(',;'),'?')
    name=os.path.basename(d[:-1]); od=os.path.join(OUT,name); os.makedirs(od,exist_ok=True)
    open(od+'/segments.txt','w').write('\n'.join(' '.join(s) for s in segs)+'\n')
    open(od+'/gold.tsv','w').write('\n'.join(f'{k}\t{v}' for k,v in sorted(key.items()))+'\n')
    json.dump({'target':name,'lang':lg,'N':n,'distinct':len({t for s in segs for t in s}),'keysize':len(key),'letters':len(set(key.values()))},open(od+'/meta.json','w'))
    kept.append((name,lg,n,len({t for s in segs for t in s}),len(set(key.values()))))
print(len(kept))
for k in kept: print(k)

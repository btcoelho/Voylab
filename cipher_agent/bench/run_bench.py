"""Benchmark cego: corre o solver sobre bench/gold/* e mede a exatidão da chave vs a chave publicada.
uso: python3 bench/run_bench.py NOME_DA_CONFIG [--extra "flags do solve"] [--seeds 1,2] [--subsample FRAC]"""
import json,os,subprocess,sys,glob,random,tempfile,argparse,concurrent.futures as cf
H=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(H)
BIN=ROOT+'/target/release/cipher_agent'
MODELS={'de':'ngram5_de_dta.bin','fr':'ngram5_fr_500.bin','it':'ngram5_it_500.bin','la':'ngram5_la_500.bin','en':'ngram5_en.bin'}
ap=argparse.ArgumentParser(); ap.add_argument('name'); ap.add_argument('--extra',default='--pt --w-prior 2.0 --restarts 12')
ap.add_argument('--seeds',default='1,2'); ap.add_argument('--subsample',type=float,default=1.0); ap.add_argument('--mode',default='homo'); ap.add_argument('--only',default=''); ap.add_argument('--itmodel',default='')
a=ap.parse_args()
if a.itmodel: MODELS['it']=a.itmodel
def nrm(c): return {'j':'i','v':'u'}.get(c,c)
def run(tgt,seed):
    d=f'{H}/gold/{tgt}'; meta=json.load(open(d+'/meta.json'))
    if meta['lang'] not in MODELS: return None
    gold={}
    for ln in open(d+'/gold.tsv'):
        k,v=ln.rstrip('\n').split('\t'); gold[k]=nrm(v)
    segs=[l.split() for l in open(d+'/segments.txt') if l.strip()]
    if a.subsample<1:
        rng=random.Random(100+seed); flat=[t for s in segs for t in s]; n=max(30,int(len(flat)*a.subsample)); st=rng.randrange(0,max(1,len(flat)-n)); flat=flat[st:st+n]
        segs=[flat[i:i+40] for i in range(0,len(flat),40)]
    tf=tempfile.NamedTemporaryFile('w',suffix='.txt',delete=False); tf.write('\n'.join(' '.join(s) for s in segs)+'\n'); tf.close()
    pf=tf.name+'.post'
    cmd=[BIN,'solve','--segments',tf.name,'--mode',a.mode,'--model',f'{ROOT}/../decipher/models/{MODELS[meta["lang"]]}','--units',f'{ROOT}/data/units_letters_only.txt','--seed',str(seed),'--threads','2','--dump-posteriors',pf]+a.extra.split()
    r=subprocess.run(cmd,capture_output=True,text=True,timeout=900)
    tot=ok=types=tok=0
    try:
        for ln in list(open(pf))[1:]:
            t,c,u1,*_=ln.split('\t'); c=int(c)
            if t not in gold: continue
            tot+=c; types+=1; 
            if nrm(u1)==gold[t]: ok+=c; tok+=1
    finally:
        for f in (tf.name,pf):
            try: os.unlink(f)
            except: pass
    nt=sum(len(s) for s in segs); ty=len({t for s in segs for t in s})
    E=[l for l in r.stdout.splitlines() if l.startswith('REAL:')]
    return dict(target=tgt,lang=meta['lang'],seed=seed,N=nt,T=ty,NT=round(nt/ty,1),acc_tok=round(ok/max(1,tot),3),acc_type=round(tok/max(1,types),3),real=E[0][:60] if E else '')
tg=[os.path.basename(p) for p in sorted(glob.glob(H+'/gold/*'))]
if a.only: tg=[t for t in tg if t in a.only.split(',')]
jobs=[(t,int(s)) for t in tg for s in a.seeds.split(',')]
res=[]
with cf.ThreadPoolExecutor(max_workers=2) as ex:
    for r in ex.map(lambda j:run(*j),jobs):
        if r: res.append(r); print(json.dumps(r),flush=True)
os.makedirs(H+'/results',exist_ok=True)
json.dump(res,open(f'{H}/results/{a.name}.json','w'),indent=1)
by={}
for r in res: by.setdefault(r['target'],[]).append(r['acc_tok'])
print('\nCONFIG',a.name,'| alvos',len(by),'| média acc_tok',round(sum(sum(v)/len(v) for v in by.values())/max(1,len(by)),3))
for t,v in by.items(): print(f'  {t:18s} {sum(v)/len(v):.2f}')

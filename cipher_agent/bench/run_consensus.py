"""Compara: semente única vs melhor-E de K vs voto de K sementes vs voto das 3 melhores por E, nos mesmos dados (janela fixa)."""
import json,os,subprocess,glob,random,tempfile,re,sys,collections,concurrent.futures as cf
H=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(H); BIN=ROOT+'/target/release/cipher_agent'
MODELS={'de':'ngram5_de_dta.bin','fr':'ngram5_fr_500.bin','it':'ngram5_it_500.bin'}
K=int(sys.argv[1]); SUB=float(sys.argv[2]); WINS=int(sys.argv[3]); EXTRA=(sys.argv[4] if len(sys.argv)>4 else '--pt --w-prior 2.0 --restarts 12').split()
nrm=lambda c:{'j':'i','v':'u'}.get(c,c)
def one(args):
    tgt,w,seed=args; d=f'{H}/gold/{tgt}'; meta=json.load(open(d+'/meta.json'))
    gold={k:nrm(v) for k,v in (l.rstrip('\n').split('\t') for l in open(d+'/gold.tsv'))}
    segs=[l.split() for l in open(d+'/segments.txt') if l.strip()]
    rng=random.Random(500+w); flat=[t for s in segs for t in s]; n=max(30,int(len(flat)*SUB)); st=rng.randrange(0,max(1,len(flat)-n)); flat=flat[st:st+n]
    tf=tempfile.NamedTemporaryFile('w',suffix='.txt',delete=False); tf.write('\n'.join(' '.join(flat[i:i+40]) for i in range(0,len(flat),40))+'\n'); tf.close(); pf=tf.name+'.p'
    r=subprocess.run([BIN,'solve','--segments',tf.name,'--mode','homo','--model',f'{ROOT}/../decipher/models/{MODELS[meta["lang"]]}','--units',f'{ROOT}/data/units_letters_only.txt','--seed',str(seed),'--threads','1','--dump-posteriors',pf]+EXTRA,capture_output=True,text=True)
    m=re.search(r'E=(-?[\d.]+)',r.stdout); E=float(m.group(1)) if m else -1e9
    post={}
    for ln in list(open(pf))[1:]:
        t,c,u1,p1,*_=ln.split('\t'); post[t]=(int(c),nrm(u1),float(p1))
    os.unlink(tf.name); os.unlink(pf)
    return tgt,w,seed,E,post,gold
tg=[t for t in sorted(os.listdir(H+'/gold')) if json.load(open(f'{H}/gold/{t}/meta.json'))['lang'] in MODELS]
jobs=[(t,w,s) for t in tg for w in range(WINS) for s in range(1,K+1)]
runs=collections.defaultdict(list)
with cf.ThreadPoolExecutor(max_workers=4) as ex:
    for tgt,w,seed,E,post,gold in ex.map(one,jobs): runs[(tgt,w)].append((E,post,gold))
def acc(post,gold):
    tot=ok=0
    for t,(c,u,p) in post.items():
        if t in gold:
            tot+=c
            if u==gold[t]:
                ok+=c
    return ok/max(1,tot)
rows=[];agg=collections.defaultdict(list)
for (tgt,w),L in sorted(runs.items()):
    single=sum(acc(p,g) for _,p,g in L)/len(L)
    bestE=acc(max(L,key=lambda x:x[0])[1],L[0][2])
    def make_vote(subset):
        vote={}
        for t in L[0][1]:
            v=collections.Counter()
            for _,p,_ in subset:
                if t in p: v[p[t][1]]+=p[t][2]
            if v:
                vote[t]=(L[0][1][t][0],v.most_common(1)[0][0],1.0)
        return vote
    vt=acc(make_vote(L),L[0][2])
    top3=sorted(L,key=lambda x:x[0],reverse=True)[:3]
    vt_top3=acc(make_vote(top3),L[0][2])
    oracle=max(acc(p,g) for _,p,g in L)
    rows.append((tgt,w,single,bestE,vt,vt_top3,oracle))
    for k,x in zip(('single','bestE','vote','vote_top3','oracle'),(single,bestE,vt,vt_top3,oracle)): agg[k].append(x)
    print(f'{tgt:16s} w{w} single {single:.2f} bestE {bestE:.2f} vote {vt:.2f} vote_top3 {vt_top3:.2f} oracle {oracle:.2f}',flush=True)
print('MÉDIA',{k:round(sum(v)/len(v),3) for k,v in agg.items()})
json.dump(rows,open(f'{H}/results/consensus_K{K}_s{SUB}.json','w'))

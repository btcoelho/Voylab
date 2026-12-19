"""Adapta um ngram5_*.bin com um corpus de época: lp += boost*min(log1p(count),cap) nos 5-gramas vistos.
uso: make_model.py base.bin corpus.txt out.bin boost [cap]"""
import struct,sys,array,math,collections,re
base,corp,out,boost=sys.argv[1],sys.argv[2],sys.argv[3],float(sys.argv[4]); cap=float(sys.argv[5]) if len(sys.argv)>5 else 3.0
raw=open(base,'rb').read()
magic,ver,order,mx=struct.unpack('>IIII',raw[:16]); assert magic==0x5A4D4D43
off=16+4+8; (tn,foc)=struct.unpack('>II',raw[20:28]); off+=foc*18
(alen,)=struct.unpack('>I',raw[off:off+4]); assert alen==26**5
head=raw[:off+4]; arr=array.array('f'); arr.frombytes(raw[off+4:off+4+alen*4]); arr.byteswap()
cnt=collections.Counter()
for line in open(corp):
    s=re.sub(r'[^a-z]','',line.lower())
    for i in range(len(s)-4):
        v=0
        for ch in s[i:i+5]: v=v*26+ord(ch)-97
        cnt[v]+=1
for v,c in cnt.items(): arr[v]+=boost*min(math.log1p(c),cap)
arr.byteswap(); open(out,'wb').write(head+arr.tobytes()+raw[off+4+alen*4:])
print('5-gramas vistos',len(cnt))

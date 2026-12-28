import sys; sys.path.insert(0,"/tmp/ireal")
import try_ as T
from try_ import *
import hmm
from backend.recognition import Recogniser
import backend.recognition.evidence as EV
def one(a):
    diff,g,seed,kw=a; kw=dict(kw); bars=kw.pop("bars",16); EV.MAX_SEG_S=kw.pop("seg",.65); grid=kw.pop("grid",False)
    if "sp" in kw: hmm.SP=kw.pop("sp")
    rng=random.Random(seed); e=IX.songs[rng.choice(IX.groups[g])]
    ev,bl=simulate_song(by[e.song_id],seed=seed,difficulty=diff,start_bar=rng.randrange(e.n_bars),shift=(sh:=rng.randrange(12)),n_bars=bars)
    old=kw.pop("old",0); r=Recogniser(IX) if old else Rec(NET,**kw); bi=0
    for t,b in ev:
        while grid and bi<len(bl) and bl[bi][0]<=t:
            x=r.bar(bl[bi][0],*bl[bi][2:]) if old else [r.seg(s) for s in r.e.set_bar(bl[bi][0],*bl[bi][2:])]; bi+=1
        r.feed(t,b)
        if old and random.random()<.05: r.guess()
    if old:
        r.flush(); gs=r.guess(); c=[IX.by_id[c.song_id].group_id for c in gs.candidates]
        return diff,bool(c) and c[0]==g,g in c[:5]
    x=r.e.flush_pending()
    if x is not None: r.seg(x)
    gp=r.result()[4]; o=np.argsort(-gp); return diff,o[0]==g,g in o[:5]
if __name__=="__main__":
    va=split_groups(IX)[1][:80]
    slow=((.8,.19,.01),(.6,.36,.04),(.3,.58,.12))
    with ProcessPoolExecutor(8) as ex:
        for kw in (dict(old=1),dict(temper=2),dict(temper=3),dict(temper=2,seg=.45),dict(temper=2,sp=slow),dict(temper=2,bars=32),dict(old=1,bars=32),dict(temper=2,grid=True),dict(old=1,grid=True)):
            res=list(ex.map(one,[(d,g,1000+i,kw) for d in ("clean","normal","hard") for i,g in enumerate(va)]))
            print(kw,{d:(round(float(np.mean([x[1] for x in res if x[0]==d])),3),round(float(np.mean([x[2] for x in res if x[0]==d])),3)) for d in ("clean","normal","hard")},flush=True)

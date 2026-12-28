import sys; sys.path.insert(0,"/tmp/ireal")
from hmm import *
from concurrent.futures import ProcessPoolExecutor
from backend.bandbox.songs import Library
from backend.recognition.index import Index
from backend.recognition.benchmark import split_groups
from backend.recognition.simulate import *
L=Library(); songs=[L.get(r[0]) for r in L.index()]; by={s["id"]:s for s in songs}
IX=Index.build(songs); NET=Net(IX)
def trial(a):
    diff,g,seed,kw=a; rng=random.Random(seed); e=IX.songs[rng.choice(IX.groups[g])]
    ev,_=simulate_song(by[e.song_id],seed=seed,difficulty=diff,start_bar=rng.randrange(e.n_bars),shift=(sh:=rng.randrange(12)),n_bars=16)
    r=Rec(NET,**kw); 
    for t,b in ev: r.feed(t,b)
    x=r.e.flush_pending()
    if x is not None: r.seg(x)
    i,p,u,k,gp,m=r.result(); o=np.argsort(-gp)
    return diff,i==g,g in o[:5],p,u,k==sh or IX.songs[m].idx!=e.idx,r.n
if __name__=="__main__":
    print("states",NET.S*36); r=Rec(NET); ev,_=simulate_song(by["autumn-leaves"],seed=1,n_bars=16)
    t=time.time(); [r.feed(*x) for x in ev]; print("ms/frame",(time.time()-t)/r.n*1000,r.result()[:4],IX.by_id["autumn-leaves"].group_id)
    tr,va,te=split_groups(IX); va=va[:60]
    with ProcessPoolExecutor(8) as ex:
        for kw in (dict(),dict(temper=.6),dict(temper=1.5)):
            res=list(ex.map(trial,[(d,g,1000+i,kw) for d in ("clean","normal","hard") for i,g in enumerate(va)]))
            print(kw,{d:(round(np.mean([x[1] for x in res if x[0]==d]),3),round(np.mean([x[2] for x in res if x[0]==d]),3)) for d in ("clean","normal","hard")},flush=True)

import soundfile as sf,numpy as np,json,trio6 as T
from concurrent.futures import ThreadPoolExecutor as X
F=dict(you='Concert Grand - Aaron Playing',LH='Concert Grand',bass='Coffee Shop Monstera',kit='Speakeasy+',swirl='Vigilante Brush Swirl');G=dict(you=.8,LH=-3.6,bass=5.3,kit=0,swirl=2.9)
with X(5) as ex:R=dict(zip(F,ex.map(lambda f:sf.read('../render6/'+f+'_1.wav',dtype='float32'),F.values())))
sr=R['you'][1];n=max(len(x) for x,_ in R.values());Y={k:np.pad(x,((0,n-len(x)),(0,0)))*10**(G[k]/20) for k,(x,_) in R.items()};Y['bass'][:,1]*=1-11/64;Y['kit'][:,0]*=1-13/64;mix=sum(Y.values());db=lambda x:20*np.log10(max(1e-9,float(x)))
ct=np.concatenate([[0],np.cumsum([60/b for b in T.bpm])]);sec=lambda b:float(np.interp(b,np.arange(len(ct)),ct));rms=lambda x:db(np.sqrt(np.mean(x**2)))
print('len %.1fs sr %d mix peak %.2f dB clipped %d'%(n/sr,sr,db(abs(mix).max()),(abs(mix)>=1).sum()),{k:round(db(abs(v).max()),1) for k,v in Y.items()})
for s in T.S:
    a,z=int(sec(s['st'])*sr),int(sec(s['st']+s['len'])*sr);print('%-30s'%s['n'],' '.join('%s %6.1f'%(k,rms(v[a:z])) for k,v in Y.items()),'mix %.1f'%rms(mix[a:z]))
for k,q in(('you','A'),('LH','P'),('bass','B'),('kit','D')):          # attack arrival versus written time
    m=abs(Y[k]).max(1);o=[]
    for t in sorted({x[0] for x in getattr(T,q)}):
        i=int(sec(t/960)*sr);w=m[max(0,i-1500):i+3500]
        if len(w)<5000 or m[max(0,i-2400):i-700].max()>.25*w.max() or w.max()<.01:continue
        o.append((np.argmax(w>.3*w.max())-1500)/sr*1000)
    print(k,'attacks measured',len(o),'median lateness %.1f ms, spread %.1f'%(np.median(o),np.percentile(o,75)-np.percentile(o,25)) if o else '')
x=Y['bass'].mean(1);c=[]
for q in T.B:
    a,z=int(sec(q[0]/960)*sr)+2500,int(sec(q[1]/960)*sr)
    if z-a<11000:continue
    w=x[a:z]*np.hanning(z-a);f=abs(np.fft.rfft(w,1<<18));fr=np.fft.rfftfreq(1<<18,1/sr);f0=440*2**((q[2]-69)/12);tot=[f[(fr>f0*2**((d-.5)/12)*h)&(fr<f0*2**((d+.5)/12)*h)].max() for d in range(-6,7) for h in(2,)];c.append(int(np.argmax(tot)-6))
print('bass notes checked',len(c),'on the written pitch',sum(i==0 for i in c));w=[]
print('end silence %.1fs, last sound %.1fs'%(n/sr-np.nonzero(abs(mix).max(1)>.002)[0][-1]/sr,np.nonzero(abs(mix).max(1)>.002)[0][-1]/sr),'last written note ends %.1fs'%sec(max(x[1] for x in T.A)/960))
i=np.argsort(-abs(mix).max(1))[:2000];tt=sorted({round(float(x)/sr,1) for x in i});print('loudest moments s',tt[:20]);print('samples over 0 dB before master',int((abs(mix)>1).sum()),'| master needed for -1 dB: %.1f'%(-1-db(abs(mix).max())))

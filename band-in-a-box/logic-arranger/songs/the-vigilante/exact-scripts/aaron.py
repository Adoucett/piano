"""Aaron's take, cleaned: his own swing is the target, only outliers move, and only part of the way."""
from load import N as RAW,PD,nm
import numpy as np
def clean_take(bpm):
    ms=lambda t,x:x/960*60000/bpm[min(int(t/960),len(bpm)-1)];tk=lambda t,x:x*960*bpm[min(int(t/960),len(bpm)-1)]/60000
    log=dict(dropped=[],raised=[],moved=0,trimmed=0,spread=0,total=0);G=[]
    for n in [list(n) for n in RAW]:
        if G and n[0]-G[-1][-1][0]<75:G[-1].append(n)
        else:G.append([n])
    RIFF={52,57,49,45,54,62,55,64,60+4,69,73,66,74,67,76}
    # half-missed chord notes come up to the chord; stray brushes go
    for i,g in enumerate(G):
        for n in list(g):
            if n[3]>=22:continue
            near=[m for h in G[max(0,i-1):i+2] for m in h if m is not n and abs(m[0]-n[0])<200 and m[3]>=40]
            if len(near)>=2 and n[2]%12 in(9,4,1) and any(m[2]%12 in(2,6,4,1,7) for m in near) and min(abs(m[2]-n[2]) for m in near)>=3:
                n[3]=int(np.mean([m[3] for m in near])*.78);n[0]=min(near,key=lambda m:abs(m[0]-n[0]))[0]+6;n[1]=max(n[1],n[0]+240);log['raised'].append((round(n[0]/3840+1,2),nm(n[2])))
            else:g.remove(n);log['dropped'].append((round(n[0]/3840+1,2),nm(n[2])))
    G=[g for g in G if g]
    for g in G:                                   # a much softer neighbouring key caught with the right one
        for n in list(g):
            if len(g)>1 and n[3]<38 and any(abs(m[2]-n[2])<=2 and m[3]>n[3]*2 and abs(m[0]-n[0])<40 for m in g if m is not n):g.remove(n);log['dropped'].append((round(n[0]/3840+1,2),nm(n[2])))
    A=sorted(n for g in G for n in g);G=[]
    for n in A:
        if G and n[0]-G[-1][-1][0]<75:G[-1].append(n)
        else:G.append([n])
    J=[];                                         # gesture = slide + its target, moved together
    for g in G:
        if J and len(J[-1][-1])==1 and g[0][0]-J[-1][-1][0][0]<300 and any(m[2]-J[-1][-1][0][2]==1 for m in g):J[-1].append(g)
        else:J.append([g])
    for j in J:
        t=j[0][0][0];log['total']+=1;f=(t/960)%1;end=t>=114.8*3840-3840
        if end:continue                           # the ending is played free: leave it alone
        s=min((0,.615,1),key=lambda x:abs(f-x));d=ms(t,(f-s)*960)
        if abs(f-s)<.13 and abs(d)>14:
            sh=-int(tk(t,(abs(d)-14)*.55*np.sign(d)));log['moved']+=abs(sh)>4
            for g in j:
                for n in g:n[0]+=sh;n[1]+=sh
    for g in G:                                   # wide accidental spreads tighten, real rolls stay
        if len(g)>=3:
            a=min(n[0] for n in g);sp=ms(a,max(n[0] for n in g)-a)
            if 26<sp:
                log['spread']+=1
                for n in g:n[0]=int(a+(n[0]-a)*.6)
    m=np.median([n[3] for g in G for n in g])
    for g in G:
        for n in g:n[3]=int(np.clip(round(n[3]+(m-n[3])*.12),30,120))
    A=sorted(n for g in G for n in g)
    for i,n in enumerate(A):                      # held notes stop when they would grind against the next one
        for k in A[i+1:]:
            if k[0]>=n[1]:break
            if abs(k[2]-n[2])==1 and k[0]-n[0]>200 and min(n[1],k[1])-k[0]>200:n[1]=k[0]+40;log['trimmed']+=1;break
            if k[2]==n[2]:n[1]=max(n[0]+60,k[0]-12);break
    return [n for n in A if n[1]>n[0]],log

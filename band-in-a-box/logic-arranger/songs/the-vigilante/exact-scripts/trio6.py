"""Trio rebuilt around Aaron's take: he is the pianist's right hand (and both hands where he plays both); this writes the left hand, bass, drums, swirl."""
import os,sys,json,random
src4=open('trio4.py').read()
defs,rest=src4.split("I0=by['Intro']['st']",1);bassdef=rest.split('# ---------- BASS')[1].split("for sec in('Head 1','Head out'):two")[0];drumdef=rest.split('# ---------- DRUMS')[1].split('HKk=[')[0].split('\n',1)[1]
fulldef='def full'+rest.split('def full',1)[1].split("if __name__")[0]
H='A7 A7|A7 A7|D9 A7/C#|Bm11 Bm11|A7/E F#m11|A7/C# B9/D#|A7/E D9/F#|A7/C# D9|B9/D# A7/E|E13sus E13sus|A7 A7|A7 A7|A7 A7/C#|D9 D9|A7/E D9/F#|E13sus E13sus'
V='A7 A7|A7 A7|A7 A7|A7 A7'
SW=dict(zip('Intro,Head 1,Hook,Head 2,Solo 1,Solo 2,Breakdown,Head out,Outro,Ending'.split(','),(.61,.607,.63,.607,.635,.63,.625,.597,.615,.59)))
defs=defs.replace("H='A69 A69|A69 A69|","H_='A69 A69|A69 A69|").replace("A4='A69 A69|A69 A69|A69 A69|A69 A69'","A4='%s';H='%s'"%(V,H)).replace("'A69 A69|A69 A69',138,84","'A7 A7|A7 A7',138,84")
defs=defs.replace("EXT={","EXT={'7b9':(4,10,1,7),'m7b5':(3,6,10,5),'7':(4,10,2,7),'m6':(3,9,2,7),'13':(4,10,2,9),").replace("exec(pre);exec(post)","pre=pre.replace(\"Q={\",\"Q={'m7b5':((3,6,10,5),(0,1,3,5,6,8,10)),'7':((4,10,2,7),(0,2,4,5,7,9,10)),'m6':((3,9,2,7),(0,2,3,5,7,9,11)),\",1)\nexec(pre);exec(post)")
exec(defs);exec(bassdef.replace('(1,2,4,6,8,9,11)','(1,2,4,6,7,9,11)'));exec(drumdef);exec(fulldef)
for s in S:s['sw']=SW[s['n'].split(' -')[0]]
OV={45:'E7 E13sus',46:'A7 A7b9',48:'D9 A7b9/C#',52:'A7/E Dm6/F',58:'A7b9 A7/C#',59:'D9 Dm6',65:'Bm7b5 A7/C#',69:'A7/C# Dm6/F',78:'Dm6/A A7',88:'Dmaj9 A7/C#',103:'G9/A A7',33:'B9/D# Bm11/D',53:'Dm6 D9',55:'E13sus D9',61:'E13sus Bb13',66:'Bb13 A7',68:'Dm6 D9/F#',71:'E13sus D9',80:'Bb13 Bb13',83:'Dm6 Dm6',95:'E13sus D9',98:'A7 D9',99:'D9 Dm6',100:'D9 D9/F#'}
for bar,t in OV.items():
    s=secat(4*(bar-1));k=(4*(bar-1)-s['st'])//2;s['c'][k:k+2]=[ch(x) for x in t.split()]
import aaron
A=json.load(open('v6/lead.json'))
P.clear();B.clear();D.clear();SWL.clear();PED.clear();CATCH.clear()
ab=[n[0]/960 for n in A]
G_=[]
for n in A:
    if G_ and n[0]-G_[-1][0][0]<75:G_[-1].append(n)
    else:G_.append([n])
ON=[(g[0][0]/960,g) for g in G_]
# the last chord rings out instead of being cut off
for n in G_[-1]:n[1]=max(n[1],115*3840+3700)
# band dynamics follow his touch
_base=inten;_ev=np.array([[t,max(n[3] for n in g)] for t,g in ON])
CUR=[]
for q in range(END+8):
    w=_ev[(abs(_ev[:,0]-q)<4)];CUR.append(np.clip(.38+(w[:,1].mean()-62)/95+min(len(w),14)*.006,.3,.95) if len(w)>1 else np.nan)
CUR=np.array(CUR);ix=np.arange(len(CUR));ok_=~np.isnan(CUR);CUR=np.interp(ix,ix[ok_],CUR[ok_]);CUR=np.convolve(np.pad(CUR,2,'edge'),np.ones(5)/5,'valid')
def inten(b):return float(.5*_base(b)+.5*CUR[int(np.clip(b,0,len(CUR)-1))])
bar=lambda n:4*(n-1)
RIFFB=set(list(range(6,10))+[26,27,28,105,106,107]+list(range(110,115)))
# ---------- where he leans in, with his exact time
ACC=[]
for t,g in ON:
    v=max(n[3] for n in g)
    if (len(g)>=3 and v>=72 or v>=112) and not(ACC and t-ACC[-1][0]<.9):ACC.append((t,v,len(g)))
sound=lambda a,z:[n for n in A if n[0]/960<z and n[1]/960>a]
near_on=lambda b,w=.17:next((t for t,g in ON if abs(t-swing(b,secat(b)['sw']))<w),None)
# ---------- LEFT HAND
SHL={(9,'7b9'):'C#3 G3 Bb3|G3 Bb3 C#4',(11,'m7b5'):'D3 F3 A3|F3 A3 D4',(4,'7'):'D3 G#3 B3|G#3 B3 D4',(2,'maj9'):'F#3 A3 C#4|F#3 B3 C#4',(7,'9'):'F3 A3 B3|F3 B3 D4',(9,'7'):'E3 G3 C#4|G3 B3 C#4|C#3 G3 B3',(2,'9'):'F#3 A3 C4|C3 F#3 B3|F#3 B3 E4',(2,'m6'):'F3 A3 B3|B2 F3 A3|F3 B3 E4',(11,'m11'):'D3 A3 B3|D3 F#3 A3|A3 D4 E4',(6,'m11'):'E3 A3 C#4|E3 A3 B3',(11,'9'):'D#3 A3 C#4|A3 C#4 D#4',(4,'13sus'):'D3 F#3 B3|D3 A3 C#4',(10,'13'):'D3 G#3 C4|G#3 C4 D4|G#3 D4 G4'}
RT=[-.026,.576,.954,1.599,1.966,2.599,2.973,3.586];RV=[69,73,74,65,64,68,78,78]
RN=[('A2',),('E3','A3','C#4'),('F#3','A3','D4'),('E3','C#4'),('G3','A3','E4'),('E3','C#4'),('F#3','A3','D4'),('E3','A3','C#4')];RL=[3.2,.5,.55,.25,.6,.22,.55,.35]
def put(t,v,p,d,sp=14):
    for i,x in enumerate(sorted(p)):P.append([int(max(0,t*960+ms(t,R.uniform(0,sp)))),int((t+d)*960),x,cl(v+(3 if i==len(p)-1 else -2)+R.gauss(0,3),18,112),'L'])
def riff(n,slots=range(8),dyn=1.):
    for i in slots:
        b=bar(n)+RT[i]+R.gauss(0,.012);ps=[pn(x) for x in RN[i]];lo=min([x[2] for x in sound(b-.02,b+RL[i])] or [99]);ps=[p for p in ps if p<lo-2]
        if ps:put(b,RV[i]*dyn,ps,RL[i])
riff(4,range(8),.6);riff(5,range(0,7),.72);riff(84,range(8),.86);riff(85,range(8),.95)
used=[]
def lhv(c,b,e,pv):
    snd=sound(b-.03,b+.35);lo=min([n[2] for n in snd] or [99]);o=[]
    for k,v in enumerate(SHL.get((c[0],c[2]),'E3 A3 C#4').split('|')):
        v=[pn(x) for x in v.split()]
        if v[-1]>lo-2 or any(abs(n[2]-p) in(1,13) and n[1]/960-b>.3 for n in snd for p in v if n[2]!=p):continue
        o.append((sum(abs(x-y) for x,y in zip(v,pv)) if pv else 0)+k*1.5+R.random()*2 and ((sum(abs(x-y) for x,y in zip(v,pv)) if pv else 0)+k*1.5+R.random()*2,v))
    return min(o)[1] if o else None
pv=None;lastpat=None;SK=set(RIFFB)|{1,2,3,4,5,29,56,61,81,82,83,84,85,96,111,113,114,115}
for n in range(10,111):
    if n in SK:continue
    b0=bar(n);sec=secat(b0)['n'];sc=[];dens=2.6 if sec.startswith('Solo 2') else 2.0 if sec[:4] in('Outr','Solo') else 2.2
    for j in range(8):
        o=j/2;b=b0+o;gs=swing(b,secat(b)['sw']);h=near_on(b);acc=any(abs(t-gs)<.17 for t,_,_ in ACC);busy=sum(1 for t in ab if abs(t-gs)<1);prevs=[t for t in ab if t<gs-.2];gap=gs-(prevs[-1] if prevs else 0);nxt=min([t for t in ab if t>gs+.1] or [999])-gs
        k=(1.7 if acc else 0)+(1.2 if h is None and gap>.7 and nxt>.35 else 0)+(.5 if o in(.5,1.5,3.5) else .1 if o in(1,3) else -.25)-(.28*max(0,busy-3))+R.random()*.9;sc.append((k,j))
    pick=[]
    for k,j in sorted(sc,reverse=True):
        if k>.75 and len(pick)<round(dens+R.uniform(-.9,.7)) and all(abs(j-x)>=2 or(x-j==1 and j%2==1) for x in pick):pick.append(j)
    if tuple(sorted(pick))==lastpat and len(pick)>1:pick=pick[:-1]
    lastpat=tuple(sorted(pick))
    for q,j in enumerate(lastpat):
        b=b0+j/2;c=chordat(b+.55 if j%4==3 else b+.01);v=lhv(c,swing(b,secat(b)['sw']),0,pv)
        if not v:continue
        pv=v;h=near_on(b);t=(h if h is not None else swing(b,secat(b)['sw']))+R.gauss(.004,.007);loc=[x[3] for x in A if abs(x[0]/960-t)<2];vel=(np.mean(loc) if loc else 70)*.72+(6 if any(abs(a-t)<.1 for a,_,_ in ACC) else 0)
        nx=(lastpat[q+1]/2 if q+1<len(lastpat) else 4)-j/2;put(t,min(vel,86),v,R.choice([.3,.36]) if nx<1.6 or R.random()<.6 else min(nx-.3,1.5))
# his riff answers him in his own long gaps over A
GAPS=[(x,y) for x,y in zip([t for t,_ in ON],[t for t,_ in ON][1:]) if y-x>=2.3 and 36<x<4*110]
for x,y in GAPS:
    for i in range(1,8):
        for n in(int(x//4)+1,int(x//4)+2):
            t=bar(n)+RT[i]
            if n in RIFFB or n in(84,85,115,114):continue
            if x+.8<t<y-.3 and chordat(t)[0]==9 and not any(abs(p[0]/960-t)<.35 for p in P):riff(n,[i],.82)
# ---------- BASS
def bt(t,d,p,v):B.append([int(max(0,t*960)),int((t+d)*960),p,cl(v+R.gauss(0,2)),''])
RB=[[(0,1.3,33),(1.5,.42,33),(3.5,.42,28)],[(0,1.3,33),(1.5,.42,33),(2,.45,31),(2.5,.8,28),(3.5,.42,31)]]
def rb(n,k,x=0):
    for o,d,p in RB[k%2]:bs(bar(n)+o,d,p,x+(3 if o==0 else 0))
for k,n in enumerate(range(6,10)):rb(n,k,-4)
two('Head 1',0,32);two('Head out',0,32)
for k,n in enumerate((26,27,28)):rb(n,k)
two('Head 2',0,8);walk('Head 2',8,32)
walk('Solo 1',0,32);walk('Solo 2',0,32)
BL={78:'A1:1.5 A2 r G2 E2 G2',79:'A1:1.5 A2 r C3 C#3 A2',80:'A#1:1.5 A#2 r:2',81:'A1:1.5 E2 A2:2',82:'A1:1.5 A2 r G2 F#2 E2',83:'D2:1.5 D2 r A1 C2 C#2',84:'A1:1.5 A2 r G2 F#2 E2',85:'A1:1.5 A2 G2 E2 r E2'}
for n,t in BL.items():
    b=bar(n)
    for tok in t.split():
        nm_,_,d=tok.partition(':');d=float(d) if d else .5
        if nm_!='r':bs(b,d*.88,pn(nm_),6)
        b+=d
for k,n in enumerate(range(102,114)):rb(n,k,2 if n<111 else -8)
def cut(T,a,z):T[:]=[x for x in T if not a<=x[0]/960<z]
cut(B,bar(61)+1.45,bar(62)-.6)                     # bar 61: his Bb7 Bb7 | A7 hits, everyone together
hits61=[t for t,g in ON if bar(61)+1<t<bar(62) and len(g)>=5]
for t,p in zip(hits61,(34,34,33)):bt(t,.4,p,90)
cut(B,bar(62)-.2,bar(62)+.3)
cut(B,bar(114)-.1,999);bt(bar(114)-.02,1.3,33,62);bt(bar(114)+1.6,.4,33,58)
ENDH=[(t,g) for t,g in ON if t>bar(114)+3 and len(g)>=4]
for (t,g),p,d in zip(ENDH,(33,33,34,33),(.5,.5,.6,2.1)):bt(t,d,p,78)
# where he lands hard on a beat the bass is also playing, they land together
for x in B:
    for t,v,k in ACC:
        if abs(x[0]/960-t)<.075:x[1]+=int((t*960-x[0])*.7);x[0]=int(x[0]+(t*960-x[0])*.7);x[3]=cl(x[3]+4)
# ---------- DRUMS
def dt(t,p,v):D.append([int(max(0,t*960+ms(t,R.gauss(0,2)))),int(t*960+280),p,cl(v,8,116),''])
RK=[0,1.5,3.5,4,5.5,7.5]
swirl(bar(3),12,.7)
for n in(6,7):
    for q in(1,3):dr(bar(n)+q,HF,40)
train(bar(8),2,.8,RK);swirl(bar(6),16,.9)
for n0,l in(('Head 1',.92),('Head 2',1.02),('Head out',.97)):
    s=by[n0]['st'];dr(s,CRR,40+22*inten(s));train(s,16,l,None,True);swirl(s,64)
h=by['Hook']['st'];dr(h,CRL,52);train(h,3,1.03,RK,False);swirl(h,16)
for t,g in ON:                                       # bar 29: his octaves, hit with him
    if bar(29)<=t<bar(30) and max(n[3] for n in g)>70:dt(t,SR_,64);dt(t,K,60)
for q in(0,1,2,3):dr(bar(29)+q,HF,48)
for sec in('Solo 1','Solo 2'):dr(by[sec]['st'],CRL,48+22*inten(by[sec]['st']));ride(sec,.96);swirl(by[sec]['st'],64,.62)
BD=by['Breakdown']['st']
for k in range(8):
    b=BD+4*k
    for q in(1,3):dr(b+q,HF,44+R.gauss(0,3))
    if k in(1,3,4):dr(b+3.5,SL,30)
for q,p,v in((0,K,58),(1,SR_,50),(1.5,SL,44),(2.5,TH,52),(3,SR_,56),(3.5,SL,46),(4,K,62),(5,SR_,58),(5.5,TH,54),(6,TM,58),(6.5,SL,56),(7,SR_,66),(7.5,TL,68)):dr(bar(84)+q,p,v)   # bars 84-85, where he rests: drum break over his riff
swirl(BD,32,.9);O=by['Outro']['st'];dr(O,CRL,62);train(O,9,1.04,RK,False);swirl(O,48);dr(bar(106),CRR,72)
for b in range(bar(105),bar(111)):dr(b,RD,44+32*inten(b)+(6 if b%2 else 0))
for n in(111,112,113):
    for q in(1,3):dr(bar(n)+q,HF,44-3*(n-111))
    if n<113:train(bar(n),1,.7,[0,1.5],False)
cut(D,bar(61)+1.45,bar(62)-.2)
for i,t in enumerate(hits61):dt(t,K,86);dt(t,SR_,80);dt(t,CRL if i==2 else TL,70)
for i,(t,g) in enumerate(ENDH):dt(t,K,66);dt(t,SR_ if i<3 else CRR,56 if i<3 else 62)
swirl(bar(114),7,.7)
for t,v,k in ACC:                                    # kick and a snare tick under his accents, at his time
    s=secat(t)['n']
    if s[:4] in('Intr','Endi','Brea') or bar(61)<=t<bar(62) or bar(29)<=t<bar(30):continue
    if any(abs(x[0]/960-t)<.09 and x[2]==K for x in D):
        for x in D:
            if abs(x[0]/960-t)<.09 and x[2]==K:x[0]=int(t*960);x[3]=max(x[3],cl(50+.25*v))
    else:dt(t,K,38+.32*v)
    if k>=3 or v>=118:dt(t,SR_,30+.3*v)
    if v>=122 and k>=2:dt(t,CRR,56)
P[:]=clean(P);B[:]=mono(clean(B));D[:]=clean(D);SWL[:]=clean(SWL)
for x in B:                                          # bass lets go rather than grind a half step under a held note
    for n in sorted(A+P):
        if x[0]+150<n[0]<x[1]-100 and (n[2]-x[2])%12==1 and min(n[1],x[1])-n[0]>200:x[1]=n[0]+30;break
Pm=P
if __name__=='__main__':
    o=sys.argv[1];os.makedirs(o,exist_ok=True)
    import trio4 as T4
    print('tempo map identical',list(T4.bpm)==list(bpm),'| aaron',len(A),'left hand',len(P),'bass',len(B),'drums',len(D),'swirl',len(SWL))
    json.dump(dict(A=A,P=P,B=B,D=D,SWL=SWL,PD=aaron.PD),open(o+'/trio5.json','w'),default=int)
    N='C C# D Eb E F F# G Ab A Bb B'.split();nm=lambda p:N[p%12]+str(p//12-1)
    cl_=[];db=0;cross=0
    for p in P:
        for n in A:
            if n[0]<p[1] and n[1]>p[0]:
                ov=(min(n[1],p[1])-max(n[0],p[0]))/960
                if abs(n[2]-p[2]) in(1,13) and ov>.2:cl_.append((round(p[0]/3840+1,2),nm(p[2]),nm(n[2]),round(ov,2)))
                db+=n[2]==p[2]
                cross+=p[2]>n[2] and ov>.12
    print('left hand vs yours: same key',db,'semitone grinds >0.2 beat',len(cl_),cl_[:12],'above your hand',cross)
    rb_=[]
    for x in B:
        for n in A+P:
            if x[0]-30<=n[0]<x[1]-100 and (n[2]-x[2])%12==1 and (min(n[1],x[1])-n[0])>240:rb_.append((round(n[0]/3840+1,2),nm(n[2]),nm(x[2])))
    print('half-step rubs over bass >1/4 beat',len(rb_),rb_[:30]);print('bass range',nm(min(x[2] for x in B)),nm(max(x[2] for x in B)))
    g=[];
    for n in P:
        if g and n[0]-g[-1][0][0]<60:g[-1].append(n)
        else:g.append([n])
    at=np.array([t for t,_ in ON]);d=[ms(q[0][0]/960,1) and min(abs(at-q[0][0]/960)) for q in g];print('left-hand chords',len(g),'landing with you',sum(x<.05 for x in d),'in your gaps',sum(x>.2 for x in d),'rhythms',len({tuple(sorted(round((q[0][0]/960%4)*2)%8 for q in g if int(q[0][0]//3840)==b)) for b in range(9,101)}))
    kt=np.array([x[0]/960 for x in D if x[2]==36]);print('your accents',len(ACC),'with kick within 15ms',sum(min(abs(kt-t))*435<15 for t,_,_ in ACC))
    for s in S:
        f=lambda X:[n[3] for n in X if s['st']*960-60<=n[0]<(s['st']+s['len'])*960-60];print('%-30s'%s['n'],' '.join('%s %3d@%2.0f'%(k,len(f(X)),np.mean(f(X) or [0])) for k,X in(('you',A),('LH',P),('bass',B),('dr',D),('sw',SWL))))
    if '-v' in sys.argv:
        for b in list(range(10,20))+[46,47,57,58,64,65,66,67]:print(b,'LH',[(round(q[0][0]/960%4+1,2),'/'.join(nm(n[2]) for n in q),q[0][3]) for q in g if int((q[0][0]+60)//3840)+1==b],'B',' '.join('%.1f%s'%(x[0]/960%4+1,nm(x[2])) for x in B if int((x[0]+60)//3840)+1==b))

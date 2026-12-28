import re,os,sys,json,itertools
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'trio.py')).read();pre,post=src.split('# ================= PIANO')[0],src.split('# ================= clean-up + write')[1].split('P=clean(P)')[0]
post+=src[src.index('def write('):src.index('if __name__')]
H='A69 A69|A69 A69|Dmaj9 A69/C#|Bm11 Bm11|A69/E F#m11|A69/C# B9/D#|A69/E F#m11|A69/C# Dmaj9|B9/D# A69/E|E13sus E13sus|A69 A69|A69 A69|B9 A69/C#|B9/D# B9/D#|A69/E F#m11|E13sus E13sus'
A4='A69 A69|A69 A69|A69 A69|A69 A69';W=.58
SEC4=[('Intro - the hook',A4+'|'+A4,137,138,W,.42,.55),('Head 1 - melody in chords',H,138,139,W,.48,.58),('Hook',A4,139,139,W,.6,.62),('Head 2 - walking',H,139,140,W,.58,.7),
('Solo 1 - short chord phrases',H,140,141,W,.52,.68),('Solo 2 - two-handed',H,141,143,W,.7,.95),('Breakdown - bass has the hook',A4+'|'+A4,140,139,W,.36,.55),('Head out',H,138,140,W,.5,.72),('Outro - hook builds',A4+'|'+A4+'|'+A4,140,142,W,.6,.92),('Ending','A69 A69|A69 A69',138,84,W,.8,.5)]
pre=re.sub(r"SEC=\[.*?\n(?=LEAD=)","SEC=SEC4\n",pre,flags=re.S).replace("Q={","Q={'9':((4,10,2,7),(0,2,4,5,7,9,10)),",1)
exec(pre);exec(post);R=random.Random(11);by={s['n'].split(' -')[0]:s for s in S};SWL=[];CATCH=[]
EXT={'maj9':(4,11,2,7,9),'69':(4,9,2,7),'m11':(3,10,2,5,7),'13sus':(5,10,2,9,7),'9':(4,10,2,7)}
ms=lambda b,x:x/1000*bpm[min(int(max(b,0)),len(bpm)-1)]/60*PPQ
LEAN={0:0,.5:5,1:4,1.5:6,2:1,2.5:5,3:4,3.5:2};drift=0
pcs=lambda c:[(c[0]+i)%12 for i in EXT[c[2]]]
harm=lambda b:chordat(b+.55 if abs(b%2-1.5)<.02 else b+.01)
def ok(v):return not any(y-x==13 for x in v for y in v) and not any(y-x<3 and x<53 for x,y in zip(v,v[1:]))
def grip(c,top,lo,octv=False):
    lo=max(lo,top-12);cand=[p for p in range(lo,top-2) if p%12 in pcs(c)];best=(9e9,(top,))
    for m in(2,1):
        for v in itertools.combinations(cand,m):
            if octv and top-12>=lo and v[0]!=top-12:continue
            w=v+(top,);g=[y-x for x,y in zip(w,w[1:])]
            if 1 in g or max(g)>8 or not ok(w):continue
            k=(2-m)*4+abs(w[-1]-w[0]-(12 if octv else 9))*.5-(1.2 if 5 in g else 0)-(1 if {pcs(c)[0],pcs(c)[1]}&{x%12 for x in v} else 0)+R.random()*.3
            if k<best[0]:best=(k,w)
    return best[1]
SH={(9,9):'E3 A3 C#4|C#3 E3 B3|C#3 E3 A3',(9,1):'E3 A3 C#4|E3 A3 B3|E3 G#3 A3',(9,4):'E3 A3 C#4|C#3 E3 B3|C#3 E3 A3',(2,2):'F#3 A3 C#4|F#3 A3 E4|D3 F#3 A3',(11,11):'D3 F#3 A3|F#3 A3 D4|D3 A3 B3',(6,6):'E3 A3 C#4|E3 A3 B3|C#3 E3 A3',(11,3):'F#3 A3 C#4|F#3 A3 B3|B2 F#3 A3',(4,4):'D3 F#3 B3|D3 A3 B3|D3 F#3 A3'}
lastc=[None]
def lh(c,prev,top,*_):
    o=[tuple(pn(x) for x in v.split()) for v in SH[(c[0],c[1])].split('|')];o=[v for v in o if v[-1]<=top] or [o[-1]]
    k=lambda v:(sum(abs(x-y) for x,y in zip(v,prev)) if prev and len(prev)==len(v) else 0)+1.5*o.index(v)+R.random()*2
    return min(o,key=k)
VEL=dict(a=(62,40),m=(52,32),g=(32,20))
def hit(b,d,L,Rr,w='m',dyn=1):
    global drift
    r=secat(b)['sw'];I=inten(b);s=swing(b,r);drift=.8*drift+R.gauss(0,1.1);t=s*PPQ+ms(s,LEAN.get(round((b%4)*2)/2%4,4)+drift-(2 if w=='a' else 0));e=swing(b+d,r)*PPQ;V=(VEL[w][0]+VEL[w][1]*I+R.gauss(0,3))*dyn;hs=R.gauss(1,2)
    for h,v,o in(('L',L,hs),('R',Rr,0)):
        v=sorted(v)
        for i,p in enumerate(v):
            top=i==len(v)-1;x=max(0,t+ms(s,o+abs(R.gauss(0,2.4))+(0 if top else 1.5)));dv=(R.gauss(10,2) if h=='R' else 0) if top else R.gauss(-5,2.5)-(3 if h=='L' else 0)
            P.append([int(x),int(max(x+ms(s,80),e+ms(s,R.gauss(-6,8 if d<=.5 else 18)))),p,cl(V+dv),h])
    if d>=1.3:PED.extend([(int(t+ms(s,60)),110),(int(e-ms(s,40)),0)])
    if w=='a':CATCH.append(b)
G=lambda t:tuple(pn(x) for x in t.split())
# ---------- THE HOOK: written chord by chord. top line E E D C# | B A, then E E D C# | F# E
X=dict(A1=('E3 A3 C#4','F#4 B4 E5'),D=('F#3 A3 D4','F#4 A4 D5'),A2=('E3 A3 C#4','E4 A4 C#5'),G=('D3 G3 B3','D4 G4 B4'),A3=('C#3 E3 A3','C#4 E4 A4'),D2=('F#3 A3 D4','A4 D5 F#5'),A4=('E3 A3 C#4','A4 C#5 E5'))
HK=[[(0,.32,'A1','a'),(1.5,.3,'A1','m'),(2.5,.32,'D','a'),(3.5,1,'A2','a'),(5.5,.35,'G','a'),(6.5,1.2,'A3','a')],[(0,.32,'A1','a'),(1.5,.3,'A1','m'),(2.5,.32,'D','a'),(3.5,1,'A2','a'),(5.5,.35,'D2','a'),(6.5,1.2,'A4','a')]]
BK=[[(0,.9,33),(1.5,.42,33),(2.5,.42,38),(3.5,1.4,33),(5.5,.45,31),(6.5,1.3,33)],[(0,.9,33),(1.5,.42,33),(2.5,.42,38),(3.5,1.4,33),(5.5,.45,38),(6.5,1.3,33)]]
def hook(b0,n2,dyn=1,octv=False,ghost=.5,piano=True,bass=True,first=0):
    for q in range(n2):
        b=b0+8*q;k=(q+first)%2
        if piano:
            for o,d,x,w in HK[k]:
                L,U=G(X[x][0]),G(X[x][1])
                if octv and w=='a':U=(U[-1],U[1]+12,U[-1]+12)
                hit(b+o,d,L,U,w,dyn)
            for o in(2,5,7.5):
                if R.random()<ghost:hit(b+o,.22,G('E3 A3'),(),'g',dyn)
        if bass:
            for o,d,p in BK[k]:bs(b+o,d,p,3 if o in(0,3.5) else 0)
def bs(b,d,p,x=0):
    r=secat(b)['sw'];s=swing(b,r);t=s*PPQ+ms(s,R.gauss(1,2));B.append([int(max(0,t)),int(swing(b+d,r)*PPQ-ms(s,8)),p,cl(61+24*inten(b)+x+R.gauss(0,3)),''])
# ---------- melody on the grid, chords underneath it
def mel(sec):
    st=by[sec]['st'];o={}
    for a,d,p in MEL:
        b=st+round(a*2)/2;pp=p+12
        if b in o:
            if o[b][0]<=d:
                if b-.5 not in o:o[b-.5]=(.45,o[b][1])
                o[b]=(d,pp)
        else:o[b]=(d,pp)
    k=sorted(o);return [(b,min(o[b][0],(k[i+1]-b if i+1<len(k) else 2)),o[b][1]) for i,b in enumerate(k)]
def head(sec,dyn=1,octv=0,answers=True):
    M=mel(sec);s=by[sec];st=s['st'];pl=None;last=-9
    for i,(b,d,p) in enumerate(M):
        c=harm(max(b,st));big=b>=st and(d>=.7 or b%2==0)
        if big:
            L=lh(c,pl,min(62,p-3));pl=L or pl;u=grip(c,p,max(57,(L[-1] if L else 55)+1),R.random()<octv);L=tuple(x for x in L if x<u[0])
            hit(b,min(d,1.6) if d>=1 else R.choice([.34,.42]),L if b-last>.6 else (),u,'a' if d>=.7 else 'm',dyn);last=b
        else:hit(b,min(d,.46),(),(p,),'m',dyn*1.05)
    if answers:                                   # one short two-handed answer in each real gap
        for (b,d,p),(b2,_,_) in zip(M,M[1:]):
            if b2-b>=2 and not 36<=b-st<48:
                for o in((1.5,) if b2-b<2.5 else (1.5,2)):
                    x=np.floor(b)+o+(.5 if b%1 else 0)
                    if b+.9<x<b2-.4:c=harm(x);L=lh(c,pl,62);pl=L or pl;hit(x,.3,L,grip(c,min(range(68,77),key=lambda q:(q%12 not in pcs(c),abs(q-73))),L[-1]+2),'m',dyn*.92)
def phrases(sec,txt,octv=0,dyn=1):
    st=by[sec]['st'];pl=None;b=st
    for tok in txt.replace('|',' ').split():
        n,_,d=tok.partition(':');d=float(d) if d else .5
        if n=='HOOK':
            hook(b,1,dyn,octv>.3,.6,True,False);b+=8;continue
        if n!='r':
            a=n.endswith('^');p=pn(n.rstrip('^'));c=harm(b)
            if a:L=lh(c,pl,min(63,p-4));pl=L or pl;hit(b,.32 if d<=.5 else min(d,1)*.8,L,grip(c,p,max(60,L[-1]+2),R.random()<octv),'a',dyn)
            else:hit(b,.46,(),(p,),'m',dyn*1.08)
        b+=d
    assert b==st+64,(sec,b-st)
I0=by['Intro']['st'];hook(I0,2,1,False,.6,True,False);hook(I0+16,2)
def middle(sec,octv=False,bass=False):hook(by[sec]['st']+42-2,1,1,octv,.5,True,bass)
head('Head 1');hook(by['Hook']['st'],2,1.03);head('Head 2',1.04,.35)
phrases('Solo 1','''r C#5 E5^:1 r C#5 B4^:1 | r:2 r A4 B4 C#5 | D5^:1 r F#5^:1 E5 C#5^:1 | D5^ r B4^:1 r:2 | r E5^ r C#5^ F#5^:1 r:1 | r E5 C#5 A4 D#5^:1 r:1 | E5^ r E5^ r F#5 A5^:1 F#5 | E5^ r C#5^:1 D5^ r F#5^:1
A5^:1 F#5^:1 E5^ r C#5^:1 | r B4 D5 E5 F#5^:1 D5^:1 | HOOK | r F#5^ r F#5^ E5^:1 r:1 | r D#5 F#5 A5 B5^:1 A5^:1 | E5^ r C#5 E5 F#5^ r A5^:1 | B4^:1 D5^ r E5^:2''')
phrases('Solo 2','''E5^ r r E5^ r D5^ r C#5^ | r E5^ r F#5^ A5^:1 E5^:1 | F#5^ r r F#5^ E5^ r C#5^:1 | D5^ r F#5^ r B5^:1 A5^:1 | A5^ r r A5^ A5^ r F#5^:1 | E5^ r A5^ r B5^:1 A5^:1 | C#6^ r r C#6^ r B5^ A5^:1 | A5^ r E5^ r F#5^:1 A5^:1
B5^ r r B5^ A5^ r C#6^:1 | B5^:1 r B5^ D6^:1 B5^:1 | HOOK | D#6^ r B5^ r C#6^:1 A5^:1 | B5^ r D#6^ r F#6^:1 D#6^:1 | E6^ r r C#6^ r A5^ F#5^:1 | E5^:1 F#5^ r B4^:2''',.6,1.02)
BD=by['Breakdown']['st']
for b in range(BD+16,BD+32,8):
    for o,x in((1.5,'A1'),(3.5,'A2'),(5.5,'G'),(6.5,'A3')):hit(b+o,.3,G(X[x][0]),G(X[x][1]),'m',.85)
head('Head out',.98,.15);O=by['Outro']['st'];hook(O,2);hook(O+16,4,1.04,True,.7)
E=by['Ending']['st'];hit(E,.32,G('E3 A3 C#4'),G('F#4 B4 E5'),'a');hit(E+1.5,.32,G('F#3 A3 D4'),G('A4 D5 F#5'),'a');hit(E+2.5,.32,G('E3 A3 C#4'),G('A4 C#5 E5'),'a');hit(E+4,3.4,G('A2 E3 A3'),G('C#4 F#4 B4 E5'),'a',.9)
# the hook answers the singer in bars 11-12 of each head (after the phrase ends on beat 3)
for sec in('Head 1','Head 2','Head out'):
    b=by[sec]['st']+40
    for o,d,x,w in HK[0]:
        if o<6:hit(b+o,min(d,.8),G(X[x][0]),G(X[x][1]),w)
# ---------- BASS
def near(pc,ref,lo=28,hi=47):return min((p for p in range(lo,hi+1) if p%12==pc),key=lambda p:abs(p-ref)+.15*abs(p-36))
def two(sec,k0,k1):
    s=by[sec];ref=33
    for k in range(k0,k1):
        c=s['c'][k];b=s['st']+2*k;p=near(c[1],ref);nx=near(chordat(b+2)[1],p)
        if k%2 and s['c'][k-1][1]==c[1]:p=near((c[0]+7)%12,ref)
        lead=nx+(-2 if nx-2>=28 and (nx-2)%12 in(1,2,4,6,8,9,11) else -1) if nx>=p else nx+(2 if (nx+2)%12 in(1,2,4,6,8,9,11) else 1)
        if (lead+1)%12 in pcs(c)+[c[0]] and lead%12 not in pcs(c)+[c[0]]:lead=p
        bs(b,1.35 if k%2==0 else .95,p,3);bs(b+1.5,.42,p if k%2==0 or abs(lead-p)>7 or lead<28 else lead,-6);ref=nx
def walk(sec,k0,k1):
    s=by[sec];ref=38
    for k in range(k0,k1):
        c=s['c'][k];b=s['st']+2*k;p=near(c[1],ref,28,50);nx=near(chordat(b+2)[1],p,28,50);same=nx==p
        if k%2 and s['c'][k-1][1]==c[1] and s['c'][k-1][0]==c[0]:p=near((c[0]+7)%12,ref,28,50)
        dia=[q for q in range(28,51) if q%12 in(1,2,4,6,8,9,11) and((q+1)%12 not in pcs(c)+[c[0]] or q%12 in pcs(c)+[c[0]])]
        a=min((q for q in dia if q!=p and q!=nx and abs(q-nx)<=2 or(same and q%12==(c[0]+7)%12)),key=lambda q:abs(q-(p+nx)/2)+R.random()*1.5,default=near((c[0]+7)%12,p,28,50))
        bs(b,.92,p,3);bs(b+1,.92,a,1);ref=a
        if R.random()<.14:bs(b+1.5,.3,a,-16)
for sec in('Head 1','Head out'):two(sec,0,20)
two('Head 2',0,4);walk('Head 2',4,20)
for sec in('Head 1','Head 2','Head out'):hook(by[sec]['st']+40,1,1,False,0,False,True);two(sec,24,32)
hook(by['Hook']['st'],0)
for sec in('Solo 1','Solo 2'):walk(sec,0,20);hook(by[sec]['st']+40,1,1,False,0,False,True);walk(sec,24,32)
for r in(0,16):
    b=BD+r
    for tok in 'A1:1.5 A2 r C#3 B2 A2 G2:1 A2 r E2:1 G2:1 A1:1.5 A2 r C#3 E3:1 D3 C#3 A2 G2 A2:2'.split():
        n,_,d=tok.partition(':');d=float(d) if d else .5
        if n!='r':bs(b,d*.88,pn(n),9)
        b+=d
for o,d,p in((0,.35,33),(1.5,.35,38),(2.5,.35,33),(4,3.6,33)):bs(E+o,d,p,8)
# ---------- DRUMS: train-beat brushes under the heads, ride for the solos, everyone on the hook accents
K,SL,SR_,HF,RD,BELL,CRL,CRR,TL,TM,TH=36,38,86,33,51,53,49,57,41,45,48
def dr(b,p,v,x=0):
    r=secat(b)['sw'];f=b-np.floor(b);t=(swing(b,r) if abs(f-.5)<.01 or f<.01 else b)*PPQ+ms(b,R.gauss(x,1.3));D.append([int(max(0,t)),int(t+280),p,cl(v,8,118),''])
def swirl(b,n,lvl=1):
    for q in range(n):
        x=b+q;I=inten(x);SWL.append([int(max(0,x*PPQ-ms(x,22)+ms(x,R.gauss(0,5)))),int((x+1.05)*PPQ),(108 if q%2==0 else 110)+R.choice([0,0,1]),cl((58 if q%2 else 46)*lvl+34*I+R.gauss(0,4)),''])
def train(b0,n,lvl=1,kicks=None,last=True):
    for bar in range(n):
        b=b0+4*bar;I=inten(b)*lvl;kk=[o-4*(bar%2) for o in kicks if 0<=o-4*(bar%2)<4] if kicks else R.choice([(0,2.5),(0,1.5),(0,2,3.5),(0,)])
        for j in range(8):
            q=j/2;back=q in(1,3)
            if last and bar==n-1 and q>=2.5:continue
            if back or R.random()<.8:dr(b+q,SR_ if j%2==0 else SL,(50+36*I if back else 22+18*I+(5 if q in(1.5,3.5) else 0))+R.gauss(0,3))
        for q in(1,3):dr(b+q,HF,42+26*I+R.gauss(0,3))
        for q in kk:dr(b+q,K,(40 if kicks else 30)+36*I+R.gauss(0,3))
        if last and bar==n-1:
            for q,p in zip((2.5,3,3.5),R.choice([(SL,SR_,SL),(SR_,TH,TL),(SL,TM,TL)])):dr(b+q,p,40+40*I+6*(q-2.5))
def ride(sec,lvl=1):
    s=by[sec];ca=sorted({c for c in CATCH if s['st']<=c<s['st']+s['len']})
    for bar in range(16):
        b=s['st']+4*bar;I=inten(b)*lvl;v=42+36*I;sk=R.choice([(1.5,3.5),(1.5,3.5),(3.5,),(1.5,)])
        for q in(0,1,2,3)+sk:dr(b+q,RD,v+(7 if q in(1,3) else 0)-(11 if q in sk else 0)+R.gauss(0,3))
        for q in(1,3):dr(b+q,HF,46+26*I+R.gauss(0,3))
        for c in ca:
            if b<=c<b+4 and (c%1==.5 or R.random()<.4):dr(c,K if R.random()<.6 else SL,36+46*I+R.gauss(0,3))
            elif b<=c<b+4 and I>.75:dr(c,SR_,46+34*I)
        if bar%8==7:
            for q,p in((2.5,SL),(3,SR_),(3.5,TH if I<.8 else TL)):dr(b+q,p,44+42*I)
HKk=[0,1.5,3.5,5.5,6.5];n0=by['Head 1']['st']
swirl(I0+12,4,.7);dr(I0+14,HF,40);dr(I0+15,HF,42);dr(I0+15.5,SL,44)
dr(I0+16,CRL,38);train(I0+16,4,1,HKk);swirl(I0+16,16)
for sec,l in(('Head 1',.95),('Head 2',1.05),('Head out',1)):
    s=by[sec]['st'];dr(s,CRR,40+22*inten(s));train(s,10,l,None,False);train(s+40,2,l,HKk);train(s+48,4,l);swirl(s,64)
h=by['Hook']['st'];dr(h,CRL,50);train(h,4,1.05,HKk);swirl(h,16)
for sec in('Solo 1','Solo 2'):dr(by[sec]['st'],CRL,48+24*inten(by[sec]['st']));ride(sec);swirl(by[sec]['st'],64,.62)
dr(by['Solo 2']['st']+40,CRR,72)
for bar in range(8):
    b=BD+4*bar
    for q in(1,3):dr(b+q,HF,44+R.gauss(0,3))
    if bar>=4:
        for q in(1.5,3.5):dr(b+q,SL,26+6*(bar-4))
        dr(b,K,34)
for q,p in((2.5,SL),(3,SR_),(3.5,TL)):dr(BD+28+q,p,54+8*q)
swirl(BD,32,.95);dr(O,CRL,60);train(O,4,1,HKk);dr(O+16,CRR,70);train(O+16,8,1.08,HKk);swirl(O,48)
for b in range(O+16,O+48,1):dr(b,RD,48+34*inten(b)+(6 if b%2 else 0))
for o in(0,1.5,2.5):dr(E+o,K,78);dr(E+o,SR_,74)
dr(E,CRL,66);dr(E+3,SL,56);dr(E+3.5,TL,62);dr(E+4,CRR,64);dr(E+4,K,66);swirl(E+4,2,.8)
P=clean(P);B=mono(clean(B));D=clean(D);SWL=clean(SWL);PED.sort()
def full(out):
    write(out);m=mido.MidiFile(out);m.tracks[0][0].name='The Vigilante - Trio';t=mido.MidiTrack();t.append(mido.MetaMessage('track_name',name='Brush Swirl'));t.append(mido.Message('program_change',channel=2,program=0));l=0
    ev=sorted([(a,1,p,v) for a,z,p,v,_ in SWL]+[(z,0,p,0) for a,z,p,v,_ in SWL])
    for a,o,p,v in ev:t.append(mido.Message('note_on' if o else 'note_off',channel=2,note=p,velocity=v,time=a-l));l=a
    m.tracks.append(t);m.save(out);return m
if __name__=='__main__':
    o=sys.argv[1];m=full(o+'/The Vigilante - Trio.mid');write(o+'/preview.mid',True);json.dump(dict(P=P,B=B,D=D,SWL=SWL,LOG=[],S=[{k:s[k] for k in('n','st','len','txt')} for s in S]),open(o+'/trio.json','w'))
    N='C C# D Eb E F F# G Ab A Bb B'.split();nm=lambda p:N[p%12]+str(p//12-1);print('bars',END//4,'length %.0fs'%m.length,'| piano',len(P),'bass',len(B),'drums',len(D),'swirl',len(SWL))
    g=[]
    for n in P:
        if g and n[0]-g[-1][0][0]<60:g[-1].append(n)
        else:g.append([n])
    print('attacks per bar %.1f'%(len(g)/(END/4)),'3+ note chords %.0f%%'%(100*np.mean([len(q)>=3 for q in g])),'left hand alone %.0f%%'%(100*np.mean([all(n[4]=='L' for n in q) for q in g])))
    bad=[(q[0][0]//3840,round(q[0][0]/960%4,1),[nm(n[2]) for n in q if n[2]%12 not in [(chordat(q[0][0]/960+.3)[0]+i)%12 for i in Q[chordat(q[0][0]/960+.3)[2]][1]]]) for q in g];bad=[x for x in bad if x[2]];print('piano notes outside the chord scale',len(bad),bad[:14])
    for h in'LR':X_=[max(n[2] for n in q if n[4]==h)-min(n[2] for n in q if n[4]==h) for q in g if any(n[4]==h for n in q)];C_=[sum(n[4]==h for n in q) for q in g];print(h,'widest reach',max(X_),'most notes',max(C_))
    print('hands crossed',sum(1 for q in g if {n[4] for n in q}=={'L','R'} and max(n[2] for n in q if n[4]=='L')>=min(n[2] for n in q if n[4]=='R')))
    bt=np.array([n[0] for n in B]);kt=np.array([n[0] for n in D if n[2]==36])
    for sec in('Intro','Hook','Outro'):
        a,z=by[sec]['st']*960,(by[sec]['st']+by[sec]['len'])*960;w=[(min(abs(bt-q[0][0])),min(abs(kt-q[0][0]))) for q in g if a<=q[0][0]<z and len(q)>=5 and q[0][0]>I0*960+15000];print(sec,'hook hits',len(w),'with bass within 20ms',sum(x[0]<46 for x in w),'with kick',sum(x[1]<46 for x in w))
    c=0
    for q in g:
        y=[n for n in B if n[0]-30<=q[0][0]<n[1]-60]
        for n in q:c+=any((n[2]-k[2])%12==1 for k in y)
    print('b9 rubs against bass',c,'| bass range',nm(min(n[2] for n in B)),nm(max(n[2] for n in B)))

    print('--wide');[print(round(q[0][0]/3840,2),secat(q[0][0]/960)['n'][:12],[nm(n[2])+n[4] for n in sorted(q,key=lambda n:n[2])]) for q in g if any((lambda v:v and max(v)-min(v)>13)([n[2] for n in q if n[4]==h]) for h in 'LR')][:12]
    print('--rubs')
    for q in g:
        for n in q:
            for k in B:
                if k[0]-30<=q[0][0]<k[1]-60 and (n[2]-k[2])%12==1:print(round(q[0][0]/3840,2),secat(q[0][0]/960)['n'][:10],nm(n[2]),'over',nm(k[2]),'%d ms'%((min(n[1],k[1])-q[0][0])/960*430),end=' ; ')
    print();bar=lambda a,z:[(round(q[0][0]/960%4+1,1),'/'.join(nm(n[2]) for n in sorted(q,key=lambda n:n[2]))) for q in g if a*960-60<=q[0][0]<z*960-60]
    s0=by['Head 1']['st']
    for k in range(16):print('head bar',k+1,bar(s0+4*k,s0+4*k+4))

    for nm_,r in(('Solo 1',(0,1,2,3,4)),('Solo 2',(0,1,6)),('Hook',(0,1,2,3))):
        for k in r:print(nm_,'bar',k+1,bar(by[nm_]['st']+4*k,by[nm_]['st']+4*k+4))
    for sec in('Head 1','Solo 2'):print(sec,'bass',' '.join(f"{n[0]/960%4+1:.1f}{nm(n[2])}" for n in B if by[sec]['st']*960-60<=n[0]<(by[sec]['st']+64)*960-60))
    for s_ in S:
        f=lambda X:[n for n in X if s_['st']*960-60<=n[0]<(s_['st']+s_['len'])*960-60];print('%-32s bars %2d vel P %2.0f B %2.0f D %2.0f'%(s_['n'],s_['len']//4,*[np.mean([n[3] for n in f(X)] or [0]) for X in(P,B,D)]),'max P',max([n[3] for n in f(P)] or [0]))

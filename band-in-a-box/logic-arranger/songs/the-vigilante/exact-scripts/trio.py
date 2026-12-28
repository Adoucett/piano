import random,itertools,sys,json,mido
import numpy as np
R=random.Random(7);PPQ=960
PC=dict(C=0,D=2,E=4,F=5,G=7,A=9,B=11)
def pn(s):
    i=1;p=PC[s[0]]
    while s[i] in '#b':p+=1 if s[i]=='#' else -1;i+=1
    return p+12*(int(s[i:])+1)
# ---------- harmony: (root, bass, quality)
Q={'maj9':((4,11,2,7),(0,2,4,6,7,9,11)),'69':((4,9,2,7),(0,2,4,6,7,9,11)),'maj9#11':((4,11,2,6),(0,2,4,6,7,9,11)),
'm9':((3,10,2,7),(0,2,3,5,7,8,9,10)),'m11':((3,10,2,5),(0,2,3,5,7,8,9,10)),'m69':((3,9,2,7),(0,2,3,5,7,9,11)),
'm7':((3,10,7,5),(0,2,3,5,7,8,9,10)),'13sus':((5,10,2,9),(0,2,4,5,7,9,10)),'7b9':((4,10,1,7),(0,1,3,4,7,8,9,10)),
'7alt':((4,10,1,8),(0,1,3,4,6,7,8,10)),'7#11':((4,10,2,6),(0,2,4,6,7,9,10)),'13':((4,10,2,9),(0,2,4,7,9,10)),'o7':((3,6,10,5),(0,1,2,3,5,6,8,10))}
def ch(s):
    s,b=(s.split('/')+[None])[:2];n=2 if len(s)>1 and s[1] in '#b' and not s.startswith('#') else 1
    r=pn(s[:n]+'0')%12;return r,(pn(b+'0')%12 if b else r),s[n:]
H1='Amaj9 F#m11|Bm11 E13sus|Dmaj9 A69/C#|Bm11 E13sus|F#m11 D69/F#|C#m7 D#o7|Amaj9/E F#m9|A69/C# Dmaj9|D#o7 A69/E|E13sus Bb7#11|Amaj9 Amaj9|Gmaj9#11 F#7alt|B13sus A69/C#|D#o7 Dmaj9|Amaj9/E F#m11|E13sus E7b9'
H2='F#m9 F#m9|Dmaj9 Bm11|Gmaj9#11 F#m11|Bm11 E13sus|Fmaj9#11 Dm69|Em9 A13|Dmaj9 C#m7|Cmaj9#11 Bm11|Bbmaj9#11 A69|E13sus E7b9|Amaj9 Fmaj9#11|Gmaj9#11 F#7alt|B13sus C#m7|D#o7 Gmaj9#11|F#m9 Fmaj9#11|E13sus E7b9'
V4='A69 A69|Gmaj9#11/A Gmaj9#11/A|Fmaj9#11/A Fmaj9#11/A|Dm69/A Dm69/A'
IN=V4+'|A69 A69|Gmaj9#11/A Gmaj9#11/A|Fmaj9#11/A Fmaj9#11/A|E13sus E13sus'
INT='A69 A69|Dmaj9/A Dmaj9/A|Gmaj9#11/A Gmaj9#11/A|E13sus E7b9'
OUTH='|'.join(H2.split('|')[:8]+H1.split('|')[8:])
# section: name, changes, bpm start/end, swing, intensity start/end
SEC=[('Intro - solo piano',IN,133,136,.58,.34,.46),('Head 1 - vocal melody',H1,138,139,.61,.46,.55),('Interlude',INT,139,139,.60,.50,.55),
('Head 2 - reharmonized, melody in the left hand',H2,139,140,.60,.50,.64),('Piano solo - chorus 1',H1,140,141,.585,.46,.58),('Piano solo - chorus 2',H1,141,143,.57,.60,.74),
('Piano solo - chorus 3 (reharm)',H2,143,147,.56,.74,.95),('Bass solo',H1,142,140,.59,.40,.50),('Head out - piano alone, then trio',OUTH,134,138,.60,.34,.52),
('Outro vamp','|'.join([V4]*4),139,142,.565,.45,.45),('Ending','A69 A69|A69 A69',112,64,.58,.34,.25)]
LEAD=4;S=[];b=LEAD
for n,h,t0,t1,sw,i0,i1 in SEC:
    c=[ch(x) for bar in h.split('|') for x in bar.split()];S.append(dict(n=n,st=b,c=c,len=2*len(c),t=(t0,t1),sw=sw,i=(i0,i1),txt=h));b+=2*len(c)
END=b;by={s['n'].split(' -')[0]+('' if 'chorus' not in s['n'] else s['n'][20:22].strip()):s for s in S}
def secat(b):
    for s in S:
        if b<s['st']+s['len']:return s
    return S[-1]
def inten(b):
    s=secat(b);x=np.clip((b-s['st'])/s['len'],0,1)
    if s['n']=='Outro vamp':return float(np.interp(x,[0,.45,.72,.8,1],[.42,.68,.9,.6,.36]))
    return s['i'][0]+(s['i'][1]-s['i'][0])*x
def chordat(b):
    s=secat(b);k=int((b-s['st'])//2);return s['c'][min(max(k,0),len(s['c'])-1)]
def swing(b,r):
    i=np.floor(b);f=b-i
    if abs(f-.5)<.01:return i+r
    if abs(f-.25)<.01:return i+r/2
    if abs(f-.75)<.01:return i+(1+r)/2
    return b
# ---------- tempo map with a gentle human sway
bpm=[];sway=0;s0=None
for k in range(END+4):
    s=secat(k);x=(k-s['st'])/s['len'];sway=.85*sway+R.gauss(0,.35);v=s['t'][0]+(s['t'][1]-s['t'][0])*np.clip(x,0,1)
    if s['n'].startswith('Intro'):v+=2.2*np.sin(2*np.pi*(k-LEAD)/16)-(3.5 if (k-LEAD)%16>13 else 0)
    if s['n'].startswith('Head out') and x<.5:v+=2.0*np.sin(2*np.pi*(k-s['st'])/16)-(4 if (k-s['st'])%16>14 else 0)
    bpm.append(v+sway)
for k in range(1,len(bpm)):bpm[k]=bpm[k-1]+np.clip(bpm[k]-bpm[k-1],-9,5)
tick=lambda b,ms=0:max(0,int(round(b*PPQ+ms/1000*bpm[min(int(max(b,0)),len(bpm)-1)]/60*PPQ)))
P=[];B=[];D=[];PED=[];LOG=[]           # (tick on, tick off, pitch, vel, hand)
class Drift:
    def __init__(s,m,sd):s.m,s.sd,s.x=m,sd,0
    def __call__(s,extra=0):s.x=.8*s.x+R.gauss(0,s.sd);return s.m+s.x+extra
dR,dL,dB,dD=Drift(7,2.8),Drift(4,2.4),Drift(-2,1.8),Drift(0,1.4)
cl=lambda v,a=1,z=127:int(max(a,min(z,round(v))))
def add(T,b,d,p,v,dr,hand='',ex=0,sw=None):
    r=sw if sw is not None else secat(b)['sw'];s=swing(b,r);e=swing(b+d,r);T.append([tick(s,dr(ex)),tick(e,dr.m-6),p,cl(v),hand])
def parse(txt,start,bars):
    o=[];t=0
    for tok in txt.replace('|',' ').split():
        n,_,d=tok.partition(':');d=float(d) if d else (.5 if n[-1]!='t' else 1/3)
        n=n.rstrip('t') if n!='r' else n
        if n!='r':o.append((start+t,d,pn(n)))
        t+=d
    assert abs(t-4*bars)<1e-6,(txt[:40],t,bars);return [(round(a*12)/12 if abs(a*12-round(a*12))<1e-6 else a,d,p) for a,d,p in o]
# ---------- the song's melody, using the singer's own placement (bar, beat, note, length)
MEL='''0 4.25 A3 .3|0 4.75 A3 .6|1 1.42 A3 .5|1 2.04 B3 .6|1 2.75 B3 1.35|1 4.18 B3 .5|1 4.70 A3 .3|2 1.12 B3 .9|2 2.12 B3 .5|2 2.70 A3 .8|2 3.80 F#3 .3|2 4.10 A3 1.6
3 2.08 B3 .5|3 2.68 A3 .3|3 3.02 C#4 1.0|3 4.15 B3 .5|3 4.70 A3 .3|4 1.10 B3 .95|4 2.10 A3 .45|4 2.63 B3 .3|4 2.98 C#4 .5|4 3.52 B3 .8|4 4.80 A3 1.0
5 2.18 B3 .5|5 2.74 A3 .3|5 3.12 B3 .9|5 4.15 B3 .5|5 4.70 A3 .3|6 1.08 B3 1.0|6 2.18 B3 .4|6 2.69 A3 .8|6 3.82 F#3 .25|6 4.10 A3 .7
7 1.10 A4 1.5|7 2.74 A3 .5|7 3.28 B3 .5|7 3.82 C#4 .6|7 4.77 A3 .3|8 1.70 A4 .3|8 2.03 B4 .8|8 2.88 B4 .22|8 3.14 A4 .7|8 3.95 A3 .7
9 1.12 A4 1.5|9 2.76 A3 .6|9 3.38 B3 .5|9 3.95 C#4 .6|9 4.75 A3 .3|10 1.12 B3 .95|10 2.14 C#4 .55|10 2.80 E3 1.1
12 3.70 D3 .4|12 4.20 A3 .4|12 4.69 B3 1.7|13 3.06 C#4 .4|13 3.50 B3 .5|13 4.08 B3 .55|13 4.70 A3 .3|14 1.02 B3 1.0|14 2.07 C#4 .55|14 3.04 F#3 .6|14 3.69 A3 1.35
15 1.18 A4 1.5|15 2.78 A3 .5|15 3.32 B3 .6|15 4.00 C#4 .5|15 4.76 A3 .3|16 1.14 B3 .95|16 2.15 C#4 .5|16 2.80 E3 1.1'''
MEL=[(int(a)*4-4+float(b)-1,float(d),pn(n)) for a,b,n,d in (x.split() for x in MEL.replace('\n','|').split('|'))]
def melody(sec,oct,hand,lo=0,hi=99,dyn=1,octv=False):
    st=by[sec]['st'];out=[]
    for a,d,p in MEL:
        if not lo<=a/4<hi and not(lo==0 and a<0):continue
        f=a%1;a=a-f+(.62+(f-.70)*.5 if .6<f<.88 else f);b=st+a;pp=p+oct
        r,_,q=chordat(b+.35 if b>=st else st);sc=[(r+i)%12 for i in Q[q][1]]
        if pp%12 not in sc and pp%12==1 and 0 in sc:pp-=1      # C# becomes C natural over the borrowed chords
        v=(54+34*inten(max(b,st))+(6 if d>.8 else 0)+(4 if p>=69 else 0)+R.gauss(0,3))*dyn
        t=tick(b,dR(4));P.append([t,tick(b+d*1.04),pp,cl(v),hand]);out.append((b,d,pp))
        if octv and d>.45:P.append([t+R.randint(2,14),tick(b+d),pp+12,cl(v-9),hand]);out.append((b,d,pp+12))
    return out
# ---------- voicings with voice leading
def voic(c,prev,lo,hi,n=3,top=127):
    r,_,q=c;pcs=[(r+i)%12 for i in Q[q][0]];cand=[p for p in range(lo,hi+1) if p%12 in pcs];best=None;need={pcs[0],pcs[1]}
    for v in itertools.combinations(cand,n):
        if v[-1]>=top or v[-1]-v[0]>14 or len({x%12 for x in v})<n:continue
        g=[y-x for x,y in zip(v,v[1:])]
        if any(x==13 for x in (y-z for y in v for z in v)) or (v[0]<53 and g[0]<3) or g.count(1)>1:continue
        k=sum(abs(a-b) for a,b in zip(v,prev)) if prev else abs(np.mean(v)-(lo+hi)/2)*2
        k+=(6 if any(y-x==1 and x<58 for x,y in zip(v,v[1:])) else 0)+5*len(need-{x%12 for x in v})+.35*abs(np.mean(v)-(lo+hi)/2)+(1.2 if 1 in g else 0)
        if best is None or k<best[0]:best=(k,v)
    return best[1] if best else (voic(c,prev,lo-3,hi,n-1,top) if n>2 else (cand[0],))
def topat(M,a,z):
    x=[p for b,d,p in M if b<z and b+d>a];return min(x) if x else 127
def ped(b0,b1):PED.append((tick(b0,45),127));PED.append((tick(b1,-25),0))
BR=[[(0,0),(.5,2),(1,1),(1.5,2)],[(0,0),(.5,1),(1,2)],[(0,0),(.5,2),(1,1)],[(0,0),(1,2),(1.5,1)],[(0,0),(.5,1),(1,2),(1.5,1)],[(0,0),(.5,1),(1.5,2)]]
def broken(sec,M,k0=0,k1=99,dyn=1,lo=48,hi=65,dens=1):
    s=by[sec];pv=None;last=None
    for k,c in enumerate(s['c']):
        if not k0<=k/2<k1:continue
        b=s['st']+2*k;v=voic(c,pv,lo,hi,3,topat(M,b,b+2));pv=v
        pat=R.choice([x for x in BR if x is not last]);last=pat
        if R.random()>dens:pat=pat[:2]
        for j,(o,i) in enumerate(pat):
            if i<len(v):add(P,b+o,max(.45,2-o),v[i],(40+30*inten(b)+(3 if o==0 else 0)+R.gauss(0,3))*dyn,dL,'L')
        ped(b,b+2)
def comp(sec,M,style,lo=50,hi=66,dyn=1):
    s=by[sec];pv=None;n=len(s['c'])//2
    G={'sparse':[[(1.5,.5)],[(0,1.4)],[(2.5,1.3)],[(.5,.4),(2.5,1)],[(3.5,.9)],[]],'mid':[[(0,1),(1.5,.4)],[(1,.4),(2.5,1.2)],[(.5,1.2),(3,.4)],[(1.5,.5),(3.5,.9)],[(0,.4),(2.5,.4)],[(.5,.3),(2,1.3)]]}[style];last=None
    for bar in range(n):
        b=s['st']+4*bar;o=[]
        for g in G:
            if g is last:continue
            busy=sum(sum(1 for x,d,p in M if abs(x-(b+q))<.3) for q,_ in g);o.append((busy+R.random()*1.6,g))
        last=min(o,key=lambda z:z[0])[1]
        for q,d in last:
            c=chordat(b+q+(.5 if q%2==1.5 and b+q+.5<END else 0));v=voic(c,pv,lo,hi,3 if style=='sparse' else R.choice([3,3,4]),topat(M,b+q,b+q+d));pv=v if len(v)==3 else v[:3];roll=0
            for p in v:add(P,b+q,d,p,(42+34*inten(b)+R.gauss(0,3)+(2 if p==v[-1] else 0))*dyn,dL,'L',roll);roll+=R.uniform(1,5)
def running(sec,M,k0,k1):              # independent left-hand line for the peak chorus
    s=by[sec];pv=None
    for k,c in enumerate(s['c']):
        if not k0<=k/2<k1:continue
        b=s['st']+2*k;v=voic(c,pv,47,64,4,topat(M,b,b+2));pv=v[:3];n=len(v);seq=R.choice([[0,2,1,3],[0,1,3,2],[0,3,2,1],[1,0,2,3]])
        for j,i in enumerate(seq):
            if R.random()<.9:add(P,b+j*.5,.55 if j<3 else .5,v[min(i,n-1)],48+34*inten(b)+(5 if (k*4+j)%3==0 else 0)+R.gauss(0,3),dL,'L')
def ostinato(sec,b0,n,M,dyn=1):         # 3+3+2 figure on an A pedal
    s=by[sec];pv=None
    for bar in range(n):
        b=s['st']+4*(b0+bar);c=chordat(b);v=voic(c,pv,52,66,3,topat(M,b,b+4));pv=v;low=45 if c[1]==9 else 40
        fig=[(0,low),(.5,low+7),(1,v[0]),(1.5,low+(12 if v[0]>low+13 else 7)),(2,v[1]),(2.5,v[0]),(3,low+7),(3.5,v[min(2,len(v)-1)])]
        if chordat(b+2)!=c:
            w=voic(chordat(b+2),v,52,66,3,topat(M,b+2,b+4));fig[4:]=[(2,w[1]),(2.5,w[0]),(3,low+12),(3.5,w[-1])];pv=w
        elif v[1]-low>19:fig[4]=(2,v[0]);fig[5]=(2.5,low+7);fig[6]=(3,v[0]);fig[7]=(3.5,v[1])
        for o,p in fig:
            if o and R.random()<.06:continue
            add(P,b+o,min(1.0,2-o) if o<2 else 1.0 if o<3 else .6,p,(38+30*inten(b)+(8 if o in(0,1.5,3) else 0)+R.gauss(0,2.5))*dyn,dL,'L')
        ped(b,b+4)
def line(sec,txt,off=0,dyn=1,hand='R',sing=False,dbl=()):
    s=by[sec];out=[]
    for q,l in enumerate(txt.strip().split('\n')):out+=parse(l,s['st']+4*off+q*16,4)
    for i,(b,d,p) in enumerate(out):
        gap=i==0 or b-(out[i-1][0]+out[i-1][1])>.4;end=i==len(out)-1 or out[i+1][0]-(b+d)>.4;pk=i>0 and i<len(out)-1 and p>out[i-1][2] and p>out[i+1][2]
        v=(55 if sec.startswith('Piano solo') else 51)+38*inten(b)+(p-72)*.45+(5 if pk else 0)+(4 if abs(b%1-.5)<.01 else 0)-(5 if gap and d<=.5 else 0)-(6 if end and d<=.5 else 0)+(6 if d>=1 else 0)+R.gauss(0,3.2)
        if d<=.34:v-=3
        ln=d*(1.03 if d<1 else .95)
        if end and d<=.5:ln=d*R.choice([.55,.9])
        add(P,b,ln,p,v*dyn,dR,hand,5 if not sing else 2)
        if (b-s['st'])//4 in dbl and d>=1:add(P,b,ln,p-12,v*dyn-8,dR,hand,7);
    LOG.extend((sec,b,d,p) for b,d,p in out);return out
# ================= PIANO
I=line('Intro','''r E5:1 C#5 B4:2|r F#5:1 D5 B4:1 A4:1|r E5:1 C5 B4:2|r F5:1 D5 B4:1 A4:1
C#5:1.5 E5 A5:2|B5 A5:1 F#5 D5:2|C6 B5:1 G5 E5:2|F#5:1 C#5:1 r:2''',sing=True);ostinato('Intro',0,8,I)
m1=melody('Head 1',12,'R');broken('Head 1',m1)
for b,d,p in m1:                       # supporting tones under the long notes
    if d>=.9 and p<81 and R.random()<.7:
        r,_,q=chordat(b+.45);x=[k for k in range(p-9,p-2) if k%12 in [(r+i)%12 for i in Q[q][0]]]
        if x:P.append([tick(b,16),tick(b+d),x[-1 if R.random()<.5 else 0],cl(42+20*inten(b)),'R'])
it=line('Interlude','r C#5 E5:1 B4:2|r C#5 F#5:1 E5 C#5 A4:1|r D5 F#5:1 C#5:2|B4:1 A4 F#4 G#4:1 r:1',sing=True);ostinato('Interlude',0,4,it)
ct=line('Head 2','''r:1 G#5:1 E5:2|F#5:2 D5:1 C#5:1|D5:1 F#5:1 E5:2|D5:2 r F#5 B5:1
G5:2 F5:1 E5:1|D5:1 G5:1 F#5:2|E5:2 G#5:1 E5:1|D5:1 G5:1 F#5:1 D5:1''',dyn=.84,sing=True)
m2=melody('Head 2',0,'L',0,8,1.04);m3=melody('Head 2',12,'R',8,16,1.05,octv=True)
s=by['Head 2'];pv=None                  # right hand: inner notes hanging below the countermelody
for k in range(16):
    b=s['st']+2*k;tp=topat(ct,b,b+2);lo=max([p for x,d,p in m2 if x<b+2 and x+d>b]+[60]);v=voic(s['c'][k],pv,max(62,lo+2),76,2,min(tp,84) if tp<127 else 76);pv=v
    for i,p in enumerate(v):
        if p>lo and p<tp and tp-p<=14:add(P,b+R.choice([0,.5,1]),1.2,p,38+24*inten(b)+R.gauss(0,3),dR,'R')
    ped(b,b+2)
broken('Head 2',m3,8,16)
C1=line('Piano solo1','''r:1 r E4 A4 B4 C#5 E5|B4:1.5 A4 F#4:1 r:1|r F#4 A4 C#5 E5 D5 C#5 A4|B4:1 r D5 F#5 E5 C#5 B4
A4:1.5 G#4 A4 C#5 B4 F#4|G#4 B4 E5 G#5 F#5 D#5 C#5 A4|G#4:1 r:1 r E4 A4 C#5|E5t F#5t E5t C#5 A4 F#4 A4 D5 C#5
A4 C#5 D#5 F#5 E5:1 C#5 A4|B4 C#5 D5 F#5 E5 D5 C5 Bb4|A4:1.5 r r:1 r E5|F#5 D5 B4 G4 A#4 D5 C#5 G4
F#4:1 A4 C#5 E5:1 C#5 B4|A4 F#4 A4 C#5 D5:1 r:1|E5t C#5t A4t G#4 B4 A4:1 r:1|r F#4 B4 D5 F5 E5 D5 B4''');comp('Piano solo1',C1,'sparse')
C2=line('Piano solo2','''C#5 E5 G#5 B5 A5 F#5 E5 C#5|D5 F#5 A5 C#6 B5 A5 F#5 D5|E5 C#5 A4 F#4 G#4 A4 B4 C#5|D5:1.5 C#5 D5t E5t F#5t A5:1
G#5 F#5 E5 C#5 B4 A4 F#4 E4|G#4 C#5 E5 B4 D#5t F#5t A5t C#6 A5|B5:1 A5 G#5 E5 C#5 A4 G#4|A4 B4 C#5 E5 F#5 A5 C#6 E6
D#6 C#6 A5 F#5 E5 C#5 B4 A4|B4 D5 F#5 A5 G#5 E5 D5 Bb4|C#5 r r:1 C#6:.25 B5:.25 A5:.25 G#5:.25 E5 C#5|B4t D5t F#5t A5 C#6 A#5 G5 E5 D5
C#5 E5 F#5 A5 G#5 E5 C#5 B4|A4 C#5 F#5 A5 E5:1 F#5 C#5|B5t A5t E5t C#5t B4t A4t G#4 A4 B4 C#5|D5 F#5 A5 B5 G#5 F5 D5 B4''');comp('Piano solo2',C2,'mid')
C3=line('Piano solo3','''C#6 A5 G#5 E5 C#5 A4 G#4 B4|A4 C#5 F#5 A5 B5 D6 C#6 A5|F#5 D5 B4 A4 C#5 E5 G#5 A5|B5:1.5 F#5 E5 A5 D6 B5
C6 B5 G5 E5 F5 D5 B4 A4|G4 B4 D5 F#5 G5 E5 C#5 B4|A4t C#5t E5t F#5t A5t C#6t E6 B5 G#5 E5|F#5 D5 B4 G4 A4 D5 F#5 A5
F6 D6 C6 A5 E5 C#5 B4 C#5|D5 F#5 A5 C#6 B5 G#5 F5 D5|E6:1 C#6:1 C6:1 A5:1|B5:1 F#5:1 A#5:1 D5 C#5
C#5t E5t A5t C#6t A5t E5t B4t E5t G#5t B5t G#5t E5t|A4t C#5t F#5t A5t F#5t C#5t B4t D5t F#5t A5t F#5t D5t|C#6:1 B5 A5 C6:1 B5 A5|F#5:1 C#5 B4 G#4 F4 E4:1''',dbl=(10,11,14))
running('Piano solo3',C3,0,10);comp_s=by['Piano solo3']
pv=None
for k in range(20,32):                   # two-handed block chords under the climax
    b=comp_s['st']+2*k;v=voic(comp_s['c'][k],pv,47,63,4,topat(C3,b,b+1));pv=v[:3];bar=k//2
    for q in ((0,1) if bar in(10,11,14) else (0,)):
        for i,p in enumerate(v):add(P,b+q,.9 if bar in(10,11,14) else 1.6,p,(50+34*inten(b)+R.gauss(0,3))*(1 if bar<15 else .75),dL,'L',i*2.5)
    ped(b,b+2)
BS=line.__wrapped__ if hasattr(line,'__wrapped__') else None
comp('Bass solo',[],'sparse',57,71,.86)
o1=melody('Head out',12,'R',0,16,.97);broken('Head out',o1,0,8,.92,45,63,.75);broken('Head out',o1,8,16)
OV=line('Outro vamp','''r:1 C#5 E5 B4:2|r:1 B4 D5 A4:2|r:1 C5 E5 B4:2|r:1 A4 D5 F5:1 E5:1
C#5 B4 E5 C#5 B4 A4 E5:1|D5 B4 F#5 D5 B4 A4 F#5:1|E5 B4 G5 E5 B4 A4 G5:1|F5 D5 A5 F5 D5 B4 A5:1
B5 A5 E5 C#5 B5 A5 E5 C#5|C#6 B5 F#5 D5 C#6 B5 F#5 D5|B5 G5 E5 C5 B5 G5 E5 C5|A5 F5 D5 B4 A5:1 F5:1
E5:2 r C#5 B4:1|D5:2 r B4 A4:1|C5:2 r B4 A4:1|F4:2 E4:2''');ostinato('Outro vamp',0,16,OV)
e=by['Ending']['st']
for b,d,ns,v in ((e,4,'A2 E3 B3 C#4|F#4 B4 E5',44),(e+4,4,'A1 E2 C#3|B3 E4 F#4 C#5',36)):
    L,Rr=ns.split('|');j=0
    for h,x in(('L',L),('R',Rr)):
        for n in x.split():P.append([tick(b,j*38),tick(b+d,0),pn(n),cl(v+R.gauss(0,2)+(6 if n in('E5','C#5') else 0)),h]);j+=1
    PED+= [(tick(b,60),127),(tick(b+d,-20),0)]
# ================= BASS (upright)
def near(pc,ref,lo=28,hi=50):
    c=[p for p in range(lo,hi+1) if p%12==pc];return min(c,key=lambda p:abs(p-ref)+.12*abs(p-37))
def nb(b,d,p,v,ex=0):add(B,b,d,p,v-7,dB,'',ex)
def two(sec,k0=0):
    s=by[sec];ref=33
    for k,c in enumerate(s['c']):
        if k/2<k0:continue
        b=s['st']+2*k;p=near(c[1],ref);nx=near(chordat(b+2)[1],p);same=k%2 and s['c'][k-1][1]==c[1]
        if same:
            f=(c[0]+(6 if c[2]=='o7' else 7))%12;p=near(f if c[0]==c[1] else c[1],ref)
        v=60+26*inten(b)+R.gauss(0,3);r=R.random()
        if r<.34:
            nb(b,1.55,p,v);a=nx+R.choice([-1,1,-2,2]);sc=[(c[0]+i)%12 for i in Q[c[2]][1]]
            if a%12 not in sc and abs(a-nx)==2:a=nx-1 if a<nx else nx+1
            if a>=28:nb(b+5/3,.32,a,v-12)
        elif r<.42 and k%2:nb(b,.9,p,v);nb(b+1,.9,p+12 if p<38 else p,v-8)
        else:nb(b,1.88,p,v)
        ref=nx
def walk(sec):
    s=by[sec];ref=40;pt=None
    for k,c in enumerate(s['c']):
        b=s['st']+2*k;hi=52 if inten(b)>.7 else 48;p=near(c[1],ref,28,hi)
        if p==pt:
            alt=[x for x in range(28,hi+1) if x%12 in((c[0]+7)%12,(c[0]+Q[c[2]][0][0])%12) and x!=pt and c[2]!='o7'] or [x for x in range(28,hi+1) if x%12==(c[0]+3)%12]
            p=min(alt,key=lambda x:abs(x-ref))
        nr=near(chordat(b+2)[1],p,28,hi);sc=[(c[0]+i)%12 for i in Q[c[2]][1]];o=[]
        for a in range(max(28,p-9),min(hi+2,p+9)+1):
            if a in(p,nr):continue
            w=abs(a-nr)*.8+.25*abs(a-p)+R.random()*2.2
            if abs(a-nr)>2:w+=(1.2 if a%12 in [(c[0]+i)%12 for i in Q[c[2]][0]]+[c[0]] else 5)
            elif a%12 not in sc and abs(a-nr)!=1:w+=5
            o.append((w,a))
        a=min(o)[1];v=66+26*inten(b)+R.gauss(0,3);nb(b,.93,p,v);nb(b+1,.93,a,v+3)
        if R.random()<.16:nb(b+2/3,.26,p,v-24)
        elif R.random()<.10:nb(b+5/3,.26,a,v-24)
        ref=a;pt=a if a==nr else None
def pedalb(sec,k0,n):
    s=by[sec]
    for i in range(n):
        b=s['st']+4*(k0+i);c=chordat(b);r=33 if c[1]==9 else 28;v=58+30*inten(b)+R.gauss(0,3);g=i%4
        F=[[(0,1.4,0),(1.5,1.3,0),(3,.9,12)],[(0,2.4,0),(2.5,1.3,7)],[(0,1.4,0),(1.5,1.3,12),(3,.9,7)],[(0,1.9,0),(2,.9,12),(3,.45,10),(3.5,.45,7)]][g]
        for q,d,x in F:
            p=r+x
            if x in(10,7) and p%12 not in [(c[0]+j)%12 for j in Q[c[2]][1]]:p=r+12
            nb(b+q,d,p,v-(6 if q else 0))
two('Head 1');pedalb('Interlude',0,4);two('Head 2');walk('Piano solo1');walk('Piano solo2');walk('Piano solo3')
bs='''A2:1.5 C#3 E3:1 C#3 B2|D3 C#3 B2 F#2 E2:1 r:1|r F#2 A2 C#3 E3 C#3 A2 G#2|B2:1.5 A2 F#2:1 E2:1
r:1 A2t B2t C#3t E3:1 D3 B2|G#2 B2 C#3 E3 D#3:1 A2:1|r:1 E3 C#3 A2 G#2 F#2:1|E2 A2 C#3 E3 F#3:1 E3 D3
C#3 A2 F#2 D#2 E2:1 r:1|B2t D3t E3t F#3:1 E3 D3 Bb2:1|A2:1 r:1 r C#3 E3 F#3|G3 F#3 D3 B2 A#2 C#3 D3 E3
F#3:1.5 E3 C#3:1 B2 A2|A2 C#3 F#3 A3 F#3:1 D3:1|E3:1 C#3 B2 A2:1 F#2:1|E2:1.5 B2 D3:1 F2 E2'''
st=by['Bass solo']['st']
for q,l in enumerate(bs.split('\n')):
    for b,d,p in parse(l,st+16*q,4):add(B,b,d*(.96 if d<1 else .92),p,80+(p-48)*.5+(5 if d>=1 else 0)+R.gauss(0,4),dB,'',6);LOG.append(('Bass solo',b,d,p))
two('Head out',8);pedalb('Outro vamp',0,16);nb(e,3.8,33,58);nb(e+4,3.8,33,48);nb(e+4,3.8,40,36,30)
# ================= DRUMS (Speakeasy brush kit articulations)
K,SL,SR_,SLAP,HF,SPL,RD,RDI,BELL,CRL,CRR,TL,TM,TH,CIR,SW=36,38,86,40,33,31,51,59,53,49,57,41,45,48,108,108
def dr(b,p,v,ex=0,d=.3):
    f=b-np.floor(b);b=np.floor(b)+.625 if abs(f-2/3)<.02 or abs(f-.5)<.01 else b;t=tick(b,dD(ex));D.append([t,t+int(d*PPQ),p,cl(v*1.08,8,120),''])
def stir(s,k0,k1):
    for bar in range(k0,k1):
        for q in range(4):
            dr(s['st']+4*bar+q,CIR,(46 if q%2==0 else 36)+34*inten(s['st']+4*bar)+R.gauss(0,4),-16+R.gauss(0,4),.95)
            if R.random()<.18:dr(s['st']+4*bar+q+.5,117,24+24*inten(s['st']+4*bar),0,.45)
def brushes(sec,k0=0,k1=None,lvl=1,fill=True):
    s=by[sec];n=s['len']//4;k1=k1 or n;stir(s,k0,k1)
    for bar in range(k0,k1):
        b=s['st']+4*bar;I=inten(b)*lvl;last=fill and bar==k1-1
        for q in(1,3):dr(b+q,HF,44+30*I+R.gauss(0,4));dr(b+q,SR_,42+42*I+R.gauss(0,4),2)
        for q in(0,2):
            if R.random()<.75:dr(b+q,SR_,26+30*I+R.gauss(0,4))
        for q in(1+2/3,3+2/3):
            if R.random()<.72 and not(last and q>3):dr(b+q,SL,24+30*I+R.gauss(0,4))
        if R.random()<.3:dr(b+R.choice([2/3,2+2/3,2+1/3]),SL,20+24*I)
        if R.random()<.7:dr(b,K,22+26*I+R.gauss(0,3))
        if R.random()<.3:dr(b+R.choice([2,2+2/3,3+2/3]),K,24+26*I)
        if last:
            for j,p in enumerate(R.choice([[SL,SR_,SL,SR_],[SR_,SL,TH,TL],[SL,SR_,TM,SR_]])):dr(b+3+(j-1)/3,p,36+38*I+4*j)
def ride(sec,lvl=1,busy=.3,crash=()):
    s=by[sec]
    for bar in range(s['len']//4):
        b=s['st']+4*bar;I=inten(b)*lvl;v=40+42*I;sk=R.choice([(1+2/3,3+2/3),(1+2/3,3+2/3),(3+2/3,),(1+2/3,),(2/3,3+2/3),(1+2/3,2+2/3)])
        if bar in crash:dr(b,R.choice([CRL,CRR]),44+40*I);dr(b,K,46+40*I)
        for q in range(4):
            if not(q==0 and bar in crash):dr(b+q,RD if R.random()<.8 else RDI,v+(6 if q%2 else 0)+R.gauss(0,3.5))
        for q in sk:dr(b+q,RD,v-13+R.gauss(0,4))
        for q in(1,3):dr(b+q,HF,46+28*I+R.gauss(0,3))
        for q in range(4):
            if R.random()<.5:dr(b+q,K,18+18*I+R.gauss(0,2))
        for q in(2/3,1+1/3,1+2/3,2,2+2/3,3+1/3,3+2/3):
            x=R.random()
            if x<busy*.55:dr(b+q,R.choice([SL,SL,SR_]),24+44*I*R.uniform(.5,1))
            elif x<busy*.8:dr(b+q,K,30+42*I*R.uniform(.6,1))
        if R.random()<.35:dr(b+R.choice([0,2]),SW,32+34*I,-8,.9)
        if bar%8==7 or bar==s['len']//4-1:
            t=[SL,SR_,TH,SL,TM,TL] if I>.6 else [SL,SR_,SL,TH]
            for j,p in enumerate(t):dr(b+4-(len(t)-j)/3,p,34+48*I+2*j+R.gauss(0,3))
dr(by['Head 1']['st']-1,HF,40);dr(by['Head 1']['st']-1/3,SL,34);dr(by['Head 1']['st']-2,CIR,40,-12,1.9)
dr(by['Intro']['st']+16,CRL,20);brushes('Head 1');brushes('Interlude',lvl=.95);brushes('Head 2',lvl=1.05)
ride('Piano solo1',.9,.2,(0,));ride('Piano solo2',1,.36,(0,8));ride('Piano solo3',1,.52,(0,4,8,10,12))
s=by['Bass solo'];stir(s,0,16)
for bar in range(16):
    b=s['st']+4*bar
    for q in(1,3):dr(b+q,HF,42+R.gauss(0,3))
    if bar%4==3:dr(b+3+2/3,SL,26)
    if R.random()<.35:dr(b+R.choice([1+2/3,2+2/3]),SL,24)
h=by['Head out'];dr(h['st']+30,CIR,34,-12,1.9);dr(h['st']+31,HF,38);brushes('Head out',8,16,.95,False)
s=by['Outro vamp']
for bar in range(16):
    b=s['st']+4*bar;I=inten(b)
    if bar%4==0:dr(b,CRL if bar%8 else CRR,30+48*I)
    for q in(1,3):dr(b+q,HF,42+26*I+R.gauss(0,3))
    for q in(0,1.5,3):dr(b+q,K,28+44*I+R.gauss(0,3))
    for q in(0,.5,1,1.5,2,2.5,3,3.5):
        if R.random()<.9:dr(b+q,RD if bar>=4 else SR_,30+38*I+(9 if q in(0,1.5,3) else 0)+R.gauss(0,3))
    if I>.55:
        for q,p in((1.5,TM),(2.5,TL),(3.5,TH)):
            if R.random()<.8:dr(b+q,p,34+44*I+R.gauss(0,4))
        dr(b+2,SR_,40+44*I)
    if bar<4 or bar>=12:
        for q in range(4):dr(b+q,CIR,(44 if q%2==0 else 34)+24*I+R.gauss(0,3),-16,.95)
dr(e,CRL,26);dr(e,K,30);dr(e+4,CRR,20);dr(e+4,CIR,30,0,3)
# ================= clean-up + write
def clean(T):
    T.sort();o=[];last={}
    for n in T:
        q=last.get(n[2])
        if q is not None:
            if n[0]-q[0]<70:
                if n[3]>q[3]:q[3]=n[3]
                q[1]=max(q[1],n[1]);continue
            if q[1]>=n[0]:q[1]=n[0]-12
        if n[1]<=n[0]:n[1]=n[0]+80
        o.append(n);last[n[2]]=n
    return o
def mono(T):
    for a,b_ in zip(T,T[1:]):
        if a[1]>b_[0] and b_[0]-a[0]>90:a[1]=b_[0]-6
    return T
P=clean(P);B=mono(clean(B));D=clean(D)
def write(out,preview=False):
    m=mido.MidiFile(type=1,ticks_per_beat=PPQ);c=mido.MidiTrack();m.tracks.append(c);ev=[(0,mido.MetaMessage('track_name',name='The Vigilante - Trio')),(0,mido.MetaMessage('time_signature',numerator=4,denominator=4)),(0,mido.MetaMessage('key_signature',key='A'))]
    ev+=[(k*PPQ,mido.MetaMessage('set_tempo',tempo=int(6e7/bpm[k]))) for k in range(END+1)]+[(s['st']*PPQ,mido.MetaMessage('marker',text=s['n'])) for s in S]
    def put(tr,ev):
        l=0
        for t,x in sorted(ev,key=lambda z:(z[0],0 if z[1].type!='note_on' else 1)):tr.append(x.copy(time=t-l));l=t
    put(c,ev);G={117:40,86:38,40:39,33:44,31:44,59:51,108:40}
    for nm,T,cn,pg in(('Piano',P,0,0),('Upright Bass',B,1,32),('Brush Drums',D,9,40)):
        t=mido.MidiTrack();m.tracks.append(t);ev=[(0,mido.MetaMessage('track_name',name=nm)),(0,mido.Message('program_change',channel=cn,program=pg))]
        for a,z,p,v,_ in T:
            if preview and cn==9:v=int(v*.6) if p in(108,117) else v;p=G.get(p,p)
            ev+=[(a,mido.Message('note_on',channel=cn,note=p,velocity=v)),(z,mido.Message('note_off',channel=cn,note=p))]
        if cn==0:ev+=[(t_,mido.Message('control_change',channel=0,control=64,value=v)) for t_,v in PED]
        put(t,ev)
    m.save(out);return m
if __name__=='__main__':
    o=sys.argv[1];m=write(o+'/The Vigilante - Trio.mid');write(o+'/preview.mid',True)
    json.dump(dict(P=P,B=B,D=D,LOG=LOG,S=[{k:s[k] for k in('n','st','len','txt')} for s in S]),open(o+'/trio.json','w'))
    print('bars',END//4,'length %.0fs'%m.length,'piano',len(P),'bass',len(B),'drums',len(D))

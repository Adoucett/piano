"""Prototype: exact filter over every place in every tune in every key, no shortlist."""
import sys, time, random, zlib
import numpy as np
sys.path.insert(0,str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from backend.recognition.evidence import MidiEvidence
from backend.recognition.chords import TRANSPOSE_TABLE
SP=((.72,.26,.02),(.5,.42,.08),(.22,.56,.22))
GRID=(.06,.88,.06)
class Net:
    def __init__(s,index):
        sl=[];song=[];bar=[];n1=[];n2=[];w=[];o=0
        for e in index.songs:
            q=[]; b=[]
            for bi,cs in enumerate(e.bar_chords):
                k=max(2,len(cs))
                if len(cs)==1: cs=cs*2
                elif len(cs)==3: cs=(cs[0],cs[1],cs[2]) 
                q+=cs; b+=[bi]*len(cs)
            n=len(q); intro=b.index(e.intro_bar)
            p=np.arange(n)+1; p[-1]=intro; r=p[p]
            sl+=q;bar+=b;song+=[e.idx]*n;n1+=list(o+p);n2+=list(o+r);w+=[1/n]*n;o+=n
        s.S=o; s.slots=np.array(sl); s.song=np.array(song); s.bar=np.array(bar)
        s.emit_idx=TRANSPOSE_TABLE[:, s.slots].astype(np.int32)
        # predecessors: position-1, position-2 and the wraps
        n1=np.array(n1);n2=np.array(n2);a=np.arange(o)
        s.w1=[(i,n1[i]) for i in a if n1[i]!=i+1]; s.w2=[(i,n2[i]) for i in a if n2[i]!=i+2]
        s.w1=np.array(s.w1);s.w2=np.array(s.w2)
        first=np.r_[True,s.song[1:]!=s.song[:-1]]; s.first=np.flatnonzero(first)
        gid=np.array([e.group_id for e in index.songs]); cnt=np.bincount(gid)
        s.prior=(np.array(w)/cnt[gid[s.song]]/len(cnt)/12).astype(np.float32)
        s.gid=gid; s.n=len(index.songs)
def step(net,A,P):
    """advance the clock one frame: A [speeds,12,S]"""
    out=np.empty_like(A)
    for k in range(len(A)):
        a=A[k]; st,nx,sk=P[k]
        o=a*st; o[:,1:]+=nx*a[:,:-1]; o[:,2:]+=sk*a[:,:-2]
        # undo the leaks over tune borders, add the wraps
        f=net.first[1:]; o[:,f]-=nx*a[:,f-1]+sk*a[:,f-2]; o[:,f+1]-=sk*a[:,f-1]
        np.add.at(o,(slice(None),net.w1[:,1]),nx*a[:,net.w1[:,0]]); np.add.at(o,(slice(None),net.w2[:,1]),sk*a[:,net.w2[:,0]])
        out[k]=np.maximum(o,0)
    return out
class Rec:
    def __init__(s,net,temper=1.,switch=1e-3,unk=.5,c=(.52,.45)):
        s.net=net;s.e=MidiEvidence();s.t=temper;s.sw=switch;s.u0=unk;s.c=c;s.reset()
    def reset(s):
        s.A=np.repeat(s.net.prior[None,None]*(1-s.u0)/3,12,1).repeat(3,0).astype(np.float32); s.U=s.u0; s.n=0
    def feed(s,t,raw):
        segs,gap=s.e.feed(t,raw)
        if gap: s.reset()
        for g in segs: s.seg(g)
    def seg(s,g):
        n=s.net
        if s.n: s.A=step(n,s.A,(GRID,)*3 if g.from_grid else SP)
        if s.n:
            s.A*=1-s.sw; s.A+=s.sw*(1-s.u0)/3*n.prior; s.U=s.U*(1-s.sw)+s.sw*s.u0
        L=g.log_lik*s.t; top=L.max(); E=np.exp(L-top).astype(np.float32)
        s.A*=E[n.emit_idx]; s.U*=float(np.exp(s.c[0]*top-s.c[1]-top))
        z=s.A.sum()+s.U; s.A/=z; s.U/=z; s.n+=1
    def result(s):
        k=s.A.sum(0); per=np.add.reduceat(k,s.net.first,axis=1)   # 12 x songs
        g=np.zeros((12,s.net.gid.max()+1)); 
        ps=per.sum(0); gp=np.bincount(s.net.gid,ps); i=int(gp.argmax()); m=int(np.where(s.net.gid==i,ps,-1).argmax())
        return i,float(gp[i]),s.U,int(per[:,m].argmax()),gp,m

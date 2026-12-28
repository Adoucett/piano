import trio6 as T
bad=[];tot=0
SC={'7b9':(0,1,3,4,6,7,9,10),'m7b5':(0,1,3,5,6,8,10),'maj9':(0,2,4,6,7,9,11),'7':(0,2,4,5,7,9,10),'9':(0,2,4,7,9,10),'m6':(0,2,3,5,7,9),'m11':(0,2,3,5,7,9,10),'13sus':(0,2,5,7,9,10),'13':(0,2,4,6,7,9,10)}
for k in range(2,226):
    b=2*k;c=T.chordat(b);w=x=0
    for n in T.A:
        a=n[0]/960
        if b-.45<=a<b+1.55:
            d=min(1.2,max(.05,n[1]/960-max(a,b-.45)))*n[3]/90;w+=d;pc=(n[2]-c[0])%12
            x+=d*(pc not in SC[c[2]])*(.3 if d<.18 else 1)
    if w>.4:
        tot+=1
        if x/w>.4:bad.append((b//4+1,b%4+1,c,round(x/w,2)))
print('chord slots with your notes',tot,'poor fits',len(bad),bad)

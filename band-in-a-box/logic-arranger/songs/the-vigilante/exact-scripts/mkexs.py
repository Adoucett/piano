import struct,re,sys
src,dst=sys.argv[1:3];d=open(src,'rb').read();i=0;C=[]
while i+84<=len(d):
    sig,size=struct.unpack_from('<II',d,i);C.append(((sig>>24)&0x0f,bytearray(d[i:i+84+size])));i+=84+size
MAP={'SwS_O_LR':108,'SwS_PM2_LR':109,'SwS_O_RL':110,'SwS_PM2_RL':111};Z=[]
for t,b in C:
    if t!=1:continue
    n=b[20:84].split(b'\0')[0].decode('latin1');k=next((v for a,v in MAP.items() if a+':' in n or n.endswith(a)),None)
    if b[90]==117 and 'SwAH' in n:k=112
    if k is None or b[90] not in(108,117):continue
    b[85]=b[90]=b[91]=k;hi=b[94];b[88]=struct.pack('b',int(round(-16+14*hi/127)))[0]
    struct.pack_into('<i',b,172,-1);struct.pack_into('<i',b,8,len(Z));Z.append((k,n,b))
h=C[0][1];struct.pack_into('<III',h,88,len(Z),0,1);struct.pack_into('<II',h,112,0,0)
out=bytes(h)+b''.join(bytes(z[2]) for z in Z)+b''.join(bytes(b) for t,b in C if t in(3,4,5));open(dst,'wb').write(out)
import collections;print(len(Z),'zones',collections.Counter(z[0] for z in Z),'bytes',len(out))

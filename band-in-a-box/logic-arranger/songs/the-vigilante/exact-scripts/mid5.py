import trio5 as T,mido,sys,json
m=mido.MidiFile(type=1,ticks_per_beat=960);c=mido.MidiTrack();m.tracks.append(c)
def put(tr,ev):
    l=0
    for t,o,x in sorted(ev,key=lambda z:z[:2]):tr.append(x.copy(time=t-l));l=t
M=mido.MetaMessage;X=mido.Message
put(c,[(0,0,M('track_name',name='The Vigilante - Trio with Aaron')),(0,1,M('time_signature',numerator=4,denominator=4)),(0,2,M('key_signature',key='A'))]+[(k*960,3,M('set_tempo',tempo=int(6e7/T.bpm[k]))) for k in range(T.END+1)]+[(s['st']*960,4,M('marker',text=s['n'].split(' -')[0])) for s in T.S])
for i,(nm,N,ch,pg) in enumerate((('Aaron - Piano',T.A,0,0),('Piano Left Hand',T.P,3,0),('Upright Bass',T.B,1,32),('Brush Drums',T.D,9,40),('Brush Swirl',T.SWL,2,0))):
    t=mido.MidiTrack();m.tracks.append(t);ev=[(0,0,M('track_name',name=nm)),(0,1,X('program_change',channel=ch,program=pg))]
    for n in N:ev+=[(int(n[0]),3,X('note_on',channel=ch,note=n[2],velocity=int(n[3]))),(int(n[1]),2,X('note_off',channel=ch,note=n[2]))]
    if i==0:ev+=[(p,2,X('control_change',channel=0,control=64,value=v)) for p,v in T.aaron.PD]
    put(t,ev)
m.save(sys.argv[1]);r=mido.MidiFile(sys.argv[1]);print('midi',[(t.name,sum(x.type=='note_on' for x in t)) for t in r.tracks],'%.0fs'%r.length)

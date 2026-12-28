"""Read notes, pedal, tempo and region positions straight from a Logic Pro .logicx, and write new notes into a COPY of it.
The format is undocumented (worked out on Logic 12.2), so write() never touches the source and re-reads what it wrote."""
import os, re, shutil, struct
from dataclasses import dataclass, field
PPQ = 960; ORG = 38400; ARR = 34560          # tick origins used inside parts and on the timeline
u32 = lambda b, o=0: struct.unpack_from('<I', b, o)[0]

@dataclass
class Part:
    name: str; id: tuple; at: int; start: int = 0; transpose: int = 0   # start = tick of the region on the timeline
    notes: list = field(default_factory=list)              # [on, off, pitch, velocity] in timeline ticks
    pedal: list = field(default_factory=list)              # [tick, value]

def data_path(p): return os.path.join(p, 'Alternatives', '000', 'ProjectData')
def _load(p):
    d = open(data_path(p), 'rb').read()
    if d[:4] != b'\x23\x47\xc0\xab' or u32(d, 16) != len(d) - 24: raise ValueError('not a Logic project layout this tool knows: ' + p)
    return d
def _chunks(d):
    k = 24
    while k + 36 <= len(d):
        n = u32(d, k + 28); yield d[k:k+4][::-1].decode('latin1'), (d[k+6], u32(d, k + 10)), k, n; k += 36 + n
    if k != len(d): raise ValueError('project file does not parse to its end')
def _groups(b):                                            # an event plus its continuation rows
    g = []
    for k in range(0, len(b), 16):
        r = b[k:k+16]
        if r[7] & 0x80 and g: g[-1] += r
        else: g.append(r)
    return g
_isnote = lambda x: x[0] & 0xf0 == 0x90 and len(x) >= 32 and x[7] == 0 and x[23] == 0x89 and x[11] > 0

def read(path):
    """-> (parts, tempo) where tempo is [(tick, bpm)]"""
    d = _load(path); parts, names, starts, tempo = [], {}, {}, []
    for tag, i, k, n in _chunks(d):
        b = d[k+36:k+36+n]
        if tag == 'MSeq':
            m = re.search(rb'[ -~]{2,}', b[:120]); names[i] = m.group().decode() if m else '?'
        elif tag == 'EvSq' and n >= 32:
            g = _groups(b); p = Part(names.get(i, '?'), i, k)
            for x in g:
                if _isnote(x): t = u32(x, 4) - ORG; p.notes.append([t, t + u32(x, 28), x[12], x[11]])
                elif x[0] & 0xf0 == 0xb0 and x[12] == 64: p.pedal.append([u32(x, 4) - ORG, x[11]])
                elif x[0] == 0x20 and len(x) >= 64: starts.setdefault((i[0], u32(x, 32)), (u32(x, 4) - ARR, struct.unpack_from('b', x, 53)[0]))   # region: position, part, transpose
            if g[0][0] == 0x60 and len(g[0]) >= 32 and not tempo:
                tempo = [(u32(x, 4) - ORG, u32(x, 16) / 1e4) for x in g if x[0] == 0x60 and len(x) >= 32 and u32(x, 4) >= ORG and 20 < u32(x, 16) / 1e4 < 400]
            if p.notes: parts.append(p)
    for p in parts:
        if p.id not in starts: raise ValueError('no timeline position found for part ' + p.name)
        p.start, p.transpose = starts[p.id]
        for n in p.notes: n[0] += p.start; n[1] += p.start
        for c in p.pedal: c[0] += p.start
        p.notes.sort(); p.pedal.sort()
    return parts, tempo or [(0, 120.0)]

def find(parts, name):
    m = [p for p in parts if p.name.lower() == name.lower()] or [p for p in parts if name.lower() in p.name.lower()]
    if len(m) != 1: raise SystemExit(f'"{name}" matches {len(m)} parts; choose one of: ' + ', '.join(p.name for p in parts))
    return m[0]

def _note(t, p, v, dur): return bytes([0x90,0,0,0]) + struct.pack('<I', t) + bytes([0,0,0,v,p,0,0,1, 0x40,0,0,0,0,0,0,0x89,0,0,0,0]) + struct.pack('<I', dur)
def write(src, dst, new, keep_pedal=()):
    """new = {part name: notes}. Those parts get these notes; their old pedal goes too, except for names in keep_pedal. Sounds, effects and mix stay."""
    if os.path.exists(dst): raise SystemExit('will not overwrite ' + dst)
    d = _load(src); parts, _ = read(src); jobs = {}
    for k, notes in new.items():
        p = find(parts, k); jobs[p.at] = (p, notes)
    keep = {find(parts, k).name for k in keep_pedal}
    out, last = b'', 0
    for a in sorted(jobs):
        p, notes = jobs[a]; n = u32(d, a + 28); g = _groups(d[a+36:a+36+n]); old = [x for x in g if _isnote(x)]; ch = old[0][0]
        if g[-1][0] != 0xf1: raise ValueError('unexpected end of part ' + p.name)
        ev = [(u32(x, 4), 0, x) for x in g[:-1] if not _isnote(x) and (p.name in keep or x[0] & 0xf0 == 0xc0)]
        for on, off, pit, vel, *_ in notes:
            t = int(on) - p.start
            if t < 0 or off <= on or not 0 < pit < 128 or not 0 < vel < 128: raise ValueError(f'bad note in {p.name}: {(on, off, pit, vel)}')
            ev.append((t + ORG, 1, bytes([ch]) + _note(t + ORG, int(pit), int(vel), int(off) - int(on))[1:]))
        ev.sort(key=lambda e: e[:2]); body = b''.join(e[2] for e in ev) + g[-1]; h = bytearray(d[a:a+36]); struct.pack_into('<I', h, 28, len(body)); out += d[last:a] + bytes(h) + body; last = a + 36 + n
    out = bytearray(out + d[last:]); struct.pack_into('<I', out, 16, len(out) - 24)
    shutil.copytree(src, dst, copy_function=shutil.copy2)
    with open(data_path(dst), 'wb') as f: f.write(out)
    got, _ = read(dst)                                      # prove it: every note back exactly
    for k, notes in new.items():
        if find(got, k).notes != sorted([int(a), int(b), int(p), int(v)] for a, b, p, v, *_ in notes): raise RuntimeError('verification failed for ' + k)
    return dst

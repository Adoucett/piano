"""Deep edit of a human take: reviewed note fixes from a text file, then timing pulled toward the player's OWN groove.
What stays: swing, lean of each part of the beat, slow push/pull through a phrase, slides, rolls, dynamics. What shrinks: random scatter."""
import re
import numpy as np
from . import harmony as H, take as K
PPQ = 960; BAR = 3840
def pitch(s): m = re.match(r'([A-G][#b]?)(-?\d)$', s); return H.pc(m[1]) + 12 * (int(m[2]) + 1)
def tick(s): b, q = s.split('.', 1); return int(round((int(b) - 1) * BAR + (float(q) - 1) * PPQ))
def apply_edits(notes, path, clock):
    N = [list(n[:4]) for n in sorted(notes)]; log = {}; marks = {}
    def get(at, p):
        c = [n for n in N if n[2] == pitch(p) and abs(n[0] - tick(at)) < 200]
        if not c: raise SystemExit(f'edits: no {p} near {at}')
        return min(c, key=lambda n: abs(n[0] - tick(at)))
    for ln in open(path):
        w = ln.split('#  ')[0].split()
        if not w or w[0] == '#': continue
        k = w[0]; log[k] = log.get(k, 0) + 1
        if k == 'drop': N.remove(get(w[1], w[2]))
        elif k == 'vel':
            n = get(w[1], w[2]); n[3] = int(w[3])
            if len(w) > 4: t = tick(w[4][1:]); d = t - n[0]; n[0] = t; n[1] = max(n[1] + d, t + 240)
        elif k == 'pitch': get(w[1], w[2])[2] = pitch(w[3])
        elif k == 'len': n = get(w[1], w[2]); n[1] = n[0] + int(float(w[3]) * PPQ)
        elif k == 'add':
            t = tick(w[1]); near = min(N, key=lambda n: abs(n[0] - t)); N.append([near[0], near[0] + int(float(w[4]) * PPQ), pitch(w[2]), int(w[3])])
        elif k == 'fall':
            ns = [get(w[1], p) for p in w[2:]]; t = min(n[0] for n in ns); v = max(60, int(np.mean(sorted(n[3] for n in ns)[1:])))
            for i, n in enumerate(ns): n[0] = t + int(clock.ticks(t, 30) * i); n[1] = n[0] + int(clock.ticks(t, 52)); n[3] = v - 4 + 2 * i
            marks[t] = ns
        else: raise SystemExit('edits: unknown line ' + ln)
    return sorted(N), log, [id(n) for ns in marks.values() for n in ns]
def gestures(N, falls=()):
    """attack groups, with quick slides (under ~85 ms) and falls tied to the note they lead into -> [[group, ...], ...]"""
    G = K.attacks(N, 75); J = []
    for g in G:
        q = J[-1][-1] if J else None
        lead = q is not None and g[0][0] - q[0][0] < 270 and (any(id(n) in falls for n in q) or g[0][0] - q[0][0] < 195 and any(m[2] - n[2] == 1 for n in q for m in g))
        if lead: J[-1].append(g)
        else: J.append([g])
    return J
def tighten(N, clock, free_from=None, scatter=.3, drift=.7, falls=(), chord_ms=12, even=.65):
    """scatter: share of random lateness/earliness kept; drift: share of slow phrase-level push/pull kept; even: how far uneven spacing inside a fast run is smoothed.
    A fast run that floats across the beat is moved as one gesture and never snapped note by note."""
    J = gestures(N, falls); own = K.swing(N); ev = []; free = lambda t: free_from is not None and t >= free_from
    for j in J:
        best = None
        for gi, g in enumerate(j):                           # the note of a slide that sits nearest the beat is the one he was aiming with
            t = float(np.median([n[0] for n in g])); sw = .5 * own + .5 * K.swing(N, t - 4 * BAR, t + 4 * BAR, own); f = (t / PPQ) % 1; s = min((0, sw, 1), key=lambda x: abs(f - x)); k = abs(f - s) - .01 * gi
            if best is None or k < best[0]: best = (k, t, f, s)
            if any(id(n) in falls for n in j[0]): break
        _, t, f, s = best; ev.append(dict(j=j, t=t, grid=t + (s - f) * PPQ, d=(f - s) * PPQ, ok=abs(f - s) < .14 and not free(t), slot=int(s not in (0, 1)), run=False))
    i = 0; runs = []
    while i < len(ev) - 1:                                   # find runs that float
        k = i
        while k + 1 < len(ev) and 150 < ev[k+1]['t'] - ev[k]['t'] < 540 and len(ev[k+1]['j'][0]) < 3: k += 1
        while k - i >= 4:                                    # trim ends that already sit on the beat grid
            if abs(ev[i]['d']) < 60 and abs(ev[i+1]['d']) < 60 and ev[i+1]['t'] - ev[i]['t'] > 330: i += 1
            elif abs(ev[k]['d']) < 60 and abs(ev[k-1]['d']) < 60 and ev[k]['t'] - ev[k-1]['t'] > 330: k -= 1
            else: break
        if k - i >= 4 and np.mean([abs(e['d']) > 75 for e in ev[i:k+1]]) >= .3 and not free(ev[k]['t']):
            runs.append((i, k))
            for e in ev[i+1:k]: e['run'] = True
        i = max(k, i + 1)
    A = [e for e in ev if e['ok'] and not e['run']]; T = np.array([e['t'] for e in A]); D = np.array([e['d'] for e in A]); SL = np.array([e['slot'] for e in A])
    lean = {k: float(np.median(D[SL == k])) for k in (0, 1)}; R = D - np.array([lean[k] for k in SL])
    for e, r in zip(A, R):
        w = np.exp(-((T - e['t']) / (2.5 * PPQ)) ** 2 / 2); slow = float((w * R).sum() / w.sum()); lim = clock.ticks(e['t'], 16)
        e['new'] = e['grid'] + lean[e['slot']] + np.clip(drift * slow, -lim, lim) + scatter * (r - slow)
    shift = lambda t: float(np.interp(t, T, [e['new'] - e['t'] for e in A]))
    for e in ev:
        if 'new' not in e: e['new'] = e['t'] + (0 if free(e['t']) else shift(e['t']) * .5)
    for a, k in runs:
        x = np.diff([e['t'] for e in ev[a:k+1]]); y = np.log(x)
        for _ in range(2): z = np.pad(y, 1, 'edge'); y = .25 * z[:-2] + .5 * z[1:-1] + .25 * z[2:]
        g = np.exp((1 - even) * np.log(x) + even * y); g *= (ev[k]['new'] - ev[a]['new']) / g.sum()
        for e, q in zip(ev[a+1:k], ev[a]['new'] + np.cumsum(g)): e['new'] = q
    moved = []
    for e in ev:
        sh = int(round(e['new'] - e['t'])); moved.append(abs(clock.ms(e['t'], sh)))
        for g in e['j']:
            for n in g: n[0] = max(0, n[0] + sh); n[1] += sh
            if len(g) >= 2 and not any(id(n) in falls for n in g):      # a chord speaks together, in the player's own finger order
                p = sorted(n[2] for n in g); slide = len(g) == 2 and p[1] - p[0] == 1; t0 = min(n[0] for n in g); sp = clock.ms(t0, max(n[0] for n in g) - t0); lim = 40 if slide else chord_ms
                if sp > lim and not free(t0):
                    mid = np.median([n[0] for n in g])
                    for n in g: d = n[1] - n[0]; n[0] = int(mid + (n[0] - mid) * lim / sp); n[1] = n[0] + d
    f = lambda v: float(np.std([clock.ms(1e5, x) for x in v])); rough = lambda key: float(np.mean([np.std(np.diff(np.diff([e[key] for e in ev[a:k+1]]))) for a, k in runs])) * 60000 / 960 / 141 if runs else 0
    return sorted(N), dict(swing=round(own, 3), lean_ms={('beat', 'upbeat')[k]: round(clock.ms(1e5, v), 1) for k, v in lean.items()}, spread_before=round(f(R), 1), spread_after=round(f([e['new'] - e['grid'] - lean[e['slot']] for e in A]), 1), median_move=round(float(np.median(moved)), 1), biggest_move=round(max(moved), 1), runs=[(round(ev[a]['t'] / BAR + 1, 2), round(ev[k]['t'] / BAR + 1, 2), k - a + 1) for a, k in runs], run_unevenness_ms=(round(rough('t'), 1), round(rough('new'), 1)))
def touch(N, clock):
    """even out only the notes that jump out of the line; stop held notes smearing into their neighbour; give clipped notes a body"""
    G = K.attacks(N, 75); top = np.array([max(n[3] for n in g) for g in G], float); t = np.array([g[0][0] for g in G]); log = dict(level=0, smear=0, clipped=0, balance=0)
    for i, g in enumerate(G):
        m = np.median(top[(abs(t - t[i]) < 3 * PPQ)]); x = top[i] - m
        if abs(x) > 26:
            d = -np.sign(x) * (abs(x) - 26) * .5; log['level'] += 1
            for n in g: n[3] = int(np.clip(n[3] + d, 20, 118))
        if len(g) >= 3:                                      # melody note on top speaks, inner notes even
            s = sorted(g, key=lambda n: n[2]); inner = np.median([n[3] for n in s[:-1]])
            for n in s[:-1]: n[3] = int(round(n[3] + .5 * (inner - n[3])))
            if s[-1][3] < inner + 4: s[-1][3] = int(min(118, inner + 4)); log['balance'] += 1
    N = sorted(N)
    for i, n in enumerate(N):
        nxt = [k for k in N[i+1:i+14] if k[0] - n[0] > 60 and k[0] < n[1]]
        for k in nxt:
            if k[2] == n[2]: n[1] = k[0] - 10; break
            if abs(k[2] - n[2]) <= 2 and n[1] - k[0] > clock.ticks(n[0], 30) and n[1] - n[0] < 1.2 * PPQ: n[1] = int(k[0] + clock.ticks(n[0], 18)); log['smear'] += 1; break
        grace = any(0 < k[0] - n[0] < 260 and abs(k[2] - n[2]) <= 2 for k in N[i+1:i+8])
        if not grace and clock.ms(n[0], n[1] - n[0]) < 48: n[1] = int(n[0] + clock.ticks(n[0], 65)); log['clipped'] += 1
    last = {}
    for n in N:
        q = last.get(n[2])
        if q and q[1] >= n[0]: q[1] = max(q[0] + 40, n[0] - 10)
        last[n[2]] = n
    return N, log

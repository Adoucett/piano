"""Build a trio around a lead piano take: a left hand that stays out of its way, bass and brush drums that follow it."""
import itertools, random
import numpy as np
from . import harmony as H, take as K
PPQ = 960; KICK, SNL, SNR, HAT, RIDE, CRASH = 36, 38, 86, 33, 51, 49
class Band:
    def __init__(s, song, lead, clock):
        s.R = random.Random(song.get('seed', 11)); s.song, s.lead, s.ck = song, lead, clock; s.secs = []; bar = song.get('first_bar', 1)
        for x in song['sections']:
            bars = [b.split() for b in x['chords'].split('|')] * x.get('repeat', 1); c = [H.chord(q) for b in bars for q in (b * 2 if len(b) == 1 else b)]
            if len(c) != 2 * len(bars): raise SystemExit(x['name'] + ': write one or two chords per bar')
            s.secs.append(dict(x, at=(bar - 1) * 4, n=len(bars), c=c, sw=x.get('swing') or K.swing(lead, (bar-1)*4*PPQ, (bar-1+len(bars))*4*PPQ, K.swing(lead)))); bar += len(bars)
        s.at = K.attacks(lead); s.on = np.array([g[0][0] / PPQ for g in s.at]); s.v = np.array([max(n[3] for n in g) for g in s.at]); s.acc = K.accents(lead); s.vm = np.median(s.v)
    cl = staticmethod(lambda v, a=8, z=116: int(np.clip(round(v), a, z)))
    def sec(s, b): return next((x for x in s.secs if b < x['at'] + 4 * x['n']), s.secs[-1])
    def ch(s, b): x = s.sec(b); return x['c'][int(np.clip((b - x['at']) // 2, 0, len(x['c']) - 1))]
    def pos(s, b): i = np.floor(b); return i + s.sec(b)['sw'] if abs(b - i - .5) < .01 else b
    def heat(s, b):                                          # band dynamics follow the player's touch
        w = s.v[abs(s.on - b) < 4]; return float(np.clip(.55 + ((w.mean() - s.vm) / 80 if len(w) else -.12) + s.sec(b).get('lift', 0), .25, .95))
    def t(s, b, late=0, sd=1.6): return int(max(0, b * PPQ + s.ck.ticks(b * PPQ, s.R.gauss(late, sd))))
    def shells(s, c, lo=48, hi=65):
        g = [(c[0] + i) % 12 for i in H.Q[c[2]][0]]; P = [p for p in range(lo, hi) if p % 12 in g]
        return [v for v in itertools.combinations(P, 3) if {g[0], g[1]} <= {p % 12 for p in v} and v[2] - v[0] <= 12 and min(np.diff(v)) >= (3 if v[0] < 52 else 2)]
    def left_hand(s):
        out, prev, lastp = [], None, None
        for x in s.secs:
            if x.get('left_hand') is False: continue
            for b0 in range(x['at'], x['at'] + 4 * x['n'], 4):
                here = [n for n in s.lead if b0 * PPQ - 100 <= n[0] < (b0 + 4) * PPQ - 100]
                if sum(n[2] < 60 for n in here) >= 4: continue   # the player is using both hands
                sc = []
                for j in range(8):
                    p = s.pos(b0 + j / 2); near = abs(s.on - p); before = s.on[s.on < p - .2]; after = s.on[s.on > p + .1]; gap = p - before[-1] if len(before) else 9; nxt = after[0] - p if len(after) else 9
                    sc.append((1.7 * any(abs(a / PPQ - p) < .17 for a, _, _ in s.acc) + 1.2 * (near.min() > .17 and gap > .7 and nxt > .35) + {1:.5, 3:.5, 7:.5, 2:.1, 6:.1}.get(j, -.25) - .28 * max(0, (near < 1).sum() - 3) + s.R.random() * .9, j))
                pick = []
                for k, j in sorted(sc, reverse=True):
                    if k > .75 and len(pick) < round(x.get('density', 2.2) + s.R.uniform(-.9, .7)) and all(abs(j - q) >= 2 for q in pick): pick.append(j)
                if sorted(pick) == lastp and len(pick) > 1: pick = pick[:-1]
                lastp = sorted(pick)
                for j in lastp:
                    b = b0 + j / 2; c = s.ch(b + (.55 if j % 4 == 3 else .01)); p = s.pos(b); i = int(abs(s.on - p).argmin()); p = s.on[i] if abs(s.on[i] - p) < .17 else p; d = s.R.choice([.3, .36, .36, 1.1])
                    snd = [n for n in s.lead if n[0] < (p + d + .05) * PPQ and n[1] > (p - .03) * PPQ]; top = min([n[2] for n in snd] or [99])
                    o = [v for v in s.shells(c) if v[-1] < top - 2 and not any(abs(n[2] - q) == 13 for n in snd for q in v)]
                    if not o: continue
                    prev = min(o, key=lambda v: (sum(abs(a - z) for a, z in zip(v, prev)) if prev else abs(v[0] - 52)) + s.R.random() * 2.5); loc = s.v[abs(s.on - p) < 2]; vel = min(86, (loc.mean() if len(loc) else 70) * .74)
                    for k, q in enumerate(prev): a = s.t(p, 3); out.append([a, max(a + 90, int((p + d) * PPQ)), q, s.cl(vel + 3 * (k == 2) + s.R.gauss(0, 3))])
        return tidy(out)
    def bass(s):
        o = []; near = lambda q, ref, lo=28, hi=48: min((p for p in range(lo, hi) if p % 12 == q), key=lambda p: abs(p - ref) + .15 * abs(p - 36)); ref = 34
        def put(b, d, p, v): o.append([s.t(s.pos(b), 1, 2), int(s.pos(b + d) * PPQ - 10), p, s.cl(58 + 28 * s.heat(b) + v + s.R.gauss(0, 3))])
        for x in s.secs:
            feel = x.get('bass', 'two')
            if feel == 'none': continue
            for k, c in enumerate(x['c']):
                b = x['at'] + 2 * k; same = k and x['c'][k-1][1] == c[1] and k % 2; p = near((c[0] + 7) % 12 if same and feel != 'pedal' else c[1], ref); nx = near(s.ch(b + 2)[1], p); sc = {(c[0] + i) % 12 for i in H.Q[c[2]][1]}
                step = [q for q in range(28, 50) if q % 12 in sc and 0 < abs(q - nx) <= 2 and q != p] or [near((c[0] + 7) % 12, p)]; a = min(step, key=lambda q: abs(q - (p + nx) / 2) + s.R.random())
                if feel == 'walk': put(b, .92, p, 3); put(b + 1, .92, a, 1)
                else: put(b, 1.35, p, 3); put(b + 1.5, .42, p if feel == 'pedal' or k % 2 == 0 else a, -6)
                ref = nx
        for n in o:                                          # meet the player on accents, then let go of half-step rubs
            for t, _, _ in s.acc:
                if abs(n[0] - t) < .075 * PPQ: n[0] += int((t - n[0]) * .7)
            for q in s.lead:
                if n[0] + 150 < q[0] < n[1] - 100 and (q[2] - n[2]) % 12 == 1: n[1] = q[0] + 30; break
        o.sort()
        for a, z in zip(o, o[1:]): a[1] = max(a[0] + 60, min(a[1], z[0] - 6))
        return o
    def drums(s):
        o = []; km = {**dict(kick=KICK, left=SNL, right=SNR, hat=HAT, ride=RIDE, crash=CRASH), **s.song.get('drum_keys', {})}
        def put(b, k, v, exact=False): a = s.t(b if exact else s.pos(b), 0, 1.3); o.append([a, a + 280, km[k], s.cl(v + s.R.gauss(0, 3))])
        for x in s.secs:
            g = x.get('drums', 'brushes')
            if g == 'none': continue
            put(x['at'], 'crash', 40 + 22 * s.heat(x['at']))
            for m in range(x['n']):
                b = x['at'] + 4 * m; I = s.heat(b); kk = s.R.choice([(0, 2.5), (0, 1.5), (0, 2, 3.5), (0,)]); fill = m % 8 == 7
                for q in (1, 3): put(b + q, 'hat', 42 + 26 * I)
                if g == 'hats': continue
                if g == 'ride':
                    for q in (0, 1, 2, 3) + s.R.choice([(1.5, 3.5), (3.5,), (1.5,)]): put(b + q, 'ride', 42 + 34 * I + 7 * (q in (1, 3)) - 11 * (q % 1 > 0))
                else:
                    for j in range(5 if fill else 8):
                        q = j / 2
                        if q in (1, 3) or s.R.random() < .8: put(b + q, 'left' if j % 2 else 'right', 50 + 36 * I if q in (1, 3) else 22 + 18 * I)
                    for q in kk: put(b + q, 'kick', 30 + 36 * I)
                if fill:
                    for q, k in ((2.5, 'left'), (3, 'right'), (3.5, 'left')): put(b + q, k, 42 + 40 * I + 5 * (q - 2.5))
        for t, v, n in s.acc:
            if s.sec(t / PPQ).get('drums') == 'none' or t < s.secs[0]['at'] * PPQ or t >= (s.secs[-1]['at'] + 4 * s.secs[-1]['n']) * PPQ: continue
            put(t / PPQ, 'kick', 38 + .32 * v, True)
            if n >= 3: put(t / PPQ, 'right', 30 + .3 * v, True)
        return tidy(o)
    def play(s): return dict(left_hand=s.left_hand(), bass=s.bass(), drums=s.drums())
def tidy(T):
    T.sort(); last = {}; o = []
    for n in T:
        q = last.get(n[2])
        if q and n[0] - q[0] < 85: q[3] = max(q[3], n[3]); continue
        if q and q[1] >= n[0]: q[1] = n[0] - 6
        o.append(n); last[n[2]] = n
    return o
def report(lead, parts):
    lh, bs = parts['left_hand'], parts['bass']; r = dict(doubled=0, above_lead=0, grinds=0, bass_rubs=0)
    for p in lh:
        for n in lead:
            ov = min(n[1], p[1]) - max(n[0], p[0])
            if ov > 115: r['doubled'] += n[2] == p[2]; r['above_lead'] += p[2] > n[2]; r['grinds'] += abs(n[2] - p[2]) in (1, 13)
    for b in bs: r['bass_rubs'] += sum(1 for n in lead + lh if b[0] - 30 <= n[0] < b[1] and min(n[1], b[1]) - n[0] > 240 and (n[2] - b[2]) % 12 == 1)
    return r

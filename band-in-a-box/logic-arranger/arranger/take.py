"""Understand and gently clean a human take. The player's own swing is the target; only outliers move, and only part of the way."""
import numpy as np
PPQ = 960
class Clock:
    def __init__(s, tempo): s.t = np.array([a for a, _ in tempo], float); s.b = np.array([b for _, b in tempo], float); s.sec = np.concatenate([[0], np.cumsum(np.diff(s.t) / PPQ * 60 / s.b[:-1])])
    def bpm(s, tick): return float(s.b[max(0, np.searchsorted(s.t, tick, 'right') - 1)])
    def ms(s, tick, d): return d / PPQ * 60000 / s.bpm(tick)
    def ticks(s, tick, ms): return ms * PPQ * s.bpm(tick) / 60000
    def seconds(s, tick): i = max(0, np.searchsorted(s.t, tick, 'right') - 1); return float(s.sec[i] + (tick - s.t[i]) / PPQ * 60 / s.b[i])
def attacks(notes, win=75):
    g = []
    for n in sorted(notes):
        if g and n[0] - g[-1][-1][0] < win: g[-1].append(n)
        else: g.append([n])
    return g
def swing(notes, a=None, z=None, default=.6):
    f = [(g[0][0] / PPQ) % 1 for g in attacks(notes) if (a is None or g[0][0] >= a) and (z is None or g[0][0] < z)]; f = [x for x in f if .48 < x < .74]
    return float(np.median(f)) if len(f) >= 6 else default
def accents(notes, loud=88):
    v = np.percentile([n[3] for n in notes], loud); o = []
    for g in attacks(notes):
        t, m = g[0][0], max(n[3] for n in g)
        if (m >= v or len(g) >= 3 and m >= np.median([n[3] for n in notes]) * .9) and not (o and t - o[-1][0] < .9 * PPQ): o.append((t, m, len(g)))
    return o
def clean(notes, clock, keep_after=None, slack=14, pull=.55, ghost=22, even=.12):
    """slack: ms of looseness left alone; pull: how far an outlier moves back; ghost: brushed keys softer than this go. Returns (notes, log)."""
    log = dict(dropped=0, moved=0, tightened=0); G = attacks([list(n[:4]) for n in notes]); own = swing(notes)
    for g in G:
        for n in list(g):
            loud = max([m[3] for m in g if m is not n] or [0])
            if n[3] < ghost or (n[3] < 38 and loud > 2 * n[3] and any(m is not n and abs(m[2] - n[2]) <= 2 for m in g)): g.remove(n); log['dropped'] += 1
    G = [g for g in G if g]; J = []
    for g in G:                                              # a half-step slide travels with the note it falls into
        if J and len(J[-1][-1]) == 1 and g[0][0] - J[-1][-1][0][0] < 300 and any(m[2] - J[-1][-1][0][2] == 1 for m in g): J[-1].append(g)
        else: J.append([g])
    for j in J:
        t = j[0][0][0]; f = (t / PPQ) % 1; s = min((0, own, 1), key=lambda x: abs(f - x)); d = clock.ms(t, (f - s) * PPQ)
        if keep_after is not None and t >= keep_after: continue
        if abs(f - s) < .13 and abs(d) > slack:
            sh = -int(clock.ticks(t, (abs(d) - slack) * pull * np.sign(d))); log['moved'] += 1
            for g in j:
                for n in g: n[0] = max(0, n[0] + sh); n[1] += sh
    for g in G:
        a = min(n[0] for n in g)
        if len(g) >= 3 and clock.ms(a, max(n[0] for n in g) - a) > 26:
            log['tightened'] += 1
            for n in g: n[0] = int(a + (n[0] - a) * .6)
    A = sorted(n for g in G for n in g); m = np.median([n[3] for n in A])
    for i, n in enumerate(A):
        n[3] = int(np.clip(round(n[3] + (m - n[3]) * even), 1, 127))
        for k in A[i+1:]:
            if k[0] >= n[1]: break
            if k[2] == n[2]: n[1] = max(n[0] + 60, k[0] - 12); break
        n[1] = max(n[1], n[0] + 40)
    return A, log

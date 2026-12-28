"""Chord charts, how well they fit what was played, and names for the chords in a take."""
NAMES = 'C C# D Eb E F F# G Ab A Bb B'.split(); L = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
# quality: (guide tones and colours for voicings, scale that sits well on it)
Q = {'': ((4,7,9,2),(0,2,4,5,7,9,11)), '69': ((4,9,2,7),(0,2,4,6,7,9,11)), 'maj7': ((4,11,2,7),(0,2,4,6,7,9,11)), 'maj9': ((4,11,2,7),(0,2,4,6,7,9,11)), 'm7': ((3,10,2,7),(0,2,3,5,7,9,10)), 'm9': ((3,10,2,7),(0,2,3,5,7,9,10)), 'm11': ((3,10,5,2),(0,2,3,5,7,9,10)),
     'm6': ((3,9,2,7),(0,2,3,5,7,9)), '7': ((4,10,2,7),(0,2,4,5,7,9,10)), '9': ((4,10,2,7),(0,2,4,5,7,9,10)), '13': ((4,10,9,2),(0,2,4,6,7,9,10)), '7b9': ((4,10,1,7),(0,1,3,4,6,7,9,10)), '7alt': ((4,10,3,8),(0,1,3,4,6,8,10)), '13sus': ((5,10,2,9),(0,2,5,7,9,10)), 'm7b5': ((3,6,10,5),(0,2,3,5,6,8,10)), 'o7': ((3,6,9),(0,2,3,5,6,8,9,11))}
def pc(s): return (L[s[0]] + sum(1 if c == '#' else -1 for c in s[1:])) % 12
def chord(s):
    a, _, b = s.partition('/'); n = 2 if len(a) > 1 and a[1] in '#b' else 1
    if a[n:] not in Q: raise SystemExit(f'unknown chord "{s}"; qualities: ' + ' '.join(k for k in Q if k))
    r = pc(a[:n]); return r, pc(b) if b else r, a[n:]
name = lambda p: NAMES[p % 12] + str(p // 12 - 1)
def misfit(notes, c, a, z, ppq=960):
    """share (0..1) of what was played between ticks a and z that fights chord c, weighted by length and loudness"""
    w = x = 0
    for n in notes:
        if a - .45 * ppq <= n[0] < z - .45 * ppq:
            d = min(1.2, max(.05, (min(n[1], z) - max(n[0], a - .45 * ppq)) / ppq)) * n[3] / 90; w += d; x += d * ((n[2] - c[0]) % 12 not in Q[c[2]][1]) * (.3 if d < .18 else 1)
    return x / w if w > .4 else 0
def suggest(notes, a, z, roots=range(12), quals=('7','9','m6','m7','maj7','13'), top=3):
    return sorted((round(misfit(notes, (r, r, q), a, z), 2), NAMES[r] + q) for r in roots for q in quals)[:top]
def describe(pitches):
    from music21 import chord as C, harmony as H
    try: s = H.chordSymbolFigureFromChord(C.Chord(sorted(pitches)))
    except Exception: s = ''
    return '' if 'Cannot' in s else s.replace('-', 'b')
def key(notes):
    import numpy as np, partitura as pt
    a = np.array([(n[0] / 960, (n[1] - n[0]) / 960, n[2], n[3], 'n%d' % i) for i, n in enumerate(notes)], dtype=[('onset_beat','f4'),('duration_beat','f4'),('pitch','i4'),('velocity','i4'),('id','U16')])
    return pt.musicanalysis.estimate_key(a)

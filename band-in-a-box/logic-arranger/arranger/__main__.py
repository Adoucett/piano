import argparse, glob, json, os
import numpy as np
from . import logicproj as P, take as K, harmony as H
def polish(notes, clock, song, folder):
    """reviewed edits if the song has an edits file, otherwise the automatic cleanup; then timing toward the player's own groove"""
    from . import polish as Q
    free = song.get('keep_free_from_bar') and (song['keep_free_from_bar'] - 1) * 3840
    if song.get('edits'): N, a, falls = Q.apply_edits(notes, os.path.join(folder, song['edits']), clock)
    else: (N, a), falls = K.clean(notes, clock, 0), []
    N, b = Q.tighten(N, clock, free, falls=set(falls)); N, c = Q.touch(N, clock); return N, dict(fixes=a, timing=b, touch=c)
def main():
    a = argparse.ArgumentParser(prog='arranger', description='Listen to a take in a Logic project and build a band around it.'); s = a.add_subparsers(dest='c', required=True)
    x = s.add_parser('listen', help='what is in the project, and how a part was played'); x.add_argument('project'); x.add_argument('--part')
    x = s.add_parser('fit', help='where a chord chart fights the take'); x.add_argument('song')
    x = s.add_parser('arrange', help='clean the take, write the band, save as a NEW project'); x.add_argument('song'); x.add_argument('--dry-run', action='store_true')
    x = s.add_parser('check', help='levels of tracks exported from Logic'); x.add_argument('folder'); x.add_argument('--gain', action='append', default=[], metavar='TRACK=DB')
    o = a.parse_args()
    if o.c == 'check':
        from .check import check
        return check(sorted(glob.glob(o.folder + '/*.wav')), {k: float(v) for k, v in (g.rsplit('=', 1) for g in o.gain)})
    if o.c == 'listen':
        parts, tempo = P.read(o.project); ck = K.Clock(tempo); print(f'tempo {min(b for _, b in tempo):.0f}-{max(b for _, b in tempo):.0f} BPM')
        for p in parts: print(f'  {p.name:28s} {len(p.notes):5d} notes  {len(p.pedal):4d} pedal moves  starts at bar {p.start // 3840 + 1}' + (f'  region transposed {p.transpose:+d}' if p.transpose else ''))
        if o.part:
            n = P.find(parts, o.part).notes; g = K.attacks(n); f = [((q[0][0] / 960 + .5) % 1 - .5) for q in g]; d = [ck.ms(q[0][0], z * 960) for q, z in zip(g, f) if abs(z) < .12]
            print(f'\n{o.part}: key {H.key(n)}, range {H.name(min(q[2] for q in n))}-{H.name(max(q[2] for q in n))}, swing {K.swing(n):.3f}, on-beat placement {np.median(d):+.0f} ms (spread {np.std(d):.0f}), touch {min(q[3] for q in n)}-{max(q[3] for q in n)}')
            for q in g:
                if len({w[2] % 12 for w in q}) >= 3: print(f'  bar {q[0][0] / 3840 + 1:7.2f}  {" ".join(H.name(w[2]) for w in sorted(q, key=lambda w: w[2])):34s} {H.describe([w[2] for w in q])}')
        return
    song = json.load(open(o.song)); parts, tempo = P.read(song['project']); ck = K.Clock(tempo); lead, log = polish(P.find(parts, song['lead']).notes, ck, song, os.path.dirname(os.path.abspath(o.song)))
    from .band import Band, report
    B = Band(song, lead, ck)
    if o.c == 'fit':
        for x in B.secs:
            for k, c in enumerate(x['c']):
                t = (x['at'] + 2 * k) * 960; m = H.misfit(lead, c, t, t + 1920)
                if m > .4: print(f'bar {t // 3840 + 1} beat {t // 960 % 4 + 1}: {H.NAMES[c[0]]}{c[2]} fights {m:.0%} of what was played; closer: ' + ', '.join(n for _, n in H.suggest(lead, t, t + 1920)))
        return
    out = B.play(); print('take:', log); print({k: len(v) for k, v in out.items()}, report(lead, out))
    if not o.dry_run: print('wrote', P.write(song['project'], song['save_as'], {song['lead']: lead, **{song['parts'][k]: v for k, v in out.items() if k in song['parts']}}))
if __name__ == '__main__': main()

"""Measure tracks exported from Logic (File > Export > All Tracks as Audio Files): peaks, balance and clipping."""
import numpy as np, soundfile as sf
db = lambda x: 20 * np.log10(max(1e-9, float(x)))
def check(files, gains):
    A = {}
    for f in files:
        x, sr = sf.read(f, dtype='float32', always_2d=True); k = f.rsplit('/', 1)[-1].rsplit('.', 1)[0]; A[k] = x * 10 ** (next((v for n, v in gains.items() if k.lower().startswith(n.lower())), 0) / 20)
        A[k] = np.repeat(A[k], 2, 1) if x.shape[1] == 1 else A[k]
    n = max(map(len, A.values())); A = {k: np.pad(v, ((0, n - len(v)), (0, 0))) for k, v in A.items()}; m = sum(A.values())
    for k, v in A.items(): print(f'{k[:38]:38s} peak {db(abs(v).max()):6.1f} dB   average {db(np.sqrt((v**2).mean())):6.1f} dB')
    pk = db(abs(m).max()); print(f'{"MIX":38s} peak {pk:6.1f} dB   ' + ('CLIPS: turn something down %.1f dB' % (pk + 1) if pk > 0 else 'no clipping')); return pk

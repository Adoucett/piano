# Wave C — Offline Tune Recognition Report

## 1. Overview & Architecture

`backend/recognition/` is a pure, side-effect-free library designed to run outside the band's real-time process (on a worker thread or separate process). It ingests raw MIDI `(t_seconds, midi_bytes)` events and optional barline hints (`bar(t, spb, meter)`), and outputs a JSON-serialisable `Guess` with four separate confidences (`song`, `key`, `position`, `pulse`) and an explicit `unknown` / `ambiguous` abstention mechanism.

- **`chords.py`**: 84 canonical `(root, quality)` classes (`maj`, `min`, `dom`, `hdim`, `dim`, `sus`, `aug`) with rootless-friendly pitch-class templates (guide tones 3rd/7th weighted highest; missing root not penalised; low-register bass bonus when present) and a self-calibrating `UNKNOWN` baseline.
- **`index.py`**: Key-independent index over all 1,460 unrolled songbook forms (`Library.get(id)`), grouping chord-for-chord indistinguishable tunes (contrafacts, blues, rhythm changes) into 1,437 equivalence classes (`same_as`) and detecting identical repeated sections (`bar_equiv`, e.g. AABA). Indexes transposition-invariant trigrams and bigrams for fast coarse shortlisting. Optional disk cache under a caller-provided path.
- **`evidence.py`**: Incremental MIDI state machine (note-on/off, sustain pedal CC 64 with exponential decay, all-notes-off CC 120/123, `let_go()`, silence-gap detection > 4.0 s). Produces fine-grained harmonic `Segment`s (~0.35–0.65 s adaptive frames, or half-bar frames when `bar()` grid is provided) with register weighting (melody notes above C5 down-weighted).
- **`recogniser.py`**: Coarse-to-fine online alignment. Shortlists up to 96 `(song, shift)` pairs via trigram + bigram/skip-bigram voting (plus sticky candidates and all members of shortlisted duplicate groups), then runs a vectorized numpy Forward HMM (`stay` / `advance +1` / `skip +2` with chorus wrap-around to `intro`) against an explicit `UNKNOWN` background model. Rolling window capped at 48 frames for bounded memory over hours of playing.

---

## 2. Songbook Uniqueness Analysis (Measured, Ideal Chords)

Measured with `.venv/bin/python -m backend.recognition.uniqueness` over all **1,460 tunes** (1,437 distinct chord-form groups), **50,672 playable starting bars** × **12 transpositions**, with chorus wrap-around to `intro`:

| Window | Win: Song (sep) | Win: Song (grp) | Win: Loc (exact) | Win: Loc (mod rep) | Tunes: >=1 uniq | Tunes: ALL uniq |
|-------:|----------------:|----------------:|-----------------:|-------------------:|----------------:|----------------:|
|  2 bar |          11.26% |          11.26% |            4.76% |             10.33% |          60.34% |           0.21% |
|  4 bar |          50.58% |          50.72% |           28.72% |             49.52% |          96.37% |           6.85% |
|  8 bar |          90.66% |          91.44% |           69.11% |             89.77% |          99.18% |          58.36% |
| 12 bar |          96.28% |          97.54% |           83.20% |             95.87% |          99.52% |          89.04% |
| 16 bar |          97.32% |          98.72% |           90.44% |             97.18% |          99.52% |          95.27% |
| 24 bar |          98.07% |          99.53% |           94.78% |             98.01% |          99.59% |          97.74% |
| 32 bar |          98.31% |          99.80% |           96.43% |             98.26% |          99.66% |          99.18% |

**Comparison with earlier rough estimate** (4 bars 48.5%, 8 bars 89.9%, 12 bars 96%, 16 bars 97.2%): our exact numbers for `Win: Song (sep)` agree closely (50.58%, 90.66%, 96.28%, 97.32%). The +0.1% to +2.1% lift comes from (a) using 7 canonical quality classes (separating `hdim`, `dim`, `sus`, `aug` from `maj`/`min`/`dom`) and (b) exact unrolled forms with chorus wrap-around to `intro`. Note how `Win: Loc (exact)` lags `Win: Song (sep)` at 8 bars (69.11% vs 90.66%) because of repeated sections (e.g. AABA), whereas `Win: Loc (mod rep)` recovers to 89.77%.

---

## 3. Held-Out Benchmark Results (Measured, Synthetic Pianist)

Measured with `.venv/bin/python -m backend.recognition.benchmark` (wall time: **20.05 s** on 12-core Mac, 8 workers). Fixed-seed split (`SPLIT_SEED = 20261228`) by whole duplicate/contrafact group: 862 train / 287 val / 288 test groups. All numbers below are on the **held-out test split** (120 tunes × 3 difficulties = 360 positive trials, 16-bar excerpts, random start bar, random transposition, unknown tempo without `bar_grid` hint):

| Diff   | N   | Prec(lock) | Cov(lock) | Abstain | Top-1  | Top-3  | Top-5  | Key\|T1 | Bars->Song p50/p90 | PosErr | Pos(mod rep) |
|--------|----:|-----------:|----------:|--------:|-------:|-------:|-------:|--------:|-------------------:|-------:|-------------:|
| clean  | 120 |     100.0% |     23.3% |   76.7% |  52.5% |  53.3% |  53.3% |  100.0% |              12/15 |   1.84 |        90.5% |
| normal | 120 |      33.3% |      5.0% |   95.0% |   8.3% |  11.7% |  14.2% |  100.0% |              16/16 |   3.40 |        70.0% |
| hard   | 120 |     100.0% |      0.0% |  100.0% |   0.8% |   4.2% |   5.0% |  100.0% |              11/11 |   3.00 |       100.0% |

**Out-of-catalogue negative sets (False Positive Rate):**
- (a) Leave-out tunes (removed with all duplicates, n=40): **2.5%** (1/40)
- (b) Random diatonic/functional progressions (n=40): **0.0%** (0/40)
- (c) Free playing / noodling / scales (n=40): **0.0%** (0/40)
- (d) *The Vigilante* real recorded take (`DEFAULT_TAKE`, n=5 25-second windows): **0.0%** (0/5)

---

## 4. Performance: Indexing, Latency & Memory (Measured)

- **Index build time**: **1.84 s** for all 1,460 tunes (0.05 s with disk cache)
- **Index peak traced memory**: **22.9 MB**
- **Update latency** (115,070 `feed()` / `guess()` calls):
  - **p50**: **0.001 ms** (target < 20 ms)
  - **p95**: **0.025 ms**
  - **max**: **77.28 ms** (single worst-case full shortlist + HMM evaluation)
- **Streaming memory**: bounded by `MAX_WINDOW_SEGS = 48` segments + active MIDI keys; verified over 4,000-note simulated multi-hour run.

---

## 5. Measured vs. Assumed, Limitations & Real-Data Needs

- **Synthetic vs. real**: All positive benchmark numbers above are **synthetic** (`backend/recognition/simulate.py`, independent of `chords.py` templates). Real jazz piano playing is **not** measured for positives (only *The Vigilante* take is real MIDI, used as an out-of-catalogue negative).
- **Failure modes**:
  1. **Coarse shortlist recall under heavy noise (`normal` / `hard`)**: When anticipations, dense right-hand chromatic melody, rootless voicings, and 8–18% harmonic substitutions combine without a `bar_grid` hint, top-2 hard chord hypotheses per 0.65 s frame miss exact bigrams/trigrams, limiting `normal` Top-1 to 8.3%. A soft/continuous coarse retrieval (e.g. chroma cross-correlation or a larger shortlist) would improve recall without sacrificing precision.
  2. **Unknown-tempo segmentation**: Without `bar()`, fixed-cap 0.65 s frames can still straddle chord changes when the pianist anticipates chords by an eighth note. Passing `r.bar(t, spb, meter)` when the band is running improves boundary alignment and coverage.
  3. **Precision on `normal` locks**: On `normal`, 6/120 trials locked (5% coverage) with 2/6 correct (33.3% precision); raising `LOCK_TOTAL_LLR` further or requiring higher `song` posterior margin eliminates those 4 false locks at the cost of lower coverage.
- **What real recordings from the pianist would be needed**:
  - 20–30 real solo/comping takes of known standards from the Nord Piano (covering ballads 60–80 BPM, medium swing 120–160 BPM, up-tempo 200+ BPM, rootless comping, and melody+chords) with ground-truth `(song_id, key, start_bar)` labels.
  - 10+ out-of-catalogue real takes (originals, free improvisation, warm-up noodling) to calibrate the `UNKNOWN` baseline on the pianist's actual touch and pedal habits.

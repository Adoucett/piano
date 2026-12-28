# Wave D: external research

Reconnaissance only. Nothing below was installed into the app's environment or
run against the working tree. Facts about each project come from its public
GitHub metadata, its file tree, its README, and in a few cases one source file
read directly on 28 December 2026. Licences were read from GitHub's reported
SPDX id; confirm the exact `LICENSE` text before reusing any code.

A reminder of this morning's priorities, which set the order here: free
improvisation first, tune recognition near the bottom. So the projects that help
the band *follow and converse* rank above the ones that help it *identify a tune*.

## Verdict key
- **Adapt**: worth reimplementing specific ideas in our own code, no files copied.
- **Reference**: read for ideas; do not depend on it.
- **Test-only**: use in the test suite, never in the live engine.
- **Later**: valuable, but only once we have real recordings or a proven director.
- **Reject**: not worth pursuing now.

## Summary table

| Project | Licence | Last push | Lang | Verdict | For |
|---|---|---|---|---|---|
| Somax2 | GPL-3.0 | 2026-11 | Max + Python | Adapt (ideas only) | Musical memory, motif recall |
| Dicy2-python | GPL-3.0 | 2025-05 | Python | Adapt (ideas only) | Memory, continuity |
| Matchmaker | Apache-2.0 | 2026-12 | Python | Reference / Later | Online position + tempo |
| music21 | BSD-3 | 2026-12 | Python | Test-only | Harmony second opinion |
| JJazzLab | LGPL-2.1 | 2026-12 | Java | Reference | Styles, transitions |
| midi-chord-recognition | none detected | 2025-06 | Python | Reference | DP chord labelling |
| Impro-Visor | GPL-2.0 | 2023-12 | Java | Reference | Jazz grammar, voicings |
| Partitura | Apache-2.0 | 2026-12 | Python | Later | Performance/score alignment |
| MidiTok | MIT | 2026-12 | Python | Later | Tokenising takes for ML |
| llama.cpp | MIT | 2026-12 | C++ | Later | Local LLM director |

GPL/LGPL note: Band Box has no declared licence yet. If it is ever released
under a permissive licence, no GPL (Somax2, Dicy2, Impro-Visor) or LGPL
(JJazzLab) *code* may be copied in. Reading them for ideas and writing our own
implementation is fine and is what is proposed. music21 (BSD), Matchmaker,
Partitura (Apache) and MidiTok, llama.cpp (MIT) are permissive and could, in
principle, be imported, subject to their transitive dependencies.

---

## 1. Somax2 (IRCAM) - Adapt the ideas, copy nothing
- Repo `DYCI2/Somax2`, GPL-3.0, Max/MSP front end with a Python runtime under `python/somax/`.
- **Relevant files** (read in the tree, not executed):
  - `somax/runtime/improvisation_memory.py` (~5 KB): what the agent has recently produced, so it can stay coherent rather than restart every event.
  - `somax/runtime/memory_spaces.py`, `runtime/peaks.py`, `runtime/activity_pattern.py`: the "activity profile" idea - past events raise the odds of what tends to follow them, and that activity decays over time.
  - `runtime/merge_actions.py`, `runtime/peak_selector.py`: how several influences (self, other players, the pianist) combine into one choice, balancing fit against novelty.
  - `runtime/player.py`, `runtime/agent.py`: one listening-and-responding agent, and how agents influence each other.
- **What it maps to**: our Wave D motif memory (step D3) and, longer term, musicians that nudge each other. We already have per-musician memory (`Musician.memory`) and interplay; this is the richer version.
- **Dependencies**: numpy; the full system wants Max/MSP, which we do not.
- **Adaptation complexity**: high if imported (Max-coupled, GPL), low-to-medium to borrow the activity-decay and memory ideas into our own `motifs.py`.
- **Licence**: GPL-3.0 - ideas only, no code.
- **Worth it when**: the motif layer measurably makes replays more coherent (a recurring figure returns) without hurting timing. Measure with the D5 lab: repetition/variation counts across a take with and without it.

## 2. Dicy2-python (IRCAM) - Adapt the ideas, copy nothing
- Repo `DYCI2/Dicy2-python`, GPL-3.0, pure Python library (no Max needed).
- **Relevant files**:
  - `dicy2/factor_oracle_model.py` and `factor_oracle_navigator.py` (~21 KB each): a Factor Oracle - an automaton over a sequence that can find where the current context recurs and continue from a related place. This is the classic way to "remember a phrase and bring it back."
  - `dicy2/prefix_indexing.py`, `dicy2/generator.py`, `dicy2/generation_scheduler.py`: querying memory by a label/context and scheduling the result.
  - `dicy2/agent.py`, `dicy2_server.py`: the agent and its OSC server.
- **What it maps to**: the same D3 motif memory. The Factor Oracle is a concrete, well-documented algorithm we could reimplement in a small module over the pianist's own recent material.
- **Dependencies**: standard library plus a small OSC server; the core model is dependency-light.
- **Adaptation complexity**: medium. The Factor Oracle itself is a few dozen lines; the risk is scope creep.
- **Licence**: GPL-3.0 - ideas only.
- **Worth it when**: D3's first, simpler motif layer proves the idea and we want sharper recall of longer phrases.

## 3. Matchmaker - Reference now, Later for position/tempo
- Repo `pymatchmaker/matchmaker`, **Apache-2.0** (permissive), actively maintained.
- **What it is**: real-time *score following* - given a known score, it reports where the performer is. Methods include online time warping (`dp/oltw_*`), HMMs (`prob/hmm.py`, `prob/outer_product_hmm.py`) and a switching Kalman filter with hidden tempo (`prob/skf.py`).
- **Why it is not a drop-in**: it assumes a notated score (MusicXML/MIDI with exact notes). Our charts are chord symbols with no melody, and in Jam Mode there is no score at all. Its own README is explicit that it expects a known score.
- **Heavy dependencies**: `librosa`, `pandas`, `matplotlib`, `partitura`, `parangonar`, `scipy`, Cython build, and FluidSynth via conda. Bringing these into the real-time process is against our constraints.
- **What to borrow**: the *tempo models* (`utils/tempo_models.py`) and the skip/repeat handling in the OLTW and HMM followers, as a reference for improving our own Wave C position tracking - if and when recognition is revived.
- **Adaptation complexity**: high as an import (dependency weight, score assumption); medium to study the tempo/skip ideas.
- **Licence**: Apache-2.0 - code could be reused, but the dependencies are the blocker.
- **Worth it when**: recognition becomes a priority again and we have real recordings to test position accuracy. Until then: reference only, do not install.

## 4. music21 - Test-only harmony second opinion
- Repo `cuthbertLab/music21`, **BSD-3**, large and active.
- **What it is**: a computational music-theory library. `music21.harmony.ChordSymbol` parses chord symbols into pitches, with inversions, alterations and added/omitted tones.
- **What it maps to**: a *second opinion* in the test suite for our `backend/analysis/changes.py` and `backend/engine/harmony.py`. The harmony subagent already found four songbook chords mangled by stray characters (`G7/BN2`, `C/Bbr`, `Gdim7/AbN2`); a cross-check against music21 would flag such cases automatically and catch future regressions.
- **Dependencies**: numpy and others; large, but it would live only in a dev/test extra, never imported by the band process.
- **Adaptation complexity**: low. A single opt-in test that compares our parsed pitch sets to music21's and prints disagreements for a human to judge (jazz spelling is a matter of taste, so disagreements are reviewed, not auto-failed).
- **Licence**: BSD-3 - fine for a test dependency.
- **Worth it when**: we next touch the harmony engine. Not on the real-time path, so no timing risk. Deferred in this wave to avoid adding a heavy dependency before it is needed.

## 5. JJazzLab - Reference reading for styles
- Repo `jjazzboss/JJazzLab`, LGPL-2.1, Java, active.
- **What it is**: a mature open Band-in-a-Box-style accompaniment generator with a style/rhythm engine ("YamJJazz").
- **What to study**: how it varies a pattern over song sections, handles section transitions and fills, and selects voicings per instrument - to sanity-check our 32 styles and the fill/transition logic in `style_reactive.py`.
- **Adaptation complexity**: not applicable as code (Java, LGPL). Reference only.
- **Worth it when**: we revisit style quality after you have played and can say which styles feel wrong.

## 6. midi-chord-recognition - Reference for DP chord labelling
- Repo `music-x-lab/midi-chord-recognition`. **No licence detected by GitHub**, so treat as all-rights-reserved: no reuse.
- **What it is** (confirmed by reading `midi_chord.py`): a dynamic-programming chord labeller over a *finished* MIDI file with *known beat positions*. It builds per-beat chroma and bass chroma, then a DP over up to 12-beat spans picks the chord path.
- **Why it cannot run live as written**: it needs the whole piece and a beat grid up front, and it walks backwards from the end. Our use is streaming.
- **What to borrow (idea only)**: the per-beat bass-chroma plus chroma split, and the span DP, are a clean template for an *offline* chord track over a saved take - useful in the D5 lab to label what you actually played, for comparison. We already have streaming chord scoring in `backend/recognition/chords.py`; this is the batch counterpart.
- **Worth it when**: we want a ground-truth chord track for a saved take in the lab. Low priority.

## 7. Impro-Visor - Reference for jazz grammar and voicings
- Repo `Impro-Visor/Impro-Visor`, GPL-2.0, Java, last pushed 2023.
- **What to study**: its note categories (chord tone / colour / approach), how it voices chords, and its melodic "grammar" for continuity across changes.
- **What it maps to**: our voicing rules in `harmony.py`/`groove.py` and, longer term, any melodic lead instrument.
- **Adaptation complexity**: ideas only (Java, GPL). Reference.

## 8. Partitura - Later
- Repo `CPJKU/partitura`, Apache-2.0, Python. Symbolic score/performance handling and alignment; it is a Matchmaker dependency.
- **Worth it when**: we have real recorded takes to align against reference performances, for the D5 lab or recognition. No takes exist yet, so deferred.

## 9. MidiTok - Later
- Repo `Natooz/MidiTok`, MIT, Python, active. Tokenises MIDI for transformer models.
- **Worth it when**: enough of your own playing is recorded to learn your tendencies (register, voicing, timing). The recording and replay machinery (`takes.py`, `replay.py`) is the right foundation; this is the step after there is data.

## 10. llama.cpp - Later
- Repo `ggml-org/llama.cpp`, MIT, C++, very active. Local LLM inference with grammar/JSON-schema-constrained output.
- **Worth it when**: the rule-based mock director (D4) proves the interface is useful and bounded. Only then is a real model worth the weight, and it must stay off the real-time thread, optional, and off by default, exactly as the mock is.

---

## Recommendation
- **Build in this wave, our own code**: motif memory (D3, ideas from Somax2/Dicy2), the comparison lab (D5), harmony following for Jam Mode (D2), and the mock director interface (D4).
- **Add a test-only cross-check against music21** the next time the harmony engine is edited.
- **Do not install** Matchmaker or its dependency stack now; keep it as the reference design for position/tempo if recognition is revived.
- **Reject nothing outright**; the lower-ranked projects are deferred, not dismissed.

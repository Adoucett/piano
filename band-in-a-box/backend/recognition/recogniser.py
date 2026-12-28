"""Online coarse-to-fine tune recogniser with explicit UNKNOWN state and 4 confidences.

Streaming API::

    r = Recogniser(index)
    r.feed(t_seconds, midi_bytes)
    r.bar(t, spb, meter)     # optional barline hint when the band is running
    guess = r.guess()        # Guess dataclass with .as_dict()
    r.let_go(t)              # keyboard unplugged / all-notes-off
    r.reset()

Architecture:
1. ``MidiEvidence`` converts MIDI events into harmonic ``Segment``s (bounded rolling window).
2. Coarse stage: queries the transposition-invariant trigram/bigram index with the
   top chord hypotheses of recent segments to shortlist up to ``SHORTLIST_K``
   ``(song_idx, shift)`` pairs (plus sticky candidates from the previous step and
   all members of any shortlisted duplicate group).
3. Fine stage: runs a vectorized numpy Forward algorithm (HMM) over each
   shortlisted ``(song_idx, shift)`` with stay/advance/skip transitions and chorus
   wrap-around, plus an explicit UNKNOWN background model.
4. Outputs four separate confidences: ``song``, ``key``, ``position``, ``pulse``.
"""
from __future__ import annotations

import math
from collections import Counter, deque
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

from .chords import split_chord_id
from .evidence import MidiEvidence, Segment
from .index import Index, SongEntry, transposed_slots

MAX_WINDOW_SEGS = 48      # rolling window of short harmonic frames (~25-30s); bounded memory forever
SHORTLIST_K = 96          # max (song, shift) candidates scored by fine HMM per update
MIN_SEGS_FOR_LOCK = 10    # never lock on fewer than 10 harmonic frames

# HMM transition log-probabilities (stay, advance +1, skip +2)
LOG_P_STAY = math.log(0.62)
LOG_P_NEXT = math.log(0.32)
LOG_P_SKIP = math.log(0.06)

# Thresholds (calibrated on validation split for >=95% precision)
LOCK_SONG_PROB = 0.90     # posterior mass of top group to accept a song/ambiguous lock
LOCK_LLR_PER_SEG = 0.42   # minimum mean LLR over UNKNOWN per segment to accept a lock
LOCK_TOTAL_LLR = 7.5      # minimum total LLR over UNKNOWN to accept a lock
LOCK_POS_CONF = 0.70      # position confidence required to upgrade 'song' -> 'located'
PRIOR_UNKNOWN = 6.0       # log-prior advantage for UNKNOWN (abstention bias)


@dataclass(frozen=True)
class Candidate:
    song_id: str
    title: str
    shift: int
    key: str
    p: float
    bars: list[int]
    llr: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Guess:
    status: str                                 # 'unknown'|'listening'|'ambiguous'|'song'|'located'
    candidates: list[Candidate] = field(default_factory=list)
    confidence: dict[str, float] = field(default_factory=lambda: {"song": 0.0, "key": 0.0, "position": 0.0, "pulse": 0.0})
    same_as: list[str] = field(default_factory=list)
    segments_heard: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "candidates": [c.as_dict() for c in self.candidates],
            "confidence": dict(self.confidence),
            "same_as": list(self.same_as),
            "segments_heard": self.segments_heard,
        }


def _logsumexp(a: np.ndarray) -> float:
    m = float(a.max())
    if not math.isfinite(m):
        return -1e9
    return m + math.log(float(np.exp(a - m).sum()))


def _hmm_forward(entry: SongEntry, shift: int, segments: list[Segment]) -> tuple[float, np.ndarray]:
    """Run vectorized Forward algorithm over ``entry`` transposed by ``shift``.

    Returns ``(total_log_lik, final_state_posterior[n_slots])``.
    """
    slots = transposed_slots(entry, shift)
    n = len(slots)
    intro = entry.intro_slot
    if n == 0 or not segments:
        return -1e9, np.zeros(max(1, n), dtype=np.float32)

    # Precompute next-state index arrays for wrap-around (chorus repeats to intro_slot)
    # prev1[j] = state that advances to j; prev2[j] = state that skips to j
    idx = np.arange(n, dtype=np.int32)
    prev1 = idx - 1
    prev2 = idx - 2
    # Normal wrap: from n-1 -> intro, and n-2 -> intro (skip), n-1 -> intro+1 (skip)
    has_prev1 = prev1 >= 0
    has_prev2 = prev2 >= 0

    # Uniform prior over all starting positions
    alpha = segments[0].log_lik[slots] - math.log(n)

    for seg in segments[1:]:
        emit = seg.log_lik[slots]
        # Stay
        stay = alpha + LOG_P_STAY

        # Advance +1
        adv1 = np.full(n, -1e9, dtype=np.float32)
        adv1[1:] = alpha[:-1] + LOG_P_NEXT
        # Wrap from n-1 to intro
        if n > 1:
            wrap1 = float(alpha[n - 1]) + LOG_P_NEXT
            if wrap1 > adv1[intro]:
                adv1[intro] = wrap1

        # Skip +2
        adv2 = np.full(n, -1e9, dtype=np.float32)
        if n > 2:
            adv2[2:] = alpha[:-2] + LOG_P_SKIP
            wrap2a = float(alpha[n - 2]) + LOG_P_SKIP
            if wrap2a > adv2[intro]:
                adv2[intro] = wrap2a
            if intro + 1 < n:
                wrap2b = float(alpha[n - 1]) + LOG_P_SKIP
                if wrap2b > adv2[intro + 1]:
                    adv2[intro + 1] = wrap2b

        # Log-sum-exp of the 3 incoming transitions (vectorized)
        m = np.maximum(stay, np.maximum(adv1, adv2))
        alpha = m + np.log(np.exp(stay - m) + np.exp(adv1 - m) + np.exp(adv2 - m)) + emit

    total_ll = _logsumexp(alpha)
    post = np.exp(alpha - total_ll)
    return float(total_ll), post.astype(np.float32)


class Recogniser:
    """Streaming offline tune recogniser."""

    def __init__(self, index: Index) -> None:
        self.index = index
        self._evidence = MidiEvidence()
        self._segments: deque[Segment] = deque(maxlen=MAX_WINDOW_SEGS)
        self._sticky: list[tuple[int, int]] = []  # (song_idx, shift) from previous update
        self._last_guess: Guess = Guess(status="unknown")
        self._dirty = False

    def reset(self) -> None:
        self._evidence.reset()
        self._segments.clear()
        self._sticky.clear()
        self._last_guess = Guess(status="unknown")
        self._dirty = False

    def bar(self, t: float, spb: float, meter: int = 4) -> None:
        """Optional barline hint from the band clock."""
        segs = self._evidence.set_bar(t, spb, meter)
        if segs:
            for s in segs:
                self._segments.append(s)
            self._dirty = True

    def let_go(self, t: float | None = None) -> None:
        """Keyboard unplugged or MIDI panic: release all held/ringing notes."""
        segs = self._evidence.let_go(t)
        if segs:
            for s in segs:
                self._segments.append(s)
            self._dirty = True

    def feed(self, t_seconds: float, midi_bytes: bytes | bytearray | list[int]) -> None:
        """Feed one raw MIDI message at timestamp ``t_seconds``."""
        segs, silence_gap = self._evidence.feed(t_seconds, midi_bytes)
        if silence_gap:
            # Long silence: fade old tune evidence so a new tune can start cleanly
            self._segments.clear()
            self._sticky.clear()
            self._last_guess = Guess(status="unknown")
            self._dirty = False
        if segs:
            for s in segs:
                self._segments.append(s)
            self._dirty = True

    def flush(self) -> None:
        """Flush any pending partial segment (useful at end of a recording)."""
        seg = self._evidence.flush_pending()
        if seg is not None:
            self._segments.append(seg)
            self._dirty = True

    def guess(self) -> Guess:
        """Return the current ``Guess`` (recomputing only if new segments arrived)."""
        if not self._dirty:
            return self._last_guess
        self._dirty = False
        self._last_guess = self._evaluate()
        return self._last_guess

    # ----- coarse-to-fine alignment -------------------------------------------------

    def _shortlist(self, segs: list[Segment]) -> list[tuple[int, int]]:
        """Query trigram/bigram index to shortlist top ``(song_idx, shift)`` pairs."""
        # Extract top-3 chord hypotheses per segment, collapsing consecutive identical top-1
        top_per_seg: list[list[int]] = []
        for s in segs:
            top3 = np.argpartition(s.log_lik, -3)[-3:]
            top3 = top3[np.argsort(-s.log_lik[top3])]
            cids = [int(c) for c in top3]
            if not top_per_seg or top_per_seg[-1][0] != cids[0]:
                top_per_seg.append(cids)

        votes: Counter[tuple[int, int]] = Counter()
        m = len(top_per_seg)

        # Trigram votes (strongest signal)
        for i in range(m - 2):
            for c0 in top_per_seg[i][:2]:
                r0, q0 = split_chord_id(c0)
                for c1 in top_per_seg[i + 1][:2]:
                    if c1 == c0:
                        continue
                    r1, q1 = split_chord_id(c1)
                    d1 = (r1 - r0) % 12
                    for c2 in top_per_seg[i + 2][:2]:
                        if c2 == c1:
                            continue
                        r2, q2 = split_chord_id(c2)
                        key = (d1, (r2 - r1) % 12, q0, q1, q2)
                        hits = self.index.trigrams.get(key)
                        if hits:
                            for s_idx, _, orig_r0 in hits:
                                votes[(s_idx, (r0 - orig_r0) % 12)] += 4

        # Bigram + skip-bigram votes (resilient to dropped chords, subs, and noisy segments)
        for step_off, weight in ((1, 2), (2, 1)):
            for i in range(m - step_off):
                for c0 in top_per_seg[i][:2]:
                    r0, q0 = split_chord_id(c0)
                    for c1 in top_per_seg[i + step_off][:2]:
                        if c1 == c0:
                            continue
                        r1, q1 = split_chord_id(c1)
                        hits = self.index.bigrams.get(((r1 - r0) % 12, q0, q1))
                        if hits:
                            for s_idx, _, orig_r0 in hits:
                                votes[(s_idx, (r0 - orig_r0) % 12)] += weight

        chosen: list[tuple[int, int]] = [pair for pair, _ in votes.most_common(SHORTLIST_K)]

        # Always include all members of a duplicate group if any member is shortlisted
        expanded: list[tuple[int, int]] = []
        exp_seen: set[tuple[int, int]] = set()
        for s_idx, shift in chosen:
            if (s_idx, shift) not in exp_seen:
                expanded.append((s_idx, shift))
                exp_seen.add((s_idx, shift))
            for mate in self.index.group_members(s_idx):
                if mate != s_idx and (mate, shift) not in exp_seen:
                    # Adjust shift for mate's first chord relative to s_idx's first chord
                    s_entry = self.index.songs[s_idx]
                    m_entry = self.index.songs[mate]
                    r_s = int(s_entry.slots[s_entry.intro_slot]) // 7
                    r_m = int(m_entry.slots[m_entry.intro_slot]) // 7
                    m_shift = (shift + r_s - r_m) % 12
                    if (mate, m_shift) not in exp_seen:
                        expanded.append((mate, m_shift))
                        exp_seen.add((mate, m_shift))
        return expanded

    def _pulse_confidence(self, segs: list[Segment]) -> float:
        if not segs:
            return 0.0
        if any(s.from_grid for s in segs[-4:]):
            return 0.92
        if len(segs) < 4:
            return 0.2
        durs = np.array([max(0.1, s.t_end - s.t_start) for s in segs[-12:]], dtype=np.float32)
        mean_d = float(durs.mean())
        cv = float(durs.std()) / max(mean_d, 1e-3)
        return float(max(0.1, min(0.85, 0.85 - 0.8 * cv)))

    def _evaluate(self) -> Guess:
        segs = list(self._segments)
        n_segs = len(segs)
        if n_segs == 0:
            return Guess(status="unknown", segments_heard=0)

        pulse_conf = self._pulse_confidence(segs)
        unknown_ll = sum(s.unknown_ll for s in segs) + PRIOR_UNKNOWN

        shortlist = self._shortlist(segs)
        if not shortlist:
            return Guess(
                status="listening" if n_segs < MIN_SEGS_FOR_LOCK else "unknown",
                confidence={"song": 0.0, "key": 0.0, "position": 0.0, "pulse": round(pulse_conf, 3)},
                segments_heard=n_segs,
            )

        # Fine HMM scoring
        scored: list[tuple[float, int, int, np.ndarray]] = []  # (ll, song_idx, shift, post)
        for s_idx, shift in shortlist:
            entry = self.index.songs[s_idx]
            ll, post = _hmm_forward(entry, shift, segs)
            scored.append((ll, s_idx, shift, post))

        scored.sort(key=lambda x: -x[0])
        self._sticky = [(s_idx, shift) for _, s_idx, shift, _ in scored[:12]]

        # Posterior over all scored (song, shift) + UNKNOWN
        # Group duplicates so a 5-song contrafact group doesn't get 5x the prior of a unique song:
        # each group gets one entry equal to the max LL among its members for each shift.
        group_best: dict[tuple[int, int], tuple[float, int, int, np.ndarray]] = {}
        for ll, s_idx, shift, post in scored:
            gid = self.index.songs[s_idx].group_id
            # Canonicalize shift by the group's first member
            rep = self.index.groups[gid][0]
            r_s = int(self.index.songs[s_idx].slots[self.index.songs[s_idx].intro_slot]) // 7
            r_r = int(self.index.songs[rep].slots[self.index.songs[rep].intro_slot]) // 7
            g_shift = (shift + r_s - r_r) % 12
            prev = group_best.get((gid, g_shift))
            if prev is None or ll > prev[0]:
                group_best[(gid, g_shift)] = (ll, s_idx, shift, post)

        items = list(group_best.items())
        lls = np.array([v[0] for _, v in items] + [unknown_ll], dtype=np.float64)
        lse = _logsumexp(lls)
        probs = np.exp(lls - lse)

        p_unknown = float(probs[-1])
        # Sum posterior per group_id (across shifts)
        group_prob: dict[int, float] = {}
        for ((gid, _), _), p in zip(items, probs[:-1]):
            group_prob[gid] = group_prob.get(gid, 0.0) + float(p)

        # Rank (gid, g_shift) by posterior
        ranked = sorted(zip(items, probs[:-1]), key=lambda x: -x[1])
        (top_gid, _), (top_ll, top_s_idx, top_shift, top_post) = ranked[0][0]
        top_pair_p = float(ranked[0][1])
        top_group_p = group_prob[top_gid]

        # Key confidence: how concentrated the top group's mass is on its best transposition
        key_conf = (top_pair_p / top_group_p) if top_group_p > 1e-6 else 0.0

        # Position confidence: aggregate slot posterior into bar posterior
        top_entry = self.index.songs[top_s_idx]
        bar_post = np.zeros(top_entry.n_bars, dtype=np.float64)
        for slot_i, p_slot in enumerate(top_post):
            bar_post[int(top_entry.slot_bar[slot_i])] += float(p_slot)

        best_bar = int(bar_post.argmax())
        # Mass within +-1 bar of best_bar
        near_mass = sum(
            float(bar_post[b])
            for b in range(max(0, best_bar - 1), min(top_entry.n_bars, best_bar + 2))
        )
        pos_conf = min(1.0, near_mass)

        # Build top-5 Candidate list
        candidates: list[Candidate] = []
        for ((gid, _), (ll, s_idx, shift, post)), p in ranked[:5]:
            entry = self.index.songs[s_idx]
            bp = np.zeros(entry.n_bars, dtype=np.float64)
            for si, ps in enumerate(post):
                bp[int(entry.slot_bar[si])] += float(ps)
            # Bars with at least 15% of the peak bar's probability
            peak = float(bp.max())
            poss_bars = [int(b) for b in np.argsort(-bp) if bp[b] >= 0.15 * peak][:6]
            candidates.append(
                Candidate(
                    song_id=entry.song_id,
                    title=entry.title,
                    shift=int(shift),
                    key=self.index.key_for(s_idx, shift),
                    p=round(float(p), 4),
                    bars=poss_bars,
                    llr=round(float(ll - unknown_ll), 3),
                )
            )

        members = self.index.groups[top_gid]
        same_as = [self.index.songs[m].song_id for m in members] if len(members) > 1 else []

        # Status decision (abstention-first)
        total_llr = top_ll - (unknown_ll - PRIOR_UNKNOWN)
        llr_per_seg = total_llr / max(1, n_segs)
        can_lock = (
            n_segs >= MIN_SEGS_FOR_LOCK
            and top_group_p >= LOCK_SONG_PROB
            and total_llr >= LOCK_TOTAL_LLR
            and llr_per_seg >= LOCK_LLR_PER_SEG
        )

        if can_lock:
            if len(members) > 1:
                status = "ambiguous"
            elif pos_conf >= LOCK_POS_CONF:
                status = "located"
            else:
                status = "song"
        elif n_segs < MIN_SEGS_FOR_LOCK:
            status = "listening"
        elif p_unknown > 0.65:
            status = "unknown"
        else:
            status = "listening"

        return Guess(
            status=status,
            candidates=candidates,
            confidence={
                "song": round(float(top_group_p), 4),
                "key": round(float(key_conf), 4),
                "position": round(float(pos_conf), 4),
                "pulse": round(float(pulse_conf), 4),
            },
            same_as=same_as,
            segments_heard=n_segs,
        )

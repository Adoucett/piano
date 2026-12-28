"""Listen to a recording and write down its tempo, key and chords.

    python -m backend.bandbox.listen URL-or-file [--title T]

Prints one JSON object a line: progress, then ``{"heard": song}`` or
``{"problem": text}``. Sound from a link is fetched with yt-dlp into a temporary
folder and deleted when the listening is done; only the chart is kept.

How it works, in numpy alone: beats from how suddenly the spectrum changes;
which notes are sounding on every beat, high and low; a small network that knows
which chord such notes make (``ear.json``: taught by the band itself, playing
songbook tunes in all its styles with a soloist on top); and the songbook's habits,
which chord tends to follow which. The meter, the bar lines and the chords are
chosen together, as whatever makes the likeliest tune. If the tune goes round,
its choruses are laid on top of each other, so a solo in one is outvoted by the rest.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

SR = 22050
HOP = 256                        # onsets, 11.6 ms
FFT, STEP = 8192, 2048           # notes, 93 ms
LONGEST_S = 15 * 60
LOW, HIGH = 28, 96               # E1 to C7
NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
# The chords it can tell apart, and how they are written.
KINDS = ("maj7", "m7", "7", "m7b5", "dim7")
EAR = Path(__file__).with_name("ear.json")
HABIT = 0.7                      # how far the songbook's habits count against the ear


def say(**k) -> None:
    print(json.dumps(k), flush=True)


class Unheard(Exception):
    pass


# ----- getting the sound --------------------------------------------------------------

def fetch(url: str, folder: Path) -> tuple[Path, dict]:
    venv_yt = Path(sys.executable).with_name("yt-dlp")
    tool = (str(venv_yt) if venv_yt.exists() else None) or shutil.which("yt-dlp") or next((p for p in ("/opt/homebrew/bin/yt-dlp", "/usr/local/bin/yt-dlp", "/Library/Frameworks/Python.framework/Versions/3.12/bin/yt-dlp")
                                          if Path(p).exists()), None)
    if tool is None:
        raise Unheard("yt-dlp is not installed, so links cannot be opened. An audio file still works.")
    say(step="fetching", text="Getting the sound")
    node = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)
    js = ["--js-runtimes", f"node:{node}"] if node else []
    order = ([tool, "--no-playlist", "--no-warnings", "--quiet", "--no-simulate", "--print-json", "--no-part", "--socket-timeout", "20",
                          *js, "--match-filter", f"!is_live & duration <? {LONGEST_S}", "-f", "bestaudio[abr<=160]/bestaudio/best",
                          "--max-filesize", "300M", "-o", str(folder / "sound.%(ext)s"), "--", url])
    for attempt in range(2):                     # YouTube now and then refuses once
        got = subprocess.run(order, capture_output=True, text=True, timeout=600)
        files = [f for f in folder.iterdir() if f.name.startswith("sound.")]
        if files or got.returncode == 0:
            break
    if not files:
        error = next((x for x in reversed(got.stderr.splitlines()) if "ERROR" in x), "")
        error = re.sub(r"^ERROR:\s*(\[[^\]]*\]\s*)?([\w-]+:\s*)?", "", error)
        if not error and got.returncode == 0:
            error = f"It is a live stream, or longer than {LONGEST_S // 60} minutes."
        raise Unheard(error[:300] or "Nothing could be fetched from that link.")
    try:
        info = json.loads(got.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        info = {}
    return files[0], info


def decode(path: Path) -> np.ndarray:
    tool = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    try:
        got = subprocess.run([tool, "-v", "error", "-nostdin", "-i", str(path), "-t", str(LONGEST_S), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    except FileNotFoundError as exc:
        raise Unheard("ffmpeg is not installed, so sound cannot be read.") from exc
    x = np.frombuffer(got.stdout, dtype="<f4").astype(np.float32)
    if len(x) < SR * 8:
        raise Unheard("There is no sound in that, or less than eight seconds.")
    return x / (np.abs(x).max() + 1e-9)


def _frames(x: np.ndarray, size: int, hop: int) -> np.ndarray:
    x = np.pad(x, (size // 2, size // 2))
    return np.lib.stride_tricks.sliding_window_view(x, size)[::hop]


# ----- beats ------------------------------------------------------------------------------

def onsets(x: np.ndarray) -> np.ndarray:
    """How much new sound starts in every frame."""
    window, frames = np.hanning(1024).astype(np.float32), _frames(x, 1024, HOP)
    edges = np.unique(np.round(np.geomspace(2, 500, 37)).astype(int))
    bands = []
    for i in range(0, len(frames), 4096):
        s = np.abs(np.fft.rfft(frames[i:i + 4096] * window, axis=1))
        bands.append(np.add.reduceat(s, edges, axis=1)[:, :-1])
    b = np.log1p(20 * np.concatenate(bands))
    rise = np.maximum(0, b[2:] - b[:-2]).mean(1)
    rise = np.concatenate([[0, 0], rise])
    width = int(0.8 * SR / HOP)
    level = np.convolve(rise, np.ones(width) / width, "same")
    out = np.maximum(0, rise - level)
    return out / (out.std() + 1e-9)


def tempo_of(on: np.ndarray) -> float:
    """Beats per minute, from how the onsets repeat. Halves and doubles are weighed
    by how well they are filled in, and by what people usually play."""
    n = 2 ** int(np.ceil(np.log2(2 * len(on))))
    f = np.fft.rfft(on, n)
    ac = np.fft.irfft(f * np.conj(f), n)[:len(on)]
    ac /= ac[0] + 1e-9
    fps = SR / HOP
    bpms = np.arange(50, 300, 0.25)
    lag = 60 * fps / bpms
    at = lambda k: np.interp(k, np.arange(len(ac)), ac)
    score = at(lag) + 0.6 * at(2 * lag) + 0.5 * at(4 * lag) + 0.25 * at(lag * 3) + 0.25 * at(8 * lag)
    prior = np.exp(-0.5 * (np.log2(bpms / 132) / 0.75) ** 2)
    return float(bpms[np.argmax(score * prior)])


def beats_of(on: np.ndarray, bpm: float, tight: float = 300) -> np.ndarray:
    """The frames of the beats: strong onsets, evenly spaced (Ellis, 2007)."""
    period = 60 * SR / HOP / bpm
    k = np.arange(-int(period), int(period) + 1)
    local = np.convolve(on, np.exp(-0.5 * (32 * k / period) ** 2), "same")
    back = np.arange(-int(round(2 * period)), -int(round(period / 2)) + 1)
    cost = -tight * np.log(-back / period) ** 2
    total, came = local.copy(), np.full(len(on), -1)
    for i in range(-back[0], len(on)):
        c = cost + total[i + back]
        j = int(np.argmax(c))
        total[i] += c[j]
        came[i] = i + back[j]
    tail = total[-int(period):]
    i = len(on) - len(tail) + int(np.argmax(tail))
    out = []
    while i >= 0:
        out.append(i)
        i = came[i]
    beats = np.array(out[::-1])
    strong = local[beats]                            # no beats in the silence round the music
    alive = np.flatnonzero(strong > 0.35 * np.median(strong))
    return beats[alive[0]:alive[-1] + 1] if len(alive) > 8 else beats


# ----- notes ------------------------------------------------------------------------------

def notes(x: np.ndarray, step: int = STEP, size: int = FFT) -> np.ndarray:
    """How strongly each semitone from LOW to HIGH sounds, a row every ``step`` samples."""
    window, frames = np.hanning(size).astype(np.float32), _frames(x, size, step)
    freq = np.fft.rfftfreq(size, 1 / SR)
    low, high = np.searchsorted(freq, (36, 4200))
    spec = np.concatenate([np.abs(np.fft.rfft(frames[i:i + 512] * window, axis=1))[:, low:high] for i in range(0, len(frames), 512)])
    f = freq[low:high]
    # Peaks only, each at its exact frequency: hiss and cymbals have none.
    a, b, c = np.log(spec[:, :-2] + 1e-9), np.log(spec[:, 1:-1] + 1e-9), np.log(spec[:, 2:] + 1e-9)
    peak = (b > a) & (b >= c)
    around = np.lib.stride_tricks.sliding_window_view(np.pad(spec, ((0, 0), (12, 12)), "edge"), 25, axis=1)[:, 1:-1].mean(-1)
    peak &= spec[:, 1:-1] > 1.6 * around
    shift = np.where(peak, 0.5 * (a - c) / (a - 2 * b + c - 1e-12), 0)
    exact = 69 + 12 * np.log2((f[1:-1] + np.clip(shift, -.5, .5) * SR / size) / 440)
    power = np.where(peak, np.sqrt(spec[:, 1:-1]), 0)
    # Tuning: where between the semitones the peaks lie.
    turn = np.angle((power * np.exp(2j * np.pi * exact)).sum()) / (2 * np.pi)
    exact = exact - turn
    near = np.round(exact).astype(int)
    fit = np.exp(-0.5 * ((exact - near) / 0.22) ** 2)
    out = np.zeros((len(spec), HIGH - LOW + 25))
    rows = np.repeat(np.arange(len(spec))[:, None], near.shape[1], 1)
    ok = (near >= LOW) & (near < HIGH + 25) & peak
    np.add.at(out, (rows[ok], near[ok] - LOW), (power * fit)[ok])
    # Overtones of a lower note are not notes: 12, 19, 24 semitones up.
    clean = out.copy()
    for up, share in ((12, .35), (19, .45), (24, .25), (28, .25)):
        clean[:, up:] -= share * out[:, :-up]
    clean = np.maximum(0, clean)[:, :HIGH - LOW]
    loud = np.convolve(clean.sum(1), np.ones(k := 21 * STEP // step) / k, "same")[:, None]
    return clean / (loud + 1e-6)


MELODY = dict(size=2048, below=0.7, high=0.0, rest=0.35, move=0.6, rise=1.3)      # chosen on his own takes, where the notes are known


def melody_of(x: np.ndarray, on: np.ndarray, size: int, below: float, high: float, rest: float, move: float, rise: float) -> list[list[float]]:
    """The top line, as well as it can be told from sound alone: [second, pitch, seconds long].
    Notes begin where new sound does, on a key that has just grown louder."""
    step, low = 512, 57
    rows = notes(x, step, size)[:, low - LOW:89 - LOW]
    rows = np.minimum(rows / (np.percentile(rows[rows > 0], 95) + 1e-9), 1.5)
    starts = np.flatnonzero((on[1:-1] > 0.5) & (on[1:-1] >= on[:-2]) & (on[1:-1] > on[2:])) + 1
    starts = [s for i, s in enumerate(starts) if i == 0 or s - starts[i - 1] >= 5]
    lag = size // (4 * step)
    level, grew = [], []
    for s, z in zip(starts, [*starts[1:], len(on)]):
        i = s * HOP // step
        j = min(len(rows), max(i + lag + 1, min(z * HOP // step, i + lag + 10)))
        now = rows[i + lag:j]
        now = np.median(now, 0) if len(now) else np.zeros(rows.shape[1])
        was = rows[max(0, i - lag - 3):max(1, i - lag)].mean(0)
        level.append(now)
        grew.append(np.clip((now - was / rise) * 2, 0, 1))
    level, grew = np.array(level), np.array(grew)
    new = level * grew
    above = np.maximum.accumulate(new[:, ::-1], 1)[:, ::-1]
    fit = new - below * np.c_[above[:, 1:], np.zeros(len(new))] + high * np.arange(new.shape[1]) * (new > 0.05)
    n = fit.shape[1]
    keys = np.arange(n)
    cost = move * 0.02 * np.abs(keys[:, None] - keys[None])      # lines move by step more than by leap
    total, came = fit[0].copy(), []
    for f in fit[1:]:
        z = total[:, None] - cost
        best = z.argmax(0)
        came.append(best)
        total = z[best, keys] + f
    path = [int(total.argmax())]
    for c in came[::-1]:
        path.append(int(c[path[-1]]))
    out = []
    for i, k in enumerate(path[::-1]):
        if new[i, k] < rest:
            continue
        a = starts[i] * HOP / SR
        if out:
            out[-1][2] = round(min(out[-1][2], a - out[-1][0]), 3)
        gone = np.flatnonzero(rows[int(a * SR / step) + lag:, k] < 0.3 * level[i, k])
        out.append([round(a, 3), int(k) + low, round(max(0.08, min(3.0, (gone[0] + lag) * step / SR if len(gone) else 3.0)), 3)])
    return out


def per_beat(rows: np.ndarray, beats: np.ndarray) -> np.ndarray:
    at = beats * HOP / STEP
    out = []
    for a, z in zip(at[:-1], at[1:]):
        i, j = int(np.ceil(a)), max(int(np.ceil(a)) + 1, int(np.ceil(z)))
        out.append(np.median(rows[i:j], 0) * .5 + rows[i:j].mean(0) * .5 if i < len(rows) else np.zeros(rows.shape[1]))
    return np.array(out)


def fold(rows: np.ndarray, low: int, high: int) -> np.ndarray:
    """Notes from ``low`` to ``high`` as twelve pitch classes, evened out."""
    out = np.zeros((len(rows), 12))
    for p in range(low, high):
        out[:, p % 12] += rows[:, p - LOW]
    return out


# ----- chords ------------------------------------------------------------------------------

class Ear:
    def __init__(self, path: Path = EAR) -> None:
        d = json.loads(path.read_text())
        self.w1, self.b1, self.w2, self.b2, self.w3 = (np.array(p, np.float32) for p in d["net"])
        habits = np.array(d["habits"])               # [within a bar, over the barline][kind][interval][kind]
        a = np.arange(60)
        self.habits = habits[:, (a % 5)[:, None], (a[None] // 5 - a[:, None] // 5) % 12, (a % 5)[None]]

    def chords(self, segments: np.ndarray) -> np.ndarray:
        """How likely each of the sixty chords is, for rows of 4 x 12 notes. Every
        root is judged by the same rule, from where that root stands."""
        turned = np.stack([np.roll(segments, -r, axis=2).reshape(len(segments), 48) for r in range(12)], 1)
        s = (np.tanh(turned @ self.w1 + self.b1) @ self.w2 + self.b2 + turned @ self.w3).reshape(len(segments), 60)
        s = s - s.max(1, keepdims=True)
        return s - np.log(np.exp(s).sum(1, keepdims=True))

    def path(self, fit: np.ndarray) -> tuple[np.ndarray, float]:
        """The likeliest chord in every half bar, and how likely the whole is."""
        total, came = fit[0].copy(), []
        for i in range(1, len(fit)):
            z = total[:, None] + HABIT * self.habits[0 if i % 2 else 1]
            best = z.argmax(0)
            came.append(best)
            total = z[best, np.arange(60)] + fit[i]
        out = [int(total.argmax())]
        for c in came[::-1]:
            out.append(int(c[out[-1]]))
        return np.array(out[::-1]), float(total.max())


def segments(rows: np.ndarray, meter: int) -> np.ndarray:
    """Two for every bar: what sounds low, in the middle and high, and what the bass
    plays as the half begins."""
    parts = [np.sqrt(fold(rows, a, z)) for a, z in ((52, 72), (72, HIGH), (LOW, 52))]
    out = []
    for bar in range(0, len(rows) - meter + 1, meter):
        for a, z in ((bar, bar + 2), (bar + 2, bar + meter)):
            out.append([*(p[a:z].mean(0) for p in parts), parts[2][a]])
    x = np.array(out, np.float32)
    return x / (x.max(2, keepdims=True) + 1e-6)


def chorus_length(rows: np.ndarray, meter: int) -> int:
    """Bars in a chorus if the tune goes round and round, else 0."""
    both = np.c_[np.sqrt(fold(rows, 50, 88)), 1.2 * np.sqrt(fold(rows, LOW, 52))]
    bars = len(both) // meter
    b = both[:bars * meter].reshape(bars, -1)
    b = b - b.mean(0)
    b = b / (np.linalg.norm(b, axis=1, keepdims=True) + 1e-6)
    alike = {k: float((b[k:] * b[:-k]).sum(1).mean()) for k in range(1, max(2, bars * 2 // 3))}
    ordinary, spread = np.median(list(alike.values())), np.std(list(alike.values())) + 1e-6
    good = [(v, k) for k, v in alike.items() if k in (8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 56, 64) and (v - ordinary) / spread > 1.3 and v > 0.12]
    top = max((v for v, _ in good), default=0)
    return min((k for v, k in good if v > 0.88 * top), default=0)


def in_double_time(p: np.ndarray, bpm: float, chorus: int) -> bool:
    """A slow tune counted twice too fast: chords come every other bar, never between,
    or the chorus is 56 or 64 bars at a tempo where tunes have half of that."""
    bars = p.reshape(-1, 2)
    if chorus >= 56 and 100 <= bpm < 150:
        return True
    if bpm < 100 or len(bars) < 16 or (bars[:, 0] != bars[:, 1]).mean() > 0.06:
        return False
    changes = np.flatnonzero(np.diff(bars[:, 0])) + 1
    if len(changes) < 6 or np.mean(np.diff(changes) <= 3) < 0.5:
        return False
    return bool(max(np.mean(changes % 2), 1 - np.mean(changes % 2)) > 0.9)


def swing_of(on: np.ndarray, beats: np.ndarray) -> float | None:
    """Where the off-beats land inside the beat: 0.5 straight, 0.67 triplets. None if there are too few."""
    grid = np.arange(0.38, 0.80, 0.01)
    at = np.interp(beats[:-1, None] + grid * np.diff(beats)[:, None], np.arange(len(on)), on)
    top = at.argmax(1)
    strong = (at.max(1) > max(0.6, 0.35 * float(np.median(on[beats])))) & (top > 0) & (top < len(grid) - 1)
    if strong.sum() < 16:
        return None
    places = np.histogram(grid[top[strong]], np.arange(0.375, 0.80, 0.01), weights=np.minimum(at.max(1)[strong], 4))[0]
    smooth = np.convolve(places, np.hanning(9), "same")
    return round(float(grid[smooth[8:36].argmax() + 8]), 2)


def hear(x: np.ndarray, progress=lambda **k: None, ear: Ear | None = None) -> dict:
    ear = ear or Ear()
    progress(step="beats", text="Finding the beat")
    on = onsets(x)
    beats = beats_of(on, tempo_of(on))
    if len(beats) < 24:
        raise Unheard("There is no steady beat in that recording.")
    progress(step="notes", text="Picking out the notes")
    rows = per_beat(notes(x), beats)
    progress(step="chords", text="Working out the chords")

    def best_grid(rows, beats, meters):
        options = []
        for m in meters:
            accents = [on[beats[i:-1:m]].mean() / (on[beats].mean() + 1e-6) for i in range(m)]
            for phase in range(m):
                fit = ear.chords(segments(rows[phase:], m))
                p, total = ear.path(fit)
                # Three or four: something comes round every so many beats. Which beat
                # is the first: mostly the chords; drums like to stress two and four.
                options.append((total / (len(fit) / 2) + 0.1 * accents[phase] + max(accents), m, phase, fit, p))
        return max(options, key=lambda o: o[0])

    _, meter, phase, fit, p = best_grid(rows, beats, (4, 3))
    seconds = lambda b: float(np.polyfit(np.arange(len(b)), b * HOP / SR, 1)[0])
    if meter == 4 and in_double_time(p, 60 / seconds(beats), chorus_length(rows[phase:], 4)):
        start = phase + (4 if np.mean((np.flatnonzero(np.diff(p[::2])) + 1) % 2) > 0.5 else 0)
        first = start % 2                            # keep every other beat, the bar's own
        beats = beats[first::2]
        rows = np.array([rows[i:i + 2].mean(0) for i in range(first, len(rows) - 1, 2)])
        beats = beats[:len(rows) + 1]
        _, meter, phase, fit, p = best_grid(rows, beats, (4,))
    rows, beats = rows[phase:], beats[phase:]
    length = chorus_length(rows, meter)
    size = length * 2
    if size and len(fit) >= 2 * size:                # let the choruses vote
        place = np.arange(len(fit)) % size
        together = np.array([fit[place == i].mean(0) for i in range(size)])
        p, _ = ear.path(0.5 * fit + 0.5 * together[place])
    n = len(p) // 2
    names = [NAMES[c // 5] + KINDS[c % 5] for c in p]
    bars = [a if a == b else f"{a} {b}" for a, b in zip(names[::2], names[1::2])]
    times = [round(float(t) * HOP / SR, 3) for t in beats[::meter][:n]]
    sure = float(np.exp(fit[np.arange(len(p)), p]).mean())
    return {"bpm": int(round(60 / seconds(beats))), "meter": meter, "bars": bars[:len(times)], "times": times, "chorus": length, "sure": sure, "swing": swing_of(on, beats),
            # the same if it turns out to be counted twice too fast, by which beat is the first
            "swing_half": [swing_of(on, beats[i::2]) for i in (0, 1)], "melody": melody_of(x, on, **MELODY), "beats": [round(float(b) * HOP / SR, 3) for b in beats]}


def song_from(h: dict, title: str, source: dict, artist: str = "") -> dict:
    from .songs import guess_key, key_name, pc
    key, minor = guess_key(h["bars"])
    plain = key_name(pc(key), minor)
    bars = [" ".join(_respell(c, plain, minor) for c in b.split()) for b in h["bars"]]
    return {"title": title, "composer": artist, "bars": bars, "marks": {str(i): "" for i in range(0, len(bars), 8)}, "key": plain, "minor": minor,
            "bpm": h["bpm"], "meter": h["meter"], "bar_times": h["times"], "source": source,
            "genre": "jazz-waltz" if h["meter"] == 3 else "ballad" if h["bpm"] < 85 else "medium-swing", "sure": round(h["sure"], 2), "chorus": h["chorus"], "swing": h.get("swing"), "swing_half": h.get("swing_half"), "melody": h.get("melody"), "beats": h.get("beats")}


def _respell(symbol: str, key: str, minor: bool) -> str:
    """Sharp keys get sharps for their own notes: F#m7 in E, not Gbm7."""
    sharp = key in (("E", "B", "F#", "C#", "G#") if minor else ("G", "D", "A", "E", "B"))
    m = re.match(r"([A-G]b?)(.*)", symbol)
    swap = {"Db": "C#", "Gb": "F#", "Ab": "G#", "Eb": "D#" if key in ("E", "B", "C#", "G#") else "Eb"}
    return (swap.get(m[1], m[1]) if sharp else m[1]) + m[2]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("--title", default="")
    a = p.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="bandbox-"))
    try:
        info: dict = {}
        if a.source.startswith(("http://", "https://")):
            path_, info = fetch(a.source, folder)
            video = info.get("id") if "youtube" in str(info.get("extractor", "")).lower() else None
            source = {"kind": "recording", "url": info.get("webpage_url") or a.source, "video": video}
        else:
            path_, source = Path(a.source), {"kind": "recording"}
        title = a.title or info.get("track") or info.get("title") or Path(a.source).stem
        say(step="reading", text="Reading the sound", title=title)
        h = hear(decode(path_), say)
        say(heard=song_from(h, str(title)[:120], source, str(info.get("artist") or info.get("uploader") or "")[:80]))
    except Unheard as exc:
        say(problem=str(exc))
    except subprocess.TimeoutExpired:
        say(problem="Getting the sound took too long.")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
    sys.exit(0)

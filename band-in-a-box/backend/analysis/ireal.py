"""iRealPro jazz standards catalog.

Parses iRealPro URLs (and RTF files containing them) into a flat list of
Standard records, then caches them as JSON. Each Standard converts to a
chord-progression string compatible with our Changes Practice engine.

Workflow:
  1. On first launch, look for `jazz1460.txt.rtf` (or any RTF/URL the user has)
     in well-known locations.
  2. Parse via pyRealParser -> flatten measures -> normalize iRealPro chord
     spellings (G-7 -> Gm7, F^7 -> Fmaj7, Ah7 -> Am7b5, Co7 -> Cdim7) into
     our format.
  3. Cache the parsed catalog as `~/.config/NordLM/standards.json` so app
     startup is instant.
  4. Standards Panel queries this cache, lets the user search by title /
     composer / key / style, and one-clicks a tune into the Changes input.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import appdirs


_APP_NAME = "NordLM"
_APP_AUTHOR = "NordLM"

# Bump whenever the catalog JSON shape changes; cached files with a lower
# version are regenerated from the bundled RTF on next load.
CATALOG_VERSION = 3


def _catalog_cache_path() -> Path:
    p = Path(appdirs.user_config_dir(_APP_NAME, _APP_AUTHOR))
    p.mkdir(parents=True, exist_ok=True)
    return p / "standards.json"


@dataclass
class Standard:
    title: str
    composer: str
    key: str
    style: str
    time_signature: tuple[int, int]
    # v2: each entry is the list of chord strings in that bar (length 1-4).
    # iRealPro multi-chord bars (e.g. ii-V in one bar: ['Em7b5', 'A7b9']) are
    # preserved end-to-end so the backing band actually plays the V.
    measures: list[list[str]] = field(default_factory=list)
    chord_count: int = 0            # bar count (NOT total chord count)
    bpm: int = 0
    # Phase 5: raw iRealPro chord_string preserved so the frontend / playback
    # API can parse section marks (repeats, endings, D.S./D.C./Coda/Fine).
    # Default empty so older cached catalogs continue to deserialize.
    chord_string: str = ""

    @property
    def progression_text(self) -> str:
        """Render the form as pipe-separated bars with comma-separated chords
        inside each bar: ``"Fmaj7 | Em7b5, A7b9 | Dm7, G7 | ..."``. Bars with
        no chords are skipped."""
        parts: list[str] = []
        for bar in self.measures:
            chords = [c for c in (bar or []) if c]
            if chords:
                parts.append(", ".join(chords))
        return " | ".join(parts)

    @property
    def unique_chord_count(self) -> int:
        out: set[str] = set()
        for bar in self.measures:
            for c in (bar or []):
                if c:
                    out.add(c)
        return len(out)

    @property
    def total_chord_count(self) -> int:
        """Total chord *events* in the form (sum of chords across bars)."""
        return sum(len([c for c in (bar or []) if c]) for bar in self.measures)

    def display_row(self) -> tuple[str, str, str, str, int]:
        return (self.title, self.composer or "-", self.key or "-",
                self.style or "-", len(self.measures))


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def parse_irealpro_url(url: str) -> list[Standard]:
    """Parse an iRealPro `irealb://...` URL into a list of Standard records."""
    try:
        from pyRealParser import Tune  # type: ignore
    except Exception as exc:
        raise RuntimeError(f"pyRealParser not installed: {exc}") from exc

    try:
        tunes = Tune.parse_ireal_url(url)
    except Exception as exc:
        raise RuntimeError(f"Could not parse iRealPro URL: {exc}") from exc

    out: list[Standard] = []
    for t in tunes:
        try:
            raw_measures = list(t.measures_as_strings or [])
            measures = [_normalize_measure_to_list(m) for m in raw_measures]
            # Filter out empty bars (parser sometimes yields empty entries for
            # codas / repeats / etc.) - we keep only bars with at least one
            # parseable chord.
            measures = [bar for bar in measures if bar]
            if not measures:
                continue
            ts = t.time_signature or (4, 4)
            try:
                ts_tuple = (int(ts[0]), int(ts[1]))
            except Exception:
                ts_tuple = (4, 4)
            out.append(Standard(
                title=(t.title or "").strip(),
                composer=(t.composer or "").strip(),
                key=(t.key or "").strip(),
                style=(t.style or "").strip(),
                time_signature=ts_tuple,
                measures=measures,
                chord_count=len(measures),
                chord_string=str(getattr(t, "chord_string", "") or ""),
            ))
        except Exception:
            continue
    return out


def parse_chord_string(chord_string: str) -> tuple[list[list[str]], tuple[int, int]]:
    """Parse an already-unscrambled iRealPro chord_string into a per-bar list
    of chord lists plus the time signature.

    Uses pyRealParser's internal cleanup + bar-splitter logic directly so we
    get the SAME flattened ``measures_as_strings`` shape that the catalog
    stores — section markers `*A` / `*B`, repeat markers `{` / `}`,
    `x` (repeat-one-bar), `r` (repeat-two-bars), endings `N1`/`N2`, staff
    text `<...>`, time sigs `T44`, etc. are all stripped from chord material
    by pyRealParser before tokenization.

    Returns ``([[chord, chord, ...], ...], (num, den))`` with empty bars
    filtered. Each inner list is the chords for one bar (length 1-4).
    """
    if not chord_string or not chord_string.strip():
        return [], (4, 4)
    try:
        from pyRealParser import Tune  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            f"pyRealParser is required for chord_string parsing: {exc}"
        ) from exc

    # The catalog's stored chord_string is already unscrambled. Skip
    # `_unscramble_chord_string` and go straight to the cleanup + splitter.
    cleaned = Tune._cleanup_chord_string(chord_string)
    raw_measures = Tune._get_measures(cleaned)
    measures = [_normalize_measure_to_list(m) for m in raw_measures]
    measures = [bar for bar in measures if bar]

    ts = Tune._get_time_signature(cleaned) or (4, 4)
    try:
        ts_tuple = (int(ts[0]), int(ts[1]))
    except (TypeError, ValueError):
        ts_tuple = (4, 4)
    return measures, ts_tuple


def parse_irealpro_rtf(path: Path) -> list[Standard]:
    """Extract the `irealb://` URL from an RTF wrapper and parse all songs."""
    text = Path(path).read_text(errors="ignore")
    m = re.search(r"irealb://[^\s}]+", text, re.DOTALL)
    if not m:
        # Last-ditch: search after stripping RTF backslash-escapes
        stripped = re.sub(r"\\[a-zA-Z]+\d*\s?", "", text)
        m = re.search(r"irealb://[^\s}]+", stripped, re.DOTALL)
    if not m:
        return []
    url = m.group(0).rstrip("}").strip()
    return parse_irealpro_url(url)


# ---------------------------------------------------------------------------
# Chord-symbol normalization (iRealPro -> our parser format)
# ---------------------------------------------------------------------------


# iRealPro non-chord markers we drop
_DROP_TOKENS = {"x", "X", "r", "n", "p", "W", "Q", "U", "S", "Y"}


def _normalize_measure_to_list(text: str) -> list[str]:
    """Convert one iRealPro measure (possibly multi-chord) to a normalized
    list of chord strings.

    iRealPro packs multiple chords in one bar by concatenation:
    ``'Eh7A7b9'`` -> ``['Em7b5', 'A7b9']``. Earlier we kept only the first
    chord which silently dropped every second/third chord in every
    multi-chord bar; that broke every real jazz standard with mid-bar V's.

    Returns ``[]`` for empty bars / drop tokens.
    """
    if not text:
        return []
    s = text.strip()
    if not s or s in _DROP_TOKENS:
        return []
    chords = _split_concatenated_chords(s)
    out: list[str] = []
    for c in chords:
        norm = _normalize_chord(c)
        if norm:
            out.append(norm)
    return out


def _normalize_measure_first(text: str) -> str:
    """Legacy single-chord-per-measure helper, kept for any callers that
    only want the downbeat chord. Returns ``""`` for empty/unparseable bars.
    """
    bar = _normalize_measure_to_list(text)
    return bar[0] if bar else ""


def _split_concatenated_chords(text: str) -> list[str]:
    """Split iRealPro's concatenated chord notation like 'G-7A-7' into
    ['G-7', 'A-7']. Each chord starts with [A-G] possibly followed by an
    accidental, and continues until the next [A-G] root letter."""
    if not text:
        return []
    chords: list[str] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c in "ABCDEFG":
            j = i + 1
            if j < len(text) and text[j] in "b#":
                j += 1
            # Continue until the next chord root letter (A-G). Slash-chord
            # bass notes are part of the same symbol, e.g. Eb-/Bb must not
            # split into ["Eb-/", "Bb"].
            while j < len(text):
                ch = text[j]
                if ch == "/":
                    j += 1
                    if j < len(text) and text[j] in "ABCDEFG":
                        j += 1
                        if j < len(text) and text[j] in "b#":
                            j += 1
                    continue
                if ch in "ABCDEFG":
                    break
                j += 1
            chord = text[i:j].strip()
            if chord:
                chords.append(chord)
            i = j
        else:
            i += 1
    return chords


def _normalize_chord(chord: str) -> str:
    """Convert iRealPro chord notation to our parser's format.

    Handles the full iRealPro chord vocabulary documented at:
    https://irealpro.com/ireal-pro-file-format/

    Mappings (longest/most-specific first):
        -^7 / -^9 / -^11 / -^13   -> m(maj7) / m(maj9) / m(maj11) / m(maj13)
        min^7 / min^9 / ...        -> m(maj7) / m(maj9) / ...
        min{rest}                  -> m{rest}
        h9                         -> m9b5
        h7 / h                     -> m7b5
        o7                         -> dim7
        o                          -> dim
        +7                         -> aug7
        +                          -> aug
        ^9 / ^13 / ^11 / etc.      -> maj9 / maj13 / maj11 / ...
        ^7 / ^                     -> maj7 / maj  (^ alone means major triad
                                                    with no 7th; we use 'maj'
                                                    which our parser treats
                                                    as Ionian)
        -{rest}                    -> m{rest}
        2 (bare)                   -> sus2
    """
    if not chord:
        return ""
    s = chord.strip()
    # Strip iRealPro decoration parens. Their content (add4, add13, etc.)
    # stays inline which our chord parser handles.
    s = s.replace("(", "").replace(")", "")
    s = re.sub(r"7at(?![a-zA-Z0-9])", "7alt", s)

    # --- Minor-major (must come before plain ^ and plain -) ---
    s = re.sub(r"([A-G][b#]?)-\^(\d+)", r"\1m(maj\2)", s)
    s = re.sub(r"([A-G][b#]?)-\^", r"\1m(maj7)", s)
    s = re.sub(r"([A-G][b#]?)min\^(\d+)", r"\1m(maj\2)", s)
    s = re.sub(r"([A-G][b#]?)min\^(?![0-9])", r"\1m(maj7)", s)

    # --- min prefix -> m prefix (must come before the lone `-` rule) ---
    s = re.sub(r"([A-G][b#]?)min", r"\1m", s)

    # --- Half-diminished ---
    s = re.sub(r"([A-G][b#]?)h9", r"\1m9b5", s)
    s = re.sub(r"([A-G][b#]?)h7", r"\1m7b5", s)
    s = re.sub(r"([A-G][b#]?)h(?![a-zA-Z0-9])", r"\1m7b5", s)

    # --- Fully diminished ---
    s = re.sub(r"([A-G][b#]?)o7", r"\1dim7", s)
    s = re.sub(r"([A-G][b#]?)o(?![a-zA-Z0-9])", r"\1dim", s)

    # --- Augmented ---
    s = re.sub(r"([A-G][b#]?)\+7", r"\1aug7", s)
    s = re.sub(r"([A-G][b#]?)\+", r"\1aug", s)

    # --- Major: ^ -> maj, regardless of what follows ---
    s = re.sub(r"([A-G][b#]?)\^", r"\1maj", s)

    # --- Minor: lone - prefix ---
    s = re.sub(r"([A-G][b#]?)-", r"\1m", s)

    # --- iRealPro "2" suffix alone = sus2 ---
    s = re.sub(r"([A-G][b#]?)2(?![a-zA-Z0-9])", r"\1sus2", s)

    # --- Strip dangling slash (bass missing) ---
    # pyRealParser sometimes emits chords like "F/" or "Cmaj7/" when the
    # bass note got absorbed into the next measure or was malformed. We
    # treat these as the upper-structure chord.
    s = s.rstrip("/")

    return s.strip()


# ---------------------------------------------------------------------------
# Catalog cache (load/save)
# ---------------------------------------------------------------------------


def save_catalog(standards: list[Standard]) -> Path:
    path = _catalog_cache_path()
    payload = {
        "version": CATALOG_VERSION,
        "count": len(standards),
        "standards": [asdict(s) for s in standards],
    }
    path.write_text(json.dumps(payload, indent=1))
    return path


def load_catalog() -> list[Standard]:
    """Load the cached standards catalog.

    Older caches (v1) stored ``measures: list[str]`` — one chord per bar,
    which silently dropped every second/third chord in every multi-chord
    bar. If we detect a stale schema, we force regeneration from the
    bundled RTF by returning ``[]`` (and printing a one-line notice to
    stderr so it's obvious in dev).
    """
    path = _catalog_cache_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    try:
        version = int(data.get("version") or 1)
    except (TypeError, ValueError):
        version = 1
    if version < CATALOG_VERSION:
        print(
            f"[migrating standards catalog to v{CATALOG_VERSION}]",
            file=sys.stderr,
            flush=True,
        )
        return []

    out: list[Standard] = []
    for raw in data.get("standards") or []:
        try:
            ts = raw.get("time_signature") or [4, 4]
            raw_measures = raw.get("measures") or []
            measures: list[list[str]] = []
            for m in raw_measures:
                if isinstance(m, list):
                    bar = [str(c).rstrip("/") for c in m if c]
                    bar = [c for c in bar if c]
                    if bar:
                        measures.append(bar)
                elif isinstance(m, str):
                    # Tolerate a stray v1 row that slipped through (shouldn't
                    # happen now that the version gate forces regen, but
                    # keeps `load_catalog` resilient to hand-edited files).
                    s = m.rstrip("/")
                    if s:
                        measures.append([s])
            out.append(Standard(
                title=raw["title"],
                composer=raw.get("composer") or "",
                key=raw.get("key") or "",
                style=raw.get("style") or "",
                time_signature=(int(ts[0]), int(ts[1])),
                measures=measures,
                chord_count=int(raw.get("chord_count") or len(measures)),
                bpm=int(raw.get("bpm") or 0),
                chord_string=raw.get("chord_string") or "",
            ))
        except Exception:
            continue
    return out


def import_from_path(path: str | Path) -> list[Standard]:
    """Top-level import: handle RTF or raw URL file."""
    p = Path(path)
    if not p.exists():
        return []
    text = p.read_text(errors="ignore")
    if "irealb://" in text:
        # Could be an RTF or just a URL in a file
        if p.suffix.lower() in (".rtf",):
            return parse_irealpro_rtf(p)
        # Plain URL file
        m = re.search(r"irealb://[^\s}]+", text, re.DOTALL)
        if m:
            return parse_irealpro_url(m.group(0).rstrip("}").strip())
    return []


def known_source_locations() -> list[Path]:
    """Places the app will check for a bundled / user-saved iRealPro file."""
    here = Path(__file__).resolve()
    project_root = here.parents[2]  # backend/analysis -> backend -> repo root
    return [
        project_root / "data" / "jazz1460.txt.rtf",
        Path.cwd() / "data" / "jazz1460.txt.rtf",
        Path.cwd() / "jazz1460.txt.rtf",
        project_root / "jazz1460.txt.rtf",
        Path(appdirs.user_config_dir(_APP_NAME, _APP_AUTHOR)) / "jazz1460.txt.rtf",
        Path.home() / "Downloads" / "jazz1460.txt.rtf",
    ]


def cache_is_stale(stds: list[Standard]) -> bool:
    """Detect a pre-Phase-5 cache (no ``chord_string`` field). The v1->v2
    schema migration is handled inside :func:`load_catalog` via the
    top-level ``version`` field, so this only needs to handle the older
    case where every cached row is missing its raw chord_string.
    """
    if not stds:
        return False
    sample = stds[: min(8, len(stds))]
    return all(not getattr(s, "chord_string", "") for s in sample)


def auto_import_if_available() -> list[Standard] | None:
    """If the cache is empty (or stale - missing ``chord_string`` from
    Phase 5) and we can find an iRealPro file in one of the known
    locations, parse + cache it. Returns the standards loaded, or None
    if nothing was found / nothing to do."""
    existing = load_catalog()
    if existing and not cache_is_stale(existing):
        return None
    for src in known_source_locations():
        if src.exists():
            try:
                stds = parse_irealpro_rtf(src) if src.suffix.lower() == ".rtf" \
                    else import_from_path(src)
                if stds:
                    save_catalog(stds)
                    return stds
            except Exception:
                continue
    return None


# ---------------------------------------------------------------------------
# Convenience: convert key string to our internal root for the Changes engine
# ---------------------------------------------------------------------------


def ireal_key_to_root(key: str) -> str:
    """iRealPro key strings like 'F', 'Bb', 'C-' (C minor), 'F#-' (F# minor).
    Strip the trailing '-' and return just the root letter+accidental."""
    if not key:
        return "C"
    k = key.strip()
    if k.endswith("-"):
        k = k[:-1]
    return k

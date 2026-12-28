"""Play with a live bass and brush drummer that follow you.

    python -m backend.live_band                    # asks for a song and tempo
    python -m backend.live_band --bpm 140          # your piano, The Vigilante chart
    python -m backend.live_band --sim              # a recorded take instead of the piano
    python -m backend.live_band --tune "Autumn Leaves" --bpm 160
    python -m backend.live_band --chords "Am7 | D7 | Gmaj7 | Gmaj7"

See LIVE_BAND.md for the Logic setup.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import queue as queue_mod
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from .engine import band_chart
from .engine.band_output import PORT_NAME, BandOutput, band_is_playing, logic_is_running
from .engine.master_clock import ClockStats, MasterClock
from .engine.player_window import PlayerWindow
from .engine.realtime import go_realtime
from .engine.style_reactive import KIT, Intent, ReactiveBand
from .midi import ports
from .midi.input_listener import MidiInputListener
from .midi.simulated_player import SimulatedPlayer, load_take

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
LOGIC_PROJECT = ROOT / "Live Band/Live Band.logicx"
SONG_DIR = ROOT / "logic-arranger/songs/the-vigilante"
DEFAULT_CHART = SONG_DIR / "song.json"
DEFAULT_TAKE = SONG_DIR / "exact-scripts/lead-v2.json"


_lines: queue_mod.Queue[str] = queue_mod.Queue(maxsize=200)


def _printer() -> None:
    while True:
        print(_lines.get(), flush=True)
        _lines.task_done()


def say(line: str) -> None:
    """Print from another thread: a slow terminal must never hold up the beat."""
    try:
        _lines.put_nowait(line)
    except queue_mod.Full:
        pass


def describe(st: Intent, chart: band_chart.Chart) -> str:
    """One status line: what the band heard, and what it will play."""
    i = st.bar_idx % chart.length
    heard = "silence" if st.feel.loudness is None else f"touch {st.feel.loudness:3.0f}, {st.feel.density:4.1f} hits/bar"
    if st.ending:
        return f"{st.bar_idx + 1:4d} {chart.hints[i].section[:12]:12s} you: {heard:24s} band: the ending"
    extra = (f", {st.fill} fill" if st.fill else "") + (", with your accents" if st.hits else "")
    return (f"{st.bar_idx + 1:4d} {chart.hints[i].section[:12]:12s} you: {heard:24s} "
            f"band: level {st.heat:.2f}, swing {st.swing:.2f}, {st.bass} bass, {st.drums}{extra}")


def timing_report(stats: ClockStats) -> str:
    def line(name: str, xs: list[float]) -> str:
        if not xs:
            return f"{name}: nothing measured"
        xs = sorted(xs)
        at = lambda q: xs[min(len(xs) - 1, int(q * len(xs)))]
        return f"{name}: median {at(.5):.2f} ms, 99% under {at(.99):.2f} ms, worst {xs[-1]:.2f} ms ({len(xs)})"
    return line("note lateness", list(stats.late_ms)) + "\n" + line("writing a bar", list(stats.build_ms))


async def play(
    chart: band_chart.Chart,
    output: BandOutput,
    listener: MidiInputListener,
    window: PlayerWindow,
    band: ReactiveBand,
    *,
    bpm: int = 140,
    count_in: int = 2,
    max_bars: int | None = None,
    echo_piano: bool = False,
    stop: asyncio.Event | None = None,
    finish: asyncio.Event | None = None,
    start_bar: int = 0,
    clock_options: dict | None = None,
    on_clock: Callable[[MasterClock], None] | None = None,
) -> ClockStats:
    """Run until ``max_bars`` have played or ``stop`` is set, then silence everything.
    Setting ``finish`` instead lets the band play an ending first. ``on_clock`` is
    handed the clock once it runs, to change tempo or chart while playing."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    stop, finish = stop or asyncio.Event(), finish or asyncio.Event()

    async def listen() -> None:
        while True:
            ev = await queue.get()
            try:
                hear(ev)
            except Exception:  # noqa: BLE001 - one bad moment must not leave the band deaf
                log.exception("could not take in %s", ev)

    def hear(ev: dict) -> None:
        if echo_piano and ev["kind"] == "note_on":
            output.on("piano", ev["pitch"], ev["velocity"])
        elif echo_piano and ev["kind"] == "note_off":
            output.off("piano", ev["pitch"])
        window.feed(ev)
        band.hear(ev)                        # Jam Mode listens here too; a no-op unless following
        if ev["kind"] == "note_on" and window.grid is not None:
            beat = window.beat_at(ev["t_perf"])
            attack = window.last_attack(beat)
            if attack is not None:
                clock.play_now(band.react(attack, beat))

    async def watch_piano() -> None:
        """Say so when the piano is unplugged, and pick it up again when it is back."""
        name, gone = listener.port_name, False
        while name and name in await asyncio.to_thread(ports.list_inputs) or gone:
            await asyncio.sleep(2)
            there = name in await asyncio.to_thread(ports.list_inputs)
            if gone and there:
                await listener.start(loop, queue)
                say(f"     {name} is back")
            elif not gone and not there:
                window.feed({"kind": "gone", "t_perf": time.perf_counter()})
                say(f"     lost {name}: the band plays on, plug it back in")
            gone = not there

    clock = MasterClock(
        **output.clock_callbacks(),
        styles={"reactive": band},
        player=window,
        count_in_keys=(KIT["kick"], KIT["hat"]),
        **(clock_options or {}),
    )

    async def wrap_up() -> None:
        await finish.wait()
        clock.finish()

    helpers = [asyncio.create_task(f()) for f in (listen, wrap_up, watch_piano)]
    waits: list[asyncio.Task] = []
    try:
        await clock.start(
            bars=chart.bars, song_form=chart.song_form, bpm=bpm, beats_per_bar=chart.beats_per_bar,
            style="reactive", count_in_bars=count_in, max_bars=max_bars, start_bar=start_bar,
        )
        if on_clock is not None:
            on_clock(clock)
        if not await listener.start(loop, queue):
            raise RuntimeError(listener.last_error or "could not open the MIDI input")
        waits = [asyncio.create_task(clock.wait()), asyncio.create_task(stop.wait())]
        await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
    finally:
        await clock.stop()
        await listener.stop()
        for t in (*helpers, *waits):
            t.cancel()
        await asyncio.gather(*helpers, *waits, return_exceptions=True)
        output.close()
    return clock.stats


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="live_band", description="A bass player and brush drummer that follow you.")
    what = p.add_mutually_exclusive_group()
    what.add_argument("--chart", type=Path, help="a logic-arranger song.json (default: The Vigilante)")
    what.add_argument("--tune", help="a title from the iReal catalog")
    what.add_argument("--chords", help='for example "Am7 | D7 | Gmaj7 | Gmaj7"')
    p.add_argument("--bpm", type=int, default=140)
    p.add_argument("--count-in", type=int, default=2, choices=(0, 1, 2), help="bars of clicks first")
    p.add_argument("--bars", type=int, help="stop after this many bars (default: loop until Ctrl-C)")
    p.add_argument("--input", help="MIDI input port (default: the Nord)")
    p.add_argument("--sound", choices=("auto", "logic", "builtin"), default="auto",
                   help="auto: Logic if it is open, otherwise the built-in synth")
    p.add_argument("--bass-octave", type=int, choices=(-1, 0, 1), help="shift the bass (default: 1 for Logic, 0 built-in)")
    p.add_argument("--touch", type=float, default=76, help="your normal key velocity to start from; the band learns the real one")
    p.add_argument("--seed", type=int, help="repeat the same band choices")
    p.add_argument("--sim", nargs="?", type=Path, const=DEFAULT_TAKE, help="replay a recorded take instead of the piano")
    p.add_argument("--no-piano", action="store_true", help="with --sim: don't sound the piano")
    a = p.parse_args(argv)
    if not 30 <= a.bpm <= 300:
        p.error("--bpm must be between 30 and 300")
    if a.bars is not None and a.bars < 1:
        p.error("--bars must be at least 1")
    return a


def choose() -> list[str]:
    """Ask what to play, and turn the answers into the usual options."""
    if not logic_is_running() and LOGIC_PROJECT.exists():
        if input("Open Logic with the Live Band project? [Y/n] ").strip().lower() in ("", "y", "yes"):
            subprocess.run(["open", str(LOGIC_PROJECT)], check=False)
            for _ in range(60):
                if logic_is_running():
                    break
                time.sleep(1)
            input("When the project has finished loading, press Return. ")
    while True:
        song = input("Song title, or chords like Am7 | D7 | Gmaj7  [The Vigilante]: ").strip()
        if not song or song.lower() in ("vigilante", "the vigilante"):
            opts = []
            break
        opts = ["--chords", song] if "|" in song else ["--tune", song]
        try:
            band_chart.from_text(song) if "|" in song else band_chart.from_tune(song)
            break
        except band_chart.ChartError as exc:
            print(exc)
    while True:
        bpm = input("Tempo [140]: ").strip() or "140"
        if bpm.isdigit() and 30 <= int(bpm) <= 300:
            return [*opts, "--bpm", bpm]
        print("A number from 30 to 300, please.")


async def main(argv: list[str] | None = None) -> int:
    a = parse_args(argv)
    try:
        if a.tune:
            chart = band_chart.from_tune(a.tune)
        elif a.chords:
            chart = band_chart.from_text(a.chords)
        else:
            chart = band_chart.from_song_json(a.chart or DEFAULT_CHART)
    except (band_chart.ChartError, OSError, KeyError, ValueError) as exc:
        print(f"Chart problem: {exc}", file=sys.stderr)
        return 1

    window = PlayerWindow(a.touch)
    band = ReactiveBand(window, chart.hints, seed=a.seed,
                        on_bar=lambda st: say(describe(st, chart)))
    bars = a.bars
    if a.sim:
        listener: MidiInputListener = SimulatedPlayer(load_take(a.sim, chart.first_tick), lambda: window.grid)
        bars = bars or chart.length
    else:
        # Looked up before our own port exists, so the band can't hear itself.
        name = a.input or ports.find_nord_input()
        if not name or (not a.input and "nord" not in name.lower()):
            print("No Nord found. Turn it on, pick a port with --input, or try --sim.\nInputs: "
                  + (", ".join(ports.list_inputs()) or "none"), file=sys.stderr)
            return 1
        listener = MidiInputListener(name)

    if band_is_playing():
        print("A live band is already playing. Stop that one first (Ctrl-C in its window).", file=sys.stderr)
        return 1
    output = BandOutput(a.bass_octave)
    try:
        sound = output.open(a.sound)
    except RuntimeError as exc:
        print(f"No sound: {exc}", file=sys.stderr)
        return 1
    where = f'MIDI port "{PORT_NAME}" (bass channel 2, drums 10, swirl 11)' if sound == "logic" else "built-in synth"
    print(f"{chart.name}, {chart.length} bars at {a.bpm} BPM. Listening to {listener.port_name}. "
          f"Playing through {where}. Ctrl-C plays an ending; twice stops at once.", flush=True)

    threading.Thread(target=_printer, name="printer", daemon=True).start()
    go_realtime()
    stop, finish = asyncio.Event(), asyncio.Event()

    def ctrl_c() -> None:                    # once: play an ending; twice: stop now
        if finish.is_set():
            stop.set()
        finish.set()

    asyncio.get_running_loop().add_signal_handler(signal.SIGINT, ctrl_c)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    try:
        stats = await play(chart, output, listener, window, band, bpm=a.bpm, count_in=a.count_in,
                           max_bars=bars, echo_piano=bool(a.sim) and not a.no_piano, stop=stop, finish=finish)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    time.sleep(0.1)                          # let the last status lines out
    print(timing_report(stats))
    return 0


if __name__ == "__main__":
    try:
        args = choose() if len(sys.argv) == 1 and sys.stdin.isatty() else sys.argv[1:]
    except (EOFError, KeyboardInterrupt):
        sys.exit(0)
    sys.exit(asyncio.run(main(args)))

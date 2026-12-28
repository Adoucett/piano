import { useEffect, useRef } from "react";
import type { StandardDetail } from "@/lib/api";

type Mutes = { drums: boolean; bass: boolean; piano: boolean };

const ROOT_PC: Record<string, number> = {
  C: 0,
  "C#": 1,
  Db: 1,
  D: 2,
  "D#": 3,
  Eb: 3,
  E: 4,
  F: 5,
  "F#": 6,
  Gb: 6,
  G: 7,
  "G#": 8,
  Ab: 8,
  A: 9,
  "A#": 10,
  Bb: 10,
  B: 11,
};

export function useBrowserBackingTrack({
  standard,
  playing,
  bpm,
  currentBar,
  mutes,
  enabled,
}: {
  standard: StandardDetail | null;
  playing: boolean;
  bpm: number;
  currentBar: number;
  mutes: Mutes;
  enabled: boolean;
}) {
  const ctxRef = useRef<AudioContext | null>(null);
  const lastBarRef = useRef<number | null>(null);

  useEffect(() => {
    if (!playing || !enabled || !standard) {
      lastBarRef.current = null;
      return;
    }
    if (lastBarRef.current === currentBar) return;
    lastBarRef.current = currentBar;

    const AudioCtor = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtor) return;
    const ctx = ctxRef.current ?? new AudioCtor();
    ctxRef.current = ctx;
    void ctx.resume();

    const barIdx = Math.max(0, currentBar - 1);
    const bar = standard.parsed_bars?.[barIdx] ?? (standard.parsed_chords?.[barIdx] ? [standard.parsed_chords[barIdx]] : []);
    if (bar.length === 0) return;

    const beatsPerBar = standard.time_signature?.[0] ?? 4;
    const secPerBeat = 60 / Math.max(20, bpm);
    const now = ctx.currentTime + 0.03;
    const splits = splitBeats(beatsPerBar, bar.length);
    let beatCursor = 0;

    if (!mutes.drums) {
      for (let beat = 0; beat < beatsPerBar; beat++) {
        playKick(ctx, now + beat * secPerBeat, beat === 0 ? 0.28 : 0.16);
        if (beat === 1 || beat === 3) playHat(ctx, now + beat * secPerBeat, 0.14);
      }
    }

    for (let i = 0; i < bar.length; i++) {
      const chord = bar[i];
      const root = chordToBassMidi(chord.display);
      const subBeats = splits[i] ?? 1;
      if (!mutes.bass && root !== null) {
        for (let b = 0; b < subBeats; b++) {
          const pitch = b === 0 ? root : root + (b % 2 === 0 ? 7 : 12);
          playBass(ctx, pitch, now + (beatCursor + b) * secPerBeat, secPerBeat * 0.82);
        }
      }
      if (!mutes.piano) {
        playSoftChord(ctx, chord.display, now + beatCursor * secPerBeat, secPerBeat * Math.max(1, subBeats) * 0.8);
      }
      beatCursor += subBeats;
    }
  }, [standard, playing, bpm, currentBar, mutes, enabled]);

  useEffect(() => {
    if (playing) return;
    const ctx = ctxRef.current;
    ctxRef.current = null;
    lastBarRef.current = null;
    if (ctx) window.setTimeout(() => void ctx.close(), 300);
  }, [playing]);
}

function splitBeats(beatsPerBar: number, count: number): number[] {
  if (count <= 1) return [beatsPerBar];
  if (count === 2) return [Math.ceil(beatsPerBar / 2), Math.floor(beatsPerBar / 2)];
  return Array.from({ length: count }, (_, i) => (i === 0 ? Math.max(1, beatsPerBar - count + 1) : 1));
}

function chordToBassMidi(chord: string): number | null {
  const slash = /\/([A-G][b#]?)/.exec(chord);
  const rootMatch = /^([A-G][b#]?)/.exec(chord);
  const name = slash?.[1] ?? rootMatch?.[1];
  if (!name) return null;
  const pc = ROOT_PC[name];
  return pc === undefined ? null : 36 + pc;
}

function chordTones(chord: string): number[] {
  const root = chordToBassMidi(chord);
  if (root === null) return [];
  const q = chord.toLowerCase();
  if (q.includes("m7b5") || q.includes("ø")) return [root + 15, root + 18, root + 22];
  if (q.includes("m") && !q.includes("maj")) return [root + 15, root + 19, root + 22];
  if (q.includes("7") && !q.includes("maj")) return [root + 16, root + 19, root + 22];
  return [root + 16, root + 19, root + 23];
}

function playBass(ctx: AudioContext, pitch: number, start: number, dur: number) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = "triangle";
  osc.frequency.value = midiHz(pitch);
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(0.22, start + 0.015);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  osc.connect(gain).connect(ctx.destination);
  osc.start(start);
  osc.stop(start + dur + 0.02);
}

function playSoftChord(ctx: AudioContext, chord: string, start: number, dur: number) {
  for (const pitch of chordTones(chord)) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.value = midiHz(pitch);
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(0.025, start + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + dur);
    osc.connect(gain).connect(ctx.destination);
    osc.start(start);
    osc.stop(start + dur + 0.02);
  }
}

function playKick(ctx: AudioContext, start: number, volume: number) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = "sine";
  osc.frequency.setValueAtTime(90, start);
  osc.frequency.exponentialRampToValueAtTime(42, start + 0.12);
  gain.gain.setValueAtTime(volume, start);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.16);
  osc.connect(gain).connect(ctx.destination);
  osc.start(start);
  osc.stop(start + 0.18);
}

function playHat(ctx: AudioContext, start: number, volume: number) {
  const buffer = ctx.createBuffer(1, Math.floor(ctx.sampleRate * 0.04), ctx.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length);
  const src = ctx.createBufferSource();
  const filter = ctx.createBiquadFilter();
  const gain = ctx.createGain();
  src.buffer = buffer;
  filter.type = "highpass";
  filter.frequency.value = 6000;
  gain.gain.value = volume;
  src.connect(filter).connect(gain).connect(ctx.destination);
  src.start(start);
}

function midiHz(pitch: number): number {
  return 440 * Math.pow(2, (pitch - 69) / 12);
}

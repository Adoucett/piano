import { useCallback, useEffect, useRef } from "react";

export type ClickPreset = "beep" | "click" | "clave" | "cowbell" | "soft";

interface UseClickOpts {
  enabled: boolean;
  bpm: number;
  beatsPerBar?: number;
  preset?: ClickPreset;
  volume?: number; // 0..1
}

/**
 * Sample-accurate Web Audio metronome. Schedules clicks ahead of time on the
 * audio thread (look-ahead scheduler pattern). No backend round-trip; zero
 * perceptible latency.
 *
 * Five presets - all built from primitive oscillators + noise so we don't
 * have to bundle audio samples:
 *   - beep    : pure sine, 1 kHz / 800 Hz (downbeat)
 *   - click   : short square click, sharp transient
 *   - clave   : square + filtered noise, woody tone
 *   - cowbell : detuned saw pair (classic 808-cowbell shape)
 *   - soft    : low triangle tick, gentle
 */
export function useWebAudioClick({
  enabled,
  bpm,
  beatsPerBar = 4,
  preset = "click",
  volume = 0.6,
}: UseClickOpts): void {
  const ctxRef = useRef<AudioContext | null>(null);
  const nextNoteTime = useRef<number>(0);
  const beatCounter = useRef<number>(0);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  // Capture latest values without re-creating the scheduler.
  const bpmRef = useRef(bpm);
  const beatsPerBarRef = useRef(beatsPerBar);
  const presetRef = useRef(preset);
  const volumeRef = useRef(volume);
  useEffect(() => {
    bpmRef.current = bpm;
    beatsPerBarRef.current = beatsPerBar;
    presetRef.current = preset;
    volumeRef.current = volume;
  }, [bpm, beatsPerBar, preset, volume]);

  const ensureCtx = useCallback((): AudioContext => {
    if (!ctxRef.current) {
      const Ctx =
        (window as unknown as { AudioContext: typeof AudioContext; webkitAudioContext?: typeof AudioContext })
          .AudioContext ??
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      ctxRef.current = new Ctx();
    }
    return ctxRef.current;
  }, []);

  const scheduleClick = useCallback((ctx: AudioContext, time: number, isDownbeat: boolean) => {
    const master = ctx.createGain();
    master.gain.value = volumeRef.current;
    master.connect(ctx.destination);

    const env = ctx.createGain();
    env.connect(master);

    const p = presetRef.current;
    if (p === "beep") {
      const osc = ctx.createOscillator();
      osc.type = "sine";
      osc.frequency.value = isDownbeat ? 1000 : 800;
      osc.connect(env);
      env.gain.setValueAtTime(0, time);
      env.gain.linearRampToValueAtTime(0.7, time + 0.002);
      env.gain.exponentialRampToValueAtTime(0.0001, time + 0.08);
      osc.start(time);
      osc.stop(time + 0.1);
    } else if (p === "click") {
      const osc = ctx.createOscillator();
      osc.type = "square";
      osc.frequency.value = isDownbeat ? 2400 : 1700;
      osc.connect(env);
      env.gain.setValueAtTime(0, time);
      env.gain.linearRampToValueAtTime(0.9, time + 0.001);
      env.gain.exponentialRampToValueAtTime(0.0001, time + 0.04);
      osc.start(time);
      osc.stop(time + 0.05);
    } else if (p === "clave") {
      const osc = ctx.createOscillator();
      osc.type = "square";
      osc.frequency.value = isDownbeat ? 2200 : 1500;
      osc.connect(env);
      const noise = ctx.createBufferSource();
      const buf = ctx.createBuffer(1, ctx.sampleRate * 0.05, ctx.sampleRate);
      const ch = buf.getChannelData(0);
      for (let i = 0; i < ch.length; i++) ch[i] = (Math.random() * 2 - 1) * 0.3;
      noise.buffer = buf;
      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.value = 1800;
      bp.Q.value = 8;
      noise.connect(bp).connect(env);
      env.gain.setValueAtTime(0, time);
      env.gain.linearRampToValueAtTime(0.7, time + 0.002);
      env.gain.exponentialRampToValueAtTime(0.0001, time + 0.06);
      osc.start(time);
      osc.stop(time + 0.05);
      noise.start(time);
      noise.stop(time + 0.05);
    } else if (p === "cowbell") {
      const o1 = ctx.createOscillator();
      const o2 = ctx.createOscillator();
      o1.type = "square";
      o2.type = "square";
      o1.frequency.value = isDownbeat ? 845 : 800;
      o2.frequency.value = isDownbeat ? 562 : 540;
      const mix = ctx.createGain();
      mix.gain.value = 0.4;
      o1.connect(mix);
      o2.connect(mix);
      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.value = 825;
      bp.Q.value = 1.5;
      mix.connect(bp).connect(env);
      env.gain.setValueAtTime(0, time);
      env.gain.linearRampToValueAtTime(0.6, time + 0.005);
      env.gain.exponentialRampToValueAtTime(0.0001, time + 0.18);
      o1.start(time);
      o2.start(time);
      o1.stop(time + 0.2);
      o2.stop(time + 0.2);
    } else {
      // soft
      const osc = ctx.createOscillator();
      osc.type = "triangle";
      osc.frequency.value = isDownbeat ? 600 : 480;
      osc.connect(env);
      env.gain.setValueAtTime(0, time);
      env.gain.linearRampToValueAtTime(0.4, time + 0.003);
      env.gain.exponentialRampToValueAtTime(0.0001, time + 0.06);
      osc.start(time);
      osc.stop(time + 0.08);
    }
  }, []);

  useEffect(() => {
    if (!enabled) {
      if (timer.current) {
        clearInterval(timer.current);
        timer.current = null;
      }
      return;
    }
    const ctx = ensureCtx();
    if (ctx.state === "suspended") {
      ctx.resume().catch(() => {});
    }
    nextNoteTime.current = ctx.currentTime + 0.05;
    beatCounter.current = 0;

    const lookahead = 25; // ms timer
    const scheduleAhead = 0.1; // seconds we'll commit ahead

    timer.current = setInterval(() => {
      const ctxNow = ctx.currentTime;
      while (nextNoteTime.current < ctxNow + scheduleAhead) {
        const secondsPerBeat = 60.0 / bpmRef.current;
        const isDownbeat = beatCounter.current % beatsPerBarRef.current === 0;
        scheduleClick(ctx, nextNoteTime.current, isDownbeat);
        nextNoteTime.current += secondsPerBeat;
        beatCounter.current++;
      }
    }, lookahead);

    return () => {
      if (timer.current) {
        clearInterval(timer.current);
        timer.current = null;
      }
    };
  }, [enabled, ensureCtx, scheduleClick]);

  // Clean up the AudioContext on unmount.
  useEffect(
    () => () => {
      ctxRef.current?.close().catch(() => {});
      ctxRef.current = null;
    },
    [],
  );
}

export const CLICK_PRESETS: { id: ClickPreset; label: string }[] = [
  { id: "beep", label: "Beep" },
  { id: "click", label: "Click" },
  { id: "clave", label: "Clave" },
  { id: "cowbell", label: "Cowbell" },
  { id: "soft", label: "Soft tick" },
];

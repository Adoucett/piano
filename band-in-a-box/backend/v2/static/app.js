/**
 * NordLM v2 vanilla-JS UI.
 *
 * - Tabs: Standards, Practice, Lessons, Recorder, Library
 * - 88-key SVG keyboard pinned to the bottom (always visible)
 * - All real-time data comes from the WebSocket; we never POST per note.
 */

const $ = (id) => document.getElementById(id);
const PCS_TO_NAME = ["C","C#","D","Eb","E","F","F#","G","Ab","A","Bb","B"];
const PITCH_NAMES = ["C","C#","D","Eb","E","F","F#","G","Ab","A","Bb","B"];

const state = {
  standards: [],
  selectedSlug: null,
  chart: [],
  repertoire: [],
  library: [],
  lastChord: null,
  rollEvents: [], // { p, t, off, v }
  rollOpen: new Map(),
  rollStart: null,
  recordingActive: false,
  pianoRollDirty: false,
};

let keyboard;
let ws;

// Audio context for chimes/buzzers + take playback. Created lazily on first
// user gesture (browsers require interaction before allowing AudioContext).
let audioCtx = null;
function getCtx() {
  if (audioCtx) return audioCtx;
  const C = window.AudioContext || window.webkitAudioContext;
  if (!C) return null;
  audioCtx = new C();
  return audioCtx;
}

// ------------- HTTP helpers -------------
async function get(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`);
  return r.json();
}
async function post(path, body = {}) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`);
  return r.json();
}
async function getText(path) {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`);
  return r.text();
}

// ------------- escape -------------
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function midiToNiceName(p) {
  const oct = Math.floor(p / 12) - 1;
  return PITCH_NAMES[((p % 12) + 12) % 12] + oct;
}

// ------------- tabs -------------
function setTab(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.dataset.view === name));
  if (name === "library") refreshLibrary();
  if (name === "lesson") refreshRepertoire();
}

document.querySelectorAll(".tab").forEach((t) => {
  t.addEventListener("click", () => setTab(t.dataset.tab));
});

// ------------- standards list / chart -------------
async function loadStandards() {
  const data = await get("/api/v2/standards");
  state.standards = data.standards;
  $("standardsCount").textContent = `${data.count.toLocaleString()} tunes`;
  renderStandards();
}

function renderStandards() {
  const q = $("searchInput").value.trim().toLowerCase();
  const list = $("standardsList");
  const rows = state.standards
    .filter((s) =>
      !q ||
      s.title.toLowerCase().includes(q) ||
      (s.composer || "").toLowerCase().includes(q),
    )
    .slice(0, 400);
  list.innerHTML = "";
  for (const s of rows) {
    const btn = document.createElement("button");
    btn.className = "row" + (state.selectedSlug === s.slug ? " active" : "");
    btn.innerHTML = `<strong>${escapeHtml(s.title)}</strong>
      <span>${escapeHtml(s.composer || "—")} · ${escapeHtml(s.key || "")} · ${escapeHtml(s.style || "")}</span>`;
    btn.onclick = () => selectStandard(s.slug);
    list.appendChild(btn);
  }
}

async function selectStandard(slug) {
  const r = await post(`/api/v2/standards/${encodeURIComponent(slug)}/select`);
  state.selectedSlug = slug;
  state.chart = r.chart || [];
  $("standardTitle").textContent = r.standard.title;
  if (r.standard.bpm && r.standard.bpm > 0) {
    $("bpmInput").value = r.standard.bpm;
  }
  renderStandards();
  renderChart();
}

function renderChart(currentBar = 0) {
  const grid = $("chartGrid");
  grid.innerHTML = "";
  for (const bar of state.chart) {
    const el = document.createElement("div");
    el.className = "bar" + (bar.bar === currentBar ? " current" : "");
    el.innerHTML = `<div class="barNum">${bar.bar}</div>
      <div class="chords">${bar.chords.map(escapeHtml).join(" · ")}</div>`;
    el.onclick = () => post("/api/v2/seek", { bar: bar.bar }).catch(() => {});
    grid.appendChild(el);
  }
}

// ------------- voicings & coaching -------------
let voicingChordCache = null;
let coachChordCache = null;

async function refreshVoicings(chord, panelId, activeId) {
  if (!chord) return;
  if (voicingChordCache === chord) {
    // re-render with new active
    const panel = $(panelId);
    panel.querySelectorAll(".voicing").forEach((v) => {
      v.classList.toggle("active", v.dataset.id === activeId);
    });
    return;
  }
  voicingChordCache = chord;
  try {
    const d = await get(`/api/v2/voicings/${encodeURIComponent(chord)}`);
    renderVoicings(panelId, d.voicings || [], activeId);
  } catch (_) {
    /* ignore */
  }
}

function renderVoicings(panelId, voicings, activeId) {
  const panel = $(panelId);
  panel.innerHTML = "";
  for (const v of voicings) {
    const card = document.createElement("div");
    card.className = "voicing" + (v.id === activeId ? " active" : "");
    card.dataset.id = v.id;
    const pretty = v.pitches.map(midiToNiceName).join(" ");
    card.innerHTML = `
      <div class="vrow">
        <div class="vlabel">${escapeHtml(v.label)}</div>
        <div class="vpitches">${escapeHtml(pretty)}</div>
      </div>
      <div class="vdesc">${escapeHtml(v.description || "")}</div>
      <svg class="miniKb" viewBox="0 0 252 36" preserveAspectRatio="none"></svg>`;
    drawMini(card.querySelector("svg"), v.pitches);
    card.onclick = () => {
      $("voicingSelect").value = v.id;
      // The next play call will use it; if currently playing, restart.
      post("/api/v2/play", { voicing: v.id }).catch(() => {});
    };
    panel.appendChild(card);
  }
}

function drawMini(svg, pitches) {
  // 24-key (C3..C5) mini keyboard
  const W = 12;
  const H = 36;
  const BW = 8;
  const BH = 22;
  const lo = 48;
  const hi = 72;
  const set = new Set(pitches.map((p) => p));
  let whiteIdx = 0;
  const ns = "http://www.w3.org/2000/svg";
  for (let p = lo; p <= hi; p++) {
    const pc = ((p % 12) + 12) % 12;
    const isWhite = [0,2,4,5,7,9,11].includes(pc);
    if (!isWhite) continue;
    const x = whiteIdx * W;
    const r = document.createElementNS(ns, "rect");
    r.setAttribute("x", x + 0.5);
    r.setAttribute("y", 0);
    r.setAttribute("width", W - 1);
    r.setAttribute("height", H);
    r.setAttribute("fill", set.has(p) ? "#0d9488" : "#f5f5f4");
    r.setAttribute("stroke", "#1f2937");
    svg.appendChild(r);
    whiteIdx += 1;
  }
  whiteIdx = 0;
  for (let p = lo; p <= hi; p++) {
    const pc = ((p % 12) + 12) % 12;
    const isWhite = [0,2,4,5,7,9,11].includes(pc);
    if (isWhite) { whiteIdx += 1; continue; }
    const x = whiteIdx * W - BW / 2;
    const r = document.createElementNS(ns, "rect");
    r.setAttribute("x", x);
    r.setAttribute("y", 0);
    r.setAttribute("width", BW);
    r.setAttribute("height", BH);
    r.setAttribute("fill", set.has(p) ? "#14b8a6" : "#0a0c11");
    r.setAttribute("stroke", "#000");
    svg.appendChild(r);
  }
}

async function refreshCoaching(chord) {
  if (!chord) return;
  if (coachChordCache === chord) return;
  coachChordCache = chord;
  try {
    const d = await get(`/api/v2/coach/${encodeURIComponent(chord)}`);
    const panel = $("coachPanel");
    panel.innerHTML = `
      <div class="crow"><div class="ck">scale</div><div class="cv">${escapeHtml(d.scale || "")}</div></div>
      <div class="crow"><div class="ck">guide tones</div><div class="cv">${(d.guide_tones || []).join(" · ")}</div></div>
      <div class="crow"><div class="ck">color tones</div><div class="cv">${(d.color_tones || []).join(" · ")}</div></div>
      <div class="crow"><div class="ck">scale tones</div><div class="cv">${(d.scale_tones || []).join(" · ")}</div></div>
      ${d.alternatives && d.alternatives.length ? `<div class="crow"><div class="ck">alternates</div><div class="cv">${d.alternatives.join(" · ")}</div></div>` : ""}
    `;
  } catch (_) {
    $("coachPanel").innerHTML = "";
  }
}

// ------------- repertoire -------------
async function refreshRepertoire() {
  if (state.repertoire.length) return renderRepertoire();
  try {
    const d = await get("/api/v2/repertoire");
    state.repertoire = d.pieces || [];
  } catch (_) { state.repertoire = []; }
  renderRepertoire();
}

function renderRepertoire() {
  const q = $("repSearch").value.trim().toLowerCase();
  const list = $("repList");
  list.innerHTML = "";
  const rows = state.repertoire
    .filter((p) =>
      !q ||
      p.title.toLowerCase().includes(q) ||
      p.composer.toLowerCase().includes(q) ||
      (p.set_name || "").toLowerCase().includes(q),
    )
    .slice(0, 200);
  for (const p of rows) {
    const btn = document.createElement("button");
    btn.className = "row";
    btn.innerHTML = `<strong>${escapeHtml(p.title)}</strong>
      <span>${escapeHtml(p.composer)} · ${escapeHtml(p.catalog || "")} · ${escapeHtml(p.key || "")}${p.cached ? " · cached" : ""}</span>`;
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await post("/api/v2/lesson/load", { piece_id: p.id, bars: "1-8" });
        $("lessonTitle").textContent = `${p.composer} - ${p.title}`;
      } catch (e) {
        alert(`Could not load: ${e.message || e}`);
      } finally {
        btn.disabled = false;
      }
    };
    list.appendChild(btn);
  }
}

// ------------- library -------------
async function refreshLibrary() {
  try {
    const d = await get("/api/v2/library");
    state.library = d.entries || [];
  } catch (_) { state.library = []; }
  renderLibrary();
}

function renderLibrary() {
  const list = $("libList");
  list.innerHTML = "";
  if (state.library.length === 0) {
    list.innerHTML = `<div style="padding:18px;color:var(--muted)">No saved recordings yet.</div>`;
    return;
  }
  for (const e of state.library) {
    const row = document.createElement("div");
    row.className = "row";
    row.style.display = "flex";
    row.style.alignItems = "center";
    row.style.gap = "8px";
    row.innerHTML = `<div style="flex:1"><strong>${escapeHtml(e.title)}</strong>
      <span>${e.bars || 0} bars · ${e.bpm || "—"} bpm</span></div>`;
    const playBtn = document.createElement("button");
    playBtn.textContent = "Load";
    playBtn.onclick = async () => {
      const r = await post(`/api/v2/library/${encodeURIComponent(e.filename)}/load`);
      if (r.packet) {
        // Fill the chatmidi text area for inspection.
        $("chatmidiText").value = JSON.stringify(r.packet, null, 2);
        setTab("recorder");
      }
    };
    const delBtn = document.createElement("button");
    delBtn.textContent = "✕";
    delBtn.onclick = async () => {
      if (!confirm(`Delete ${e.title}?`)) return;
      await fetch(`/api/v2/library/${encodeURIComponent(e.filename)}`, { method: "DELETE" });
      refreshLibrary();
    };
    row.appendChild(playBtn);
    row.appendChild(delBtn);
    list.appendChild(row);
  }
}

// ------------- piano roll -------------
const ROLL_WINDOW_MS = 12000;
let rollAnimRequested = false;
const roll = $("pianoRoll");
const rollCtx = roll ? roll.getContext("2d") : null;

function ensurePianoRollSize() {
  const dpr = window.devicePixelRatio || 1;
  const rect = roll.getBoundingClientRect();
  const w = Math.max(800, Math.floor(rect.width * dpr));
  const h = Math.max(160, Math.floor(rect.height * dpr));
  if (roll.width !== w || roll.height !== h) {
    roll.width = w;
    roll.height = h;
  }
}

function drawPianoRoll() {
  rollAnimRequested = false;
  if (!rollCtx) return;
  ensurePianoRollSize();
  const w = roll.width;
  const h = roll.height;
  rollCtx.fillStyle = "#06080f";
  rollCtx.fillRect(0, 0, w, h);

  const lo = 21, hi = 108;
  const span = hi - lo + 1;
  const rowH = h / span;
  rollCtx.fillStyle = "#0f1626";
  for (let p = lo; p <= hi; p++) {
    if (p % 12 !== 0) continue;
    const y = h - (p - lo + 1) * rowH;
    rollCtx.fillRect(0, y, w, 1);
  }

  // Active recording: timeline scrolls right
  const now = state.recordingActive
    ? performance.now()
    : (state.rollEvents.length
        ? state.rollEvents[state.rollEvents.length - 1].t + (state.rollEvents[state.rollEvents.length - 1].off ?? 0)
        : performance.now());
  const start = now - ROLL_WINDOW_MS;
  for (const ev of state.rollEvents) {
    const t1 = ev.off ?? now;
    if (t1 < start) continue;
    const x0 = ((Math.max(ev.t, start) - start) / ROLL_WINDOW_MS) * w;
    const x1 = ((Math.min(t1, now) - start) / ROLL_WINDOW_MS) * w;
    const y = h - (ev.p - lo + 1) * rowH;
    const lit = ev.off == null;
    rollCtx.fillStyle = lit ? "#5eead4" : `rgba(45,212,191,${0.3 + Math.min(0.4, ev.v / 200)})`;
    rollCtx.fillRect(x0, y, Math.max(2, x1 - x0), Math.max(2, rowH - 1));
  }

  // now-line
  rollCtx.strokeStyle = "#fbbf24";
  rollCtx.lineWidth = 1.5;
  rollCtx.beginPath();
  rollCtx.moveTo(w - 1, 0);
  rollCtx.lineTo(w - 1, h);
  rollCtx.stroke();
}

function requestRollFrame() {
  if (rollAnimRequested) return;
  rollAnimRequested = true;
  requestAnimationFrame(drawPianoRoll);
}

// rAF loop only while recording or visible take exists
setInterval(() => {
  const tab = document.querySelector(".tab.active")?.dataset.tab;
  if (tab === "recorder" && (state.recordingActive || state.rollEvents.length)) {
    requestRollFrame();
  }
}, 60);

function pruneRoll() {
  const cutoff = performance.now() - ROLL_WINDOW_MS - 1000;
  if (state.rollEvents.length > 4000) {
    state.rollEvents = state.rollEvents.filter((ev) => (ev.off ?? ev.t) >= cutoff);
  }
}
setInterval(pruneRoll, 4000);

// ------------- chat midi text -------------
async function refreshChatmidi() {
  try {
    const txt = await getText("/api/v2/record/chatmidi.txt");
    $("chatmidiText").value = txt;
  } catch (_) { /* ignore */ }
}

// ------------- audio feedback (chime/buzz, take playback) -------------
function chime(kind) {
  const ctx = getCtx();
  if (!ctx) return;
  const now = ctx.currentTime;
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  if (kind === "ok") {
    osc.type = "sine"; osc.frequency.value = 980;
  } else {
    osc.type = "sawtooth"; osc.frequency.value = 140;
  }
  gain.gain.value = 0;
  gain.gain.linearRampToValueAtTime(0.07, now + 0.005);
  gain.gain.linearRampToValueAtTime(0, now + (kind === "ok" ? 0.16 : 0.22));
  osc.connect(gain).connect(ctx.destination);
  osc.start(now);
  osc.stop(now + 0.3);
}

// ------------- transport buttons -------------
$("playBtn").onclick = async () => {
  await post("/api/v2/play", {
    bpm: Number($("bpmInput").value || 100),
    feel: $("feelSelect").value,
    voicing: $("voicingSelect").value,
    play_drums: $("muteDrums").checked,
    play_bass: $("muteBass").checked,
    play_piano: $("mutePiano").checked,
  });
};
$("stopBtn").onclick = () => post("/api/v2/stop").catch(() => {});
$("recordBtn").onclick = async () => {
  if (state.recordingActive) {
    await post("/api/v2/record/stop");
    $("recordBtn").classList.remove("active");
    $("recordBtn").textContent = "Record";
    state.recordingActive = false;
    refreshChatmidi();
  } else {
    state.rollEvents = [];
    state.rollOpen = new Map();
    state.rollStart = performance.now();
    await post("/api/v2/record/start");
    $("recordBtn").classList.add("active");
    $("recordBtn").textContent = "Stop";
    state.recordingActive = true;
    setTab("recorder");
  }
};

$("recPlayBtn").onclick = () => post("/api/v2/record/play").catch(() => {});
$("panicBtn").onclick = () => post("/api/v2/panic").catch(() => {});
$("recClearBtn").onclick = async () => {
  await post("/api/v2/record/clear").catch(() => {});
  state.rollEvents = [];
  state.rollOpen = new Map();
  $("chatmidiText").value = "";
  drawPianoRoll();
};
$("recCopyBtn").onclick = async () => {
  await refreshChatmidi();
  await navigator.clipboard.writeText($("chatmidiText").value);
  const btn = $("recCopyBtn");
  const prev = btn.textContent;
  btn.textContent = "Copied!";
  setTimeout(() => (btn.textContent = prev), 1200);
};
$("recSaveBtn").onclick = async () => {
  const title = prompt("Recording title:", `Take ${new Date().toLocaleString()}`);
  if (!title) return;
  await post("/api/v2/library/save", { title });
  alert("Saved to library");
};

$("libRefresh").onclick = refreshLibrary;
$("repSearch").addEventListener("input", renderRepertoire);
$("searchInput").addEventListener("input", renderStandards);

// Standards mute checkboxes / feel / voicing — push without restarting
function applyTransportSettings() {
  // The play endpoint accepts partial; we only push if currently playing
  if (!engineState?.playing) return;
  post("/api/v2/play", {
    bpm: engineState.bpm,
    feel: $("feelSelect").value,
    voicing: $("voicingSelect").value,
    play_drums: $("muteDrums").checked,
    play_bass: $("muteBass").checked,
    play_piano: $("mutePiano").checked,
  });
}
$("feelSelect").onchange = applyTransportSettings;
$("voicingSelect").onchange = applyTransportSettings;
$("muteDrums").onchange = applyTransportSettings;
$("muteBass").onchange = applyTransportSettings;
$("mutePiano").onchange = applyTransportSettings;

// Lesson buttons
$("lessonResetBtn").onclick = () => post("/api/v2/lesson/reset");
$("lessonBackBtn").onclick = () => post("/api/v2/lesson/back");
$("lessonSkipBtn").onclick = () => post("/api/v2/lesson/skip");
$("lessonStopBtn").onclick = () => post("/api/v2/lesson/stop");

// Spacebar = play/stop
window.addEventListener("keydown", (e) => {
  const tag = (e.target && e.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (e.code === "Space") {
    e.preventDefault();
    (engineState?.playing ? $("stopBtn") : $("playBtn")).click();
  } else if (e.key === "Escape") {
    e.preventDefault();
    $("panicBtn").click();
  } else if (e.key === "1") setTab("standards");
  else if (e.key === "2") setTab("practice");
  else if (e.key === "3") setTab("lesson");
  else if (e.key === "4") setTab("recorder");
  else if (e.key === "5") setTab("library");
});

// If the page is closing, fire-and-forget a panic so the backend doesn't
// keep the band looping after the tab is gone. WebSocket disconnect on
// the server also handles this, but sending one extra is cheap.
window.addEventListener("beforeunload", () => {
  try {
    navigator.sendBeacon?.("/api/v2/panic");
  } catch (_) { /* ignore */ }
});

// ------------- websocket / state -------------
let engineState = null;
function applyState(s) {
  engineState = s;
  // status badges
  $("statusBadge").className = "badge " + (s.playing ? "live" : "");
  $("statusBadge").textContent = s.playing ? "playing" : (s.recording ? "recording" : "idle");
  $("midiBadge").textContent = "midi: " + (s.midi_in ? "in" : (s.midi_out ? "out" : "none"));
  $("audioBadge").textContent = "audio: " + (s.audio_live ? "live" : "off");
  $("currentChord").textContent = s.current_chord || "—";
  $("currentScale").textContent = s.current_scale || "—";
  $("currentBar").textContent = s.current_bar || "—";
  $("detectedChord").textContent = s.detected_chord || "—";
  $("freeChord").textContent = s.detected_chord || "—";
  $("freeScale").textContent = s.detected_scale || "—";
  $("recCount").textContent = `${s.recorded_count || 0} events`;
  $("recStatus").textContent = s.recording ? "recording…" : "idle";
  if (typeof s.bpm === "number" && !document.activeElement?.id?.includes("bpmInput")) {
    $("bpmInput").value = s.bpm;
  }
  if (s.feel) $("feelSelect").value = s.feel;
  if (s.voicing_style) $("voicingSelect").value = s.voicing_style;
  $("muteDrums").checked = !!s.play_drums;
  $("muteBass").checked = !!s.play_bass;
  $("mutePiano").checked = !!s.play_piano;

  // keyboard
  keyboard.setHeld(s.held || {});
  keyboard.setScale(s.current_scale_pcs || [], rootPc(s.current_scale_root));
  keyboard.setVoicing(s.current_voicing_pitches || []);
  keyboard.setTargets(s.lesson_active ? (s.lesson_expected || []) : []);

  // chart highlight
  renderChart(s.current_bar || 0);

  // voicings + coach for the current chord (debounced via cache key)
  const chord = s.current_chord || s.detected_chord;
  if (chord && chord !== state.lastChord) {
    state.lastChord = chord;
    refreshVoicings(chord, "voicingPanel", s.voicing_style);
    refreshVoicings(chord, "freeVoicings", s.voicing_style);
    refreshCoaching(chord);
  }

  // lesson stats
  $("lessonStep").textContent = `${(s.lesson_idx || 0) + 1} / ${Math.max(s.lesson_total || 0, 1)}`;
  $("lessonHits").textContent = s.lesson_hits || 0;
  $("lessonMisses").textContent = s.lesson_misses || 0;
  $("lessonStreak").textContent = s.lesson_streak || 0;
  $("lessonExpected").textContent = (s.lesson_expected || []).map(midiToNiceName).join(" · ") || "—";
  if (s.lesson_title) $("lessonTitle").textContent = s.lesson_title;

  // recording state
  if (s.recording !== state.recordingActive) {
    state.recordingActive = !!s.recording;
    $("recordBtn").classList.toggle("active", state.recordingActive);
    $("recordBtn").textContent = state.recordingActive ? "Stop" : "Record";
  }
}

function rootPc(name) {
  if (!name) return null;
  const map = {C:0,"C#":1,Db:1,D:2,"D#":3,Eb:3,E:4,F:5,"F#":6,Gb:6,G:7,"G#":8,Ab:8,A:9,"A#":10,Bb:10,B:11};
  return map[name] ?? null;
}

function handleMidiEvent(ev) {
  // Update piano-roll buffer locally for crisp rendering.
  if (!ev || typeof ev.pitch !== "number") return;
  const t = performance.now();
  if (ev.kind === "note_on" && ev.velocity > 0) {
    const evt = { p: ev.pitch, t, off: null, v: ev.velocity };
    state.rollEvents.push(evt);
    state.rollOpen.set(ev.pitch, evt);
    requestRollFrame();
  } else {
    const open = state.rollOpen.get(ev.pitch);
    if (open) { open.off = t; state.rollOpen.delete(ev.pitch); }
    requestRollFrame();
  }
}

function handleLesson(msg) {
  const r = msg.result || {};
  if (r.correct || r.advanced) {
    if ($("lessonChime").checked) chime("ok");
  } else if (!r.correct) {
    if ($("lessonBuzz").checked) chime("bad");
  }
}

function connectWs() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(`${proto}//${location.host}/ws/v2`);
  ws.onmessage = (event) => {
    let msg;
    try { msg = JSON.parse(event.data); } catch { return; }
    if (msg.state) applyState(msg.state);
    if (msg.type === "midi" && msg.event) handleMidiEvent(msg.event);
    if (msg.type === "lesson") handleLesson(msg);
  };
  ws.onclose = () => setTimeout(connectWs, 600);
}

// ------------- boot -------------
keyboard = new PianoKeyboard($("keyboard"));
loadStandards().catch((err) => console.warn("standards load failed", err));
connectWs();
window.addEventListener("resize", () => requestRollFrame());

// On stop-recording or any recorded state change, refresh ChatMIDI text.
let lastRecCount = 0;
setInterval(() => {
  if (!engineState) return;
  const c = engineState.recorded_count || 0;
  if (c !== lastRecCount && !engineState.recording) {
    lastRecCount = c;
    refreshChatmidi();
  } else if (c !== lastRecCount) {
    lastRecCount = c;
  }
}, 800);

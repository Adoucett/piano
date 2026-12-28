// Band Box: everything on the screen. The server holds the truth ("state"); this
// draws it and sends requests. Nothing here keeps time: bars arrive with the
// moment they sound, and the picture is drawn from that.

const $ = (s, el = document) => el.querySelector(s);
const el = (tag, props = {}, ...kids) => {
  const e = Object.assign(document.createElement(tag), props);
  for (const [k, v] of Object.entries(props)) if (k.startsWith("aria-") || k.startsWith("data-") || k === "role") e.setAttribute(k, v);
  e.append(...kids.filter(k => k != null));
  return e;
};
const PCS = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const pc = n => (PCS[n[0]] + (n[1] === "#" ? 1 : n[1] === "b" ? 11 : 0)) % 12;
const MAJOR = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
const MINOR = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"];
const pretty = s => s.replace(/b/g, "♭").replace(/#/g, "♯");
// The same, with flats and sharps sized to sit in the condensed type.
const signs = s => pretty(s).split(/([♭♯])/).filter(Boolean).map(x => /[♭♯]/.test(x) ? el("span", { className: "sign" }, x) : x);
const REPEAT = `<svg viewBox="0 0 34 24" aria-label="same again"><path d="M9 22 25 2" stroke="currentColor" stroke-width="3.4"/><circle cx="8.5" cy="7" r="2.9" fill="currentColor"/><circle cx="25.5" cy="17" r="2.9" fill="currentColor"/></svg>`;

let lib, S = null, ws, tab = "songs", view = "chart";
let genres = {}, starred = new Set(), times = null, drag = null;

// ---------------------------------------------------------------- talking to the server

async function api(path, body, method) {
  const form = body instanceof FormData;
  const r = await fetch(path, body === undefined ? { method: method || "GET" } : { method: method || "POST", body: form ? body : JSON.stringify(body), headers: form ? {} : { "Content-Type": "application/json" } });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || "That did not work.");
  return data;
}
const send = (what, data = {}) => ws?.readyState === 1 && ws.send(JSON.stringify({ do: what, ...data }));

function connect() {
  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = e => { const m = JSON.parse(e.data); on[m.type]?.(m); };
  ws.onclose = () => { toast("Lost the band. Trying again."); setTimeout(connect, 1000); };
}

let guess = null;
function drawGuess() {
  const box = $("#guess"), m = guess;
  box.hidden = !S?.listen;
  if (box.hidden) return;
  const pct = v => `${Math.round(100 * (v || 0))}%`;
  const say = {
    unknown: "Nothing I know, or not enough yet.", listening: "Listening.", off: m?.problem || "Starting.",
    ambiguous: "One of several tunes with the same changes:", song: "Sounds like this, somewhere in the form:", located: "Sounds like this:",
  }[m?.status || "off"];
  const show = ["ambiguous", "song", "located"].includes(m?.status) ? m.candidates : [];
  box.replaceChildren(el("span", {}, say), ...show.map(c => {
    const bars = c.bars || [], where = !bars.length ? "" : bars.length === 1 ? `, bar ${bars[0] + 1}` : `, bar ${bars.slice(0, 4).map(b => b + 1).join(" or ")}`;
    return el("button", { type: "button", className: "quiet", disabled: S.playing !== "stopped", title: S.playing === "stopped" ? "Put it on the stand. Nothing starts to play." : "Stop the band first",
      onclick: () => send("load_guess", { id: c.song_id, shift: c.shift }) }, `${c.title} in ${pretty(c.key)}${where}`);
  }));
  if (show.length) box.append(el("span", {}, `Tune ${pct(m.confidence.song)}, key ${pct(m.confidence.key)}, place ${pct(m.confidence.position)}, pulse ${pct(m.confidence.pulse)}`));
}

let toastTimer;
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("#toast").classList.remove("show"), 4500);
}

// ---------------------------------------------------------------- what arrives

let version = null;
const on = {
  hello(m) { if (version && version !== m.version) location.reload(); version = m.version; },
  state(m) {
    const before = S;
    S = m;
    if (S.playing === "stopped" && before && before.playing !== "stopped") { now = null; count = null; energy.length = 0; plans.clear(); }
    draw(before);
  },
  bar(m) { now = m; count = null; if (S) { S.at = m; if (Number($("#bpm").value) !== m.bpm && document.activeElement !== $("#bpm")) $("#bpm").value = m.bpm; } showBar(); drawPeople(); },
  count(m) { count = m; },
  plan(m) { plans.set(m.bar, m); for (const k of plans.keys()) if (k < m.bar - 4 || k > m.bar) plans.delete(k); heard(m); },
  session(m) { if (S) { S.session = m; drawSession(); } },
  no_track(m) { openStrip = m.slot; noTrack = m; setView(innerWidth > 1180 ? view : "booth"); stripStamp = ""; drawStrips(); stripEls[m.slot]?.scrollIntoView({ block: "nearest" }); },
  frame(m) {
    for (const [slot, v] of Object.entries(m.hits)) hits[slot] = Math.max(hits[slot] || 0, v / 127);
    for (const [k, v] of m.keys) keyEls[k]?.classList.toggle("down", v > 0);
  },
  mine(m) { lib.mine = m.songs; if (tab === "mine") drawList(); },
  favourites(m) { starred = new Set(m.ids); drawStar(); if ($("#by-star").getAttribute("aria-pressed") === "true") drawList(); },
  problem(m) { toast(m.text); },
  guess(m) { guess = m; drawGuess(); },
  leader(m) { if (S) { S.ai = m; drawLeader(); } },
  leader_log(m) { const i = decided.findIndex(d => d.id === m.line.id); if (i < 0) decided.push(m.line); else decided[i] = m.line; drawDecided(); },
  talk(m) { talked.push(m.line); drawTalk(); },
  talk_all(m) { talked = m.lines; decided = m.log; drawTalk(); drawDecided(); },
  talking(m) { $("#talk").classList.toggle("busy", m.on); $("#talk-go").disabled = m.on; $("#talk-go").textContent = m.on ? m.text || "Thinking" : "Send"; },
  take(m) {
    const length = `${Math.floor(m.seconds / 60)}:${String(Math.floor(m.seconds % 60)).padStart(2, "0")}`;
    toast(`Saved ${length} with ${m.notes} of your notes${m.complete ? "" : ". INCOMPLETE: " + m.problems.map(p => p.text).join(", ")}. ${m.path.split("/").slice(-4).join("/")}`);
  },
  listening(m) { listening(m); },
  studying(m) { studying(m); },
};

// ---------------------------------------------------------------- the clock's picture

let now = null, count = null;
const hits = {}, energy = [];
let hereEl = null, lastBeat = -1;

/** Keep a bar in sight, with the lines after it. Measured on screen: a bar's own offset counts from its line. */
function reveal(bar) {
  const c = $("#chart"), box = c.getBoundingClientRect(), b = bar.getBoundingClientRect();
  const top = b.top - box.top, room = c.clientHeight;
  if (top < 4 || top + b.height * 2.6 > room) c.scrollTo({ top: Math.max(0, c.scrollTop + top - Math.min(room * .2, b.height * 1.4)), behavior: "smooth" });
}
function showBar() {
  hereEl?.classList.remove("here");
  hereEl = null;
  if (!now || !S) return;
  if (shownPrint !== now.printed && S.printed[now.printed] && now.rev === S.rev) drawChart(now.printed);
  hereEl = $(`#chart .bar[data-i="${now.bar}"]`);
  if (hereEl) {
    hereEl.classList.add("here");
    reveal(hereEl);
  }
}

function chordAt(bar, beat, printed) {
  const text = S.printed[printed]?.bars[bar];
  if (!text) return "";
  return spread(text.split(" "), beat, S.meter);
}
function spread(c, beat, m) {
  const lens = c.length === 1 ? [m] : c.length === 2 ? [m - (m >> 1), m >> 1] : [m - c.length + 1, ...Array(c.length - 1).fill(1)];
  let t = 0;
  for (let i = 0; i < c.length; i++) { t += lens[i]; if (beat < t) return c[i]; }
  return c.at(-1);
}

function frame() {
  requestAnimationFrame(frame);
  if (!S) return;
  const t = Date.now() / 1000;
  let beat = -1;
  if (count) beat = Math.floor((t - count.at) / count.spb) < 1 ? count.beat - 1 : -1;
  else if (now && S.playing !== "stopped") {
    const pos = Math.max(0, Math.min(now.meter - .001, (t - now.at) / now.spb));
    beat = Math.floor(pos);
    const sweep = hereEl && $(".sweep", hereEl);
    if (sweep) sweep.style.transform = `scaleX(${pos / now.meter})`;
  } else if (times && video.at != null) follow();
  if (beat !== lastBeat) {
    lastBeat = beat;
    [...$("#beats").children].forEach((b, i) => b.classList.toggle("on", beat >= 0 && i === beat % $("#beats").children.length));
    drawNow(beat);
  }
  for (const s of S.strips) {
    const e = stripEls[s.slot];
    if (e && hits[s.slot] !== undefined) { e.style.setProperty("--hit", hits[s.slot].toFixed(2)); cardEls[s.slot]?.e.style.setProperty("--hit", hits[s.slot].toFixed(2)); hits[s.slot] = hits[s.slot] < .02 ? undefined : hits[s.slot] * .88; }
  }
}

let toneOf = "";
function drawNow(beat) {
  const playing = now && S.playing !== "stopped";
  let a = "", b = "";
  if (playing) {
    const own = plans.get(now.n);            // in a jam: what the band really plays, not what is printed
    a = own?.away ? spread(own.chords, beat, now.meter) : chordAt(now.bar, beat, now.printed);
    const end = S.loop ? S.loop[1] : S.printed[now.printed].bars.length;
    for (let i = beat + 1, bar = now.bar, k = 0; k < 24 && !b; k++, i++) {
      if (i >= now.meter) { i = 0; bar = bar + 1 >= end ? (S.loop ? S.loop[0] : S.song.intro || 0) : bar + 1; }
      if (S.mode === "free") break;
      const c = chordAt(bar, i, now.printed);
      if (c !== a) b = c;
    }
  } else if (count) a = String(count.beat);
  else a = chordAt(S.cue || (S.loop?.[0] ?? 0), 0, 0);
  $("#now-chord").replaceChildren(...chordNodes(a));
  $("#next-chord").replaceChildren(...(b ? ["then ", ...chordNodes(b)] : []));
  if (a !== toneOf) { toneOf = a; const t = tones(a); keyEls.forEach((k, i) => k?.classList.toggle("tone", t.has(i % 12))); }
}

// ---------------------------------------------------------------- chords

function chordNodes(c) {
  const m = /^([A-G][b#]?)([^/]*)(?:\/(.+))?$/.exec(c);
  if (!m) return [c];
  let q = m[2].replace(/^maj7?|^\^7?/, x => /7|^\^/.test(x) ? "Δ" : "").replace(/^m7b5/, "ø").replace(/^mmaj7|^m\^7/, "–Δ").replace(/^dim7?/, "°").replace(/^m(?!aj)/, "–").replace(/^aug/, "+");
  const out = [...signs(m[1])];
  if (q.startsWith("–")) { out.push("–"); q = q.slice(1); }
  if (q) out.push(el("sup", {}, ...signs(q)));
  if (m[3]) out.push(el("u", {}, "/", ...signs(m[3])));
  return out;
}

function tones(c) {
  const m = /^([A-G][b#]?)([^/]*)/.exec(c);
  if (!m) return new Set();
  const q = m[2], r = pc(m[1]);
  const minor = /^m(?!aj)/.test(q), dim = /^dim/.test(q), half = /^m7b5/.test(q), sus = /sus/.test(q);
  const n = dim ? [0, 3, 6, 9] : half ? [0, 3, 6, 10] : [0, sus ? 5 : minor ? 3 : 4, /b5/.test(q) ? 6 : /aug|\+|#5/.test(q) ? 8 : 7];
  if (!dim && !half) n.push(/maj|\^/.test(q) ? 11 : /6/.test(q) ? 9 : /7|9|11|13|alt/.test(q) ? 10 : 0);
  return new Set(n.map(x => (x + r) % 12));
}

// ---------------------------------------------------------------- the chart

let shownPrint = -1, shownKey = "";
function drawChart(k) {
  const sheet = S.printed[k] || S.printed[0], bars = sheet.bars, marks = S.song.marks || {};
  shownPrint = S.printed[k] ? k : 0;
  const lines = [];
  let line = null, inLine = 0;
  bars.forEach((bar, i) => {
    const mark = marks[i];
    if (!line || inLine === 4 || (mark && i)) {
      line?.lastElementChild?.classList.add("last");
      line = el("div", { className: "line" + (mark ? " marked" : "") });
      if (mark) line.append(el("span", { className: "mark" }, el("b", {}, mark)));
      lines.push(line);
      inLine = 0;
    }
    const chords = bar.split(" ");
    const same = i && inLine && bar === bars[i - 1] && chords.length === 1;
    const cell = el("div", { className: "bar" + (chords.length === 2 ? " two" : chords.length > 2 ? " many" : "") + (i === bars.length - 1 ? " final" : ""), "data-i": i, title: bar });
    if (same) cell.append(el("span", { className: "same", innerHTML: REPEAT }));
    else {
      cell.style.gridTemplateColumns = chords.length > 1 ? `repeat(${chords.length}, minmax(0, 1fr))` : "";
      chords.forEach(c => cell.append(el("span", { className: "chord" }, ...chordNodes(c))));
    }
    cell.append(el("span", { className: "sweep" }));
    line.append(cell);
    inLine++;
  });
  line?.lastElementChild?.classList.add("last");
  $("#chart").className = lines.length <= 2 ? "few" : lines.length <= 4 ? "some" : "";
  $("#chart").replaceChildren(...lines);
  hereEl = null;
  markBars();
}

function markBars() {
  document.querySelectorAll("#chart .bar").forEach((b, i) => {
    b.classList.toggle("loop", !!S.loop && i >= S.loop[0] && i < S.loop[1]);
    b.classList.toggle("cue", S.playing === "stopped" && S.cue > 0 && i === S.cue);
    b.classList.toggle("pick", !!drag && drag.moved && i >= Math.min(drag.a, drag.z) && i <= Math.max(drag.a, drag.z));
  });
}

$("#chart").addEventListener("pointerdown", e => { const b = e.target.closest(".bar"); if (b && e.button === 0) drag = { a: +b.dataset.i, z: +b.dataset.i, moved: false }; });
$("#chart").addEventListener("pointermove", e => {
  if (!drag) return;
  const b = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".bar");
  if (b && +b.dataset.i !== drag.z) { drag.z = +b.dataset.i; drag.moved = true; markBars(); }
});
addEventListener("pointerup", e => {
  if (!drag) return;
  const d = drag;
  drag = null;
  if (d.moved) send("loop", { from: d.a, to: d.z });
  else if (e.shiftKey) send("loop", { from: S.loop ? S.loop[0] : S.cue || d.a, to: d.a });
  else if (video.at != null && times) seekVideo(times[d.a]);
  else send("go", { bar: d.a });
  markBars();
});

// ---------------------------------------------------------------- drawing the state

function draw(before) {
  const g = genres[S.genre], song = S.song;
  const newSong = !before || before.song.id !== song.id || before.song.saved !== song.saved;
  document.body.classList.toggle("playing", S.playing !== "stopped");
  document.body.classList.toggle("ending", S.playing === "ending");
  document.body.classList.toggle("counting", S.playing === "counting");
  $("#play").setAttribute("aria-label", S.playing === "stopped" ? "Play" : S.playing === "ending" ? "Stop now" : "Stop with an ending");
  $("#play").title = S.playing === "stopped" ? "Play (space)" : S.playing === "ending" ? "Stop now (space)" : "Play an ending and stop (space)";
  document.documentElement.style.setProperty("--ink", g.colour);
  document.documentElement.style.setProperty("--ink-text", dark(g.colour) ? "#fff" : "#14161a");
  if (newSong) {
    $("#title").textContent = song.title;
    document.title = song.title + " · Band Box";
    drawRecording();
    $("#chart").scrollTop = 0;
  }
  const bars = song.bars.length;
  $("#byline").textContent = [song.composer, `${bars} bars`, S.meter !== 4 ? `${S.meter} beats in a bar` : ""].filter(Boolean).join(" · ");
  $("#style-now").textContent = g.name;
  const names = song.minor ? MINOR : MAJOR, home = pc(song.key), key = (home + S.shift + 12) % 12;
  const stamp = song.id + song.minor + home;
  if (stamp !== shownKey) {
    shownKey = stamp;
    $("#key").replaceChildren(...names.map((n, i) => el("option", { value: i }, pretty(n) + (song.minor ? "–" : ""))));
  }
  $("#key").value = key;
  drawStar();
  const chartStamp = S.rev + song.id + (song.saved || "");
  if (chartStamp !== drawnRev) { drawnRev = chartStamp; drawChart(now && now.rev === S.rev ? now.printed : 0); }
  markBars();
  showBar();
  $("#loopbar").hidden = !S.loop;
  if (S.loop) $("#loopbar").replaceChildren(`Going round bars ${S.loop[0] + 1} to ${S.loop[1]}.`, button("Play it all", () => send("loop")), button("Keep as its own song", keepLoop));
  if ($("#beats").children.length !== S.meter) $("#beats").replaceChildren(...Array.from({ length: S.meter }, () => el("i")));
  if (document.activeElement !== $("#bpm")) $("#bpm").value = S.bpm;
  $("#count-in").value = S.count_in;
  $("#choruses").value = S.choruses;
  $("#cycle").value = S.cycle;
  $("#climb").value = S.climb;
  drawMode();
  drawPeople();
  drawSession();
  drawStrips();
  drawKnobs();
  drawInputs();
  lastBeat = -2;
  if (tab === "styles" || newSong || before?.genre !== S.genre) markList();
}
let drawnRev = "";
const button = (text, act) => el("button", { className: "quiet", onclick: act }, text);
const dark = c => { const [r, g, b] = [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)); return r * .3 + g * .59 + b * .11 < 128; };

function drawStar() {
  if (!S) return;
  const yes = starred.has(S.song.id);
  $("#star").textContent = yes ? "★" : "☆";
  $("#star").classList.toggle("on", yes);
  $("#star").setAttribute("aria-pressed", yes);
}

async function keepLoop() {
  const [a, z] = S.loop, src = await api(`/api/songs/${S.song.id}`);
  const marks = Object.fromEntries(Object.entries(src.marks).filter(([k]) => k >= a && k < z).map(([k, v]) => [k - a, v]));
  const saved = await api("/api/songs", { ...src, text: undefined, id: "", title: `${src.title} (bars ${a + 1}–${z})`, bars: src.bars.slice(a, z), marks: Object.keys(marks).length ? marks : { 0: "" }, bar_times: undefined, hints: undefined, intro: 0, bpm: S.bpm, genre: S.genre });
  send("load", { id: saved.id });
  toast("Saved in Mine.");
}

// ---------------------------------------------------------------- how it plays with you, and who does what

const plans = new Map();                     // bar -> what the band decided for it
const SAYS = {
  chart: "The band reads the chart and follows your touch, not your chords.",
  jam: "The band starts from the chart. When you play other chords, it goes with you.",
  free: "No chart. Comp a few bars and the band picks up your changes.",
};
const lately = () => now && S.playing !== "stopped" ? plans.get(now.n) : null;
function drawMode() {
  document.querySelectorAll("#mode button").forEach(b => b.setAttribute("aria-checked", b.dataset.mode === S.mode));
  document.body.dataset.mode = S.mode || "chart";
  $("#alarm").hidden = !S.logic_frozen;
  if (S.logic_frozen && !$("#alarm").children.length) $("#alarm").replaceChildren("Logic is stuck and has probably gone silent. The band is still playing.", el("button", { className: "ink", onclick: () => send("outs", { to: "synth" }) }, "Use the built-in sounds"));
  if (!S.logic_frozen) $("#alarm").replaceChildren();
  sayMode();
}
function sayMode() {
  const p = lately(), box = $("#mode-says");
  if (!p || S.mode === "chart") { box.textContent = SAYS[S.mode] || ""; return; }
  const said = [];
  if (p.heard) said.push("Hearing ", el("b", {}, ...chordNodes(p.heard)), ". "); else said.push(p.touch == null ? "You are resting. " : "No clear chord from you right now. ");
  if (p.away) said.push("The band is on ", el("b", {}, ...p.chords.flatMap((c, i) => i ? [" ", ...chordNodes(c)] : chordNodes(c))), S.mode === "free" ? "." : ", with you and not the chart.");
  else said.push(S.mode === "free" ? "Until it knows your chords, it plays the chart." : "The band is on the chart.");
  box.replaceChildren(...said);
}

const cardEls = {};
let cardStamp = "";
function drawPeople() {
  const all = S.strips.filter(s => s.on), stamp = all.map(s => s.slot + s.name).join();
  if (stamp !== cardStamp) {
    cardStamp = stamp;
    for (const k in cardEls) delete cardEls[k];
    $("#cards").replaceChildren(...all.map(s => {
      const c = { who: el("small"), does: el("p", { className: "does" }), why: el("p", { className: "why" }), level: el("i") };
      c.e = el("div", { className: "card" }, el("header", {}, el("span", { className: "pulse" }), el("b", {}, s.name), c.who), c.does, c.why, el("div", { className: "level", title: "How hard they are playing" }, c.level));
      cardEls[s.slot] = c;
      return c.e;
    }));
  }
  const p = lately(), solo = S.strips.some(s => s.solo);
  for (const s of all) {
    const c = cardEls[s.slot], m = p?.people?.[s.slot], who = playerOf(s.slot), quiet = solo && !s.solo;
    c.who.textContent = [who.id === "neutral" ? "" : who.name, m?.mood].filter(Boolean).join(", ");
    c.does.textContent = quiet ? "Muted" : m ? m.does : S.playing === "counting" ? "Ready" : S.playing === "stopped" ? "Waiting" : "Playing";
    c.why.textContent = quiet ? "Somebody else is on solo" : m?.why || "";
    c.level.style.width = `${Math.round(100 * (m && !quiet ? m.level : 0))}%`;
    c.e.classList.toggle("out", !!quiet || /^(Laying out|Waiting)/.test(c.does.textContent));
  }
  $("#along").textContent = p?.along || (S.playing === "counting" ? "Counting in." : S.playing === "stopped" ? "Press space and play. Each musician says here what they are up to." : "");
  sayMode();
}

function drawSession() {
  const s = S.session, box = $("#rec");
  box.hidden = !s?.wanted;
  if (!s) return;
  box.classList.toggle("on", s.on);
  box.textContent = s.on ? `Recording ${Math.floor(s.seconds / 60)}:${String(s.seconds % 60).padStart(2, "0")}, ${s.notes.toLocaleString()} notes` : "Records when you play";
  $("#record").checked = s.wanted;
}

// ---------------------------------------------------------------- mixer

const stripEls = {};
const playersFor = slot => lib.players[slot] || lib.players.part;
const playerOf = slot => playersFor(slot).find(p => p.id === S.players[slot]) || playersFor(slot)[0];
let trioStamp = "", studyBusy = false;
const trioNow = () => (lib.trios || []).find(t => t.bass === playerOf("bass").id && t.drums === playerOf("drums").id);
function drawTrio() {
  const all = lib.trios || [], t = trioNow();
  $("#trio").hidden = !all.length;
  if (!all.length) return;
  const stamp = all.map(x => x.id + x.name).join();
  if (stamp !== trioStamp) {
    trioStamp = stamp;
    $("#trio-pick").replaceChildren(el("option", { value: "", disabled: true }, "Your own choice"), ...all.map(x => el("option", { value: x.id }, x.name)));
  }
  $("#trio-pick").value = t ? t.id : "";
  $("#trio-about").textContent = t ? t.about : `${playerOf("bass").name} on bass, ${playerOf("drums").name} on drums.`;
}
async function learnTrio() {
  if (studyBusy) return;
  studyBusy = $("#study-go").disabled = true;
  $("#study-says").textContent = "Opening the links";
  try { await api("/api/study", { links: $("#study-links").value, name: $("#study-name").value, base: trioNow()?.id.startsWith("my-") ? "mehldau" : trioNow()?.id || "mehldau" }); }
  catch (e) { studying({ step: "failed", text: e.message }); }
}
async function studying(m) {
  $("#study-says").textContent = m.step === "done" ? `${m.name} is ready. ${m.about}${m.failed?.length ? " Skipped: " + m.failed.join(" ") : ""}` : m.text;
  if (m.step !== "done" && m.step !== "failed") return;
  studyBusy = $("#study-go").disabled = false;
  if (m.step === "done") { const fresh = await api("/api/library"); lib.trios = fresh.trios; lib.players = fresh.players; send("trio", { id: m.id }); drawTrio(); }
}
let openStrip = null, stripStamp = "", noTrack = null;
function drawStrips() {
  drawTrio();
  const stamp = S.genre + S.strips.map(s => s.slot + s.name + s.out + playerOf(s.slot).id).join() + openStrip + (noTrack?.slot || "");
  if (stamp !== stripStamp) {
    stripStamp = stamp;
    for (const k in stripEls) delete stripEls[k];
    $("#strips").replaceChildren(...S.strips.map(makeStrip));
  }
  for (const s of S.strips) {
    const e = stripEls[s.slot];
    e.classList.toggle("off", !s.on);
    $(".power", e).setAttribute("aria-pressed", s.on);
    $(".solo", e).setAttribute("aria-pressed", s.solo);
    const v = $("input.volume", e);
    if (document.activeElement !== v || !v.matches(":active")) v.value = s.volume;
    const oct = $(".octave", e);
    if (oct) { oct.textContent = s.octave ? `${s.octave > 0 ? "+" : "−"}${Math.abs(s.octave)} oct` : "octave"; $("select.sound", e).value = s.program; $(".pan", e).value = s.pan; }
  }
}
function makeStrip(s) {
  const set = o => send("strip", { slot: s.slot, set: o }), cur = () => S.strips.find(x => x.slot === s.slot), who = playerOf(s.slot);
  const e = el("div", { className: "strip" },
    el("button", { className: "power", title: "In or out", "aria-label": `${s.name} plays`, onclick: () => set({ on: !cur().on }) }),
    el("button", { className: "name", title: "Personality, sound, octave and pan", "aria-expanded": openStrip === s.slot, onclick: () => { openStrip = openStrip === s.slot ? null : s.slot; drawStrips(); } },
      s.name, who.id === "neutral" ? null : el("small", {}, who.name)),
    el("button", { className: "out", title: s.out === "logic" ? "Plays through Logic. Click for the built-in sound." : "Plays its built-in sound. Click to send it to Logic.", onclick: () => set({ out: cur().out === "logic" ? "synth" : "logic" }) }, s.out === "logic" ? "Logic" : "Built-in"),
    el("button", { className: "solo", title: "Only this", onclick: () => set({ solo: !cur().solo }) }, "Solo"),
    el("input", { type: "range", className: "volume", min: 0, max: 127, "aria-label": `${s.name} volume`, oninput: ev => set({ volume: +ev.target.value }) }));
  if (openStrip === s.slot) {
    const people = el("select", { className: "who", "aria-label": `${s.name} personality`, onchange: ev => send("player", { slot: s.slot, who: ev.target.value }) },
      ...playersFor(s.slot).map(p => el("option", { value: p.id }, p.name)));
    people.value = who.id;
    const pick = el("select", { className: "sound", "aria-label": `${s.name} sound`, onchange: ev => set({ program: +ev.target.value }) });
    if (s.slot === "drums") for (const [n, name] of Object.entries(lib.kits)) pick.append(el("option", { value: n }, name + " kit"));
    else for (const [fam, all] of Object.entries(lib.sounds)) pick.append(Object.assign(el("optgroup"), { label: fam }));
    if (s.slot !== "drums") Object.values(lib.sounds).forEach((all, i) => { for (const [n, name] of Object.entries(all)) pick.children[i].append(el("option", { value: n }, name)); });
    const oct = d => set({ octave: cur().octave + d });
    e.append(el("div", { className: "more" }, people, el("p", {}, who.about), pick,
      el("div", { className: "stepper" }, el("button", { onclick: () => oct(-1), "aria-label": "Octave down" }, "−"), el("span", { className: "octave" }), el("button", { onclick: () => oct(1), "aria-label": "Octave up" }, "+")),
      el("label", {}, "Left", el("input", { type: "range", className: "pan", min: 0, max: 127, "aria-label": "Pan", oninput: ev => set({ pan: +ev.target.value }) }), "Right"),
      s.out === "logic" ? el("label", {}, "In Logic the sound is whatever is on that track.") : null,
      s.out === "logic" && !["bass", "drums"].includes(s.slot) ? button("That track is gone", () => send("logic_track", { slot: s.slot, on: false })) : null));
    if (noTrack?.slot === s.slot) e.append(el("div", { className: "note" },
      el("p", {}, `Live Band.logicx has no track for ${s.name}, so in Logic it would be silent. It keeps its built-in sound. To use Logic, add a software instrument track there that listens to MIDI channel ${noTrack.channel} and arm it.`),
      button("I have that track", () => { noTrack = null; send("logic_track", { slot: s.slot, on: true }); }), button("Leave it", () => { noTrack = null; drawStrips(); })));
  }
  return stripEls[s.slot] = e;
}

// ---------------------------------------------------------------- knobs

const KNOBS = {
  energy: ["Energy", "How hard the band plays before it hears you"], busy: ["Busy", "How many notes it fills the room with"],
  follow: ["Follows you", "How much your touch moves the band"], fills: ["Fills", "How often the drummer fills"], answers: ["Answers", "How often it answers your phrases"],
  accents: ["Kicks", "How often it hits your rhythms with you"], chords: ["Chording", "How much the other instruments comp"], loose: ["Loose", "How human the timing is"],
  lay_back: ["Lay back", "Behind the beat, or on top of it"], swing: ["Swing", "Straight to dotted. Double-click to follow you"],
};
const CENTRE = { energy: 0, busy: 0, follow: 1, fills: 1, answers: 1, accents: 1, chords: 1, loose: 1, lay_back: 0, swing: null };
const knobEls = {};
const CHOICE = {
  bass: ["Bass", { auto: "listens and decides", two: "in two", broken: "broken up", walk: "always walks", pedal: "holds a pedal" }],
  drums: ["Drums", { auto: "listen and decide", brushes: "brushes", ride: "ride cymbal", hats: "hi-hats" }],
  trade: ["Trade with drums", { 0: "off", 2: "twos", 4: "fours", 8: "eights" }],
};
function arc(a, z) {
  const p = t => { const r = (t * 270 - 225) * Math.PI / 180; return [22 + 17 * Math.cos(r), 22 + 17 * Math.sin(r)]; };
  if (a > z) [a, z] = [z, a];
  const [x1, y1] = p(a), [x2, y2] = p(z);
  return `M${x1} ${y1}A17 17 0 ${(z - a) * 270 > 180 ? 1 : 0} 1 ${x2} ${y2}`;
}
function makeKnobs() {
  for (const [k, [name, about]] of Object.entries(KNOBS)) {
    const e = el("div", { className: "knob", tabIndex: 0, title: about, role: "slider", "aria-label": name, "aria-valuemin": lib.ranges[k][0], "aria-valuemax": lib.ranges[k][1] });
    e.innerHTML = `<svg viewBox="0 0 44 44" fill="none" stroke-width="5" stroke-linecap="round"><path class="track" d="${arc(0, 1)}"/><path class="arc"/><path class="needle" stroke-width="3"/></svg><span>${name}</span>`;
    const [low, high] = lib.ranges[k];
    const val = () => S.tweaks[k] ?? .62;
    const set = v => { S.tweaks[k] = v == null ? null : Math.max(low, Math.min(high, v)); drawKnobs(); clearTimeout(e.t); e.t = setTimeout(() => send("tweak", { set: { [k]: S.tweaks[k] } }), 40); };
    e.onpointerdown = ev => {
      ev.preventDefault(); e.focus(); e.setPointerCapture(ev.pointerId); e.classList.add("turning");
      let y = ev.clientY, v = val();
      e.onpointermove = m => { v += (y - m.clientY) / (m.shiftKey ? 700 : 150) * (high - low); y = m.clientY; v = Math.max(low, Math.min(high, v)); const c = CENTRE[k]; set(c != null && Math.abs(v - c) < (high - low) * .025 ? c : v); };
      e.onpointerup = e.onpointercancel = () => { e.onpointermove = null; e.classList.remove("turning"); drawKnobs(); };
    };
    e.ondblclick = () => set(CENTRE[k]);
    e.onkeydown = ev => { const d = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1 }[ev.key]; if (d) { ev.preventDefault(); ev.stopPropagation(); set(val() + d * (high - low) / 20); } };
    e.onwheel = ev => { ev.preventDefault(); set(val() - Math.sign(ev.deltaY) * (high - low) / 60); };
    knobEls[k] = e;
    $("#knobs").append(e);
  }
  for (const [k, [name, options]] of Object.entries(CHOICE))
    $("#choices").append(el("label", {}, name, el("select", { "data-choice": k, onchange: ev => send("tweak", { set: { [k]: k === "trade" ? +ev.target.value : ev.target.value } }) }, ...Object.entries(options).map(([v, t]) => el("option", { value: v }, t)))));
  $("#choices").append(el("label", { className: "check", title: "On in every jam. Without it the band winds down when you rest." }, el("input", { type: "checkbox", id: "drive", onchange: ev => send("tweak", { set: { drive: ev.target.checked } }) }), "Keep driving when I stop playing"),
    el("label", { className: "check", title: "The bass and chords clear out for the drummer's fills, the kick follows the bass, and the chords move away from your hands." },
      el("input", { type: "checkbox", id: "interplay", onchange: ev => send("tweak", { set: { interplay: ev.target.checked } }) }), "Play to each other"),
    el("label", { className: "check", title: "When you keep returning to a rhythmic idea, the band locks in with it." },
      el("input", { type: "checkbox", id: "motifs", onchange: ev => send("tweak", { set: { motifs: ev.target.checked } }) }), "Remember my ideas"));
}
function drawKnobs() {
  for (const [k, e] of Object.entries(knobEls)) {
    const [low, high] = lib.ranges[k], v = S.tweaks[k], at = ((v ?? .62) - low) / (high - low), c = ((CENTRE[k] ?? low) - low) / (high - low);
    $(".arc", e).setAttribute("d", v == null ? "" : arc(c, at + .0001));
    const r = (at * 270 - 225) * Math.PI / 180;
    $(".needle", e).setAttribute("d", v == null ? "" : `M${22 + 5 * Math.cos(r)} ${22 + 5 * Math.sin(r)}L${22 + 11 * Math.cos(r)} ${22 + 11 * Math.sin(r)}`);
    const words = v == null ? "follows you" : k === "lay_back" ? `${Math.round(Math.abs(v))} ms ${v > 0 ? "late" : v < 0 ? "early" : ""}` : k === "swing" ? `${Math.round(v * 100)}%` : ["energy", "busy"].includes(k) ? `${v > 0 ? "+" : ""}${Math.round(v * 100)}` : `${Math.round(v * 100)}%`;
    $("span", e).textContent = e.classList.contains("turning") ? words : KNOBS[k][0];
    e.setAttribute("aria-valuenow", v ?? "");
    e.setAttribute("aria-valuetext", words);
  }
  document.querySelectorAll("[data-choice]").forEach(s => { s.value = S.tweaks[s.dataset.choice]; });
  $("#drive").checked = S.tweaks.drive;
  $("#listen").checked = !!S.listen;
  drawLeader();
  drawGuess();
  $("#interplay").checked = !!S.tweaks.interplay;
  $("#motifs").checked = !!S.tweaks.motifs;
  if (!$("#level").matches(":active")) $("#level").value = S.level;
}

let talked = [], decided = [], folded = true;
function drawTalk() {
  const box = $("#talk-lines");
  box.hidden = !talked.length || folded;
  $("#talk-fold").hidden = $("#talk-undo").hidden = !talked.length;
  $("#talk-fold").textContent = folded ? "All" : "Close";
  const last = talked.findLast(l => l.who === "band");
  $("#talk-last").hidden = !last;
  $("#talk-last").textContent = $("#talk-last").title = last ? last.text + (last.did ? ` ${last.soon ? "At the next four bars" : "Set"}: ${pretty(last.did)}` : "") : "";
  box.replaceChildren(...talked.slice(-20).map(l => el("p", { className: l.who + (l.trouble ? " trouble" : "") }, l.text,
    l.did ? el("small", {}, (l.soon ? "At the next four bars: " : "Set: ") + pretty(l.did).replace(/^./, c => c.toUpperCase())) : null)));
  box.scrollTop = box.scrollHeight;
}
function drawDecided() {
  $("#ai-log ol").replaceChildren(...decided.slice(-20).reverse().map(d => el("li", {}, el("b", {}, `Bar ${d.bar}: ${d.what}`), d.why ? ` ${d.why}` : "", d.heard ? el("i", {}, `Heard: ${pretty(d.heard)}`) : null, d.did ? el("small", {}, d.did.replace(/^./, c => c.toUpperCase())) : null)));
}
function drawDirector() {
  const a = S.ai || {}, d = a.director;
  $("#director").hidden = !a.on || !d;
  if (!d) return;
  if (!$("#dials").children.length) {
    $("#director-pick").append(...Object.entries(S.directors).map(([k, n]) => el("option", { value: k }, n)), el("option", { value: "" }, "My own mix"));
    $("#director-pick").onchange = e => e.target.value && send("director", { id: e.target.value });
    for (const [k, name] of [["initiative", "Starts ideas"], ["risk", "Takes risks"], ["memory", "Brings back my ideas"], ["space", "Leaves me space"]])
      $("#dials").append(el("label", {}, name, el("input", { type: "range", min: 0, max: 100, step: 5, "data-dial": k, onchange: e => send("director", { set: { [k]: +e.target.value } }) })));
  }
  const keys = Object.keys(d);
  $("#director-pick").value = Object.keys(S.director_of).find(k => S.director_of[k].every((v, i) => v === d[keys[i]])) || "";
  document.querySelectorAll("[data-dial]").forEach(i => { if (!i.matches(":active")) i.value = d[i.dataset.dial]; });
}

function drawLeader() {
  const a = S.ai || {};
  drawDirector();
  $("#ai").checked = !!a.on;
  $("#leader").hidden = !a.on || S.playing === "stopped";
  $("#leader").textContent = a.say ? `AI: “${a.say}”` : "AI: listening.";
  $("#ai-spent").textContent = a.on || a.calls ? `Today: ${a.calls} ${a.calls === 1 ? "request" : "requests"}, about ${(a.usd * 100).toFixed(2)} cents. It stops at $${a.cap.toFixed(2)} a day.` : "";
}

function drawInputs() {
  const names = [...new Set([...S.inputs, ...(S.input ? [S.input] : [])])];
  $("#input").replaceChildren(el("option", { value: "auto" }, S.input == null && S.piano ? `Automatic: ${S.piano}` : "Automatic: the Nord"), ...names.map(n => el("option", { value: "=" + n }, n)), el("option", { value: "" }, "None: just play"));
  $("#input").value = S.input == null ? "auto" : S.input === "" ? "" : "=" + S.input;
  $("#remote").checked = S.remote;
  $("#listening").textContent = S.piano ? "to your piano" : "no piano connected";
  $("#you-play").textContent = S.piano ? S.piano.replace(/ MIDI Output$/, "") : "no piano connected";
  $("#logic-piano").hidden = !S.logic;
  $("#logic-piano").textContent = S.logic_piano === false ? "Logic piano off" : "Logic piano on";
  $("#logic-piano").setAttribute("aria-pressed", S.logic_piano !== false);
  const inLogic = S.strips.some(s => s.out === "logic");
  $("#all-out").hidden = !S.logic;
  $("#all-out").textContent = inLogic ? "Everyone on the built-in sounds" : "Bass and drums back to Logic";
  $("#all-out").onclick = () => send("outs", { to: inLogic ? "synth" : "logic" });
  const toLogic = S.strips.filter(s => s.out === "logic").map(s => s.name);
  $("#outs").textContent = !S.logic ? "Logic is not open, so everything plays its built-in sound." : toLogic.length ? `In Logic: ${toLogic.join(", ")}. The rest plays its built-in sound.` : "Everything plays its built-in sound.";
}

// ---------------------------------------------------------------- you and the band

function heard(m) {
  energy.push([m.heat, m.energy]);
  if (energy.length > 64) energy.shift();
  drawEnergy();
}
function drawEnergy() {
  const c = $("#energy"), w = c.clientWidth, h = 90, d = devicePixelRatio;
  if (!w) return;
  c.width = w * d; c.height = h * d;
  const x = c.getContext("2d"), css = getComputedStyle(document.documentElement);
  x.scale(d, d);
  const step = w / 32, all = energy.slice(-32), ink = css.getPropertyValue("--ink"), text = css.getPropertyValue("--text");
  x.fillStyle = ink;
  all.forEach(([heat], i) => { const b = Math.max(2, heat * (h - 8)); x.fillRect(i * step + 1, h - b, step - 2, b); });
  x.strokeStyle = text; x.lineWidth = 2.5; x.lineJoin = "round"; x.beginPath();
  let pen = false;
  all.forEach(([, you], i) => { if (you == null) { pen = false; return; } const y = h - 4 - you * (h - 8); pen ? x.lineTo((i + .5) * step, y) : x.moveTo((i + .5) * step, y); pen = true; });
  x.stroke();
}

// ---------------------------------------------------------------- keyboard picture

const keyEls = [];
function makeKeys() {
  for (let k = 21; k <= 108; k++) { const e = el("i", { className: [1, 3, 6, 8, 10].includes(k % 12) ? "black" : "" }); keyEls[k] = e; $("#keys").append(e); }
}

// ---------------------------------------------------------------- library

function sleeve(g) {
  // A cover drawn from the style's own drum bar: low drums, middle, high.
  const { steps, rows } = g.drums, deep = "rgb(0 0 0 / .28)", light = "rgb(255 255 255 / .82)", n = lib.genres.indexOf(g);
  let s = "";
  const kind = (n + (n >> 1)) % 4;         // never the same as the one beside or above
  if (kind === 0) {                       // a record: hits as spokes
    s += `<circle cx="62" cy="40" r="44" fill="${deep}"/>`;
    rows.forEach((r, j) => r.forEach(i => { const a = i / steps * 6.283 - 1.571, q = 15 + j * 10; s += `<circle cx="${62 + q * Math.cos(a)}" cy="${40 + q * Math.sin(a)}" r="${[4.4, 3.2, 1.8][j]}" fill="${light}"/>`; }));
  } else if (kind === 1) {                // columns
    for (let i = 0; i < steps; i++) { const h = rows[0].includes(i) ? 58 : rows[1].includes(i) ? 42 : rows[2].includes(i) ? 24 : 5; s += `<rect x="${6 + i * 88 / steps}" y="8" width="${88 / steps - 1.6}" height="${h}" fill="${rows[0].includes(i) ? light : deep}"/>`; }
  } else if (kind === 2) {                // a grid of dots
    rows.forEach((r, j) => { for (let i = 0; i < steps; i++) s += `<circle cx="${9 + (i + .5) * 82 / steps}" cy="${52 - j * 18}" r="${r.includes(i) ? [6, 5, 3][j] : 1}" fill="${r.includes(i) ? light : deep}"/>`; });
  } else {                                // stripes on the slant
    for (let i = 0; i < steps; i++) { const w = rows[0].includes(i) ? 5 : rows[1].includes(i) ? 3.2 : rows[2].includes(i) ? 1.4 : 0; if (w) s += `<path d="M${10 + i * 92 / steps} 62 l26 -66" stroke="${rows[1].includes(i) ? light : deep}" stroke-width="${w}"/>`; }
  }
  const b = el("button", { className: "sleeve" + (dark(g.colour) ? "" : " dark-text"), "data-genre": g.id, title: `${g.about}\n${g.parts.join(", ")}`, onclick: () => { send("genre", { id: g.id, tempo: true }); } });
  b.style.setProperty("--c", g.colour);
  b.innerHTML = `<svg viewBox="0 0 100 100" aria-hidden="true">${dark(g.colour) ? s : s.replaceAll(light, "rgb(20 22 26 / .85)").replaceAll(deep, "rgb(255 255 255 / .4)")}</svg>`;
  b.append(el("b", {}, g.name));
  return b;
}

const row = (id, title, sub, key, degrees) => {
  const b = el("button", { className: "song", "data-id": id, onclick: () => { send("load", { id }); if (innerWidth <= 760) setView("chart"); }, ondblclick: () => S.playing === "stopped" && send("play") }, el("b", {}, title), el("em", {}, ...(key ? signs(key.replace("m", "–")) : [])));
  b.append(degrees ? el("small", { className: "degrees" }, degrees) : el("small", {}, sub));
  if (degrees && sub) b.title = sub;
  return b;
};
const plain = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/['’.]/g, "").toLowerCase();

function drawList() {
  const words = plain($("#search").value).split(/\s+/).filter(Boolean), only = $("#by-star").getAttribute("aria-pressed") === "true";
  const fits = (id, ...t) => (!only || starred.has(id)) && (!words.length || words.every(w => plain(t.join(" ")).includes(w)));
  const list = $("#list"), out = [];
  $("#finder").hidden = tab === "styles";
  $("#filters").hidden = tab !== "songs";
  if (tab === "songs") {
    const st = $("#by-style").value, k = $("#by-key").value, book = $("#by-book").value;
    const got = lib.songbook.filter(s => fits(s[0], s[1], s[2]) && (!st || s[4] === st) && (!k || s[3] === k) && (!book || s[7].includes(book)));
    if (!words.length && !st && !k && !book && !only && lib.recent.length) {
      const known = Object.fromEntries(lib.songbook.map(s => [s[0], s])), r = lib.recent.map(i => known[i]).filter(Boolean).slice(0, 4);
      if (r.length) out.push(el("h4", {}, "Lately"), ...r.map(s => row(s[0], s[1], s[2], s[3])));
    }
    if (words.length) { const w = words.join(" "); got.sort((a, b) => plain(b[1]).startsWith(w) - plain(a[1]).startsWith(w)); }
    out.push(el("h4", {}, `${got.length.toLocaleString()} ${got.length === 1 ? "tune" : "tunes"}`), ...got.map(s => row(s[0], s[1], [s[2], s[4]].filter(Boolean).join(" · "), s[3])));
    if (!got.length) out.push(el("p", { className: "none" }, "Not in the songbook. ", el("br"), button("Add it from a link", openAdder)));
  } else if (tab === "progressions") {
    let last = "";
    for (const p of lib.progressions) {
      if (!fits(p.id, p.title, p.composer, p.style)) continue;
      if (p.style !== last) out.push(el("h4", {}, last = p.style));
      out.push(row(p.id, p.title, p.composer, "", squeeze(p.degrees)));
    }
  } else if (tab === "styles") {
    for (const fam of [...new Set(lib.genres.map(g => g.family))]) out.push(el("h4", {}, fam), el("div", { className: "sleeves" }, ...lib.genres.filter(g => g.family === fam).map(sleeve)));
  } else {
    const got = lib.mine.filter(s => fits(s.id, s.title, s.composer));
    out.push(...got.map(s => row(s.id, s.title, [s.composer, s.source?.kind === "recording" ? s.source.chart ? "songbook chart" : "heard from a recording" : "", `${s.bars} bars`].filter(Boolean).join(" · "), s.key + (s.minor ? "m" : ""))));
    if (!got.length) out.push(el("p", { className: "none" }, "Your own songs live here. Paste a link or type some chords to start.", el("br"), button("Add a song", openAdder)));
  }
  list.replaceChildren(...out);
  markList();
}
const squeeze = d => { const o = d.filter((x, i) => x !== d[i - 1]); return pretty(o.slice(0, 9).join("  ")).replaceAll("-", "–") + (o.length > 9 ? " …" : ""); };
function markList() {
  if (!S) return;
  document.querySelectorAll(".song").forEach(e => e.classList.toggle("on", e.dataset.id === S.song.id));
  document.querySelectorAll(".sleeve").forEach(e => { e.classList.toggle("on", e.dataset.genre === S.genre); e.setAttribute("aria-pressed", e.dataset.genre === S.genre); });
}
function setTab(t) {
  tab = t;
  document.querySelectorAll("#tabs button").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === t));
  $("#search").placeholder = t === "songs" ? "Title or composer" : t === "progressions" ? "Name, like tritone or Coltrane" : "Search my songs";
  $("#list").scrollTop = 0;
  drawList();
}
function setView(v) {
  view = v;
  document.body.dataset.view = v;
  document.querySelectorAll("#views button").forEach(b => b.classList.toggle("on", b.dataset.view === v));
  if (v === "booth") drawEnergy();
}

// ---------------------------------------------------------------- the recording a song came from

const video = { at: null, stamp: 0, playing: false };
async function drawRecording() {
  const box = $("#recording"), src = S.song.source || {};
  times = null; video.at = null; video.playing = false;
  box.hidden = !(src.kind === "recording" && src.video);
  if (box.hidden) return;
  const id = src.video;
  if (S.has_times) times = (await api(`/api/songs/${S.song.id}`)).bar_times;
  const words = src.chart ? "This is the songbook’s chart, at the recording’s tempo." : "The chords were worked out by ear, so check them against the recording. Click a bar to hear it.";
  box.replaceChildren(el("div", {}, el("p", {}, words), button("Show the recording", () => {
    if (S.playing !== "stopped") send("stop", { now: true });
    const f = el("iframe", { src: `https://www.youtube.com/embed/${encodeURIComponent(id)}?enablejsapi=1&playsinline=1&origin=${encodeURIComponent(location.origin)}`, allow: "autoplay; encrypted-media", title: "The recording" });
    f.referrerPolicy = "strict-origin-when-cross-origin";
    f.onload = () => { const hello = () => f.contentWindow?.postMessage(JSON.stringify({ event: "listening", id: 1 }), "https://www.youtube.com"); hello(); setTimeout(hello, 800); };
    box.replaceChildren(f, el("div", {}, el("p", {}, words), button("Hide it", drawRecording)));
  })));
}
addEventListener("message", e => {
  if (e.origin !== "https://www.youtube.com" || typeof e.data !== "string") return;
  let m; try { m = JSON.parse(e.data); } catch { return; }
  const i = m.info;
  if (i && typeof i === "object") {
    if (i.playerState !== undefined) video.playing = i.playerState === 1;
    if (i.currentTime !== undefined) { video.at = i.currentTime; video.stamp = performance.now(); }
  }
});
function seekVideo(t) {
  const w = $("#recording iframe")?.contentWindow;
  for (const [func, args] of [["seekTo", [Math.max(0, t - .05), true]], ["playVideo", []]]) w?.postMessage(JSON.stringify({ event: "command", func, args }), "https://www.youtube.com");
}
function follow() {
  const t = video.at + (video.playing ? (performance.now() - video.stamp) / 1000 : 0);
  let i = times.findLastIndex(x => x <= t);
  const want = i < 0 ? null : $(`#chart .bar[data-i="${i}"]`);
  if (want !== hereEl) {
    hereEl?.classList.remove("here");
    hereEl = want;
    if (want) { want.classList.add("here"); reveal(want); }
  }
  if (want && times[i + 1]) $(".sweep", want).style.transform = `scaleX(${Math.min(1, (t - times[i]) / (times[i + 1] - times[i]))})`;
}

// ---------------------------------------------------------------- adding songs

const STEPS = ["fetching", "reading", "beats", "notes", "chords", "done"];
let job = null;
function openAdder() { $("#add-result").replaceChildren(); $("#adder").showModal(); $("#paste").focus(); }
async function addText() {
  const text = $("#paste").value.trim();
  if (!text) return;
  await adding(() => api("/api/add", { text }));
}
async function addFile(file) {
  const form = new FormData();
  form.append("file", file);
  await adding(() => api("/api/add/file", form));
}
async function adding(ask) {
  const out = $("#add-result");
  $("#add-go").disabled = true;
  try {
    const got = await ask();
    if (got.kind === "listening") { job = got.job; listening({ job, step: "fetching", text: "Opening it" }); return; }
    if (got.kind === "saved") { out.replaceChildren(el("p", {}, `${got.songs.length} ${got.songs.length === 1 ? "song" : "songs"} added to Mine.${got.failed.length ? ` Could not read: ${got.failed.join(", ")}.` : ""}`)); send("load", { id: got.songs[0] }); setTab("mine"); }
    if (got.kind === "chords") {
      const saved = await api("/api/songs", { title: "New song", bars: got.bars, marks: got.marks, key: got.key, minor: got.minor });
      send("load", { id: saved.id });
      $("#adder").close();
      $("#paste").value = "";
      setTab("mine");
      edit(saved.id);
    }
  } catch (e) { out.replaceChildren(el("p", { className: "bad" }, e.message)); }
  $("#add-go").disabled = false;
}
function listening(m) {
  if (m.job !== job) return;
  const out = $("#add-result");
  if (m.step === "failed" || m.step === "stopped") {
    out.replaceChildren(el("p", { className: "bad" }, m.text || "Stopped."));
  } else if (m.step === "done") {
    const s = m.song, go = id => { send("load", { id }); $("#adder").close(); $("#paste").value = ""; setTab("mine"); };
    out.replaceChildren(
      el("p", {}, `Heard “${s.title}”: ${pretty(s.key)}${s.minor ? " minor" : ""}, ${s.bpm} beats a minute. ${s.sure > .6 ? "The chords came through clearly." : s.sure > .4 ? "Some chords are guesses, so check them." : "It was hard to hear, so treat the chords as a rough start."}`),
      el("p", { className: "row" },
        s.songbook ? el("button", { type: "button", className: "ink", onclick: () => go(s.songbook.id) }, `Use the songbook’s “${s.songbook.title}”`) : null,
        el("button", { type: "button", className: s.songbook ? "quiet" : "ink", onclick: () => go(s.id) }, "Use what it heard")));
  } else {
    const i = STEPS.indexOf(m.step), bar = el("i");
    bar.style.width = `${(i + 1) / STEPS.length * 100}%`;
    out.replaceChildren(el("p", {}, `${m.text}${m.title ? `: ${m.title}` : ""}`), el("div", { className: "steps" }, bar), el("p", { className: "row" }, el("button", { type: "button", className: "quiet", onclick: () => api(`/api/add/${job}`, undefined, "DELETE") }, "Stop")));
    return;
  }
  job = null;
  $("#add-go").disabled = false;
}

// ---------------------------------------------------------------- the editor

let editing = null, checkTimer;
async function edit(id) {
  editing = await api(`/api/songs/${id}`);
  const mine = editing.id.startsWith("my-");
  $("#ed-title").value = editing.title;
  $("#ed-composer").value = editing.source?.kind === "progression" ? "" : editing.composer || "";
  const names = MAJOR.map(k => [k, pretty(k)]).concat(MINOR.map(k => [k + "m", pretty(k) + " minor"]));
  $("#ed-key").replaceChildren(...names.map(([v, t]) => el("option", { value: v }, t)));
  setKey(editing.key, editing.minor);
  $("#ed-meter").value = editing.meter;
  $("#ed-bpm").value = editing.id === S.song.id ? S.bpm : editing.bpm;
  $("#ed-genre").replaceChildren(...lib.genres.map(g => el("option", { value: g.id }, g.name)));
  $("#ed-genre").value = editing.id === S.song.id ? S.genre : editing.genre;
  $("#ed-text").value = editing.text;
  $("#ed-save").textContent = mine ? "Save" : "Save my version";
  $("#ed-remove").hidden = !mine;
  $("#ed-note").textContent = "Bars are split by |, sections are named in [brackets], % repeats a bar.";
  $("#ed-note").className = "";
  $("#editor").showModal();
}
const setKey = (k, minor) => { $("#ed-key").value = [...$("#ed-key").options].find(o => o.value.endsWith("m") === !!minor && pc(o.value) === pc(k)).value; };
function checkSoon() {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(async () => {
    try {
      const got = await api("/api/check", { text: $("#ed-text").value, meter: +$("#ed-meter").value });
      $("#ed-note").textContent = `${got.bars.length} bars. Sounds like ${pretty(got.key)}${got.minor ? " minor" : " major"}.`;
      $("#ed-note").className = "";
      $("#ed-save").disabled = false;
    } catch (e) { $("#ed-note").textContent = e.message; $("#ed-note").className = "bad"; $("#ed-save").disabled = true; }
  }, 250);
}
async function retime(half) {
  let got;
  try { got = await api("/api/check", { text: $("#ed-text").value, meter: +$("#ed-meter").value }); } catch { return; }
  const bars = [], times = editing.bar_times, stamps = [];
  if (half) for (let i = 0; i < got.bars.length; i += 2) { const a = got.bars[i], b = got.bars[i + 1] ?? a; bars.push(a === b ? a : `${a.split(" ")[0]} ${b.split(" ")[0]}`); if (times) stamps.push(times[i]); }
  else got.bars.forEach((b, i) => { const c = b.split(" "); bars.push(c.slice(0, Math.ceil(c.length / 2)).join(" "), c.slice(Math.ceil(c.length / 2)).join(" ") || c.at(-1)); if (times) stamps.push(times[i], times[i + 1] ? (times[i] + times[i + 1]) / 2 : times[i] + 1); });
  editing.bar_times = times ? stamps : undefined;
  editing.hints = undefined;
  $("#ed-text").value = bars.reduce((t, b, i) => t + (i ? (i % 4 ? " | " : "\n") : "") + b, "");
  $("#ed-bpm").value = Math.round(+$("#ed-bpm").value * (half ? .5 : 2));
  checkSoon();
}
async function saveEdit() {
  const key = $("#ed-key").value;
  try {
    const saved = await api("/api/songs", { id: editing.id, source: editing.id.startsWith("my-") ? editing.source : { kind: "typed" }, bar_times: editing.bar_times, hints: editing.hints, intro: editing.intro, title: $("#ed-title").value, composer: $("#ed-composer").value, key: key.replace("m", ""), minor: key.endsWith("m"), meter: +$("#ed-meter").value, bpm: +$("#ed-bpm").value || 120, genre: $("#ed-genre").value, text: $("#ed-text").value });
    $("#editor").close();
    if (saved.id !== S.song.id) { send("load", { id: saved.id }); setTab("mine"); }
    else { if (saved.bpm !== S.bpm) send("tempo", { bpm: saved.bpm }); if (saved.genre !== S.genre) send("genre", { id: saved.genre }); }
  } catch (e) { $("#ed-note").textContent = e.message; $("#ed-note").className = "bad"; }
}
let sureTimer;
async function removeEdit(b) {
  if (b.dataset.sure !== "1") { b.dataset.sure = "1"; b.textContent = "Click again to remove it"; clearTimeout(sureTimer); sureTimer = setTimeout(() => { b.dataset.sure = ""; b.textContent = "Remove from my songs"; }, 3000); return; }
  await api(`/api/songs/${editing.id}`, undefined, "DELETE");
  b.dataset.sure = ""; b.textContent = "Remove from my songs";
  $("#editor").close();
  if (editing.id === S.song.id) send("load", { id: "autumn-leaves" });
}

// ---------------------------------------------------------------- buttons and keys

function wire() {
  $("#tabs").onclick = e => e.target.dataset.tab && setTab(e.target.dataset.tab);
  $("#views").onclick = e => { const v = e.target.dataset.view; if (v) setView(v); };
  $("#search").oninput = drawList;
  $("#by-style").onchange = $("#by-key").onchange = $("#by-book").onchange = drawList;
  $("#by-star").onclick = e => { e.target.setAttribute("aria-pressed", e.target.getAttribute("aria-pressed") !== "true"); drawList(); };
  $("#play").onclick = () => send("toggle");
  $("#tap").onpointerdown = () => send("tap");
  document.querySelectorAll("[data-bpm]").forEach(b => { b.onclick = () => send("tempo", { bpm: S.bpm + +b.dataset.bpm }); });
  $("#bpm").onchange = e => { const v = parseFloat(e.target.value); if (v) send("tempo", { bpm: v }); e.target.blur(); };
  $("#bpm").onkeydown = e => { if (e.key === "Enter") e.target.blur(); };
  $("#tempo-box").onwheel = e => { e.preventDefault(); send("tempo", { bpm: S.bpm - Math.sign(e.deltaY) }); };
  document.querySelectorAll("[data-key]").forEach(b => { b.onclick = () => send("shift", { by: S.shift + +b.dataset.key }); });
  $("#key").onchange = e => send("shift", { by: +e.target.value - pc(S.song.key) });
  $("#style-now").onclick = () => { setTab("styles"); setView("library"); };
  $("#star").onclick = () => send("favourite", { id: S.song.id });
  $("#edit").onclick = () => edit(S.song.id);
  $("#choruses").append(el("option", { value: 0 }, "until I stop"), ...[1, 2, 3, 4, 5, 6, 8, 10].map(n => el("option", { value: n }, String(n))));
  for (const [id, what, field] of [["count-in", "count_in", "bars"], ["choruses", "choruses", "n"], ["cycle", "cycle", "by"], ["climb", "climb", "bpm"]])
    $("#" + id).onchange = e => { send(what, { [field]: id === "cycle" ? e.target.value : +e.target.value }); e.target.blur(); };
  $("#level").oninput = e => send("level", { value: +e.target.value });
  $("#reset-mix").onclick = () => send("reset_mix");
  $("#reset-feel").onclick = () => send("reset_tweaks");
  $("#input").onchange = e => send("input", { name: e.target.value === "auto" ? null : e.target.value.replace(/^=/, "") });
  $("#remote").onchange = e => send("remote", { on: e.target.checked });
  $("#add").onclick = openAdder;
  $("#add-go").onclick = addText;
  $("#paste").onkeydown = e => { if (e.key === "Enter" && (e.metaKey || /^\s*(https?:|irealb)/.test(e.target.value))) { e.preventDefault(); addText(); } };
  $("#add-file").onchange = e => { if (e.target.files[0]) addFile(e.target.files[0]); e.target.value = ""; };
  $("#ed-text").oninput = $("#ed-meter").onchange = checkSoon;
  $("#ed-save").onclick = saveEdit;
  $("#ed-remove").onclick = e => removeEdit(e.target);
  $("#ed-half").onclick = () => retime(true);
  $("#ed-double").onclick = () => retime(false);
  document.querySelectorAll("dialog form").forEach(f => { f.onsubmit = e => { if (e.submitter?.value !== "close") e.preventDefault(); }; });
  addEventListener("dragover", e => { e.preventDefault(); if (!$("#adder").open && !$("#editor").open) openAdder(); $("#adder").classList.add("over"); });
  addEventListener("dragleave", e => { if (!e.relatedTarget) $("#adder").classList.remove("over"); });
  addEventListener("drop", e => {
    e.preventDefault();
    $("#adder").classList.remove("over");
    const f = e.dataTransfer.files[0], t = e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain");
    if (f) addFile(f); else if (t) { $("#paste").value = t; addText(); }
  });
  $("#listen").onchange = e => { guess = null; send("listen", { on: e.target.checked }); };
  $("#talk").onsubmit = e => { e.preventDefault(); const t = $("#talk-text").value.trim(); if (t && !$("#talk-go").disabled) { send("talk", { text: t }); $("#talk-text").value = ""; } };
  $("#talk-undo").onclick = () => send("undo_talk");
  $("#talk-last").onclick = () => { folded = false; drawTalk(); };
  addEventListener("pointerdown", e => { if (!folded && !e.target.closest("#talk")) { folded = true; drawTalk(); } });
  $("#talk-fold").onclick = () => { folded = !folded; drawTalk(); };
  $("#ai").onchange = e => send("ai", { on: e.target.checked });
  $("#panic").onclick = () => send("panic");
  document.querySelectorAll("#mode button").forEach(b => { b.onclick = () => send("mode", { to: b.dataset.mode }); });
  $("#logic-piano").onclick = () => send("logic_piano", { on: S.logic_piano === false });
  $("#record").onchange = e => send("record", { on: e.target.checked });
  $("#fine").open = localStorage.getItem("fine") === "1";
  $("#fine").ontoggle = () => localStorage.setItem("fine", $("#fine").open ? "1" : "");
  $("#save-take").onclick = () => send("save_take");
  addEventListener("keydown", e => {
    if (e.key === "Escape" && !document.querySelector("dialog[open]") && !(e.target.id === "search" && e.target.value)) { send("panic"); return; }
    if (e.metaKey || e.ctrlKey || e.altKey || document.querySelector("dialog[open]") || e.target.matches("input:not([type=range]):not([type=checkbox]), textarea, select")) return;
    const act = {
      " ": () => send("toggle"), ArrowUp: () => send("tempo", { bpm: S.bpm + 2 }), ArrowDown: () => send("tempo", { bpm: S.bpm - 2 }),
      "[": () => send("shift", { by: S.shift - 1 }), "]": () => send("shift", { by: S.shift + 1 }), t: () => send("tap"), k: () => send("save_take"),
      j: () => send("mode", { to: { chart: "jam", jam: "free", free: "chart" }[S.mode] }), m: () => S.logic && send("logic_piano", { on: S.logic_piano === false }),
      "/": () => { setView("library"); if (tab === "styles") setTab("songs"); $("#search").focus(); $("#search").select(); }, l: () => S.loop && send("loop"), a: openAdder, e: () => edit(S.song.id),
    }[e.key];
    if (act) { e.preventDefault(); act(); }
  });
  $("#search").onkeydown = e => { if (e.key === "Enter") { const f = $("#list .song:not(.recent)"); f?.click(); e.target.blur(); } if (e.key === "Escape") { e.target.value = ""; drawList(); e.target.blur(); } };
  addEventListener("resize", drawEnergy);
  // A small window that floats over Logic. Only Chrome and its relatives can.
  if (window.documentPictureInPicture && window === top) {
    $("#dock").hidden = false;
    $("#dock").onclick = async () => {
      const open = documentPictureInPicture.window;
      if (open) { open.close(); return; }
      const w = await documentPictureInPicture.requestWindow({ width: 420, height: Math.min(860, screen.availHeight - 40) });
      w.document.title = "Band Box";
      w.document.body.style.cssText = "margin:0;background:#14161a;overflow:hidden";
      w.document.body.append(Object.assign(w.document.createElement("iframe"), { src: location.href, style: "border:0;width:100vw;height:100vh;display:block" }));
      $("#dock").textContent = "Close sidecar";
      w.addEventListener("pagehide", () => { $("#dock").textContent = "Sidecar"; });
    };
  }
}

lib = await api("/api/library");
$("#trio-pick").onchange = ev => send("trio", { id: ev.target.value });
$("#study-go").onclick = learnTrio;
genres = Object.fromEntries(lib.genres.map(g => [g.id, g]));
starred = new Set(lib.favourites);
$("#by-book").append(el("option", { value: "" }, "Every playlist"), ...[...new Set(lib.songbook.flatMap(s => s[7]))].map(b => el("option", { value: b }, b)));
$("#by-style").append(el("option", { value: "" }, "Any style"), ...[...new Set(lib.songbook.map(s => s[4]))].filter(Boolean).sort().map(s => el("option", { value: s }, s)));
$("#by-key").append(el("option", { value: "" }, "Any key"), ...[...new Set(lib.songbook.map(s => s[3]))].sort().map(s => el("option", { value: s }, pretty(s).replace("m", " minor"))));
makeKeys();
makeKnobs();
wire();
setTab("songs");
setView("chart");
connect();
requestAnimationFrame(frame);

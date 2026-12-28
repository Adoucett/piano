/**
 * 88-key SVG piano keyboard (vanilla, no framework).
 *
 * Ported from the original v1 React component. Single SVG element built once
 * on init; subsequent updates only flip class/style on existing nodes. No
 * framework reconciliation, no per-frame allocation.
 */

const SVG = "http://www.w3.org/2000/svg";
const LOWEST = 21; // A0
const HIGHEST = 108; // C8
const WHITE_PCS = new Set([0, 2, 4, 5, 7, 9, 11]);
const WHITE_W = 24;
const WHITE_H = 110;
const BLACK_W = 14;
const BLACK_H = 70;

const DEGREE_LABELS = ["1","b2","2","b3","3","4","b5","5","b6","6","b7","7"];

class PianoKeyboard {
  constructor(host) {
    this.host = host;
    this.keys = [];
    this.byPitch = new Map();
    this.scaleSet = new Set();
    this.scaleRoot = null;
    this.heldVel = new Map();
    this.voiced = new Set();
    this.targets = new Set();
    this._build();
  }

  _build() {
    this.host.innerHTML = "";
    const out = [];
    let whiteIdx = 0;
    for (let p = LOWEST; p <= HIGHEST; p++) {
      const pc = ((p % 12) + 12) % 12;
      const isWhite = WHITE_PCS.has(pc);
      out.push({ pitch: p, isWhite, whiteIndex: isWhite ? whiteIdx : -1, pc });
      if (isWhite) whiteIdx += 1;
    }
    this.keys = out;
    const totalWhite = out.filter((k) => k.isWhite).length;
    const widthPx = totalWhite * WHITE_W;
    const heightPx = WHITE_H;

    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("width", "100%");
    svg.setAttribute("height", "100%");
    svg.setAttribute("viewBox", `0 0 ${widthPx} ${heightPx}`);
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "88-key piano keyboard");
    svg.style.display = "block";

    const whiteG = document.createElementNS(SVG, "g");
    const blackG = document.createElementNS(SVG, "g");

    for (const k of out) {
      if (k.isWhite) {
        const x = k.whiteIndex * WHITE_W;
        const rect = document.createElementNS(SVG, "rect");
        rect.setAttribute("x", String(x + 0.5));
        rect.setAttribute("y", "0");
        rect.setAttribute("width", String(WHITE_W - 1));
        rect.setAttribute("height", String(WHITE_H));
        rect.setAttribute("rx", "2");
        rect.setAttribute("ry", "2");
        rect.setAttribute("fill", "#f5f5f4");
        rect.setAttribute("stroke", "#2a2f3a");
        rect.setAttribute("stroke-width", "1");

        const inscale = document.createElementNS(SVG, "rect");
        inscale.setAttribute("x", String(x + 4));
        inscale.setAttribute("y", String(WHITE_H - 18));
        inscale.setAttribute("width", String(WHITE_W - 8));
        inscale.setAttribute("height", "3");
        inscale.setAttribute("rx", "1");
        inscale.setAttribute("fill", "#0d9488");
        inscale.setAttribute("opacity", "0");

        const target = document.createElementNS(SVG, "rect");
        target.setAttribute("x", String(x + 2));
        target.setAttribute("y", String(WHITE_H - 12));
        target.setAttribute("width", String(WHITE_W - 4));
        target.setAttribute("height", "8");
        target.setAttribute("rx", "2");
        target.setAttribute("fill", "#fbbf24");
        target.setAttribute("opacity", "0");

        const voiced = document.createElementNS(SVG, "rect");
        voiced.setAttribute("x", String(x + 1.5));
        voiced.setAttribute("y", "1");
        voiced.setAttribute("width", String(WHITE_W - 3));
        voiced.setAttribute("height", String(WHITE_H - 2));
        voiced.setAttribute("rx", "2.5");
        voiced.setAttribute("fill", "none");
        voiced.setAttribute("stroke", "#fbbf24");
        voiced.setAttribute("stroke-width", "2");
        voiced.setAttribute("opacity", "0");

        const label = document.createElementNS(SVG, "text");
        label.setAttribute("x", String(x + WHITE_W / 2));
        label.setAttribute("y", String(WHITE_H - 22));
        label.setAttribute("text-anchor", "middle");
        label.setAttribute("font-size", "8");
        label.setAttribute("fill", "#475569");
        label.style.pointerEvents = "none";
        label.textContent = "";

        const cLabel = document.createElementNS(SVG, "text");
        cLabel.setAttribute("x", String(x + WHITE_W / 2));
        cLabel.setAttribute("y", String(WHITE_H - 4));
        cLabel.setAttribute("text-anchor", "middle");
        cLabel.setAttribute("font-size", "7");
        cLabel.setAttribute("fill", "#94a3b8");
        cLabel.style.pointerEvents = "none";
        if (k.pc === 0) cLabel.textContent = `C${Math.floor(k.pitch / 12) - 1}`;

        whiteG.appendChild(rect);
        whiteG.appendChild(inscale);
        whiteG.appendChild(voiced);
        whiteG.appendChild(target);
        whiteG.appendChild(label);
        whiteG.appendChild(cLabel);
        this.byPitch.set(k.pitch, { rect, inscale, voiced, target, label });
      }
    }

    for (let i = 0; i < out.length; i++) {
      const k = out[i];
      if (k.isWhite) continue;
      let prevWhite = null;
      for (let j = i - 1; j >= 0; j--) {
        if (out[j].isWhite) { prevWhite = out[j]; break; }
      }
      if (!prevWhite) continue;
      const x = prevWhite.whiteIndex * WHITE_W + WHITE_W - BLACK_W / 2;

      const rect = document.createElementNS(SVG, "rect");
      rect.setAttribute("x", String(x));
      rect.setAttribute("y", "0");
      rect.setAttribute("width", String(BLACK_W));
      rect.setAttribute("height", String(BLACK_H));
      rect.setAttribute("rx", "1.5");
      rect.setAttribute("ry", "1.5");
      rect.setAttribute("fill", "#050608");
      rect.setAttribute("stroke", "#000");

      const inscale = document.createElementNS(SVG, "circle");
      inscale.setAttribute("cx", String(x + BLACK_W / 2));
      inscale.setAttribute("cy", String(BLACK_H - 10));
      inscale.setAttribute("r", "3");
      inscale.setAttribute("fill", "#2dd4bf");
      inscale.setAttribute("stroke", "#fff");
      inscale.setAttribute("stroke-width", "0.6");
      inscale.setAttribute("opacity", "0");

      const target = document.createElementNS(SVG, "rect");
      target.setAttribute("x", String(x + 1.5));
      target.setAttribute("y", String(BLACK_H - 10));
      target.setAttribute("width", String(BLACK_W - 3));
      target.setAttribute("height", "6");
      target.setAttribute("rx", "1.5");
      target.setAttribute("fill", "#fbbf24");
      target.setAttribute("opacity", "0");

      const voiced = document.createElementNS(SVG, "rect");
      voiced.setAttribute("x", String(x + 1));
      voiced.setAttribute("y", "1");
      voiced.setAttribute("width", String(BLACK_W - 2));
      voiced.setAttribute("height", String(BLACK_H - 2));
      voiced.setAttribute("rx", "1.5");
      voiced.setAttribute("fill", "none");
      voiced.setAttribute("stroke", "#fbbf24");
      voiced.setAttribute("stroke-width", "1.6");
      voiced.setAttribute("opacity", "0");

      blackG.appendChild(rect);
      blackG.appendChild(inscale);
      blackG.appendChild(voiced);
      blackG.appendChild(target);
      this.byPitch.set(k.pitch, { rect, inscale, voiced, target, label: null });
    }

    svg.appendChild(whiteG);
    svg.appendChild(blackG);
    this.host.appendChild(svg);
    this.svg = svg;
  }

  setHeld(heldMap) {
    // heldMap: { pitch: velocity }
    const next = new Map();
    if (heldMap) {
      for (const [p, v] of Object.entries(heldMap)) {
        next.set(parseInt(p, 10), Number(v));
      }
    }
    // Clear keys that were held but are no longer
    for (const [pitch, _] of this.heldVel) {
      if (!next.has(pitch)) {
        const els = this.byPitch.get(pitch);
        if (els) {
          const isW = WHITE_PCS.has(((pitch % 12) + 12) % 12);
          els.rect.setAttribute("fill", isW ? "#f5f5f4" : "#050608");
        }
      }
    }
    // Apply current holds
    for (const [pitch, vel] of next) {
      const els = this.byPitch.get(pitch);
      if (!els) continue;
      const isW = WHITE_PCS.has(((pitch % 12) + 12) % 12);
      const lit = `hsl(160 84% ${isW ? 50 + Math.min(20, vel / 6) : 40 + Math.min(20, vel / 6)}%)`;
      els.rect.setAttribute("fill", lit);
    }
    this.heldVel = next;
  }

  setScale(pcs, rootPc) {
    const next = new Set(Array.isArray(pcs) ? pcs : []);
    this.scaleSet = next;
    this.scaleRoot = (rootPc == null || rootPc < 0) ? null : ((rootPc % 12) + 12) % 12;
    for (const k of this.keys) {
      const els = this.byPitch.get(k.pitch);
      if (!els) continue;
      const inScale = next.has(k.pc);
      els.inscale.setAttribute("opacity", inScale ? "1" : "0");
      const isRoot = inScale && this.scaleRoot != null && k.pc === this.scaleRoot;
      if (k.isWhite) {
        if (isRoot) {
          els.inscale.setAttribute("fill", "#0f766e");
          els.inscale.setAttribute("height", "5");
        } else {
          els.inscale.setAttribute("fill", "#0d9488");
          els.inscale.setAttribute("height", "3");
        }
        if (els.label) {
          if (inScale && this.scaleRoot != null && k.pitch >= 60 && k.pitch <= 84) {
            const offset = (k.pc - this.scaleRoot + 12) % 12;
            els.label.textContent = DEGREE_LABELS[offset];
            els.label.setAttribute("fill", isRoot ? "#0f766e" : "#475569");
          } else {
            els.label.textContent = "";
          }
        }
      } else {
        // black key
        els.inscale.setAttribute("r", isRoot ? "4" : "3");
        els.inscale.setAttribute("fill", isRoot ? "#14b8a6" : "#2dd4bf");
      }
    }
  }

  setVoicing(pitches) {
    const next = new Set(Array.isArray(pitches) ? pitches : []);
    for (const pitch of this.voiced) {
      if (!next.has(pitch)) {
        const els = this.byPitch.get(pitch);
        if (els) els.voiced.setAttribute("opacity", "0");
      }
    }
    for (const pitch of next) {
      const els = this.byPitch.get(pitch);
      if (els) els.voiced.setAttribute("opacity", "0.85");
    }
    this.voiced = next;
  }

  setTargets(pitches) {
    const next = new Set(Array.isArray(pitches) ? pitches : []);
    for (const pitch of this.targets) {
      if (!next.has(pitch)) {
        const els = this.byPitch.get(pitch);
        if (els) els.target.setAttribute("opacity", "0");
      }
    }
    for (const pitch of next) {
      const els = this.byPitch.get(pitch);
      if (els) els.target.setAttribute("opacity", "1");
    }
    this.targets = next;
  }
}

window.PianoKeyboard = PianoKeyboard;

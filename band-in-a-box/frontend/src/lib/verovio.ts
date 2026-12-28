/** Lazy-load + cache the verovio toolkit. Each VerovioToolkit instance owns
 *  one piece of loaded notation; we share the underlying WASM module across
 *  instances. */

type ToolkitOptions = Record<string, unknown>;

export interface VerovioInstance {
  loadData: (data: string) => boolean;
  renderToSVG: (page?: number) => string;
  setOptions: (options: ToolkitOptions) => void;
  getOptions: () => ToolkitOptions;
  getPageCount: () => number;
  getElementsAtTime: (ms: number) => { notes?: string[]; chords?: string[]; rests?: string[]; page?: number };
  getTimesForElement: (xmlId: string) => { realTimeOnsetMilliseconds?: number[] } | Record<string, unknown>;
  redoLayout: (options?: ToolkitOptions) => void;
  destroy: () => void;
}

let modulePromise: Promise<unknown> | null = null;

async function loadModule(): Promise<unknown> {
  if (!modulePromise) {
    modulePromise = (async () => {
      // Use the Humdrum-bundled WASM build so kern (`**kern`) input works.
      // The non-hum module silently fails `loadData` on Humdrum data, which
      // is what produced the "verovio.loadData returned false" error in the
      // Repertoire tab.
      const m = await import(/* @vite-ignore */ "verovio/wasm-hum");
      const create = (m as { default: (arg?: unknown) => Promise<unknown> }).default;
      return create();
    })();
  }
  return modulePromise;
}

/** Construct a fresh toolkit. Call .destroy() when done to free the C++ instance. */
export async function createVerovioToolkit(options?: ToolkitOptions): Promise<VerovioInstance> {
  const VerovioModule = await loadModule();
  const esm = await import(/* @vite-ignore */ "verovio/esm");
  const Ctor = (esm as { VerovioToolkit: new (m: unknown) => VerovioInstance }).VerovioToolkit;
  const tk = new Ctor(VerovioModule);
  if (options) tk.setOptions(options);
  return tk;
}

export const DEFAULT_VEROVIO_OPTIONS: ToolkitOptions = {
  pageWidth: 2100,
  pageHeight: 2970,
  pageMarginTop: 50,
  pageMarginBottom: 50,
  pageMarginLeft: 50,
  pageMarginRight: 50,
  scale: 40,
  adjustPageHeight: true,
  footer: "none",
  header: "none",
  svgViewBox: true,
  svgBoundingBoxes: false,
  svgRemoveXlink: true,
  svgFormatRaw: true,
};

/** Sniff a notation blob and return the verovio ``inputFrom`` value that
 *  parses it cleanly. Verovio's auto-detect chokes on Humdrum kern files
 *  whose header is dominated by metadata comments (``!!!COM:`` etc.), so we
 *  short-circuit on a ``**kern`` token instead.
 */
export function detectVerovioInputFrom(data: string): string {
  const head = data.slice(0, 4000);
  if (/\*\*kern/.test(head)) return "humdrum";
  if (/<\s*(score-partwise|score-timewise|mei)\b/i.test(head)) {
    return head.includes("<mei") ? "mei" : "musicxml";
  }
  if (/^\s*X:\s*\d/m.test(head)) return "abc";
  return "auto";
}

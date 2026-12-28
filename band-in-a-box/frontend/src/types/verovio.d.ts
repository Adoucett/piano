declare module "verovio/wasm" {
  /** Emscripten module factory exported by verovio's wasm-only build. */
  const createVerovioModule: (arg?: unknown) => Promise<unknown>;
  export default createVerovioModule;
}

declare module "verovio/wasm-hum" {
  /** Emscripten module factory for the Humdrum-bundled wasm build (used so
   *  kern files in the Repertoire tab actually parse). */
  const createVerovioModule: (arg?: unknown) => Promise<unknown>;
  export default createVerovioModule;
}

declare module "verovio/esm" {
  export class VerovioToolkit {
    constructor(VerovioModule: unknown);
    loadData(data: string): boolean;
    renderToSVG(page?: number): string;
    setOptions(options: Record<string, unknown>): void;
    getOptions(): Record<string, unknown>;
    getPageCount(): number;
    getElementsAtTime(ms: number): {
      notes?: string[];
      chords?: string[];
      rests?: string[];
      page?: number;
    };
    getTimesForElement(xmlId: string): Record<string, unknown>;
    redoLayout(options?: Record<string, unknown>): void;
    destroy(): void;
  }
}

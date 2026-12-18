const PATHS = {
  brand: "M2 17h20M6 17V6m12 11V6M2 14c2 0 4-4 4-8 1 5 3 7 6 7s5-2 6-7c0 4 2 8 4 8",
  chip: "M7 7h10v10H7zM10 4v3m4-3v3M10 17v3m4-3v3M4 10h3m-3 4h3m10-4h3m-3 4h3",
  close: "M6 6l12 12M18 6 6 18",
  copy: "M10 8h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-8a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2zM16 5V4H4v12h1",
  download: "M12 4v11m-5-4 5 5 5-5M5 20h14",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  keys: "M5 6h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2zM7 10h.01M11 10h.01M15 10h.01M8 14h8",
  moon: "M20 14A8 8 0 0 1 10 4a8 8 0 1 0 10 10z",
  panel: "M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM14.5 5v14",
  sun: "M8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0M12 3v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4",
  swap: "M4 8h15l-4-4M20 16H5l4 4",
};

/**
 * The box of the brand is that of its drawing (with the half stroke), not 24 x 24: then the page can
 * give it the height of the capital letters beside it (.brand in tokens.css).
 */
const BOXES: Partial<Record<keyof typeof PATHS, string>> = { brand: "1.1 5.1 21.8 12.8" };

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg className="ic" viewBox={BOXES[name] ?? "0 0 24 24"} aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

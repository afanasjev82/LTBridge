// The bridge is the progress bar: a cable on two towers, and a deck with one plate for each piece.
import { useEffect, useRef, useState } from "react";
import { groupPlates, type Plate, percent, spokenStep } from "../core/figures";
import { counts } from "../core/runner";
import { showPiece, useApp, usePage, usePieces } from "./page";
import { labelOf, STATE } from "./words";

const CABLE_TOP = 10;
const DECK_TOP = 88;
const TOWER_FOOT = 118;
/** The lowest point of the cable is this much above the deck. */
const SAG = 12;
const CABLE_STEPS = 90;
const HANGERS_OF_ONE_PLATE = 23;

const ONE_PLATE: Plate[] = [{ from: 0, to: 0, chars: 1, share: 0, status: "wait" }];

/** The places of the towers, and the height of the cable at each place. */
function cableOf(width: number) {
  const left = width * 0.2;
  const right = width * 0.8;
  const rise = DECK_TOP - CABLE_TOP;
  const heightAt = (x: number): number => {
    if (x < left) return DECK_TOP - rise * (x / left) ** 2;
    if (x > right) return DECK_TOP - rise * ((width - x) / (width - right)) ** 2;
    const fromMiddle = (2 * (x - left)) / (right - left) - 1;
    return CABLE_TOP + (rise - SAG) * (1 - fromMiddle ** 2);
  };
  return { towers: [left, right], heightAt };
}

/** One hanger above the middle of each plate. A plate alone has a row of them. */
function hangersOf(plates: Plate[], width: number): { x: number; status: Plate["status"] }[] {
  const [only] = plates;
  if (plates.length === 1 && only) {
    const step = width / (HANGERS_OF_ONE_PLATE + 1);
    return Array.from({ length: HANGERS_OF_ONE_PLATE }, (_, i) => ({
      x: (i + 1) * step,
      status: only.status,
    }));
  }
  const all = plates.reduce((sum, plate) => sum + plate.chars, 0) || 1;
  let before = 0;
  return plates.map(({ chars, status }) => {
    const x = ((before + chars / 2) / all) * width;
    before += chars;
    return { x, status };
  });
}

function Cable({ plates, width }: { plates: Plate[]; width: number }) {
  const { towers, heightAt } = cableOf(width);
  const points = Array.from({ length: CABLE_STEPS + 1 }, (_, i) => {
    const x = (width * i) / CABLE_STEPS;
    return `${x.toFixed(1)},${heightAt(x).toFixed(1)}`;
  });
  return (
    <svg aria-hidden="true">
      {hangersOf(plates, width).map(({ x, status }) => (
        <line
          key={x}
          className="hang"
          data-st={status}
          x1={x}
          x2={x}
          y1={heightAt(x)}
          y2={DECK_TOP}
        />
      ))}
      <polyline className="cable" points={points.join(" ")} />
      {towers.map((x) => (
        <path
          key={x}
          className="tower"
          d={`M${x - 7} ${TOWER_FOOT}L${x - 5} 4h10L${x + 7} ${TOWER_FOOT}z`}
        />
      ))}
    </svg>
  );
}

/**
 * The progress for a screen reader. It is not the deck itself, because a progress bar cannot hold
 * buttons. A new text at each 10 %: it says "translated" only when no piece is without a translation.
 */
function Progress() {
  const run = useApp((state) => state.run);
  const now = run ? percent(run) : 0;
  const [last, setLast] = useState({ at: 0, text: "" });
  if (now !== last.at) {
    const step = spokenStep(last.at, now);
    const word = run && counts(run).notTranslated > 0 ? "finished" : "translated";
    const same = now < last.at ? "" : last.text;
    setLast({ at: now, text: step === null ? same : `${step} % ${word}` });
  }
  return (
    <>
      <div
        className="sr-only"
        role="progressbar"
        aria-label="Progress of the translation"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={now}
      />
      <p className="sr-only" aria-live="polite">
        {last.text}
      </p>
    </>
  );
}

export function Bridge() {
  const page = usePage();
  const pieces = usePieces();
  const selected = useApp((state) => state.selected);
  const deck = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const plates = pieces ? groupPlates(pieces) : ONE_PLATE;

  useEffect(() => {
    const element = deck.current;
    if (!element) return;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <div className="span">
      {width > 0 && <Cable plates={plates} width={width} />}
      {/* biome-ignore lint/a11y/useSemanticElements: a fieldset is for form fields. */}
      <div ref={deck} className="deck" role="group" aria-label="Pieces of the text">
        {plates.map(({ from, to, chars, status }, i) => {
          const look = { "data-seg": i, "data-st": status, style: { flex: `${chars} 1 0` } };
          if (plates.length === 1) return <span key={from} {...look} title={STATE[status]} />;
          const label = labelOf(from, to, status);
          const current = selected !== null && from <= selected && selected <= to;
          return (
            <button
              key={from}
              type="button"
              {...look}
              title={label}
              aria-label={label}
              aria-current={current || undefined}
              onClick={() => showPiece(page, from)}
            />
          );
        })}
      </div>
      <Progress />
    </div>
  );
}

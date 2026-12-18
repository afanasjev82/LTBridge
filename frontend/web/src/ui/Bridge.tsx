// The bridge is the progress bar: a cable on two towers, and a deck with one plate for each piece.
import { type CSSProperties, useEffect, useRef, useState } from "react";
import {
  groupPlates,
  maxPlatesFor,
  type Plate,
  percent,
  pieceOfPlate,
  spokenStep,
} from "../core/figures";
import { counts } from "../core/runner";
import { type OnPick, onArrows, showPiece, useApp, usePage, usePieces } from "./page";
import { labelOf, labelOfPiece, STATE, stateNameOf } from "./words";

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

/** The width follows the length. A plate of more than one piece is filled by its finished share. */
function lookOf({ from, to, chars, share, status }: Plate) {
  const style: CSSProperties & { "--p"?: string } = { flex: `${chars} 1 0` };
  if (to > from) style["--p"] = `${share * 100}%`;
  return { "data-st": status, "data-group": to > from || undefined, style };
}

export function Bridge({ onPick }: { onPick: OnPick }) {
  const page = usePage();
  const pieces = usePieces();
  const selected = useApp((state) => state.selected);
  const deck = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  // A narrow deck has fewer plates, so that each plate stays wide enough to see and to click.
  const plates = pieces ? groupPlates(pieces, maxPlatesFor(width)) : ONE_PLATE;
  /** A plate of more than one piece selects the piece with a problem, if it has one. */
  const pieceOf = (plate: Plate | undefined) => (plate && pieces ? pieceOfPlate(pieces, plate) : 0);
  const current = plates.findIndex(
    ({ from, to }) => selected !== null && from <= selected && selected <= to,
  );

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
      <div
        ref={deck}
        className="deck"
        role="group"
        aria-label="Pieces of the text"
        onKeyDown={onArrows((button) => {
          showPiece(page, pieceOf(plates[Number(button.dataset.seg)]));
          // The card would take the focus from the plates.
          onPick(null);
        })}
      >
        {plates.map((plate, i) => {
          const { from, to, status } = plate;
          const look = { "data-seg": i, ...lookOf(plate) };
          // A plate of one piece has the name of that piece; a group has the name of its worst state.
          const one = from === to ? pieces?.[from] : undefined;
          if (plates.length === 1) {
            return <span key={from} {...look} title={one ? stateNameOf(one) : STATE[status]} />;
          }
          const label = one ? labelOfPiece(one) : labelOf(from, to, status);
          return (
            <button
              key={from}
              type="button"
              {...look}
              title={label}
              aria-label={label}
              aria-current={i === current || undefined}
              tabIndex={i === Math.max(current, 0) ? 0 : -1}
              onClick={(event) => {
                showPiece(page, pieceOf(plate));
                onPick(event.currentTarget);
              }}
            />
          );
        })}
      </div>
      <Progress />
    </div>
  );
}

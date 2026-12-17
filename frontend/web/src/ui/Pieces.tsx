// A long text piece by piece: the source, the numbered pier and the answer.
import { memo } from "react";
import type { Piece } from "../core/runner";
import { editText, useApp, usePage, usePieces } from "./page";
import { cn } from "./parts/cn";
import { labelOf, reasonOf } from "./words";

/** Three lines in the place of a text that is not here yet. */
export function Skeleton() {
  return (
    <>
      <i className="sk" />
      <i className="sk" />
      <i className="sk" />
    </>
  );
}

function Answer({ piece, source, target }: { piece: Piece; source: string; target: string }) {
  const { controller } = usePage();
  const { i, status, why, out } = piece;
  if (status === "wait" || status === "run") return <Skeleton />;
  if (status === "ok" || status === "cache") {
    return (
      <p dir="auto" lang={target}>
        {out}
      </p>
    );
  }
  return (
    <>
      {status === "mark" && (
        <p dir="auto" className="mb-2">
          {out ?? source}
        </p>
      )}
      <p className={cn("nt", status)}>
        {reasonOf(piece)}
        {why !== "too-long" && (
          <button type="button" onClick={() => controller.retry(i)}>
            Retry
          </button>
        )}
      </p>
    </>
  );
}

/** A run changes only the `piece` of a row that changes, so all other rows stay as they are. */
const Row = memo(function Row(props: { piece: Piece; target: string; current: boolean }) {
  const { piece, target, current } = props;
  const { controller } = usePage();
  const { i, o, n, status } = piece;
  const source = controller.text().slice(o, o + n);
  const label = labelOf(i, i, status);
  return (
    <li className="row" data-row={i} aria-current={current || undefined}>
      <p className="pc src" dir="auto">
        {source}
      </p>
      <button
        type="button"
        className="pier"
        data-pier={i}
        data-st={status}
        title={label}
        aria-label={label}
        onClick={() => controller.select(i)}
      >
        <b>{i + 1}</b>
      </button>
      <div className="pc" data-out={i} data-st={status}>
        <Answer piece={piece} source={source} target={target} />
      </div>
    </li>
  );
});

export function Pieces() {
  const page = usePage();
  const pieces = usePieces();
  const target = useApp((state) => state.target);
  const selected = useApp((state) => state.selected);
  return (
    <>
      <div className="tools">
        <button type="button" className="btn out" onClick={() => editText(page)}>
          Edit text
        </button>
      </div>
      {pieces === null ? (
        <p className="short text-soft">The pieces of the text appear here.</p>
      ) : (
        <ol className="rows">
          {pieces.map((piece) => (
            <Row key={piece.i} piece={piece} target={target} current={piece.i === selected} />
          ))}
        </ol>
      )}
    </>
  );
}

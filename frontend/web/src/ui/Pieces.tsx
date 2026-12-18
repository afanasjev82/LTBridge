// A long text piece by piece: the source, the numbered pier and the answer.
import { type MouseEvent, memo, useEffect, useRef, useState } from "react";
import { isHalted } from "../app/controller";
import type { Piece } from "../core/runner";
import { OpenFile } from "./OpenFile";
import { editText, type OnPick, type Place, tryPiece, useApp, usePage, usePieces } from "./page";
import { cn } from "./parts/cn";
import { TextTools } from "./TextTools";
import { labelOfPiece, NO_BETTER, reasonOf } from "./words";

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

/** `halted`: the run did not end. Then "Continue" is the next step, and a row has no "Retry". */
function Answer(props: { piece: Piece; source: string; target: string; halted: boolean }) {
  const { piece, source, target, halted } = props;
  const page = usePage();
  const { i, status, why, out, retryFailed } = piece;
  if (status === "wait" || status === "run") return <Skeleton />;
  if (status === "ok" || status === "cache") {
    return (
      <>
        <p dir="auto" lang={target}>
          {out}
        </p>
        {retryFailed && <p className="nt mt-2">{NO_BETTER}</p>}
      </>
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
        {why !== "too-long" && !halted && (
          <button type="button" onClick={() => tryPiece(page, i, "retry")}>
            Retry
          </button>
        )}
      </p>
    </>
  );
}

/**
 * A row can be much higher than the window, so the card opens at the pointer. A click of the keyboard
 * has no pointer: then it is the middle of the part of the pier that is in view.
 */
function placeOf({ detail, clientX, clientY }: MouseEvent, pier: Element | null): Place {
  let point = { x: clientX, y: clientY };
  if (detail === 0 && pier) {
    const { left, right, top, bottom } = pier.getBoundingClientRect();
    point = { x: (left + right) / 2, y: (Math.max(top, 0) + Math.min(bottom, innerHeight)) / 2 };
  }
  return { getBoundingClientRect: () => DOMRect.fromRect(point) };
}

/** A run changes only the `piece` of a row that changes, so all other rows stay as they are. */
const Row = memo(function Row(props: {
  piece: Piece;
  target: string;
  current: boolean;
  halted: boolean;
  onPick: OnPick;
}) {
  const { piece, target, current, halted, onPick } = props;
  const { controller } = usePage();
  const { i, o, n, status } = piece;
  const source = controller.text().slice(o, o + n);
  const label = labelOfPiece(piece);

  function onClick(event: MouseEvent<HTMLElement>): void {
    const part = event.target as Element;
    const onPier = part.closest(".pier") !== null;
    // "Retry" has its own action, and a user who marks a text wants to copy it.
    if (part.closest("button") && !onPier) return;
    if (!onPier && getSelection()?.isCollapsed === false) return;
    controller.select(i);
    onPick(placeOf(event, event.currentTarget.querySelector(".pier")));
  }

  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the pier in it is a button, for the keyboard.
    <li className="row" data-row={i} aria-current={current || undefined} onClick={onClick}>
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
      >
        <b>{i + 1}</b>
      </button>
      <div className="pc" data-out={i} data-st={status}>
        <Answer piece={piece} source={source} target={target} halted={halted} />
      </div>
    </li>
  );
});

export function Pieces({ onPick }: { onPick: OnPick }) {
  const page = usePage();
  const pieces = usePieces();
  const target = useApp((state) => state.target);
  const selected = useApp((state) => state.selected);
  const halted = useApp((state) => isHalted(state.run));
  const edit = useRef<HTMLButtonElement>(null);
  const [said, setSaid] = useState("");
  const count = pieces?.length ?? 0;

  // The view came by itself (a paste of a long text, Ctrl+Enter): the text box went away with the
  // focus. The focus goes to "Edit text", and the status says what is on the page now.
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when the view opens.
  useEffect(() => {
    if (document.activeElement !== document.body && document.activeElement !== null) return;
    edit.current?.focus();
    if (count > 0) setSaid(`The text is shown in ${count} pieces`);
  }, []);

  return (
    <>
      <div className="tools">
        <button ref={edit} type="button" className="btn out" onClick={() => editText(page)}>
          Edit text
        </button>
        <OpenFile />
        <TextTools />
        <p role="status" className="sr-only">
          {said}
        </p>
      </div>
      {pieces === null ? (
        <p className="short text-soft">The pieces of the text appear here.</p>
      ) : (
        <ol className="rows">
          {pieces.map((piece) => (
            <Row
              key={piece.i}
              piece={piece}
              target={target}
              current={piece.i === selected}
              halted={halted}
              onPick={onPick}
            />
          ))}
        </ol>
      )}
    </>
  );
}

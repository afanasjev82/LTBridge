// A long text piece by piece: the source, the numbered pier and the answer.
import {
  type MouseEvent,
  memo,
  type PointerEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { isHalted } from "../app/controller";
import type { Piece } from "../core/runner";
import { OpenFile } from "./OpenFile";
import { editText, type OnPick, type Place, tryPiece, useApp, usePage, usePieces } from "./page";
import { cn } from "./parts/cn";
import { ResultTools } from "./ResultTools";
import { TextTools } from "./TextTools";
import { SOURCE_CLICK_MS } from "./timing";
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

/**
 * The place of the click in the source text of a piece, in UTF-16 units from the start of the piece.
 * The paragraph has one text node: the source text.
 */
function placeIn(source: Element, { clientX, clientY }: MouseEvent): number {
  const point = document.caretPositionFromPoint?.(clientX, clientY);
  let node = point?.offsetNode;
  let offset = point?.offset ?? 0;
  if (!node || !source.contains(node)) {
    // A browser without the method: the click has put a caret there.
    const selection = getSelection();
    node = selection?.anchorNode ?? undefined;
    offset = selection?.anchorOffset ?? 0;
  }
  if (!node || !source.contains(node)) return 0;
  // A place between the children of the paragraph: before or after its text.
  if (node === source) return offset === 0 ? 0 : (source.textContent?.length ?? 0);
  return offset;
}

/**
 * A click on the source text opens the text box with the caret at that place (`at`, in the text of
 * the controller). Null = a click that selects a word or a line: then the text box does not open.
 */
type OnEdit = (at: number | null) => void;
/** The pointer went down on this source text: it looks pressed until the text box opens or not. */
type OnPress = (source: Element) => void;

/** A run changes only the `piece` of a row that changes, so all other rows stay as they are. */
const Row = memo(function Row(props: {
  piece: Piece;
  target: string;
  current: boolean;
  halted: boolean;
  onPick: OnPick;
  onEdit: OnEdit;
  onPress: OnPress;
}) {
  const { piece, target, current, halted, onPick, onEdit, onPress } = props;
  const { controller } = usePage();
  const { i, o, n, status } = piece;
  const source = controller.text().slice(o, o + n);
  const label = labelOfPiece(piece);

  function onClick(event: MouseEvent<HTMLElement>): void {
    const part = event.target as Element;
    const onPier = part.closest(".pier") !== null;
    // "Retry" has its own action, and a user who marks a text wants to copy it.
    if (part.closest("button") && !onPier) return;
    const marked = getSelection()?.isCollapsed === false;
    const text = part.closest(".src");
    if (text) {
      onEdit(marked || event.detail > 1 ? null : o + placeIn(text, event));
      return;
    }
    // A click on another part ends a click on the source text that waits.
    onEdit(null);
    if (!onPier && marked) return;
    controller.select(i);
    onPick(placeOf(event, event.currentTarget.querySelector(".pier")));
  }

  function onPointerDown({ button, target }: PointerEvent<HTMLElement>): void {
    const text = (target as Element).closest(".src");
    if (button === 0 && text) onPress(text);
  }

  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: the pier in it is a button, for the keyboard.
    <li
      className="row"
      data-row={i}
      aria-current={current || undefined}
      onClick={onClick}
      onPointerDown={onPointerDown}
    >
      {/* Not a button: a user can also select a part of the text, for a copy. */}
      <p className="pc src" dir="auto" title="Click to edit">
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
  const later = useRef<ReturnType<typeof setTimeout>>(undefined);
  const pressed = useRef<Element | null>(null);

  const release = useCallback(() => {
    pressed.current?.classList.remove("pressed");
    pressed.current = null;
  }, []);

  // The source text looks pressed at once. When no click comes (the pointer went up on another
  // part, or a touch became a scroll), it looks normal again.
  const onPress = useCallback<OnPress>(
    (source) => {
      release();
      source.classList.add("pressed");
      pressed.current = source;
      const end = () => {
        removeEventListener("pointerup", end, true);
        removeEventListener("pointercancel", end, true);
        // The click comes after the pointerup, in the same task.
        setTimeout(() => later.current === undefined && release());
      };
      addEventListener("pointerup", end, true);
      addEventListener("pointercancel", end, true);
    },
    [release],
  );

  // The first click of a double click must not open the text box: the user selects a word. So the
  // text box opens when no second click came. The text must still be the same. Any later pointer
  // or key ends the wait (also the second click): that action is for another part of the page.
  const waiting = useRef<() => void>(() => {});
  const onEdit = useCallback<OnEdit>(
    (at) => {
      waiting.current();
      // The pointerup of the click ends a pressed look (onPress).
      if (at === null) return;
      const text = page.controller.text();
      const end = () => {
        clearTimeout(later.current);
        later.current = undefined;
        removeEventListener("pointerdown", cancel, true);
        removeEventListener("keydown", cancel, true);
        waiting.current = () => {};
      };
      const cancel = () => {
        end();
        release();
      };
      later.current = setTimeout(() => {
        cancel();
        if (page.controller.text() === text) editText(page, at);
      }, SOURCE_CLICK_MS);
      addEventListener("pointerdown", cancel, true);
      addEventListener("keydown", cancel, true);
      waiting.current = end;
    },
    [page, release],
  );
  useEffect(() => () => waiting.current(), []);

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
        <div className="acts">
          <button ref={edit} type="button" className="btn out" onClick={() => editText(page)}>
            Edit text
          </button>
          <OpenFile />
          <TextTools />
          <p role="status" className="sr-only">
            {said}
          </p>
        </div>
        <div className="acts">
          <ResultTools />
        </div>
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
              onEdit={onEdit}
              onPress={onPress}
            />
          ))}
        </ol>
      )}
    </>
  );
}

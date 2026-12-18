import { useEffect, useRef, useState } from "react";
import { useStore } from "../app/store";
import { clearText, copyText, undoClear, useApp, usePage } from "./page";
import { Icon } from "./parts/icons";

const UNDO_GONE = "Undo is no longer possible";

/**
 * "Copy text" and "Clear text" for the whole source text, in the tools row of each view. They show
 * only when there is a text. After a clear, "Undo clear" is in the place of "Clear text" for some
 * time.
 */
export function TextTools() {
  const page = usePage();
  const { controller } = page;
  const waiting = useStore(page.draft.store, (state) => state.waiting);
  const chars = useApp((state) => state.chars);
  const running = useApp((state) => state.run?.phase === "running");
  const canUndo = useApp((state) => state.canUndoClear);
  const undoButton = useRef<HTMLButtonElement>(null);
  const [said, setSaid] = useState("");

  // When the time of the offer ends, the button goes away. A focus on it would go to the body, so
  // it goes to the text box. This looks before React removes the button.
  useEffect(
    () =>
      controller.store.subscribe(() => {
        const { canUndoClear, undoClearTimedOut } = controller.store.get();
        if (canUndoClear) return setSaid("");
        const button = undoButton.current;
        if (!undoClearTimedOut || button === null || document.activeElement !== button) return;
        document.querySelector("textarea")?.focus();
        setSaid(UNDO_GONE);
      }),
    [controller],
  );

  // The box can have a text that the controller does not have yet.
  const empty = (waiting ?? chars) === 0;
  return (
    <>
      {!empty && (
        <button type="button" className="btn out" onClick={() => copyText(page)}>
          <Icon name="copy" />
          Copy text
        </button>
      )}
      {canUndo ? (
        <button
          ref={undoButton}
          type="button"
          className="btn out"
          data-undo-clear
          onClick={() => undoClear(page)}
        >
          Undo clear
        </button>
      ) : (
        !empty && (
          // A run must be cancelled first.
          <button
            type="button"
            className="btn out"
            disabled={running}
            onClick={() => clearText(page)}
          >
            <Icon name="close" />
            Clear text
          </button>
        )
      )}
      <p role="status" className="sr-only">
        {said}
      </p>
    </>
  );
}

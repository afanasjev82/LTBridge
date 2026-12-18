import { useStore } from "../app/store";
import { clearText, copyText, undoClear, useApp, usePage } from "./page";
import { Icon } from "./parts/icons";

/**
 * "Copy text" and "Clear text" for the whole source text, in the tools row of each view. After a
 * clear, "Undo clear" is in the place of "Clear text" for some time.
 */
export function TextTools() {
  const page = usePage();
  const waiting = useStore(page.draft.store, (state) => state.waiting);
  const chars = useApp((state) => state.chars);
  const running = useApp((state) => state.run?.phase === "running");
  const canUndo = useApp((state) => state.canUndoClear);
  // The box can have a text that the controller does not have yet.
  const empty = (waiting ?? chars) === 0;
  return (
    <>
      <button type="button" className="btn out" disabled={empty} onClick={() => copyText(page)}>
        <Icon name="copy" />
        Copy text
      </button>
      {canUndo ? (
        <button type="button" className="btn out" data-undo-clear onClick={() => undoClear(page)}>
          Undo clear
        </button>
      ) : (
        // A run must be cancelled first.
        <button
          type="button"
          className="btn out"
          disabled={empty || running}
          onClick={() => clearText(page)}
        >
          <Icon name="close" />
          Clear text
        </button>
      )}
    </>
  );
}

// The question for the encoding of a file that is not UTF-8. The page never guesses it.
import { useRef } from "react";
import { chooseEncoding, useApp, usePage } from "./page";
import { Dialog } from "./parts/dialog";
import { encodingName } from "./words";

export function EncodingDialog() {
  const page = usePage();
  const { controller } = page;
  const ask = useApp((state) => state.ask);
  const bad = ask?.bad ?? 0;
  // The button that opened the file chooser goes away when the text of the file is there.
  const chosen = useRef(false);
  const toText = () => {
    const box = chosen.current && document.querySelector("textarea");
    chosen.current = false;
    return box || true;
  };
  return (
    <Dialog
      open={ask !== null}
      onOpenChange={(open) => !open && controller.cancelAsk()}
      title="This file is not UTF-8. Choose its encoding."
      finalFocus={toText}
    >
      {ask && (
        <form
          className="grid gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            chosen.current = true;
            void chooseEncoding(page, ask.encoding);
          }}
        >
          <p className="text-sm text-soft [overflow-wrap:anywhere]" dir="auto">
            {ask.name}
          </p>
          <label className="grid gap-1">
            Encoding
            <select
              className="field"
              value={ask.encoding}
              onChange={(event) => controller.tryEncoding(event.target.value)}
            >
              {ask.choices.map((choice) => (
                <option key={choice} value={choice}>
                  {encodingName(choice)}
                </option>
              ))}
            </select>
          </label>
          <pre className="preview" data-testid="preview" dir="auto">
            {ask.preview}
          </pre>
          <div role="status">
            {bad > 0 && (
              <p className="text-sm font-semibold text-(--warn)">
                {bad === 1
                  ? "1 character does not fit this encoding"
                  : `${bad.toLocaleString("en-US")} characters do not fit this encoding`}
              </p>
            )}
          </div>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn out" onClick={controller.cancelAsk}>
              Cancel
            </button>
            <button type="submit" className="btn pri">
              Use this encoding
            </button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

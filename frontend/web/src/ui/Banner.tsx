// What the user must know about a result that is not complete. It is above both views.
import { counts, type RunState } from "../core/runner";
import { useApp, usePage } from "./page";
import { reasonOf } from "./words";

function Problem({ run }: { run: RunState }) {
  const { controller } = usePage();
  const bad = run.pieces.filter(({ status }) => status === "mark" || status === "fail");
  const [first] = bad;
  if (run.phase === "running" || !first) return null;

  const alone = run.pieces.length === 1;
  const done = run.phase === "done";
  const again = bad.filter((piece) => piece.why !== "too-long").length;
  return (
    <div className="line" data-testid="banner">
      <p>
        {alone ? reasonOf(first) : <b className="font-semibold">{controller.summary()}</b>}
        {!alone && done && counts(run).translated > 0 && " The rest of the text is complete."}
      </p>
      {done && again > 0 && (
        <button type="button" className="btn pri" onClick={controller.retryAll}>
          {alone ? "Retry" : `Retry ${again} ${again === 1 ? "piece" : "pieces"}`}
        </button>
      )}
    </div>
  );
}

/** It stays in view: below a long result, or in the second pane of a small phone, nobody sees it. */
export function Banner() {
  const run = useApp((state) => state.run);
  return (
    <div role="status" className="note">
      {run && <Problem run={run} />}
    </div>
  );
}

/** The texts of html that the pieces do not have. A text that goes whole has them all. */
export function Kept() {
  const { attributes, scripts } = useApp((state) => state.kept);
  const shown = useApp(({ way, run }) => way === "pieces" && run?.phase !== "running");
  if (!shown || attributes + scripts === 0) return null;
  return (
    <div className="px-(--gap) pt-2 text-sm text-soft">
      {attributes > 0 && (
        <p>
          {attributes === 1
            ? "1 attribute text stays in the source language"
            : `${attributes} attribute texts stay in the source language`}
        </p>
      )}
      {scripts > 0 && (
        <p>
          {scripts === 1
            ? "1 script has texts that stay in the source language"
            : `${scripts} scripts have texts that stay in the source language`}
        </p>
      )}
    </div>
  );
}

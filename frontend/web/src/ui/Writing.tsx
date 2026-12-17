import { useEffect, useRef } from "react";
import { LONG_SAMPLE, SAMPLE_SOURCE, SHORT_SAMPLE, sampleTarget } from "../app/samples";
import { useStore } from "../app/store";
import { counts } from "../core/runner";
import { useApp, usePage } from "./page";
import { Icon } from "./parts/icons";
import { reasonOf } from "./words";

const PASTES = ["insertFromPaste", "insertFromDrop"];

function Source() {
  const { controller, draft } = usePage();
  const box = useRef<HTMLTextAreaElement>(null);
  const waiting = useStore(draft.store, (state) => state.waiting);
  const chars = useApp((state) => state.chars);

  useEffect(() => (box.current ? draft.attach(box.current) : undefined), [draft]);

  function trySample(sample: string): void {
    draft.replace(() => {
      const { target, languages } = controller.store.get();
      controller.setSource(SAMPLE_SOURCE);
      controller.setTarget(sampleTarget(target, languages));
      controller.setText(sample, "pasted");
    });
    // The button goes away.
    box.current?.focus();
  }

  return (
    <section className="pane" aria-label="Source">
      <textarea
        ref={box}
        dir="auto"
        aria-label="Text to translate"
        placeholder="Type or paste a text of any length, or drop a file here"
        onInput={({ nativeEvent }) => {
          const how = nativeEvent instanceof InputEvent ? nativeEvent.inputType : "";
          if (PASTES.includes(how)) draft.pasted();
          else draft.typed();
        }}
      />
      {(waiting ?? chars) === 0 && (
        <div className="flex flex-wrap gap-2 px-[22px] pb-[22px]">
          <button type="button" className="btn out" onClick={() => trySample(SHORT_SAMPLE)}>
            Try a short text
          </button>
          <button type="button" className="btn out" onClick={() => trySample(LONG_SAMPLE)}>
            Try a long text
          </button>
          <button type="button" className="btn out" disabled>
            <Icon name="file" />
            Open a file
          </button>
        </div>
      )}
    </section>
  );
}

/**
 * What went wrong, with the way to try again. It is above both panes and stays in view: below a long
 * result, or in the second pane of a small phone, nobody sees it.
 */
function Problem() {
  const { controller } = usePage();
  const run = useApp((state) => state.run);
  if (run?.phase !== "done") return null;
  const bad = run.pieces.filter(({ status }) => status === "mark" || status === "fail");
  const [first] = bad;
  if (!first) return null;
  return (
    <p className="line note" data-testid="problem">
      {run.pieces.length === 1 ? reasonOf(first) : controller.summary()}
      {bad.some((piece) => piece.why !== "too-long") && (
        <button type="button" className="btn out" onClick={controller.retryAll}>
          Retry
        </button>
      )}
    </p>
  );
}

function Result() {
  const { controller } = usePage();
  const run = useApp((state) => state.run);
  if (run === null) {
    return <p className="short text-soft">The translation appears here, piece by piece.</p>;
  }
  if (run.phase === "running") {
    return (
      <div className="short" data-st="run">
        <span className="sr-only">In progress</span>
        <i className="sk" />
        <i className="sk" />
        <i className="sk" />
      </div>
    );
  }
  if (counts(run).waiting > 0) {
    return <p className="short text-soft">The translation is not finished.</p>;
  }
  // When nothing came back, the source text alone would look like an answer.
  if (!run.pieces.some((piece) => piece.out !== null)) {
    return <p className="short text-soft">There is no translation.</p>;
  }
  return (
    <p className="short" data-testid="result" dir="auto" lang={run.input.target}>
      {controller.result()}
    </p>
  );
}

export function Writing() {
  return (
    <>
      <Problem />
      <div className="write">
        <Source />
        <section className="pane" aria-label="Translation">
          <Result />
        </section>
      </div>
    </>
  );
}

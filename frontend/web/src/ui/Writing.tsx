import { useEffect, useRef } from "react";
import { LONG_SAMPLE, SAMPLE_SOURCE, SHORT_SAMPLE, sampleTarget } from "../app/samples";
import { useStore } from "../app/store";
import { counts } from "../core/runner";
import { OpenFile } from "./OpenFile";
import { Skeleton } from "./Pieces";
import { useApp, usePage } from "./page";
import { TextTools } from "./TextTools";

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
    // The gap: the frame of the text box (its focus outline) ends above the buttons, not on them.
    <section className="pane gap-2" aria-label="Source">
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
      <div className="flex flex-wrap gap-2 px-[22px] pb-[22px]">
        {(waiting ?? chars) === 0 && (
          <>
            <button type="button" className="btn out" onClick={() => trySample(SHORT_SAMPLE)}>
              Try a short text
            </button>
            <button type="button" className="btn out" onClick={() => trySample(LONG_SAMPLE)}>
              Try a long text
            </button>
          </>
        )}
        <OpenFile />
        <TextTools />
      </div>
    </section>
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
        <Skeleton />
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
    <div className="write">
      <Source />
      <section className="pane" aria-label="Translation">
        <Result />
      </section>
    </div>
  );
}

import { useEffect, useRef } from "react";
import { LONG_SAMPLE, SAMPLE_SOURCE, SHORT_SAMPLE, sampleTarget } from "../app/samples";
import { useStore } from "../app/store";
import { KNOWN_TYPES } from "../core/files";
import { counts } from "../core/runner";
import { Skeleton } from "./Pieces";
import { openFile, useApp, usePage } from "./page";
import { Icon } from "./parts/icons";

const PASTES = ["insertFromPaste", "insertFromDrop"];

function Source() {
  const page = usePage();
  const { controller, draft } = page;
  const box = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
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
          <button type="button" className="btn out" onClick={() => picker.current?.click()}>
            <Icon name="file" />
            Open a file
          </button>
          <input
            ref={picker}
            type="file"
            accept={KNOWN_TYPES.join(",")}
            hidden
            onChange={({ currentTarget }) => {
              const file = currentTarget.files?.[0];
              // The same file can then be chosen again.
              currentTarget.value = "";
              if (file) void openFile(page, file);
            }}
          />
        </div>
      )}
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

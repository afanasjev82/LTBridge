import { type ReactNode, useEffect, useRef, useState } from "react";
import { LONG_SAMPLE, SAMPLE_SOURCE, SHORT_SAMPLE, sampleTarget } from "../app/samples";
import { useStore } from "../app/store";
import { counts } from "../core/runner";
import { OpenFile } from "./OpenFile";
import { Skeleton } from "./Pieces";
import { useApp, usePage } from "./page";
import { ResultTools } from "./ResultTools";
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
    <>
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
      <div className="acts">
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
    </>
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

type PaneName = "Source" | "Translation";

function Pane(props: { name: PaneName; selected: string | null; children: ReactNode }) {
  const { name, selected, children } = props;
  return (
    <section className="pane" aria-label={name} data-selected={selected === name || undefined}>
      {children}
    </section>
  );
}

/**
 * The name of the pane where the user is: the last place of the focus or of a press of the pointer.
 * A press on a text that takes no focus also counts. Null = a place outside of both panes.
 */
function useSelectedPane(): string | null {
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    const select = (place: Element | null) =>
      setSelected(place?.closest(".pane")?.getAttribute("aria-label") ?? null);
    const listen = ({ target }: Event) => select(target instanceof Element ? target : null);
    // The focus can be in the text box before the listeners are there.
    select(document.activeElement);
    document.addEventListener("pointerdown", listen, true);
    document.addEventListener("focusin", listen, true);
    return () => {
      document.removeEventListener("pointerdown", listen, true);
      document.removeEventListener("focusin", listen, true);
    };
  }, []);
  return selected;
}

/**
 * Gives the heights of the button rows to the CSS, without the padding of a row: `--tools-h` is the
 * higher one of the two, `--tools-last-h` is the one of the result (0 px without buttons). The toast
 * stands above the buttons, also when they wrap (tokens.css).
 */
function useToolsHeight() {
  const view = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const { style } = document.documentElement;
    const rows = [...(view.current?.querySelectorAll(".acts") ?? [])];
    const heights = rows.map(() => 0);
    const observer = new ResizeObserver((entries) => {
      for (const { target, contentRect } of entries) {
        heights[rows.indexOf(target)] = contentRect.height;
      }
      style.setProperty("--tools-h", `${Math.max(...heights)}px`);
      style.setProperty("--tools-last-h", `${heights.at(-1)}px`);
    });
    for (const row of rows) observer.observe(row);
    return () => {
      observer.disconnect();
      style.removeProperty("--tools-h");
      style.removeProperty("--tools-last-h");
    };
  }, []);
  return view;
}

export function Writing() {
  const selected = useSelectedPane();
  const view = useToolsHeight();
  return (
    <div className="write" ref={view}>
      <Pane name="Source" selected={selected}>
        <Source />
      </Pane>
      <Pane name="Translation" selected={selected}>
        <Result />
        {/* Without buttons the row stays, so the text above it has its place from the start. */}
        <div className="acts">
          <ResultTools />
        </div>
      </Pane>
    </div>
  );
}

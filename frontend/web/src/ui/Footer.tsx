import { type MouseEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useStore } from "../app/store";
import { browserTimers } from "../app/timers";
import { figures, fmtAbout, fmtClock, fmtNumber, fmtSpeed } from "../core/figures";
import { sizeRefusal } from "../core/route";
import { counts } from "../core/runner";
import { copy, download, go, newTranslation, useApp, usePage } from "./page";
import { Icon } from "./parts/icons";

const TICK_MS = 250;
const SHORT_TIME_MS = 10_000;
/** Two clicks within this time are a double click. */
const DOUBLE_CLICK_MS = 500;

/** The time of now, again and again while `running`. */
function useNow(running: boolean): number {
  const [, setTicks] = useState(0);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setTicks((ticks) => ticks + 1), TICK_MS);
    return () => clearInterval(timer);
  }, [running]);
  return browserTimers.now();
}

function fmtTime(ms: number): string {
  if (ms < 100) return "under 0.1 s";
  return ms < SHORT_TIME_MS ? `${(ms / 1000).toFixed(1)} s` : fmtClock(ms);
}

function Figure({ name, id, children }: { name: string; id: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd data-testid={`figure-${id}`}>{children}</dd>
    </div>
  );
}

function FigureList() {
  const { draft } = usePage();
  const waiting = useStore(draft.store, (state) => state.waiting);
  const chars = useApp((state) => state.chars);
  const run = useApp((state) => state.run);
  const copied = useApp((state) => state.copiedChars);
  const estimate = useApp((state) => state.estimateMs);
  const running = run?.phase === "running";
  const now = useNow(running);

  const all = run && figures(run, copied, now);
  const { charsDone, timeMs, leftMs, tokensIn, tokensOut, speed } = all ?? {};
  // Before a run there is nothing to report. The page never shows a 0 for that.
  const absent = run === null ? "not measured" : running ? "measuring" : "not reported";
  return (
    <dl className="fig">
      <Figure name="Characters" id="chars">
        {all && charsDone != null ? (
          <>
            {fmtNumber(charsDone)} <span>of {fmtNumber(all.charsTotal)}</span>
          </>
        ) : (
          fmtNumber(waiting ?? chars)
        )}
      </Figure>
      <Figure name="Time" id="time">
        {timeMs != null ? fmtTime(timeMs) : estimate !== null ? fmtAbout(estimate) : absent}
        {leftMs != null && <span> about {fmtClock(Math.max(leftMs, 1000))} left</span>}
      </Figure>
      <Figure name="Tokens" id="tokens">
        {tokensIn != null && tokensOut != null ? (
          <>
            {fmtNumber(tokensIn)} <span>in</span> {fmtNumber(tokensOut)} <span>out</span>
          </>
        ) : (
          absent
        )}
      </Figure>
      <Figure name="Speed" id="speed">
        {speed != null ? (
          <>
            {fmtSpeed(speed)} <span>per second</span>
          </>
        ) : (
          absent
        )}
      </Figure>
    </dl>
  );
}

/**
 * Calls `act` for the first click of a double click only. The button starts and stops a run, so the
 * second click would undo the first.
 */
function useOneClick(): (act: () => void) => (event: MouseEvent) => void {
  const last = useRef(Number.NEGATIVE_INFINITY);
  return (act) =>
    ({ timeStamp }) => {
      const first = timeStamp - last.current > DOUBLE_CLICK_MS;
      last.current = timeStamp;
      if (first) act();
    };
}

function GoButton() {
  const page = usePage();
  const oneClick = useOneClick();
  const { controller, draft } = page;
  const waiting = useStore(draft.store, (state) => state.waiting);
  const caps = useApp((state) => state.caps);
  const bytes = useApp((state) => state.bytes);
  const run = useApp((state) => state.run);
  const view = useApp((state) => state.view);
  const planned = useApp((state) => state.planned);

  const button = (name: string, act: () => void, disabled = false) => (
    <button
      type="button"
      className="btn pri"
      data-testid="go"
      disabled={disabled}
      onClick={oneClick(act)}
    >
      {name}
    </button>
  );
  if (run?.phase === "running") return button("Cancel", controller.cancel);
  if (run?.phase === "done" && (run.pieces.length > 1 || view === "pieces")) {
    return button("New translation", () => newTranslation(page));
  }
  // While the user types, only the length is known. The page reads the text a moment later.
  const empty = waiting === null ? controller.text().trim() === "" : waiting === 0;
  const canContinue = run?.phase === "stopped" || run?.phase === "need-key";
  const refused = caps === null || (waiting === null && sizeRefusal(bytes, caps) !== null);
  const toSend = planned?.filter((piece) => piece.status === "wait").length ?? 0;
  let name = "Translate";
  if (canContinue) name = `Continue, ${counts(run).waiting} left`;
  else if (toSend > 1) name = `Translate ${toSend} pieces`;
  return button(name, () => go(page), empty || refused);
}

export function Footer() {
  const page = usePage();
  const hasResult = useApp(({ run }) => run?.pieces.some((piece) => piece.out !== null) ?? false);
  return (
    <footer className="foot">
      <FigureList />
      <span className="flex-1 max-[760px]:hidden" />
      {hasResult && (
        <>
          <button
            type="button"
            className="btn text-sm"
            data-testid="copy"
            onClick={() => void copy(page)}
          >
            <Icon name="copy" />
            Copy
          </button>
          <button
            type="button"
            className="btn text-sm"
            data-testid="download"
            onClick={() => download(page)}
          >
            <Icon name="download" />
            Download
          </button>
        </>
      )}
      <GoButton />
    </footer>
  );
}

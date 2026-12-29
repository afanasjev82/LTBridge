import {
  type MouseEvent,
  type ReactNode,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { isFinishedInPieces } from "../app/controller";
import { useStore } from "../app/store";
import { browserTimers } from "../app/timers";
import {
  costOf,
  figures,
  fmtAbout,
  fmtClock,
  fmtCost,
  fmtNumber,
  fmtSpeed,
  fmtTime,
} from "../core/figures";
import { sizeRefusal } from "../core/route";
import { counts, type Phase } from "../core/runner";
import { copy, download, go, newTranslation, useApp, usePage } from "./page";
import { Icon } from "./parts/icons";
import { DOUBLE_CLICK_MS, JUST_ENDED_MS } from "./timing";

const TICK_MS = 250;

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

const TOKENS_HELP =
  "Input and output tokens of the engine for this text. " +
  "Cached input tokens show when the engine reports them";
const SPEED_HELP = "Output tokens per second, over the whole run";
const COST_HELP =
  "An estimate from the token counts and the prices of the server. It is not a bill";

/** `help` says what the figure is: a title for the pointer, a description for a screen reader. */
function Figure(props: { name: string; id: string; help?: string; children: ReactNode }) {
  const { name, id, help, children } = props;
  return (
    <div title={help}>
      <dt>{name}</dt>
      <dd data-testid={`figure-${id}`} aria-description={help}>
        {children}
      </dd>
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
  const price = useApp((state) => state.caps?.info?.price ?? null);
  const running = run?.phase === "running";
  const now = useNow(running);

  const all = run && figures(run, copied, now);
  const { charsDone, timeMs, leftMs, tokensIn, tokensOut, tokensTotal, tokensCached, speed } =
    all ?? {};
  const cost = run ? costOf(run.pieces, price) : null;
  // A figure without data says so, as the design says. The page never shows a 0 for that.
  const absent = "not reported";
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
      <Figure name="Tokens" id="tokens" help={TOKENS_HELP}>
        {tokensIn != null && tokensOut != null && tokensTotal != null ? (
          <>
            {fmtNumber(tokensTotal)} <span>total</span> {fmtNumber(tokensIn)}{" "}
            <span>in{tokensCached ? ` (${fmtNumber(tokensCached)} cached)` : ""}</span>{" "}
            {fmtNumber(tokensOut)} <span>out</span>
          </>
        ) : (
          absent
        )}
      </Figure>
      <Figure name="Cost" id="cost" help={COST_HELP}>
        {cost ? (
          <>
            {fmtCost(cost.nano)}
            {cost.currency && <span> {cost.currency}</span>}
            <span> estimate{cost.date && `, price of ${cost.date}`}</span>
          </>
        ) : (
          absent
        )}
      </Figure>
      <Figure name="Speed" id="speed" help={SPEED_HELP}>
        {speed != null ? (
          <>
            {fmtSpeed(speed)} <span>tok/s</span>
          </>
        ) : (
          absent
        )}
      </Figure>
    </dl>
  );
}

/**
 * Calls `act` only for a click that was meant for the action that the button has now.
 * The second click of a double click would undo the first. And when a run ends by itself, "Cancel"
 * becomes a button that takes the result away: a click on "Cancel" that comes too late does nothing.
 * With `hasNewText` the click is for the new text, also when the run of the old one just ended.
 */
function useMeantClick(
  phase: Phase | undefined,
  hasNewText: boolean,
): (act: () => void) => (event: MouseEvent) => void {
  const lastClick = useRef(Number.NEGATIVE_INFINITY);
  const endedAt = useRef(Number.NEGATIVE_INFINITY);
  const before = useRef(phase);
  useLayoutEffect(() => {
    const ended = before.current === "running" && phase === "done";
    // The clock of `timeStamp`.
    endedAt.current = ended ? performance.now() : Number.NEGATIVE_INFINITY;
    before.current = phase;
  }, [phase]);

  return (act) =>
    ({ timeStamp }) => {
      const isSecond = timeStamp - lastClick.current <= DOUBLE_CLICK_MS;
      const isLate = !hasNewText && timeStamp - endedAt.current <= JUST_ENDED_MS;
      lastClick.current = timeStamp;
      if (!isSecond && !isLate) act();
    };
}

function GoButton() {
  const page = usePage();
  const { controller, draft } = page;
  const waiting = useStore(draft.store, (state) => state.waiting);
  const caps = useApp((state) => state.caps);
  const bytes = useApp((state) => state.bytes);
  const run = useApp((state) => state.run);
  const finished = useApp(isFinishedInPieces);
  const planned = useApp((state) => state.planned);
  const preparing = useApp((state) => state.preparing);
  // "New translation" also deletes a new text.
  const meantClick = useMeantClick(run?.phase, waiting !== null && !finished);

  const button = (name: string, act: () => void, disabled = false) => (
    <button
      type="button"
      className="btn pri"
      data-testid="go"
      disabled={disabled || preparing}
      aria-busy={preparing || undefined}
      onClick={meantClick(act)}
    >
      {name}
    </button>
  );
  if (run?.phase === "running") return button("Cancel", controller.cancel);
  // The plan of the text is not here yet. The click that waits for it starts the run.
  if (preparing) return button("Preparing", () => {});
  if (finished) return button("New translation", () => newTranslation(page));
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

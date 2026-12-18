// The panel at the side: the pieces as numbered tiles, the counts and the card of one piece, and
// below them the recent translations.
import { useEffect, useId, useLayoutEffect, useState } from "react";
import { isHalted } from "../app/controller";
import { cacheOf, fmtNumber, fmtTime, MAX_PLATES, percent, repairsOf } from "../core/figures";
import type { HistoryEntry } from "../core/history";
import { counts, type Piece, type RunState } from "../core/runner";
import type { Detected, Language } from "../core/types";
import {
  onArrows,
  type Place,
  partOfPiece,
  showPiece,
  tryPiece,
  useApp,
  usePage,
  usePieces,
} from "./page";
import { cn } from "./parts/cn";
import { Popover } from "./parts/popover";
import { directionOf, labelOfPiece, languageName, NO_BETTER, stateNameOf } from "./words";

const ARMED_MS = 5000;

const isGood = ({ status }: Piece) => status === "ok" || status === "cache";
const isBad = ({ status }: Piece) => status === "mark" || status === "fail";

/** A number that the server did not send is never shown as 0. */
const reported = (n: number | null | undefined) => (n == null ? "not reported" : fmtNumber(n));
const titleOf = (piece: Piece, total: number) => `Piece ${piece.i + 1} of ${total}`;

/**
 * What the page knows about one piece, and the button for a new try. A run that did not end has no
 * "Retry this piece" and no "Translate again": "Continue" is the next step there. A new try of one
 * piece sends all waiting pieces too, so it would start the run again. The focus goes to a part
 * of the piece.
 */
function Card(props: { piece: Piece; total: number; onDone?(): void }) {
  const { piece, total, onDone } = props;
  const page = usePage();
  const halted = useApp((state) => isHalted(state.run));
  const { i, chars, status, why, message, stats, ms, retryFailed } = piece;
  const tooLong = why === "too-long";
  const hasAnswer = isGood(piece) || (status === "mark" && !tooLong);
  const name = stateNameOf(piece);
  const tryAgain = (how: "retry" | "again") => {
    tryPiece(page, i, how);
    onDone?.();
  };
  return (
    <div data-testid="card">
      <h3 className="mx-1.5 mb-2 font-semibold">{titleOf(piece, total)}</h3>
      <dl className="kv">
        <dt>State</dt>
        <dd>{name}</dd>
        <dt>Characters</dt>
        <dd>{fmtNumber(chars)}</dd>
        {hasAnswer && (
          <>
            <dt>Time</dt>
            <dd>{ms === null ? "not reported" : fmtTime(ms)}</dd>
            <dt>Tokens out</dt>
            <dd>{reported(stats?.tokensOut)}</dd>
            <dt>Repairs</dt>
            <dd>{reported(stats?.repairs)}</dd>
          </>
        )}
      </dl>
      {/* The error of the server on its own line, below the name of the state. */}
      {message !== null && message !== name && (
        <p className="mx-1.5 mt-2 text-sm" data-testid="card-message">
          {message}
        </p>
      )}
      {retryFailed && <p className="mx-1.5 mt-2 text-sm text-soft">{NO_BETTER}</p>}
      {isBad(piece) && !tooLong && !halted && (
        <button type="button" className="btn pri mx-1.5 mt-3" onClick={() => tryAgain("retry")}>
          Retry this piece
        </button>
      )}
      {isGood(piece) && !halted && (
        <button type="button" className="btn out mx-1.5 mt-3" onClick={() => tryAgain("again")}>
          Translate again
        </button>
      )}
    </div>
  );
}

/** The card of the selected piece while the panel is closed. `at` is the part that was clicked. */
export function CardWindow({ at, onClose }: { at: Place | null; onClose(): void }) {
  const pieces = usePieces();
  const selected = useApp((state) => state.selected);
  const piece = selected === null ? undefined : pieces?.[selected];
  const total = pieces?.length ?? 0;
  return (
    <Popover
      open={at !== null && piece !== undefined}
      onOpenChange={(open) => !open && onClose()}
      anchor={at}
      label={piece ? titleOf(piece, total) : ""}
    >
      {piece && <Card piece={piece} total={total} onDone={onClose} />}
    </Popover>
  );
}

/** With very many pieces the tiles are only those that run or are not translated. */
/** Tells the page that the user chose a piece in the panel. */
type OnPiece = (i: number) => void;

function Tiles(props: { pieces: Piece[]; selected: number | null; onPiece: OnPiece }) {
  const { pieces, selected, onPiece } = props;
  const page = usePage();
  const many = pieces.length > MAX_PLATES;
  const shown = many ? pieces.filter((p) => p.status === "run" || isBad(p)) : pieces;
  // The tile with the focus can go away, when its piece is translated. This is read before the
  // change of the page, and the focus then goes to another part of that piece.
  const active = document.activeElement;
  const focused = active instanceof HTMLElement ? active.dataset.tile : undefined;
  useLayoutEffect(() => {
    const lost = document.activeElement === null || document.activeElement === document.body;
    const i = Number(focused);
    if (focused !== undefined && lost && !shown.some((piece) => piece.i === i)) {
      partOfPiece(i)?.focus();
    }
  });
  if (shown.length === 0) return null;
  const tabStop = shown.find((piece) => piece.i === selected) ?? shown[0];
  return (
    // biome-ignore lint/a11y/useSemanticElements: a fieldset is for form fields.
    <div
      className="tiles"
      role="group"
      aria-label="Pieces"
      onKeyDown={onArrows((tile) => showPiece(page, Number(tile.dataset.tile)))}
    >
      {shown.map((piece) => {
        const { i, status } = piece;
        const label = labelOfPiece(piece);
        return (
          <button
            key={i}
            type="button"
            data-tile={i}
            data-st={status}
            title={label}
            aria-label={label}
            aria-current={i === selected || undefined}
            tabIndex={piece === tabStop ? 0 : -1}
            onClick={() => {
              showPiece(page, i);
              onPiece(i);
            }}
          >
            {i + 1}
          </button>
        );
      })}
    </div>
  );
}

function GoToPiece({ total, onPiece }: { total: number; onPiece: OnPiece }) {
  const page = usePage();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const number = Number(new FormData(event.currentTarget).get("piece"));
        showPiece(page, number - 1);
        onPiece(number - 1);
      }}
    >
      <label className="flex items-center justify-between gap-3 text-sm">
        Go to piece
        {/* The browser itself refuses a number out of the range. */}
        <input
          name="piece"
          type="number"
          min={1}
          max={total}
          required
          className="h-10 w-28 rounded-md border border-(--line) bg-(--card) px-3 text-base"
        />
      </label>
    </form>
  );
}

function stateOf(run: RunState): string {
  const { notTranslated } = counts(run);
  if (run.phase === "running") return `pieces, ${percent(run)} % of the text`;
  if (run.phase !== "done") return "stopped, finished pieces kept";
  return notTranslated > 0
    ? `pieces translated, ${notTranslated} not translated`
    : "pieces translated";
}

/** The number of the pieces, or how many of them are translated. */
function Headline({ pieces, run }: { pieces: Piece[]; run: RunState | null }) {
  const chars = pieces.map((piece) => piece.chars);
  const sizes = () => `${fmtNumber(Math.min(...chars))} to ${fmtNumber(Math.max(...chars))}`;
  return (
    <div>
      <p className="big">
        {run ? `${counts(run).translated} of ${pieces.length}` : `${pieces.length} pieces`}
      </p>
      <p className="text-sm text-soft">{run ? stateOf(run) : `${sizes()} characters each`}</p>
    </div>
  );
}

function Counts({ pieces, run }: { pieces: Piece[]; run: RunState | null }) {
  const { notTranslated } = counts({ pieces });
  return (
    <dl className="kv3">
      <div>
        <dt>From cache</dt>
        <dd>{reported(cacheOf(pieces, run !== null))}</dd>
      </div>
      <div>
        <dt>Repairs</dt>
        <dd>{reported(repairsOf(pieces, run !== null))}</dd>
      </div>
      <div>
        <dt>Not translated</dt>
        <dd>{fmtNumber(notTranslated)}</dd>
      </div>
    </dl>
  );
}

/** The language that the server found: `English, 99 %`. An opened entry has no confidence. */
function foundName(languages: Language[], { language, confidence }: Detected): string {
  const name = languageName(languages, language);
  return confidence > 0 ? `${name}, ${fmtNumber(confidence)} %` : name;
}

/** The figures of a text that goes whole, in one request. */
function Whole({ run }: { run: RunState }) {
  const languages = useApp((state) => state.languages);
  // A text with a plan has the language of the plan. A short text has the one of the answer.
  const ofPlan = useApp((state) => state.detected);
  const [piece] = run.pieces;
  const found = piece?.detected ?? ofPlan;
  let fromCache = "not reported";
  if (piece?.status === "cache") fromCache = "Yes";
  else if (piece?.stats?.cache !== undefined) fromCache = "No";
  return (
    <dl className="kv" data-testid="whole">
      {/* The one plate is no button, so the state of the piece is said here in words. */}
      <dt>State</dt>
      <dd>{piece ? stateNameOf(piece) : "not reported"}</dd>
      {run.input.source === "auto" && (
        <>
          <dt>Language found</dt>
          <dd>{found ? foundName(languages, found) : "not reported"}</dd>
        </>
      )}
      <dt>Pieces</dt>
      <dd>{fmtNumber(run.pieces.length)}</dd>
      <dt>From cache</dt>
      <dd>{fromCache}</dd>
      <dt>Repairs</dt>
      <dd>{reported(repairsOf(run.pieces, true))}</dd>
    </dl>
  );
}

function Details({ onPiece }: { onPiece: OnPiece }) {
  const run = useApp((state) => state.run);
  const pieces = usePieces();
  const selected = useApp((state) => state.selected);
  // A text that goes whole has one piece, and the user sees it only in the piece view.
  const inPieces = useApp((state) => state.view === "pieces");
  const shown = pieces !== null && (pieces.length > 1 || inPieces) ? pieces : null;
  const piece = selected === null ? undefined : shown?.[selected];
  let alone = <p className="text-sm text-soft">A long text shows its pieces here.</p>;
  if (run !== null) alone = <Whole run={run} />;
  return (
    <section>
      <h2 className={cn(shown && "sr-only")}>Details</h2>
      {shown === null ? (
        alone
      ) : (
        <>
          <Headline pieces={shown} run={run} />
          {shown.length > MAX_PLATES && <GoToPiece total={shown.length} onPiece={onPiece} />}
          <Tiles pieces={shown} selected={selected} onPiece={onPiece} />
          <Counts pieces={shown} run={run} />
        </>
      )}
      {shown && piece && (
        <div className="insp">
          <Card piece={piece} total={shown.length} />
        </div>
      )}
    </section>
  );
}

function Entry({ entry, onOpened }: { entry: HistoryEntry; onOpened(): void }) {
  const { controller, draft } = usePage();
  const languages = useApp((state) => state.languages);
  const isOpen = useApp((state) => state.entryId === entry.id);
  const { id, title, translated, total, slim } = entry;
  const pieces = total === 1 ? "piece" : "pieces";

  async function open(): Promise<void> {
    // A text that waits would end the run that opens here.
    draft.flush();
    // The user can type while the text of now is kept.
    await controller.openEntry(id, draft.flush);
    if (controller.store.get().entryId !== id) return;
    // An entry without a translation opens in the text box.
    draft.show();
    onOpened();
  }

  return (
    <li>
      <button
        type="button"
        data-entry={id}
        aria-current={isOpen ? "location" : undefined}
        onClick={() => void open()}
      >
        <span className="block truncate" dir="auto" title={title}>
          {title}
        </span>
        <small>
          {directionOf(languages, entry)},{" "}
          {translated < total ? (
            <span className="text-(--warn)">
              {fmtNumber(translated)} of {fmtNumber(total)} {pieces}
            </span>
          ) : (
            `${fmtNumber(total)} ${pieces}`
          )}
          {slim && ", title and figures only"}
        </small>
      </button>
    </li>
  );
}

function RecentList({ onOpened }: { onOpened(): void }) {
  const { controller } = usePage();
  const history = useApp((state) => state.history);
  const keep = useApp((state) => state.keep);
  const failed = useApp((state) => state.historyFailed);
  return (
    <>
      {failed ? (
        <p className="text-sm text-(--warn)">The recent translations could not be read.</p>
      ) : history.length === 0 ? (
        <p className="text-sm text-soft">No recent translations.</p>
      ) : (
        <ul className="his">
          {history.map((entry) => (
            <Entry key={entry.id} entry={entry} onOpened={onOpened} />
          ))}
        </ul>
      )}
      <label className="check text-sm">
        <input
          type="checkbox"
          // biome-ignore lint/a11y/useAriaPropsForRole: a checkbox says itself if it is checked.
          role="switch"
          checked={keep}
          onChange={(event) => controller.setKeep(event.target.checked)}
        />
        Keep recent translations
      </label>
    </>
  );
}

/**
 * The first click asks: the button says how many translations a second click deletes. After 5 s, at
 * Esc or when the focus goes away, it is "Clear" again.
 */
function ClearButton() {
  const { controller } = usePage();
  const count = useApp((state) => state.history.length);
  // The number that the button showed. When the list changes, the user must look again.
  const [armedAt, setArmedAt] = useState<number | null>(null);
  const armed = armedAt === count;
  useEffect(() => {
    if (!armed) return;
    const timer = setTimeout(() => setArmedAt(null), ARMED_MS);
    // Esc goes back also when the button has no focus: some browsers give none at a click.
    const back = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setArmedAt(null);
    };
    window.addEventListener("keydown", back);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("keydown", back);
    };
  }, [armed]);
  return (
    <button
      type="button"
      className="clear"
      data-armed={armed || undefined}
      disabled={count === 0}
      onClick={() => {
        setArmedAt(armed ? null : count);
        if (armed) void controller.clearHistory();
      }}
      onBlur={() => setArmedAt(null)}
    >
      {armed
        ? `Delete ${fmtNumber(count)} ${count === 1 ? "translation" : "translations"}`
        : "Clear"}
    </button>
  );
}

function Recent({ onOpened }: { onOpened(): void }) {
  const available = useApp((state) => state.historyAvailable);
  const id = useId();
  return (
    <section aria-labelledby={id}>
      <div className="flex items-baseline justify-between">
        <h2 id={id}>Recent, on this computer</h2>
        {available && <ClearButton />}
      </div>
      {available ? (
        <RecentList onOpened={onOpened} />
      ) : (
        <p className="text-sm text-soft">Recent translations are not available in this browser</p>
      )}
    </section>
  );
}

/** `onOpened` is called when the text has changed to that of an entry. */
/** `onPiece`: a tile or "Go to piece" chose a piece. `onOpened`: an entry opened. */
export function Panel({ onOpened, onPiece }: { onOpened(): void; onPiece: OnPiece }) {
  return (
    <aside className="side" data-testid="panel" aria-label="Details and recent translations">
      <Details onPiece={onPiece} />
      <Recent onOpened={onOpened} />
    </aside>
  );
}

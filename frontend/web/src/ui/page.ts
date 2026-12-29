// What each part of the page can use: the controller, the draft and the actions on both.
import { createContext, type KeyboardEvent, useContext } from "react";
import { flushSync } from "react-dom";
import type { AppState, createController } from "../app/controller";
import type { createDraft } from "../app/draft";
import { useStore } from "../app/store";
import type { Piece } from "../core/runner";
import { boxPlace } from "../core/text";
import { showCaretLine } from "./caret";

export type Page = {
  controller: ReturnType<typeof createController>;
  draft: ReturnType<typeof createDraft>;
};

export const PageContext = createContext<Page | null>(null);

export function usePage(): Page {
  const page = useContext(PageContext);
  if (page === null) throw new Error("No PageContext");
  return page;
}

export function useApp<S>(selector: (state: AppState) => S): S {
  return useStore(usePage().controller.store, selector);
}

/** The pieces of the run, else those of the plan. Null = there is no plan yet, or none is needed. */
export const usePieces = (): Piece[] | null => useApp(({ run, planned }) => run?.pieces ?? planned);

/** Translate, go on with a run that did not end, or retry what a finished long text does not have. */
export function go({ controller, draft }: Page): void {
  draft.flush();
  void controller.translate();
}

/**
 * The button that was clicked goes away, so the focus moves to the text box, at its start or at
 * `at` (a place in the text box, see `boxPlace`). The caret is put first: the focus then scrolls
 * the text box so that the caret is in view.
 */
function toTextBox(act: () => void, at = 0): void {
  flushSync(act);
  const box = document.querySelector("textarea");
  box?.setSelectionRange(at, at);
  box?.focus();
}

/**
 * Shows the text box. `at` is a place in the text of the controller (UTF-16 units): the caret goes
 * to it, for example at a click on the source text of a piece. The box scrolls so that the caret
 * line and the line below it are in view.
 */
export function editText({ controller }: Page, at = 0): void {
  toTextBox(controller.editText, boxPlace(controller.text(), at));
  // The focus of the browser shows the caret line, often at the bottom edge of the box. The user
  // also sees the line below it, so the place of the click has context.
  const box = document.querySelector("textarea");
  if (box) showCaretLine(box);
}

/** The text box gets the text of a file that opened, and the focus when nothing else has it. */
/** True = the file is open. */
async function showFile({ draft }: Page, opened: Promise<boolean>): Promise<boolean> {
  if (!(await opened)) return false;
  draft.show();
  const box = document.querySelector("textarea");
  // The focus goes to the text, unless the user has moved it to another place in the meantime.
  const from = document.activeElement;
  if (box && (from === document.body || from?.closest("[data-open-file]"))) {
    box.setSelectionRange(0, 0);
    box.focus();
  }
  return true;
}

/** Opens a file that the user chose or dropped. True = the file is open. */
export function openFile(page: Page, file: File): Promise<boolean> {
  const { controller, draft } = page;
  draft.flush();
  const read = async () => new Uint8Array(await file.arrayBuffer());
  // The user can type while the file is read and while the text of now is kept.
  return showFile(page, controller.openFile(file.name, file.size, read, draft.flush));
}

export function chooseEncoding(page: Page, encoding: string): Promise<boolean> {
  const { controller, draft } = page;
  draft.flush();
  return showFile(page, controller.chooseEncoding(encoding, draft.flush));
}

/** Puts back a dropped result. A text that waits is given first, so a refused Undo loses nothing. */
export function undo({ controller, draft }: Page, id: number): void {
  draft.flush();
  toTextBox(() => {
    controller.undo(id);
    draft.show();
  });
}

/**
 * Swaps the languages. When the finished translation becomes the source text, the text box gets it.
 * The focus stays where it is.
 */
export function swapSides({ controller, draft }: Page): void {
  draft.flush();
  const before = controller.text();
  controller.swap();
  if (controller.text() !== before) draft.show();
}

export const newTranslation = ({ controller, draft }: Page) =>
  toTextBox(() => draft.replace(controller.newTranslation));

/** Selects a piece and scrolls to it, also from the text box. */
export function showPiece({ controller, draft }: Page, i: number): void {
  draft.flush();
  const { run, planned } = controller.store.get();
  // The change that waited has ended the plan.
  if (run === null && planned === null) return;
  controller.select(i);
  flushSync(controller.showPieces);
  scrollToRow(i);
}

/** The most frames in which the page looks at the place of the row after a scroll. */
const SCROLL_FRAMES = 60;
/** The row stays in its place for this many frames: then the scroll is complete. */
const STILL_FRAMES = 3;

const rowOf = (i: number) => document.querySelector(`[data-row="${i}"]`);

/**
 * Scrolls to the row of a piece. A row out of view has a guessed height, and it gets its real
 * height one or two frames after it comes into view. So the rows above the target can push the
 * target away after the scroll. The browser also moves the scroll position to keep other rows in
 * place. The page scrolls again each time that the row moves, until the row stays in its place.
 * When the user scrolls, types or touches the page, the page stops.
 */
function scrollToRow(i: number): void {
  const first = rowOf(i);
  if (first === null) return;
  first.scrollIntoView();
  let top = first.getBoundingClientRect().top;
  let still = 0;
  let user = false;
  const onUser = () => {
    user = true;
  };
  const listen = (on: boolean) => {
    for (const name of USER_EVENTS) {
      if (on) addEventListener(name, onUser, { capture: true, passive: true });
      else removeEventListener(name, onUser, { capture: true });
    }
  };
  const look = (left: number) => {
    const row = rowOf(i);
    if (user || row === null || left === 0) return listen(false);
    if (row.getBoundingClientRect().top === top) {
      still += 1;
      if (still >= STILL_FRAMES) return listen(false);
    } else {
      still = 0;
      row.scrollIntoView();
      top = row.getBoundingClientRect().top;
    }
    requestAnimationFrame(() => look(left - 1));
  };
  listen(true);
  requestAnimationFrame(() => look(SCROLL_FRAMES));
}

/** The input of the user that stops the scroll to a row. */
const USER_EVENTS = ["wheel", "touchstart", "pointerdown", "keydown"] as const;

/** The button that opens and closes the panel. It is always on the page. */
export const panelButton = (): HTMLElement | null =>
  document.querySelector<HTMLElement>("[data-panel-button]");

/** The element, when it can have the focus: on a small screen the open panel makes the text inert. */
const reachable = (element: HTMLElement | null) => (element?.closest("[inert]") ? null : element);

/** A part of the piece that can have the focus: its tile, else its pier, else the panel button. */
export const partOfPiece = (i: number): HTMLElement | null =>
  document.querySelector<HTMLElement>(`[data-tile="${i}"]`) ??
  reachable(document.querySelector<HTMLElement>(`[data-pier="${i}"]`)) ??
  panelButton();

/**
 * A new try of one piece. `again` does not use the cache of the server. A text that waits is given
 * first: when that has ended the run, nothing is sent. The button goes away, so the focus goes to a
 * part of the piece.
 */
export function tryPiece({ controller, draft }: Page, i: number, how: "retry" | "again"): void {
  draft.flush();
  flushSync(() => (how === "again" ? controller.again(i) : controller.retry(i)));
  partOfPiece(i)?.focus();
}

/** The place of a click. The card of a piece opens there when the panel is closed. */
export type Place = { getBoundingClientRect(): DOMRect };

/** Tells the page where the user selected a piece. Null = the card stays closed. */
export type OnPick = (at: Place | null) => void;

/** Left and Right move the focus to the next button of a group and select it. */
export const onArrows =
  (select: (button: HTMLElement) => void) =>
  (event: KeyboardEvent<HTMLElement>): void => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    const buttons = [...event.currentTarget.querySelectorAll("button")];
    const next = buttons[buttons.indexOf(event.target as HTMLButtonElement) + step];
    if (!next) return;
    next.focus();
    select(next);
  };

/** "Copied", and how many pieces are not translated. */
function report({ controller }: Page, word: string): void {
  const left = controller.summary();
  controller.say(left === null ? word : `${word}. ${left}`, "short");
}

const NO_RESULT = "There is no translation of the changed text.";

/** False when the change that waited has ended the run: then there is no result any more. */
function hasResult({ controller, draft }: Page): boolean {
  draft.flush();
  if (controller.store.get().run !== null) return true;
  controller.say(NO_RESULT);
  return false;
}

export async function toClipboard(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Without https the browser has no `navigator.clipboard`.
  }
  const focused = document.activeElement;
  const area = document.createElement("textarea");
  area.value = text;
  area.className = "sr-only";
  document.body.append(area);
  area.select();
  const done = document.execCommand("copy");
  area.remove();
  if (focused instanceof HTMLElement) focused.focus();
  return done;
}

export async function copy(page: Page): Promise<void> {
  if (!hasResult(page)) return;
  if (await toClipboard(page.controller.result())) report(page, "Copied");
  else page.controller.say("The browser did not permit the copy.");
}

/** Copies the whole source text, with the line ends of its file. See `draft.text`. */
export async function copyText({ controller, draft }: Page): Promise<void> {
  const text = draft.text();
  if (text === "") return;
  if (await toClipboard(text)) controller.say("Text copied", "short");
  else controller.say("The browser did not permit the copy.");
}

/** The button goes away, and "Undo clear" comes in its place: it gets the focus. */
export function clearText({ controller, draft }: Page): void {
  draft.flush();
  flushSync(() => draft.replace(controller.clearText));
  document.querySelector<HTMLElement>("[data-undo-clear]")?.focus();
}

export const undoClear = ({ controller, draft }: Page) =>
  toTextBox(() => draft.replace(controller.undoClear));

export function download(page: Page): void {
  if (!hasResult(page)) return;
  const { controller } = page;
  const bytes = new Uint8Array(controller.resultBytes());
  const url = URL.createObjectURL(new Blob([bytes]));
  const link = document.createElement("a");
  link.href = url;
  link.download = controller.resultName();
  link.click();
  // The browser reads the URL after the click.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  // The browser can still ask, block or stop the download.
  report(page, "The download started");
}

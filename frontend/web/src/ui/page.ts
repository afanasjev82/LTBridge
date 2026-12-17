// What each part of the page can use: the controller, the draft and the actions on both.
import { createContext, type KeyboardEvent, useContext } from "react";
import { flushSync } from "react-dom";
import type { AppState, createController } from "../app/controller";
import type { createDraft } from "../app/draft";
import { useStore } from "../app/store";
import type { Piece } from "../core/runner";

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

/** The button that was clicked goes away, so the focus moves to the text box, at its start. */
function toTextBox(act: () => void): void {
  flushSync(act);
  const box = document.querySelector("textarea");
  box?.setSelectionRange(0, 0);
  box?.focus();
}

export const editText = ({ controller }: Page) => toTextBox(controller.editText);

/** The text box gets the text of a file that opened, and the focus when nothing else has it. */
async function showFile({ draft }: Page, opened: Promise<boolean>): Promise<void> {
  if (!(await opened)) return;
  draft.show();
  const box = document.querySelector("textarea");
  if (box && document.activeElement === document.body) {
    box.setSelectionRange(0, 0);
    box.focus();
  }
}

/** Opens a file that the user chose or dropped. */
export function openFile(page: Page, file: File): Promise<void> {
  const { controller, draft } = page;
  draft.flush();
  const read = async () => {
    const bytes = new Uint8Array(await file.arrayBuffer());
    // The text of now is kept first, so the controller must have all of it.
    draft.flush();
    return bytes;
  };
  return showFile(page, controller.openFile(file.name, file.size, read));
}

export function chooseEncoding(page: Page, encoding: string): Promise<void> {
  page.draft.flush();
  return showFile(page, page.controller.chooseEncoding(encoding));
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
  flushSync(() => controller.store.set({ view: "pieces" }));
  const row = document.querySelector(`[data-row="${i}"]`);
  row?.scrollIntoView();
  // The rows around it have their real height only after the next frame, so the place changes.
  requestAnimationFrame(() => requestAnimationFrame(() => row?.scrollIntoView()));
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
  controller.store.set({ toast: left === null ? word : `${word}. ${left}` });
}

/** False when the change that waited has ended the run: then there is no result any more. */
function hasResult({ controller, draft }: Page): boolean {
  draft.flush();
  return controller.store.get().run !== null;
}

async function toClipboard(text: string): Promise<boolean> {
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
  else page.controller.store.set({ toast: "The browser did not permit the copy." });
}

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
  report(page, "Saved");
}

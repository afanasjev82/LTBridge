// What each part of the page can use: the controller, the draft and the actions on both.
import { createContext, useContext } from "react";
import type { AppState, createController } from "../app/controller";
import type { createDraft } from "../app/draft";
import { useStore } from "../app/store";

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

/** Translate, or go on with a run that was cancelled. */
export function go({ controller, draft }: Page): void {
  draft.flush();
  // A change of the text ends the run, so this is read after it.
  if (controller.store.get().run?.phase === "stopped") controller.resume();
  else void controller.translate();
}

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

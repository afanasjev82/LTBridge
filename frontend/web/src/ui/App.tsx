import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { isAnswered } from "../app/controller";
import { Banner, Kept } from "./Banner";
import { Bridge } from "./Bridge";
import { EncodingDialog } from "./EncodingDialog";
import { FileCard } from "./FileCard";
import { Footer } from "./Footer";
import { Header } from "./Header";
import { LanguageBar } from "./LanguageBar";
import { CardWindow, Panel } from "./Panel";
import { Pieces } from "./Pieces";
import {
  go,
  openFile,
  type Page,
  type Place,
  panelButton,
  swapSides,
  undo,
  useApp,
  usePage,
} from "./page";
import { Icon } from "./parts/icons";
import { TopLine } from "./TopLine";
import { Writing } from "./Writing";

const TOAST_MS = 5000;

/** The panel has its own place beside the text. Else it lies over the text. */
const WIDE = "(min-width: 901px)";
const isWide = () => matchMedia(WIDE).matches;

function useWide(): boolean {
  return useSyncExternalStore((changed) => {
    const query = matchMedia(WIDE);
    query.addEventListener("change", changed);
    return () => query.removeEventListener("change", changed);
  }, isWide);
}

/** The S key, also on a keyboard with letters that are not Latin. */
const isS = ({ key, code }: KeyboardEvent) =>
  key.toLowerCase() === "s" || (code === "KeyS" && !/^[a-z]$/i.test(key));

/** `closeCovering` closes the panel that lies over the text. False = there is no such panel. */
function onKey(page: Page, event: KeyboardEvent, closeCovering: () => boolean): void {
  const { controller } = page;
  // The question for the encoding closes itself at Esc. The page under it waits.
  if (event.isComposing || controller.store.get().ask !== null) return;
  const ctrl = event.ctrlKey || event.metaKey;
  // An armed "Clear" goes back at Esc, and the run goes on. It can have no focus.
  const armed = document.querySelector("[data-armed]") !== null;
  if (event.key === "Escape") {
    // An open window closes itself. The run goes on. So does the panel over the text.
    if (document.querySelector('[role="dialog"]') !== null || armed) return;
    if (!closeCovering()) controller.cancel();
  } else if (ctrl && event.key === "Enter") {
    event.preventDefault();
    // A key that is held down sends more events.
    if (!event.repeat) go(page);
  } else if (ctrl && event.shiftKey && isS(event)) {
    event.preventDefault();
    if (event.repeat) return;
    swapSides(page);
  }
}

/**
 * A short confirmation closes after 5 s. A message about a loss or a refusal stays until the user
 * closes it. Each toast is a new element, so a screen reader says the same text again.
 */
function Toast() {
  const page = usePage();
  const { controller } = page;
  const toast = useApp((state) => state.toast);
  const id = useApp((state) => state.toastId);
  const short = useApp((state) => state.toastShort);
  const canUndo = useApp((state) => state.canUndo);
  useEffect(() => {
    if (toast === null || !short) return;
    const timer = setTimeout(() => controller.dismissToast(id), TOAST_MS);
    return () => clearTimeout(timer);
  }, [toast, id, short, controller]);
  return (
    <div role="status" className="toasts">
      {toast !== null && (
        <div className="toast" key={id}>
          <p>{toast}</p>
          {canUndo && (
            <button type="button" className="btn" onClick={() => undo(page, id)}>
              Undo
            </button>
          )}
          {!short && (
            <button
              type="button"
              className="btn sq"
              aria-label="Close the message"
              onClick={() => controller.dismissToast(id)}
            >
              <Icon name="close" />
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** A drag that has a file in it. A text that the user drags goes to the text box as before. */
const hasFile = (event: DragEvent) => event.dataTransfer?.types.includes("Files") ?? false;

const ONLY_FIRST = "Only the first file was opened.";

/**
 * The browser sends a dragover at least each 550 ms while a drag is over the page (HTML: each
 * 350 ms, plus or minus 200 ms). With no event for this time, the drag is not over the page.
 */
const DRAG_GONE_MS = 2000;
/** A leave to no part is followed at once by the dragover of the next part, if one is there. */
const DRAG_LEFT_MS = 100;

/**
 * A file can drop anywhere on the page. The browser would open it in the place of the page. True
 * while a file is over the page. This counts no enters and leaves: a leave from a part that React
 * removed does not get to the window. A leave to no part, a drop, the end of the drag, or no event
 * for some time ends it.
 */
function useDrop(page: Page): boolean {
  const [inside, setInside] = useState(false);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const outIn = (ms: number) => {
      clearTimeout(timer);
      timer = setTimeout(() => setInside(false), ms);
    };
    const out = () => {
      clearTimeout(timer);
      setInside(false);
    };
    const enter = (event: DragEvent) => {
      if (!hasFile(event)) return;
      setInside(true);
      outIn(DRAG_GONE_MS);
    };
    const leave = (event: DragEvent) => {
      // A leave to another part of the page has that part. A leave out of the window has none.
      if (hasFile(event) && event.relatedTarget === null) outIn(DRAG_LEFT_MS);
    };
    const over = (event: DragEvent) => {
      if (!hasFile(event)) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
      // A drag that started before the page had its listeners gave no enter.
      setInside(true);
      outIn(DRAG_GONE_MS);
    };
    const drop = async (event: DragEvent) => {
      if (!hasFile(event)) return;
      event.preventDefault();
      out();
      // With more than one file, the first one opens, and the page says so.
      const files = event.dataTransfer?.files;
      const file = files?.[0];
      if (!file || !(await openFile(page, file)) || (files?.length ?? 0) < 2) return;
      const { toast } = page.controller.store.get();
      page.controller.say(toast === null ? ONLY_FIRST : `${toast} ${ONLY_FIRST}`);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("dragend", out);
    window.addEventListener("drop", drop);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("dragend", out);
      window.removeEventListener("drop", drop);
    };
  }, [page]);
  return inside;
}

/**
 * The browser asks before it closes the page: a closed page loses the run, and an answer that the
 * store does not have.
 */
function useAskBeforeLeaving(): void {
  const loses = useApp(({ run, saved }) => run?.phase === "running" || (!saved && isAnswered(run)));
  useEffect(() => {
    if (!loses) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [loses]);
}

/** Another page can change the history, so the list is read again when the user comes back. */
function useReadOnReturn(page: Page): void {
  useEffect(() => {
    const read = () => {
      if (document.visibilityState === "visible") page.controller.refreshHistory();
    };
    document.addEventListener("visibilitychange", read);
    return () => document.removeEventListener("visibilitychange", read);
  }, [page]);
}

export function App() {
  const page = usePage();
  const view = useApp((state) => state.view);
  useAskBeforeLeaving();
  const dragging = useDrop(page);
  useReadOnReturn(page);
  // On a small screen the panel lies over the text, so it starts closed.
  const [panelOpen, setPanelOpen] = useState(isWide);
  const [pickedAt, setPickedAt] = useState<Place | null>(null);
  const showPanel = (open: boolean) => {
    setPanelOpen(open);
    setPickedAt(null);
  };
  /** On a small screen an entry that opens closes the panel. Its button keeps the focus. */
  const closeOnPhone = () => {
    if (isWide()) return;
    flushSync(() => showPanel(false));
    panelButton()?.focus();
  };
  /** On a small screen a tile closes the panel, and the card window shows the piece at its row. */
  const showOnPhone = (i: number) => {
    if (isWide()) return;
    flushSync(() => showPanel(false));
    const pier = document.querySelector<HTMLElement>(`[data-pier="${i}"]`);
    pier?.focus({ preventScroll: true });
    setPickedAt(pier);
  };
  const wide = useWide();
  const covering = useRef(false);
  covering.current = panelOpen && !wide;

  useEffect(() => {
    const closeCovering = () => {
      if (!covering.current) return false;
      flushSync(() => setPanelOpen(false));
      panelButton()?.focus();
      return true;
    };
    const listen = (event: KeyboardEvent) => onKey(page, event, closeCovering);
    // Before the windows, which close at Esc: after that nobody knows that one was open.
    window.addEventListener("keydown", listen, { capture: true });
    return () => window.removeEventListener("keydown", listen, { capture: true });
  }, [page]);

  return (
    <div className="page">
      <Header panelOpen={panelOpen} onPanel={() => showPanel(!panelOpen)} />
      <TopLine />
      <LanguageBar />
      <Bridge onPick={setPickedAt} />
      <div className="body">
        {/* On a small screen the open panel lies over the text: the text cannot be reached. */}
        <main className="main" inert={panelOpen && !wide}>
          <FileCard />
          <Banner />
          <Kept />
          {view === "pieces" ? <Pieces onPick={setPickedAt} /> : <Writing />}
        </main>
        {panelOpen && <Panel onOpened={closeOnPhone} onPiece={showOnPhone} />}
        <CardWindow at={panelOpen ? null : pickedAt} onClose={() => setPickedAt(null)} />
      </div>
      <Toast />
      <Footer />
      <EncodingDialog />
      {dragging && (
        <div className="drop" aria-hidden="true">
          <p>Drop the file to open it</p>
        </div>
      )}
    </div>
  );
}

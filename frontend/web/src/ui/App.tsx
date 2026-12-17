import { useEffect, useState } from "react";
import { Bridge } from "./Bridge";
import { Footer } from "./Footer";
import { Header } from "./Header";
import { LanguageBar } from "./LanguageBar";
import { go, type Page, useApp, usePage } from "./page";
import { TopLine } from "./TopLine";
import { Writing } from "./Writing";

const TOAST_MS = 5000;

/** The S key, also on a keyboard with letters that are not Latin. */
const isS = ({ key, code }: KeyboardEvent) =>
  key.toLowerCase() === "s" || (code === "KeyS" && !/^[a-z]$/i.test(key));

function onKey(page: Page, event: KeyboardEvent): void {
  if (event.isComposing) return;
  const { controller } = page;
  const ctrl = event.ctrlKey || event.metaKey;
  if (event.key === "Escape") {
    // An open window closes itself. The run goes on.
    if (document.querySelector('[role="dialog"]') === null) controller.cancel();
  } else if (ctrl && event.key === "Enter") {
    event.preventDefault();
    // A key that is held down sends more events.
    if (!event.repeat) go(page);
  } else if (ctrl && event.shiftKey && isS(event)) {
    event.preventDefault();
    if (event.repeat) return;
    page.draft.flush();
    controller.swap();
  }
}

function Toast() {
  const { controller } = usePage();
  const toast = useApp((state) => state.toast);
  useEffect(() => {
    if (toast === null) return;
    const timer = setTimeout(controller.dismissToast, TOAST_MS);
    return () => clearTimeout(timer);
  }, [toast, controller]);
  return <div role="status">{toast !== null && <p className="toast">{toast}</p>}</div>;
}

export function App() {
  const page = usePage();
  // On a small screen the panel lies over the text, so it starts closed.
  const [panelOpen, setPanelOpen] = useState(() => matchMedia("(min-width: 901px)").matches);

  useEffect(() => {
    const listen = (event: KeyboardEvent) => onKey(page, event);
    // Before the windows, which close at Esc: after that nobody knows that one was open.
    window.addEventListener("keydown", listen, { capture: true });
    return () => window.removeEventListener("keydown", listen, { capture: true });
  }, [page]);

  return (
    <div className="page">
      <Header panelOpen={panelOpen} onPanel={() => setPanelOpen(!panelOpen)} />
      <TopLine />
      <LanguageBar />
      <Bridge />
      <div className="body">
        <main className="main">
          <Writing />
        </main>
        {panelOpen && (
          <aside className="side" data-testid="panel" aria-label="Details and recent translations">
            <section>
              <h2>Details</h2>
              <p className="text-sm text-soft">A long text shows its pieces here.</p>
            </section>
          </aside>
        )}
        <Toast />
      </div>
      <Footer />
    </div>
  );
}

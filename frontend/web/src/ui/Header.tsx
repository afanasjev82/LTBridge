import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { keyMessageOf } from "../app/controller";
import { fmtNumber } from "../core/figures";
import type { Format } from "../core/types";
import { useApp, usePage } from "./page";
import { Icon } from "./parts/icons";
import { Popover } from "./parts/popover";
import { chooseTheme, followSystem, themeNow } from "./theme";

const FORMATS: [Format, string][] = [
  ["text", "Text"],
  ["html", "HTML"],
];

const SHORTCUTS = [
  ["Translate", "Ctrl + Enter"],
  ["Cancel", "Esc"],
  ["Swap languages and texts", "Ctrl + Shift + S"],
  ["Next piece", "Right arrow"],
];

function FormatSwitch() {
  const { controller, draft } = usePage();
  const format = useApp((state) => state.format);
  return (
    <fieldset className="switch" aria-label="Format">
      {FORMATS.map(([value, name]) => (
        <button
          key={value}
          type="button"
          aria-pressed={format === value}
          onClick={() => {
            draft.flush();
            controller.setFormat(value);
          }}
        >
          {name}
        </button>
      ))}
    </fieldset>
  );
}

/** The key is never in the state of the page: the form has it until the controller gets it. */
function KeyForm({ onDone, onForgot }: { onDone(): void; onForgot(): void }) {
  const { controller } = usePage();
  const needed = useApp((state) => state.keyNeeded);
  const message = useApp(keyMessageOf);
  const saved = useApp((state) => state.keySaved);
  const field = useRef<HTMLInputElement>(null);
  return (
    <form
      className="mx-1.5 mt-3 grid gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        onDone();
        controller.setKey(String(form.get("key")).trim(), form.has("remember"));
      }}
    >
      {needed && <p className="font-semibold text-(--warn)">{message}</p>}
      <label className="grid gap-1">
        API key
        <input ref={field} name="key" type="password" autoComplete="off" required />
      </label>
      <label className="check">
        {/* A new box when the stored key goes, so that it shows the new start value. */}
        <input key={String(saved)} name="remember" type="checkbox" defaultChecked={saved} />
        Remember on this computer
      </label>
      <button type="submit" className="btn pri">
        Use this key
      </button>
      {saved && (
        <button
          type="button"
          className="btn out"
          onClick={() => {
            // The button goes away, so the focus goes to the field.
            flushSync(() => {
              onForgot();
              controller.forgetKey();
            });
            field.current?.focus();
          }}
        >
          Forget key
        </button>
      )}
    </form>
  );
}

/** The window opens by itself each time that the key is needed. */
function useKeyQuestion() {
  const needed = useApp((state) => state.keyNeeded);
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(false);
  // A server without the plan does not say before the first 403 that it wants a key.
  const [asked, setAsked] = useState(false);
  if (needed !== seen) {
    setSeen(needed);
    if (needed) {
      setOpen(true);
      setAsked(true);
    }
  }
  return { open, setOpen, asked };
}

function ModelWindow() {
  const { open, setOpen, asked } = useKeyQuestion();
  const caps = useApp((state) => state.caps);
  const parallel = useApp((state) => state.parallel);
  // A stored key can be forgotten, also on a server that does not want one. Then the field stays.
  const [forgot, setForgot] = useState(false);
  const saved = useApp((state) => state.keySaved);
  const model = caps?.info?.model;
  const name = caps === null ? "not known yet" : model?.id || "not reported";
  const context = model?.maxModelLen;
  const trigger = (
    <button
      type="button"
      className="btn max-w-64 text-sm max-[760px]:w-9 max-[760px]:p-0"
      aria-label={`Active model: ${name}`}
      title="Active model"
    >
      <span className="min-[761px]:hidden">
        <Icon name="chip" />
      </span>
      <span className="truncate max-[760px]:hidden">{model?.id || "Model"}</span>
    </button>
  );
  return (
    <Popover trigger={trigger} label="Active model" open={open} onOpenChange={setOpen}>
      <dl className="kv">
        <dt>Model</dt>
        <dd>{name}</dd>
        <dt>Context</dt>
        <dd>{context ? `${fmtNumber(context)} tokens` : "not reported"}</dd>
        <dt>Parallel</dt>
        <dd>{parallel === 1 ? "1 piece" : `${parallel} pieces`}</dd>
      </dl>
      <p className="mx-1.5 mt-2 text-sm text-soft">The server sets the model.</p>
      {(caps?.info?.keyRequired || asked || saved || forgot) && (
        <KeyForm onDone={() => setOpen(false)} onForgot={() => setForgot(true)} />
      )}
    </Popover>
  );
}

function Shortcuts() {
  const trigger = (
    <button
      type="button"
      className="btn sq max-[760px]:hidden"
      aria-label="Keyboard shortcuts"
      title="Keyboard shortcuts"
    >
      <Icon name="keys" />
    </button>
  );
  return (
    <Popover trigger={trigger} label="Keyboard shortcuts">
      <dl className="kv keys">
        {SHORTCUTS.map(([action, keys]) => (
          <div key={action} className="contents">
            <dt>{action}</dt>
            <dd>{keys}</dd>
          </div>
        ))}
      </dl>
    </Popover>
  );
}

function ThemeButton() {
  const [theme, setTheme] = useState(themeNow);
  useEffect(() => followSystem(setTheme), []);
  const other = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      className="btn sq"
      aria-label="Light or dark theme"
      title="Light or dark theme"
      onClick={() => {
        chooseTheme(other);
        setTheme(other);
      }}
    >
      <Icon name={theme === "dark" ? "sun" : "moon"} />
    </button>
  );
}

export function Header({ panelOpen, onPanel }: { panelOpen: boolean; onPanel(): void }) {
  return (
    <header className="top">
      <h1 className="brand">
        <Icon name="brand" />
        LTBridge
      </h1>
      <span className="flex-1" />
      <FormatSwitch />
      <ModelWindow />
      <Shortcuts />
      <ThemeButton />
      <button
        type="button"
        className="btn sq"
        aria-label="Details and recent translations"
        title="Details and recent translations"
        aria-expanded={panelOpen}
        data-panel-button
        onClick={onPanel}
      >
        <Icon name="panel" />
      </button>
    </header>
  );
}

import { useEffect, useState } from "react";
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
  ["Swap languages", "Ctrl + Shift + S"],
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

function ModelWindow() {
  const caps = useApp((state) => state.caps);
  const parallel = useApp((state) => state.parallel);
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
    <Popover trigger={trigger} label="Active model">
      <dl className="kv">
        <dt>Model</dt>
        <dd>{name}</dd>
        <dt>Context</dt>
        <dd>{context ? `${fmtNumber(context)} tokens` : "not reported"}</dd>
        <dt>Parallel</dt>
        <dd>{parallel === 1 ? "1 piece" : `${parallel} pieces`}</dd>
      </dl>
      <p className="mx-1.5 mt-2 text-sm text-soft">The server sets the model.</p>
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
      <dl className="kv">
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
        onClick={onPanel}
      >
        <Icon name="panel" />
      </button>
    </header>
  );
}

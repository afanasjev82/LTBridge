import { type KeyboardEvent, useEffect, useId, useState } from "react";
import { swappedLangs, swapsTexts } from "../app/controller";
import { useStore } from "../app/store";
import type { Language } from "../core/types";
import { swapSides, useApp, usePage } from "./page";
import { cn } from "./parts/cn";
import { Icon } from "./parts/icons";
import { Popover } from "./parts/popover";
import { languageName } from "./words";

type Option = Pick<Language, "code" | "name">;

/**
 * A search field with the list of the languages that fit. The focus stays in the field.
 * `unknown` says why the server list is empty: it shows in the place of "No such language.".
 */
function LanguageList(props: {
  options: Option[];
  chosen: string;
  unknown: string | null;
  onPick(code: string): void;
}) {
  const { options, chosen, unknown, onPick } = props;
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(() => options.findIndex(({ code }) => code === chosen));
  const id = useId();
  const found = options.filter(({ name }) => name.toLowerCase().includes(query.toLowerCase()));
  const active = found[at];
  const activeId = active && `${id}-${active.code}`;

  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView({ block: "nearest" });
  }, [activeId]);

  function onKeyDown(event: KeyboardEvent): void {
    // With Ctrl it is "Translate". While a word is composed, the keys belong to that.
    if (event.nativeEvent.isComposing || event.ctrlKey || event.metaKey) return;
    if (event.key === "ArrowDown") setAt(Math.min(at + 1, found.length - 1));
    else if (event.key === "ArrowUp") setAt(Math.max(at - 1, 0));
    else if (event.key === "Enter" && active) onPick(active.code);
    else return;
    event.preventDefault();
  }

  return (
    <>
      <input
        role="combobox"
        aria-label="Search languages"
        aria-expanded="true"
        aria-controls={id}
        aria-autocomplete="list"
        aria-activedescendant={activeId}
        placeholder="Search languages"
        autoComplete="off"
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setAt(0);
        }}
        onKeyDown={onKeyDown}
      />
      <div role="listbox" id={id} aria-label="Languages">
        {found.map(({ code, name }, i) => (
          // biome-ignore lint/a11y/useKeyWithClickEvents: the search field handles the keys.
          <div
            key={code}
            id={`${id}-${code}`}
            role="option"
            tabIndex={-1}
            aria-selected={code === chosen}
            className={cn("option", i === at && "active")}
            onClick={() => onPick(code)}
          >
            {name}
          </div>
        ))}
      </div>
      {unknown !== null ? (
        <p className="m-1.5 text-soft">{unknown}</p>
      ) : (
        found.length === 0 && <p className="m-1.5 text-soft">No such language.</p>
      )}
    </>
  );
}

function LanguageButton({ side }: { side: "source" | "target" }) {
  const { controller, draft } = usePage();
  const [open, setOpen] = useState(false);
  const languages = useApp((state) => state.languages);
  const down = useApp((state) => state.boot.kind === "down");
  const chosen = useApp((state) => state[side]);
  const detected = useApp((state) => state.detected);

  const found = chosen === "auto" ? detected?.language : undefined;
  const name = languageName(languages, found ?? chosen);
  const label = side === "source" ? "Source language" : "Target language";
  const auto = { code: "auto", name: languageName([], "auto") };
  const options: Option[] = side === "source" ? [auto, ...languages] : languages;
  // The list of the server is empty only before the server has answered, or after a failed start.
  let unknown: string | null = null;
  if (languages.length === 0)
    unknown = down ? "The languages are not known yet." : "Loading languages";

  function pick(code: string): void {
    setOpen(false);
    draft.flush();
    if (side === "source") controller.setSource(code);
    else controller.setTarget(code);
  }

  const trigger = (
    <button
      type="button"
      className={cn("btn lang", side === "target" && "justify-self-end text-end")}
      aria-label={`${label}: ${name}${found ? " detected" : ""}`}
    >
      <span>
        {name}
        {found && <small> detected</small>}
      </span>
    </button>
  );
  return (
    <Popover trigger={trigger} label={label} open={open} onOpenChange={setOpen}>
      <LanguageList options={options} chosen={chosen} unknown={unknown} onPick={pick} />
    </Popover>
  );
}

export function LanguageBar() {
  const page = usePage();
  const canSwap = useApp((state) => swappedLangs(state) !== null);
  // A text that waits in the text box is a change, so the translation is then not of this text.
  const typing = useStore(page.draft.store, (state) => state.waiting !== null);
  const label = useApp(swapsTexts) && !typing ? "Swap languages and texts" : "Swap languages";
  return (
    <div className="cross">
      <LanguageButton side="source" />
      <button
        type="button"
        className="btn sq"
        aria-label={label}
        title={label}
        disabled={!canSwap}
        onClick={() => swapSides(page)}
      >
        <Icon name="swap" />
      </button>
      <LanguageButton side="target" />
    </div>
  );
}

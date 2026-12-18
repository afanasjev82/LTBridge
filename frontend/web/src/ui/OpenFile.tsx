import { useRef } from "react";
import { KNOWN_TYPES } from "../core/files";
import { openFile, usePage } from "./page";
import { Icon } from "./parts/icons";

/** The button "Open a file" and its file field. Each view has one, so a keyboard can open a file. */
export function OpenFile() {
  const page = usePage();
  const picker = useRef<HTMLInputElement>(null);
  return (
    <>
      <button
        type="button"
        className="btn out"
        data-open-file
        onClick={() => picker.current?.click()}
      >
        <Icon name="file" />
        Open a file
      </button>
      <input
        ref={picker}
        type="file"
        accept={KNOWN_TYPES.join(",")}
        hidden
        onChange={({ currentTarget }) => {
          const file = currentTarget.files?.[0];
          // The same file can then be chosen again.
          currentTarget.value = "";
          if (file) void openFile(page, file);
        }}
      />
    </>
  );
}

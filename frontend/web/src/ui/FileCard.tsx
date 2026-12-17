// The file that the text came from. It stays after "Edit text" until the text really changes.
import { fmtBytes } from "../core/figures";
import { useApp } from "./page";
import { encodingName } from "./words";

export function FileCard() {
  const file = useApp((state) => state.file);
  if (file === null) return null;
  const html = file.kind === "html";
  return (
    <div className="file" data-testid="file">
      <i aria-hidden="true">{html ? "HTML" : "TXT"}</i>
      <div className="min-w-0">
        <b className="block font-semibold [overflow-wrap:anywhere]" dir="auto">
          {file.name}
        </b>
        <p className="text-sm text-soft">
          {html ? "HTML" : "Text"}, {fmtBytes(file.bytes)}, {encodingName(file.encoding)}
        </p>
      </div>
    </div>
  );
}

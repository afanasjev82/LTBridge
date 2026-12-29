import { copy, download, useApp, usePage } from "./page";
import { Icon } from "./parts/icons";

/**
 * "Copy translation" and "Download", in the tools row of each view. They show only when the run has
 * an answer.
 */
export function ResultTools() {
  const page = usePage();
  const hasResult = useApp(({ run }) => run?.pieces.some((piece) => piece.out !== null) ?? false);
  if (!hasResult) return null;
  return (
    <>
      <button type="button" className="btn out" data-testid="copy" onClick={() => void copy(page)}>
        <Icon name="copy" />
        Copy translation
      </button>
      <button
        type="button"
        className="btn out"
        data-testid="download"
        onClick={() => download(page)}
      >
        <Icon name="download" />
        Download
      </button>
    </>
  );
}

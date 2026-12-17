import { useApp, usePage } from "./page";

/** One line for what the page waits for, or why it cannot go on. */
export function TopLine() {
  const { controller } = usePage();
  const boot = useApp((state) => state.boot);
  const notice = useApp((state) => state.notice);

  let line = notice;
  if (boot.kind === "busy") line = "Waiting for a free place on the server";
  if (boot.kind === "down") line = boot.cause;
  return (
    <div role="status">
      {line !== null && (
        <div className="line" data-testid="topline">
          <span>{line}</span>
          {boot.kind === "down" && (
            <button type="button" className="btn out" onClick={() => void controller.boot()}>
              Try again
            </button>
          )}
        </div>
      )}
    </div>
  );
}

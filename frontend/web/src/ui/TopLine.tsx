import { useState } from "react";
import { isKeyError } from "../app/controller";
import { NEEDS_KEY } from "../core/planner";
import { useApp, usePage } from "./page";

/** The planner asks again and again until there is a place. The line stays while it asks. */
function useWaitsForPlan(): boolean {
  const plan = useApp((state) => state.plan.kind);
  const [waited, setWaited] = useState(false);
  const waits = plan === "busy" || (waited && plan === "loading");
  if (waits !== waited) setWaited(waits);
  return waits;
}

/** One line for what the page waits for, or why it cannot go on. */
export function TopLine() {
  const { controller } = usePage();
  const boot = useApp((state) => state.boot);
  const notice = useApp((state) => state.notice);
  const waitsForKey = useApp(({ keyNeeded, plan }) => keyNeeded || isKeyError(plan));
  const waitsForPlan = useWaitsForPlan();

  let line = waitsForKey ? NEEDS_KEY : notice;
  if (boot.kind === "busy" || waitsForPlan) line = "Waiting for a free place on the server";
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

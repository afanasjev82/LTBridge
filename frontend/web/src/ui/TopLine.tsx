import { useEffect, useState } from "react";
import { canRetryPlan, messageOf } from "../app/controller";
import { useApp, usePage } from "./page";

/** The planner asks again and again until there is a place. The line stays while it asks. */
function useWaitsForPlan(): boolean {
  const plan = useApp((state) => state.plan.kind);
  const [waited, setWaited] = useState(false);
  const waits = plan === "busy" || (waited && plan === "loading");
  if (waits !== waited) setWaited(waits);
  return waits;
}

const SLOW_START_MS = 1000;

/** True when the start of the page takes more than 1 s. */
function useSlowStart(): boolean {
  const loading = useApp((state) => state.boot.kind === "loading");
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    setSlow(false);
    if (!loading) return;
    const timer = setTimeout(() => setSlow(true), SLOW_START_MS);
    return () => clearTimeout(timer);
  }, [loading]);
  return loading && slow;
}

/**
 * One line for what the page waits for, or why it cannot go on. A notice, for example about a file,
 * comes first. A line about a failure has "Try again".
 */
export function TopLine() {
  const { controller } = usePage();
  const boot = useApp((state) => state.boot);
  const notice = useApp((state) => state.notice);
  const keyLine = useApp((state) => messageOf({ ...state, notice: null }));
  const planFailed = useApp(
    ({ plan, notice }) => canRetryPlan(plan) && plan.kind === "error" && notice === plan.message,
  );
  const waitsForPlan = useWaitsForPlan();
  const slowStart = useSlowStart();

  let bootLine: string | null = null;
  if (slowStart) bootLine = "Connecting to the server";
  if (boot.kind === "busy" || waitsForPlan) bootLine = "Waiting for a free place on the server";
  if (boot.kind === "down") bootLine = boot.cause;
  const line = notice ?? bootLine ?? keyLine;
  let again: (() => void) | null = null;
  if (notice === null && boot.kind === "down") again = () => void controller.boot();
  if (planFailed) again = controller.retryPlan;
  return (
    <div role="status">
      {line !== null && (
        <div className="line" data-testid="topline">
          <span>{line}</span>
          {again && (
            <button type="button" className="btn out" onClick={again}>
              Try again
            </button>
          )}
        </div>
      )}
    </div>
  );
}

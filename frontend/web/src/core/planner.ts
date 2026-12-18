// Gets the plan of the text while the user types. Only the newest text has an effect.
import { type Api, backoffMs } from "./api";
import { validatePlan } from "./route";
import type { Plan, TranslateRequest } from "./types";

/** `waiting`: for the end of the typing. `busy`: for a free place on the server (429). */
export type PlannerState =
  | { kind: "none" }
  | { kind: "waiting" }
  | { kind: "loading" }
  | { kind: "busy" }
  | { kind: "ready"; plan: Plan }
  | { kind: "error"; message: string };

/** `sleep` also ends, without an error, at once when the signal is aborted. */
export type Timers = { now(): number; sleep(ms: number, signal: AbortSignal): Promise<void> };

const DELAY_MS = 600;
/** The waits before the two more tries when there is no answer. */
export const GONE_STEPS_MS = [2000, 8000];
export const NO_ANSWER = "No answer from the server";
export const NO_FIT = "The server sent a plan that does not fit the text";
export const NEEDS_KEY = "The server needs a key";

export function createPlanner(deps: {
  api: Pick<Api, "plan">;
  timers: Timers;
  /** Is called when the kind of the state changes. */
  onChange(s: PlannerState): void;
  delayMs?: number;
}): {
  /** Asks after the delay, if no newer call comes. */
  request(req: TranslateRequest): void;
  /** Asks at once. Gives `ready` or `error`, or `none` when a newer call cancels this one. */
  now(req: TranslateRequest): Promise<PlannerState>;
  clear(): void;
  state(): PlannerState;
} {
  const { api, timers, onChange, delayMs = DELAY_MS } = deps;
  let current: PlannerState = { kind: "none" };
  let job = new AbortController();

  /** Cancels the work of the older call and gives the signal for the new one. */
  function next(): AbortSignal {
    job.abort();
    job = new AbortController();
    return job.signal;
  }

  function set(state: PlannerState): PlannerState {
    // Between two plans or two errors there is always another state.
    if (state.kind !== current.kind) {
      current = state;
      onChange(state);
    }
    return state;
  }

  /** Each step after an `await` checks the signal first: a cancelled call must not set a state. */
  async function ask(req: TranslateRequest, signal: AbortSignal): Promise<PlannerState> {
    let busyCount = 0;
    let goneCount = 0;
    while (!signal.aborted) {
      set({ kind: "loading" });
      const answer = await api.plan(req, signal);
      if (signal.aborted) break;
      if (answer.ok) {
        const plan = answer.value;
        if (validatePlan(plan, req.q.length)) return set({ kind: "ready", plan });
        return set({ kind: "error", message: NO_FIT });
      }

      const { error } = answer;
      if (error.kind === "key") return set({ kind: "error", message: NEEDS_KEY });
      if (error.kind === "refused") return set({ kind: "error", message: error.message });
      let waitMs: number | undefined;
      if (error.kind === "busy") {
        set({ kind: "busy" });
        waitMs = backoffMs(busyCount++, error.retryAfterS);
      } else {
        waitMs = GONE_STEPS_MS[goneCount++];
      }
      if (waitMs === undefined) return set({ kind: "error", message: NO_ANSWER });
      await timers.sleep(waitMs, signal);
    }
    return { kind: "none" };
  }

  return {
    request(req) {
      const signal = next();
      set({ kind: "waiting" });
      void timers.sleep(delayMs, signal).then(() => ask(req, signal));
    },

    now: (req) => ask(req, next()),

    clear() {
      next();
      set({ kind: "none" });
    },

    state: () => current,
  };
}

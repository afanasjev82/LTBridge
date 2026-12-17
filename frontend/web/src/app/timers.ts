// The clock of the browser.
import type { Timers } from "../core/planner";

export const browserTimers: Timers = {
  now: () => performance.now(),

  sleep: (ms, signal) =>
    new Promise((done) => {
      if (signal.aborted) return done();
      const end = () => {
        clearTimeout(timer);
        signal.removeEventListener("abort", end);
        done();
      };
      const timer = setTimeout(end, ms);
      signal.addEventListener("abort", end);
    }),
};

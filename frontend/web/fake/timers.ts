import type { Timers } from "../src/core/planner";

/** All promises that can go on without a timer have gone on after this. */
const settle = () => new Promise<void>((done) => setImmediate(done));

/** A clock that only `advance` moves. */
export function manualTimers(): Timers & { advance(ms: number): Promise<void> } {
  let clock = 0;
  const sleeps = new Set<{ at: number; wake(): void }>();

  return {
    now: () => clock,

    sleep(ms, signal) {
      return new Promise((done) => {
        if (signal.aborted) return done();
        const sleep = { at: clock + ms, wake };
        function wake() {
          sleeps.delete(sleep);
          signal.removeEventListener("abort", wake);
          done();
        }
        sleeps.add(sleep);
        signal.addEventListener("abort", wake);
      });
    },

    /** Wakes the sleeps of the next `ms` in the order of their time, also those that start on the way. */
    async advance(ms) {
      const end = clock + ms;
      await settle();
      for (;;) {
        const due = [...sleeps].filter((sleep) => sleep.at <= end).sort((a, b) => a.at - b.at)[0];
        if (!due) break;
        clock = due.at;
        due.wake();
        await settle();
      }
      clock = end;
    },
  };
}

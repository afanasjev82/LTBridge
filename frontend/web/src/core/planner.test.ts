import { describe, expect, it } from "vitest";
import { createFake, type FakeOptions, fakePlan, type Scenario } from "../../fake/fake";
import { fakeFetch } from "../../fake/fetch";
import { manualTimers } from "../../fake/timers";
import { type Api, createApi, type Result } from "./api";
import { createPlanner, type PlannerState } from "./planner";
import type { Plan, TranslateRequest } from "./types";

const request = (q: string): TranslateRequest => ({
  q,
  source: "auto",
  target: "ru",
  format: "text",
});
const A = request("The first synthetic text.");
const B = request("Another synthetic text, a little longer.");
const C = request("The last text.");
const NO_FIT = "The server sent a plan that does not fit the text";

/** The planner with a clock of the test. `asked` has the time of each plan request. */
function setup(plan: Api["plan"]) {
  const timers = manualTimers();
  const states: PlannerState[] = [];
  const asked: { at: number; req: TranslateRequest; signal: AbortSignal | undefined }[] = [];
  const planner = createPlanner({
    api: {
      plan(req, signal) {
        asked.push({ at: timers.now(), req, signal });
        return plan(req, signal);
      },
    },
    timers,
    onChange: (state) => states.push(state),
  });
  const times = () => asked.map((each) => each.at);
  const kinds = () => states.map((state) => state.kind);
  return { planner, timers, states, asked, times, kinds };
}

function withFake(scenario: Scenario, options?: FakeOptions) {
  const fake = createFake(scenario, options);
  return { fake, ...setup(createApi(fakeFetch(fake), () => null).plan) };
}

/** A plan call that waits until the test answers it. It does not look at the signal. */
function held() {
  const answers: ((result: Result<Plan>) => void)[] = [];
  const parts = setup(() => new Promise((answer) => answers.push(answer)));
  const answer = (place: number, req: TranslateRequest) =>
    answers[place]?.({ ok: true, value: fakePlan(req.q, 400, 131072) });
  return { ...parts, answer };
}

/** The length of the text of each ready plan. */
const readyLengths = (states: PlannerState[]) =>
  states.flatMap((state) => (state.kind === "ready" ? [state.plan.chars] : []));

describe("the wait before the request", () => {
  it("asks 600 ms after the last change", async () => {
    const { fake, planner, timers, times, kinds } = withFake("normal");
    planner.request(A);
    await timers.advance(100);
    planner.request(B);
    await timers.advance(100);
    planner.request(C);
    await timers.advance(599);
    expect(fake.log).toHaveLength(0);
    expect(planner.state()).toEqual({ kind: "waiting" });

    await timers.advance(1);
    await timers.advance(10_000);
    expect(times()).toEqual([800]);
    expect(fake.log.map((each) => each.path)).toEqual(["/translate_plan"]);
    expect(JSON.parse(fake.log[0]?.body ?? "")).toEqual(C);
    expect(kinds()).toEqual(["waiting", "loading", "ready"]);
  });

  it("now asks at once, and no request follows from the older wait", async () => {
    const { planner, timers, times } = withFake("normal");
    planner.request(A);
    const end = planner.now(B);
    expect(planner.state()).toEqual({ kind: "loading" });
    expect(await end).toMatchObject({ kind: "ready", plan: { chars: B.q.length } });
    expect(await end).toBe(planner.state());
    await timers.advance(10_000);
    expect(times()).toEqual([0]);
  });

  it("clear ends the wait", async () => {
    const { planner, timers, asked, kinds } = withFake("normal");
    expect(planner.state()).toEqual({ kind: "none" });
    planner.request(A);
    planner.clear();
    await timers.advance(10_000);
    expect(asked).toHaveLength(0);
    expect(kinds()).toEqual(["waiting", "none"]);
  });
});

describe("an older request", () => {
  // MUTATION: the answer of a cancelled request is used -> observed red
  it("a newer request cancels the older one", async () => {
    const { planner, timers, states, asked, answer } = held();
    planner.request(A);
    await timers.advance(600);
    planner.request(B);
    expect(asked.map((each) => each.signal?.aborted)).toEqual([true]);
    await timers.advance(600);
    expect(asked.map((each) => each.req)).toEqual([A, B]);

    answer(0, A);
    await timers.advance(0);
    expect(planner.state()).toEqual({ kind: "loading" });
    answer(1, B);
    await timers.advance(0);
    expect(readyLengths(states)).toEqual([B.q.length]);
    expect(planner.state()).toMatchObject({ kind: "ready", plan: { chars: B.q.length } });
  });

  it("the answer of the older one can also come last", async () => {
    const { planner, timers, states, answer } = held();
    const older = planner.now(A);
    const newer = planner.now(B);
    answer(1, B);
    expect(await newer).toMatchObject({ kind: "ready", plan: { chars: B.q.length } });
    answer(0, A);
    // The caller of the older one gets no plan, also not the plan of the newer text.
    expect(await older).toEqual({ kind: "none" });
    await timers.advance(10_000);
    expect(readyLengths(states)).toEqual([B.q.length]);
  });

  it("clear drops the answer", async () => {
    const { planner, asked, kinds, answer } = held();
    const end = planner.now(A);
    planner.clear();
    expect(asked[0]?.signal?.aborted).toBe(true);
    answer(0, A);
    expect(await end).toEqual({ kind: "none" });
    expect(kinds()).toEqual(["loading", "none"]);
  });

  it("is not tried again when a newer one comes during its wait", async () => {
    const { fake, planner, timers, times } = withFake("down503");
    const older = planner.now(A);
    await timers.advance(1000);
    fake.set("normal");
    expect(await planner.now(B)).toMatchObject({ kind: "ready" });
    expect(await older).toEqual({ kind: "none" });
    await timers.advance(60_000);
    expect(times()).toEqual([0, 1000]);
  });
});

describe("the answers of the server", () => {
  it("429 is tried again with the busy state", async () => {
    const { fake, planner, timers, times, kinds } = withFake("busy429");
    const end = planner.now(A);
    await timers.advance(999);
    expect(planner.state()).toEqual({ kind: "busy" });
    expect(fake.log).toHaveLength(1);
    await timers.advance(2001);
    expect(await end).toMatchObject({ kind: "ready" });
    expect(times()).toEqual([0, 1000, 2000, 3000]);
    const busy = ["loading", "busy"];
    expect(kinds()).toEqual([...busy, ...busy, ...busy, "loading", "ready"]);
  });

  it("429 without Retry-After uses the steps and has no limit", async () => {
    const { planner, timers, times } = withFake("normal", { planStatus: 429 });
    void planner.now(A);
    await timers.advance(60_000);
    expect(times()).toEqual([0, 1000, 3000, 7000, 15_000, 30_000, 45_000, 60_000]);
    expect(planner.state()).toEqual({ kind: "busy" });
    planner.clear();
  });

  // MUTATION: one more try after the two -> observed red
  it("503 gives two more tries, then an error", async () => {
    const { planner, timers, times, kinds } = withFake("down503");
    const end = planner.now(A);
    await timers.advance(60_000);
    expect(times()).toEqual([0, 2000, 10_000]);
    expect(await end).toEqual({ kind: "error", message: "No answer from the server" });
    expect(kinds()).toEqual(["loading", "error"]);
  });

  it("503 can end well", async () => {
    const { fake, planner, timers, times } = withFake("down503");
    const end = planner.now(A);
    await timers.advance(1000);
    fake.set("normal");
    await timers.advance(1000);
    expect(await end).toMatchObject({ kind: "ready" });
    expect(times()).toEqual([0, 2000]);
  });

  it("403 is an error at once", async () => {
    const { planner, timers, times } = withFake("key403");
    expect(await planner.now(A)).toEqual({ kind: "error", message: "The server needs a key" });
    await timers.advance(60_000);
    expect(times()).toEqual([0]);
  });

  it("another status is an error with the text of the server", async () => {
    const { planner, timers, times } = withFake("normal", { planStatus: 400 });
    expect(await planner.now(A)).toEqual({ kind: "error", message: "The fake answers 400" });
    await timers.advance(60_000);
    expect(times()).toEqual([0]);
  });

  // MUTATION: the plan is not checked -> observed red
  it("a plan that does not fit is an error", async () => {
    const q = "First synthetic paragraph.\n\nSecond one.";
    const plan = fakePlan(q, 30, 131072);
    expect(plan.pieces).toHaveLength(3);
    const body = JSON.stringify({ ...plan, pieces: plan.pieces.slice(0, -1) });
    const api = createApi(
      () => Promise.resolve(new Response(body)),
      () => null,
    );
    const { planner, states } = setup(api.plan);
    expect(await planner.now(request(q))).toEqual({ kind: "error", message: NO_FIT });
    expect(readyLengths(states)).toEqual([]);
  });

  it("a new request starts after an error", async () => {
    const { fake, planner } = withFake("key403");
    await planner.now(A);
    fake.set("normal");
    expect(await planner.now(A)).toMatchObject({ kind: "ready" });
  });
});

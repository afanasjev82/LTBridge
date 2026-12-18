import { describe, expect, it } from "vitest";
import { fakePlan } from "../../fake/fake";
import {
  capsFrom,
  chooseWay,
  effectiveParallel,
  SHORT_BYTES,
  sizeRefusal,
  sourceFor,
  validatePlan,
} from "./route";
import type { BridgeInfo, Detected, Plan, PlanPiece, ServerCaps } from "./types";

// The emoji is 2 units and 4 bytes, so a check that counts characters or bytes does not pass.
const TEXT = "First synthetic \u{1F600} paragraph.\n\nSecond one.\n\nThird one.\n";
const PLAN = fakePlan(TEXT, 30, 131072);

function bridgeInfo(limits: Partial<BridgeInfo["limits"]> = {}): BridgeInfo {
  return {
    features: { modelSelect: false, piece: true, plan: true },
    keyRequired: false,
    limits: { parallel: 8, planBytes: 5_000_000, requestBytes: 131072, ...limits },
    model: { id: "fake-model", maxModelLen: 8192 },
    version: "0.5.0",
  };
}

const bridge = (limits?: Partial<BridgeInfo["limits"]>): ServerCaps => ({
  kind: "bridge",
  info: bridgeInfo(limits),
});

const legacy = (charLimit: number): ServerCaps => ({ kind: "legacy", charLimit, info: null });

/** A plan with this many pieces to send and a copied piece after each of them. */
function planWith(sent: number, detectedLanguage?: Detected): Plan {
  const pieces = Array.from({ length: sent }, (_, i): PlanPiece[] => [
    { o: i * 10, n: 8, t: true },
    { o: i * 10 + 8, n: 2, t: false },
  ]).flat();
  if (sent === 0) pieces.push({ o: 0, n: 10, t: false });
  return { ...PLAN, pieces, ...(detectedLanguage && { detectedLanguage }) };
}

const detected = (language: string, confidence: number) => planWith(3, { confidence, language });

describe("capsFrom", () => {
  it("is bridge only with the plan and the piece", () => {
    const info = bridgeInfo();
    expect(capsFrom(info, null)).toEqual({ kind: "bridge", info });
    for (const off of [{ plan: false }, { piece: false }]) {
      const half = { ...info, features: { ...info.features, ...off } };
      expect(capsFrom(half, 700)).toEqual({ kind: "legacy", charLimit: 700, info: half });
    }
  });

  // MUTATION: a negative charLimit is used as a limit -> observed red
  it("a negative charLimit is no limit", () => {
    const caps = capsFrom(null, -1);
    expect(caps).toEqual({ kind: "legacy", charLimit: Number.POSITIVE_INFINITY, info: null });
    expect(sizeRefusal(50_000_000, caps)).toBeNull();
  });

  it("is legacy with 5000 when the server says nothing", () => {
    expect(capsFrom(null, null)).toEqual({ kind: "legacy", charLimit: 5000, info: null });
    expect(capsFrom(null, 0)).toEqual({ kind: "legacy", charLimit: 0, info: null });
  });
});

describe("validatePlan", () => {
  /** The good plan with one changed piece. */
  const changed = (place: number, change: Partial<PlanPiece>): Plan => ({
    ...PLAN,
    pieces: PLAN.pieces.map((piece, i) => (i === place ? { ...piece, ...change } : piece)),
  });
  const second = PLAN.pieces[1] as PlanPiece;
  const last = PLAN.pieces.at(-1) as PlanPiece;
  const TOO_LONG = [...PLAN.pieces.slice(0, -1), { ...last, n: last.n + 1 }];

  it("is true for a plan of the text", () => {
    expect(PLAN.pieces).toHaveLength(6);
    expect(validatePlan(PLAN, TEXT.length)).toBe(true);
    const one = fakePlan("One piece.", 400, 131072);
    expect(validatePlan(one, 10)).toBe(true);
  });

  // MUTATION: no check that the last end is the length of the text -> observed red (the last ends)
  // MUTATION: no check that a piece starts at the end before it -> observed red (the first three)
  // In the first three and the negative piece the sum of the lengths is right.
  it.each<[string, Plan]>([
    ["a gap", changed(1, { o: second.o + 1 })],
    ["an overlap", changed(1, { o: second.o - 1 })],
    ["a first piece that starts late", changed(0, { o: 1 })],
    ["a gap with a shorter piece", changed(1, { o: second.o + 1, n: second.n - 1 })],
    ["a last end one short", { ...PLAN, pieces: PLAN.pieces.slice(0, -1) }],
    ["a last end one over", { ...PLAN, pieces: TOO_LONG }],
    ["an empty piece", { ...PLAN, pieces: [{ o: 0, n: 0, t: false }, ...PLAN.pieces] }],
    [
      "a negative piece",
      { ...PLAN, pieces: [...TOO_LONG, { o: TEXT.length + 1, n: -1, t: true }] },
    ],
    ["no pieces", { ...PLAN, pieces: [] }],
    ["another unit", { ...PLAN, offsetUnit: "utf8" as "utf16" }],
  ])("is false for %s", (_name, plan) => {
    expect(validatePlan(plan, TEXT.length)).toBe(false);
  });

  it("is false for no pieces also with an empty text", () => {
    expect(validatePlan({ ...PLAN, pieces: [] }, 0)).toBe(false);
  });

  it("is false for the plan of another text", () => {
    expect(validatePlan(PLAN, TEXT.length + 1)).toBe(false);
    expect(validatePlan(PLAN, TEXT.length - 1)).toBe(false);
  });
});

describe("chooseWay", () => {
  it("is legacy for each size on a server without the plan", () => {
    for (const bytes of [10, 10_000_000]) {
      expect(chooseWay(bytes, legacy(5000), null)).toBe("legacy");
    }
  });

  it("is short up to 4000 bytes", () => {
    expect(SHORT_BYTES).toBe(4000);
    expect(chooseWay(4000, bridge(), null)).toBe("short");
    expect(chooseWay(4000, bridge(), planWith(3))).toBe("short");
    expect(chooseWay(4001, bridge(), planWith(3))).toBe("pieces");
  });

  it("is whole when at most one piece is sent", () => {
    expect(chooseWay(4001, bridge(), planWith(1))).toBe("whole");
    expect(chooseWay(4001, bridge(), planWith(0))).toBe("whole");
    expect(chooseWay(4001, bridge(), planWith(2))).toBe("pieces");
  });

  // MUTATION: the request limit is not checked for one sent piece -> observed red
  it("never sends more than the server takes in one request", () => {
    expect(chooseWay(131072, bridge(), planWith(1))).toBe("whole");
    expect(chooseWay(200_000, bridge(), planWith(1))).toBe("pieces");
    expect(chooseWay(30_000, bridge({ requestBytes: 5000 }), planWith(1))).toBe("pieces");
    expect(chooseWay(30_000, bridge({ requestBytes: 5000 }), planWith(0))).toBe("pieces");
    expect(chooseWay(3000, bridge({ requestBytes: 2000 }), planWith(1))).toBe("pieces");
  });
});

describe("sourceFor", () => {
  it("is the detected language for pieces", () => {
    expect(sourceFor("pieces", "auto", detected("en", 99), "ru")).toBe("en");
  });

  // MUTATION: the detected code is used when it is the target -> observed red
  it("stays auto when the detected language does not help", () => {
    expect(sourceFor("pieces", "auto", detected("en", 0), "ru")).toBe("auto");
    expect(sourceFor("pieces", "auto", detected("ru", 99), "ru")).toBe("auto");
    expect(sourceFor("pieces", "auto", planWith(3), "ru")).toBe("auto");
  });

  it("stays auto for one request", () => {
    expect(sourceFor("whole", "auto", detected("en", 99), "ru")).toBe("auto");
    expect(sourceFor("short", "auto", null, "ru")).toBe("auto");
    expect(sourceFor("legacy", "auto", null, "ru")).toBe("auto");
  });

  it("is the chosen language in each way", () => {
    for (const way of ["short", "whole", "pieces", "legacy"] as const) {
      expect(sourceFor(way, "de", detected("en", 99), "ru")).toBe("de");
    }
  });
});

describe("effectiveParallel", () => {
  it.each([
    [16, "h2", 16],
    [16, "h3", 16],
    [16, "http/1.1", 5],
    [16, undefined, 5],
    [16, "", 5],
    [3, "http/1.1", 3],
    [0, "h2", 1],
    [0, "http/1.1", 1],
  ])("%i over %s is %i", (parallel, protocol, expected) => {
    expect(effectiveParallel(parallel, protocol)).toBe(expected);
  });
});

describe("sizeRefusal", () => {
  it("names both numbers for a text above the limit of the plan", () => {
    expect(sizeRefusal(6_200_000, bridge())).toBe(
      "This text has 6,200,000 bytes. This server takes at most 5,000,000 bytes.",
    );
    expect(sizeRefusal(5_000_000, bridge())).toBeNull();
  });

  it("has no limit when planBytes is 0", () => {
    expect(sizeRefusal(6_200_000, bridge({ planBytes: 0 }))).toBeNull();
  });

  it("uses the limit of one request on a server without the plan", () => {
    expect(sizeRefusal(5001, legacy(5000))).toBe(
      "This text has 5,001 bytes. This server takes at most 5,000 bytes.",
    );
    expect(sizeRefusal(5000, legacy(5000))).toBeNull();
  });
});

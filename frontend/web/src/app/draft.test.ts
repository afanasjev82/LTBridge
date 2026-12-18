import { beforeEach, expect, test, vi } from "vitest";
import { createDraft } from "./draft";

function setup() {
  let text = "";
  const given: [string, string][] = [];
  const controller = {
    text: () => text,
    setText(next: string, how: "typed" | "pasted") {
      text = next;
      given.push([next, how]);
    },
  };
  const box = {
    value: "",
    get textLength() {
      return this.value.length;
    },
  };
  const draft = createDraft(controller);
  const type = (value: string) => {
    box.value = value;
    draft.typed();
  };
  return { box, controller, draft, given, type, waiting: () => draft.store.get().waiting };
}

beforeEach(() => {
  vi.useFakeTimers();
});

test("typing gives the text at most one time in 150 ms, and the last value always", () => {
  const { box, draft, given, type, waiting } = setup();
  draft.attach(box);
  type("a");
  vi.advanceTimersByTime(100);
  type("ab");
  expect(given).toEqual([]);
  expect(waiting()).toBe(2);
  vi.advanceTimersByTime(50);
  expect(given).toEqual([["ab", "typed"]]);
  expect(waiting()).toBeNull();
  type("abc");
  vi.advanceTimersByTime(150);
  expect(given).toEqual([
    ["ab", "typed"],
    ["abc", "typed"],
  ]);
});

test("a paste gives the text at once", () => {
  const { box, draft, given, type } = setup();
  draft.attach(box);
  type("a");
  box.value = "a long text";
  draft.pasted();
  expect(given).toEqual([["a long text", "pasted"]]);
  vi.advanceTimersByTime(1000);
  expect(given).toHaveLength(1);
});

test("flush gives a waiting value one time, and nothing when none waits", () => {
  const { box, draft, given, type } = setup();
  draft.attach(box);
  draft.flush();
  expect(given).toEqual([]);
  type("last");
  draft.flush();
  vi.advanceTimersByTime(1000);
  expect(given).toEqual([["last", "typed"]]);
});

test("another text drops the waiting value and shows in the box", () => {
  const { box, controller, draft, given, type, waiting } = setup();
  draft.attach(box);
  type("not wanted");
  draft.replace(() => controller.setText("a sample", "pasted"));
  expect(box.value).toBe("a sample");
  expect(waiting()).toBeNull();
  vi.advanceTimersByTime(1000);
  expect(given).toEqual([["a sample", "pasted"]]);

  // "New translation" when the controller did not get the text yet: its text does not change.
  type("");
  draft.flush();
  type("not wanted");
  draft.replace(() => controller.setText("", "typed"));
  expect(box.value).toBe("");
});

test("a new box shows the text, and a box that goes away gives its last value", () => {
  const { box, controller, draft, given, type } = setup();
  controller.setText("from before", "pasted");
  const detach = draft.attach(box);
  expect(box.value).toBe("from before");
  type("the last word");
  detach();
  expect(given.at(-1)).toEqual(["the last word", "typed"]);
});

test("show puts the text of the controller into the box and drops a waiting one", () => {
  const { box, controller, draft, given, type, waiting } = setup();
  draft.show(); // There is no box yet.
  draft.attach(box);
  type("typed");
  controller.setText("another text", "pasted");
  draft.show();
  expect(box.value).toBe("another text");
  expect(waiting()).toBeNull();
  vi.advanceTimersByTime(1000);
  expect(given).toEqual([["another text", "pasted"]]);
});

// MUTATION: typed does not tell the controller -> observed red
test("each typed event tells the controller at once that the user types", () => {
  const typing = vi.fn();
  const draft = createDraft({ text: () => "", setText: () => {}, typing });
  draft.attach({ value: "a", textLength: 1 });
  draft.typed();
  expect(typing).toHaveBeenCalledTimes(1);
  draft.pasted();
  expect(typing).toHaveBeenCalledTimes(1);
});

// MUTATION: `text` gives the value of the box -> observed red
// MUTATION: `text` does not give a waiting text first -> observed red
test("text gives a waiting text first, else the text of the controller", () => {
  const { box, controller, draft, given, type } = setup();
  draft.attach(box);
  controller.setText("One line.\r\nTwo lines.", "pasted");
  // The box has only LF: the text of the controller keeps the line ends of a file.
  box.value = "One line.\nTwo lines.";
  expect(draft.text()).toBe("One line.\r\nTwo lines.");
  type("Another text");
  expect(draft.text()).toBe("Another text");
  expect(given.at(-1)).toEqual(["Another text", "typed"]);
  expect(draft.store.get().waiting).toBeNull();
});

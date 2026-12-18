// The text box is not controlled by React. This part gives its text to the controller: while the
// user types not for each key, but before each action that needs the text.
import { createStore } from "./store";

/** The part of a text area that is used here. */
export type Box = { value: string; readonly textLength: number };

type TextOwner = {
  text(): string;
  setText(text: string, how: "typed" | "pasted"): void;
  /** The user types. The text comes later. */
  typing?(): void;
};

const STEP_MS = 150;

export function createDraft(controller: TextOwner) {
  /** `waiting` is the length of a text that the controller does not have yet, in UTF-16 units. */
  const store = createStore<{ waiting: number | null }>({ waiting: null });
  let box: Box | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;

  function settle(): void {
    clearTimeout(timer);
    timer = undefined;
    store.set({ waiting: null });
  }

  function give(how: "typed" | "pasted"): void {
    if (box) controller.setText(box.value, how);
    settle();
  }

  function flush(): void {
    if (timer !== undefined) give("typed");
  }

  function show(): void {
    settle();
    if (box) box.value = controller.text();
  }

  return {
    store,

    /** Puts the text into a new box. The returned function is for a box that goes away. */
    attach(next: Box): () => void {
      box = next;
      box.value = controller.text();
      return () => {
        flush();
        box = null;
      };
    },

    typed(): void {
      controller.typing?.();
      if (box) store.set({ waiting: box.textLength });
      timer ??= setTimeout(() => give("typed"), STEP_MS);
    },

    pasted: () => give("pasted"),

    /** Gives a waiting text to the controller. Call it before an action that needs the text. */
    flush,

    /**
     * The whole text of now. A waiting text is given first. Then it is the text of the controller,
     * not of the box: the controller keeps the line ends of a file, the box has only "\n".
     */
    text(): string {
      flush();
      return controller.text();
    },

    /** For an action that puts another text in the place of this one. A waiting text is dropped. */
    replace(act: () => void): void {
      settle();
      act();
      show();
    },

    /** The controller has another text now. Puts it into the box. A waiting text is dropped. */
    show,
  };
}

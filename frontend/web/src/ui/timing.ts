// The times of the main button and of a click on a source text. The browser tests read them too.

/** Two clicks of the main button within this time are a double click. */
export const DOUBLE_CLICK_MS = 500;
/**
 * A click on a source text waits this long for a second click (a double click selects a word).
 * Shorter than DOUBLE_CLICK_MS: the user sees the text box sooner, and a person clicks twice
 * within about 150 ms. The source text looks pressed while it waits.
 */
export const SOURCE_CLICK_MS = 250;
/** A click within this time after the end of a run was meant for "Cancel". */
export const JUST_ENDED_MS = 1000;

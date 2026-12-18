// The line of the caret in a text box, and the scroll that shows it with one more line below it.

/** The line of the caret, in pixels from the top of the content of the box (its padding counts). */
export type CaretLine = { top: number; bottom: number; line: number };

/**
 * The scrollTop at which the caret line is in view with one more line visible below it. A box
 * that is in that state already keeps its scroll. A box too low for two lines shows the caret
 * line at its top. `height` is the visible height of the box (clientHeight), `pad` its bottom
 * padding: the line below the caret ends above the padding.
 */
export function scrollForCaret(
  { top, bottom, line }: CaretLine,
  scrollTop: number,
  height: number,
  pad = 0,
): number {
  const least = bottom + line + pad - height; // A smaller scroll hides the line below the caret.
  const most = top; // A larger one hides the top of the caret line. It wins over `least`.
  return Math.max(0, Math.min(Math.max(scrollTop, least), most));
}

/**
 * Measures the caret line of the box with a hidden copy of the box: the same font, width and
 * wrap, with the text up to the caret and a mark at the caret.
 */
export function caretLineOf(box: HTMLTextAreaElement): CaretLine {
  const style = getComputedStyle(box);
  const copy = document.createElement("div");
  for (const name of ["font", "letterSpacing", "wordSpacing", "tabSize", "lineHeight"] as const) {
    copy.style[name] = style[name];
  }
  for (const name of ["paddingTop", "paddingLeft", "paddingRight", "direction"] as const) {
    copy.style[name] = style[name];
  }
  Object.assign(copy.style, {
    position: "absolute",
    top: "0",
    left: "0",
    visibility: "hidden",
    boxSizing: "border-box",
    width: `${box.clientWidth}px`,
    whiteSpace: "pre-wrap",
    overflowWrap: "break-word",
  });
  copy.textContent = box.value.slice(0, box.selectionEnd);
  const mark = document.createElement("span");
  mark.textContent = "|";
  copy.append(mark);
  document.body.append(copy);
  const { offsetTop, offsetHeight } = mark;
  copy.remove();
  const parsed = Number.parseFloat(style.lineHeight);
  const line = Number.isFinite(parsed) ? parsed : offsetHeight;
  // The mark is the content area of the letters, in the middle of its line.
  const top = offsetTop - (line - offsetHeight) / 2;
  return { top, bottom: top + line, line };
}

/** Scrolls the box so that its caret line and the line below it are in view. */
export function showCaretLine(box: HTMLTextAreaElement): void {
  const pad = Number.parseFloat(getComputedStyle(box).paddingBottom) || 0;
  box.scrollTop = scrollForCaret(caretLineOf(box), box.scrollTop, box.clientHeight, pad);
}

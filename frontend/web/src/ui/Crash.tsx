// An error in a part of the page must not take the text of the user with it. The controller still
// has the text and the result, so this view lets the user copy them.
import { Component, type ReactNode } from "react";
import { type Page, toClipboard } from "./page";

type Props = { page: Page; children: ReactNode };
type State = { failed: boolean; said: string | null };

export class Crash extends Component<Props, State> {
  state: State = { failed: false, said: null };

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true };
  }

  async copy(what: "text" | "result"): Promise<void> {
    const { controller, draft } = this.props.page;
    draft.flush();
    const value = what === "text" ? controller.text() : controller.result();
    const done = value !== "" && (await toClipboard(value));
    const name = what === "text" ? "The text" : "The result";
    // As at a normal copy, the user must know that the result is not complete.
    const left = what === "result" ? controller.summary() : null;
    const copied = left === null ? `${name} was copied.` : `${name} was copied. ${left}`;
    const said = value === "" ? `${name} is empty.` : copied;
    this.setState({ said: done || value === "" ? said : "The browser did not permit the copy." });
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="crash">
        <h1>The page stopped because of an error.</h1>
        <p>Your text and the result are still here. Copy them, then reload the page.</p>
        <p className="crash-acts">
          <button type="button" className="btn pri" onClick={() => void this.copy("text")}>
            Copy the text
          </button>
          <button type="button" className="btn out" onClick={() => void this.copy("result")}>
            Copy the result
          </button>
        </p>
        <p role="status">{this.state.said}</p>
      </main>
    );
  }
}

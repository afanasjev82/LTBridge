import type { FetchLike } from "../src/core/api";
import type { createFake } from "./fake";

const aborted = () => new DOMException("The request was cancelled", "AbortError");

/** The fake server as a `fetch` function. */
export function fakeFetch(fake: ReturnType<typeof createFake>): FetchLike {
  return async (input, init) => {
    const signal = init?.signal ?? undefined;
    if (signal?.aborted) throw aborted();
    const url = new URL(input, "http://localhost");
    // The fake ends the wait of a cancelled request at once, so the abort is not late here.
    const got = await fake.handle(
      {
        method: init?.method ?? "GET",
        path: url.pathname,
        search: url.search,
        headers: Object.fromEntries(new Headers(init?.headers)),
        body: typeof init?.body === "string" ? init.body : "",
      },
      signal,
    );
    if (signal?.aborted) throw aborted();
    if ("cut" in got) throw new TypeError("Failed to fetch");
    return new Response(got.body, { status: got.status, headers: got.headers });
  };
}

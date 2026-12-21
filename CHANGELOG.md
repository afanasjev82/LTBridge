# Changelog

Each release has one section. For versions before 0.4.1, read the messages of the git tags.

## Unreleased

### Added

- **api:** cost headers, cost protocol 1 (`docs/cost-headers.md`). A request with `X-Translate-Stats: 1` also gets `X-Translate-Cost-Protocol: 1`, the cached and reasoning token counts, and the estimated cost with its currency, source and price date. The headers of protocol 1 do not change.
- **config:** `--prices` / `LTBRIDGE_PRICES`, a price table per model id with optional time bands in UTC. A price from the engine's model list is used when the table has no price for the model.
- **api:** `GET /bridge/info` has the field `price`.
- **page:** the Cost figure in the footer: the sum of the pieces, marked as an estimate.

## 0.6.1 - 2026-12-21

### Fixed

- **core:** an answer no longer keeps the prompt's own last line. For a text that is already in the target language, a model can answer with the text and the label of the prompt (`English:`, `Русский:`). The label is removed, and the word `Text:` before the text too. When the answer repeats the source and a translation follows the label, the translation is the answer. No part of a long text is lost.

## 0.6.0 - 2026-12-19

### Added

- Cost headers protocol 1 (`docs/cost-headers.md`). A request that sends `X-Translate-Stats: 1` now also gets
  the cached and reasoning token counts and an estimated cost in whole nano-units, with its currency, source
  and price date. Protocol 1 of the statistics headers does not change.
- A price table: `--prices` or `LTBRIDGE_PRICES` (JSON, rates per 1,000,000 tokens, optional UTC time bands).
  Without it, LTBridge uses the `pricing` object of the engine's `GET /v1/models` when the engine gives one
  (vllm-serve v1.1.0 and later). An engine price with no currency is in USD.
- The cost is computed for each engine call at the time of the call, with exact decimals, and rounded one time.
  It is an estimate for display, not for accounting.
- `GET /bridge/info` has a new field `price`: the price in use, or `null`.
- The page shows a Cost figure in the footer after the token figures.

## 0.5.1 - 2026-12-19

### Added

- **page:** a click on the source text of a piece opens the text box with the caret at that place. The row looks pressed at once, the text box opens after 250 ms (a double click still selects a word), another click or key cancels it, and the caret line has one more line below it.
- **page:** Copy text, Clear text and Undo clear for the source text. Undo clear also puts back the result that the clear dropped. A language or format change ends the Undo offer.
- **page:** the Speed figure shows its unit, tok/s (output tokens per second over the whole run).

### Fixed

- **page:** on a phone the text box keeps 160 px of height when the buttons under it wrap to a second row.
- **page:** the focus frame of the text box no longer covers the buttons under it.
- **page:** the brand drawing is as high as the capital letters of "LTBridge" and stands on the same baseline. A browser without the `cap` unit uses 0.7em.
- **page:** the header stays one row at 360 px with the larger brand drawing.
- **page:** the buttons of the tools row ("Open a file" and the others) have one top and one height.
- **page:** the source column no longer has the hover background, because a click there edits and does not select.

## 0.5.0 - 2026-12-18

### Added

- **frontend:** a new page, built with TypeScript, React and Vite. It replaces the plain page. It has a light and a dark theme, works on a phone, and passes an automatic WCAG 2.2 AA check.
- **frontend:** a long text runs as a plan of pieces. The page shows each piece with its state, and you can try one piece again. A run that stops can continue.
- **frontend:** open or drop a text or HTML file, choose its encoding when it is not clear, and download the result.
- **frontend:** recent translations stay in the browser when you choose to keep them. A result that is not saved can be undone.
- **frontend:** the details panel shows the figures of the whole text and of each piece, and the pieces that are possibly not translated.
- **server:** `POST /translate_plan` gives the plan of a long text: its pieces and their sizes. When 8 plans wait, the answer is 429 with `Retry-After`.
- **server:** `GET /bridge/info` tells the page what the server supports.
- **server:** `/translate` accepts the optional field `"piece": true` for one piece of a plan. A request without this field works as before.
- **config:** `--plan-char-limit` (also `LTBRIDGE_PLAN_CHAR_LIMIT`), the largest text in UTF-8 bytes for `POST /translate_plan`. The default is 5000000. `/translate` keeps `--char-limit`.
- **server:** cache headers for `/ui/` and `index.html`, and the type of `.woff2` files.
- **release:** both packages have one version, and a release on GitHub waits for the approval of the owner.

### Fixed

- **core:** the check of an open HTML end reads the text as a browser does.

## 0.4.1 - 2026-12-11

### Fixed

- **core:** an HTML answer that repairs a simple malformed source is accepted. Every other source gives the result of 0.4.0.

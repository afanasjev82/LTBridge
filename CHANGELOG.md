# Changelog

Each release has one section. For versions before 0.4.1, read the messages of the git tags.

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

# LTBridge

Python port of [LTEngine](https://github.com/afanasjev82/LTEngine) `--features api` mode.

A LibreTranslate-compatible REST translation server that proxies requests to an external OpenAI-compatible LLM (e.g., vLLM, LM Studio, llama-server, Ollama, OpenAI). No local model loading — just a running LLM endpoint.

LTBridge is the productionized successor of the LTEngine api-mode port (formerly LTEngine-py).

### Backend compatibility

LTBridge is **inference-server agnostic**: it needs only `GET /v1/models` and
`POST /v1/chat/completions` (non-streaming) from an **instruct-tuned** model. Verified
end-to-end so far:

| Server | Model | Result |
|---|---|---|
| vLLM (CUDA) | `gemma-4-12b-it` (AWQ-INT4) | ✅ reference deployment; full differential parity suite |
| LM Studio (Apple MLX) | `qwen2.5-14b-instruct-mlx` | ✅ `/translate` verified live, zero code changes |
| LM Studio (Apple MLX) | `qwen/qwen3.8-27b` (4-bit, hybrid reasoning) | ✅ with `--llm-reasoning-effort none`; without it long texts come back untranslated (see note below) |

Notes:
- **Instruct models only** — the prompt is a system+user pair expecting a plain translated reply; base/completion-only models and reasoning-only endpoints won't return usable text.
- **Hybrid reasoning models** (Qwen3.x, QwQ, DeepSeek-R1 distills) — every request carries `chat_template_kwargs: {"enable_thinking": false}`, which vLLM/SGLang honour but **LM Studio ignores**. Left on, the model reasons at `temperature 0` (greedy decoding can loop for minutes), the call runs past `--llm-timeout`, and the response falls back to the **untranslated source text** with a `200` (the grace-race fallback, see `server/streaming.py`). Pass `--llm-reasoning-effort none` to switch thinking off there. A leading `<think>…</think>` block that a backend leaves inline in `content` is always stripped; an unterminated one is a `500` rather than reasoning passed off as a translation.
- **DeepSeek API** — not usable today: the served models (`deepseek-chat`/`deepseek-reasoner`) are not exposed as instruct-style completions in the way LTBridge's prompt expects, and the request carries the vLLM/SGLang `chat_template_kwargs: {"enable_thinking": false}` extension inherited from LTEngine (kept for byte-parity). Servers that reject unknown parameters would need an opt-in compat mode that omits it — not built yet.
- Add a row above whenever you verify a new backend.

`ltbridge` is a **byte-parity** port: its behavior is validated against a differential test suite that runs the Rust reference binary and this Python server side by side and diffs their responses (see [Development](#development)).

## Requirements

- Python 3.12+
- [uv](https://github.com/astral-sh/uv)
- An external OpenAI-compatible LLM server
- **WSL (Ubuntu-20.04) on Windows** — see [Development](#development); Windows itself can only edit source, not install/run/test

## Quick Start

```bash
# Install dependencies (WSL/Linux — see Development)
uv sync

# Start server (minimum: --llm-url is required)
uv run ltbridge --llm-url http://localhost:8000

# With explicit model and port
uv run ltbridge --llm-url http://localhost:8000 --llm-model my-model --port 5050
```

On startup, `ltbridge` prints a banner with build info (git SHA, granian/litestar
versions) and the applied config, then — if `--llm-model` is omitted — resolves the
model from `{llm-url}/v1/models` before binding. This resolve is **fail-fast**: it
**exits with code 1** if it can't get a model name back (e.g. the LLM endpoint is
unreachable), mirroring the Rust reference's startup behavior.

## API

Fully compatible with the [LibreTranslate API](https://libretranslate.com/docs/):

| Endpoint | Method | Description |
|---|---|---|
| `/translate` | POST | Translate text |
| `/detect` | POST | Detect language |
| `/languages` | GET | List supported languages |
| `/health` | GET | Health check |
| `/frontend/settings` | GET | Frontend config |
| `/metrics` | GET | Prometheus metrics (`ltengine_http_requests_total`, `ltengine_http_requests_duration_seconds` — actix_web_prom-compatible schema; plus the `ltbridge_translate_*` counters while loss-proof translation is on) |
| `/translate_plan` | POST | Plan of a long text: the pieces a client sends one by one (`docs/bridge-api.md`) |
| `/bridge/info` | GET | Limits, features and the active model for the bundled page |

### Translate

```bash
curl -X POST http://localhost:5050/translate \
  -H "Content-Type: application/json" \
  -d '{"q": "Hello!", "source": "en", "target": "es"}'
# {"translatedText": "¡Hola!"}
```

### Auto-detect Source Language

```bash
curl -X POST http://localhost:5050/translate \
  -H "Content-Type: application/json" \
  -d '{"q": "Ciao!", "source": "auto", "target": "en"}'
# {"detectedLanguage": {"confidence": 83, "language": "it"}, "translatedText": "Bye!"}
```

With `"format": "html"` the detection reads the visible text and not the markup (from
v0.7.0). `/detect` has no format and reads the text as it comes.

## Embedding LTBridge in another Litestar app

`ltbridge.server` re-exports its public embedding surface for a host app
(e.g. the host proxy) to mount directly, sharing the host's
own pooled `httpx.AsyncClient` and reproducing byte-identical error bodies:

```python
from ltbridge.config import Config
from ltbridge.server import boundary, build_llm_client, create_router, exception_handlers

llm_client = build_llm_client(config, my_pooled_httpx_client)
inner = Litestar(route_handlers=[create_router(config, llm_client), my_own_route],
                 exception_handlers=exception_handlers())

# The outermost ASGI callable your server imports.
app = boundary(inner, extra_api_paths=frozenset({"/my/own/route"}))
```

`boundary()` is **required for parity**, not optional polish. The router alone
reproduces the response *bodies*; the semantics of every path the router does
*not* own live in an outer ASGI layer:

| request | with `boundary()` | router only |
|---|---|---|
| `POST /translate/` (trailing slash) | `405`, pinned body | **`200`** — Litestar slash-normalizes onto `/translate` |
| `GET /` | `200 text/html`, bundled UI | `404` |
| `GET /nope` | `404 Not found`, no `Content-Type` | `404` JSON-shaped by the host |

Only an **exact** match against `API_PATHS | extra_api_paths` reaches the inner
app, so every route the host owns must be listed in `extra_api_paths` (exact
strings — a trailing-slash variant is not implied). Pass `serve_static=False`
to drop the bundled UI and 404 the whole static surface instead. The wrapper
records **no metrics** — the host owns its own request accounting.

`create_router(config, llm_client, observer=...)` (v0.2.0) takes an optional
`TranslateObserver`: any object with an `on_translate(stats)` method. With
`Config(split_enabled=True)` (the default) it receives one `TranslateStats` per
translated request (counts only, never text: calls, units cut, repairs, filled
units, untranslated characters, failed checks, outcome, seconds); an observer
that raises is logged and never fails the request. With the switch on, the echo of
`q` after a failure past the 1 s grace is always marked (`"fallback"` plus
`"untranslatedChars"`), whatever `Config.mark_fallback` says. `PrometheusTranslateObserver(registry)`
counts them as `ltbridge_translate_*` on a host's own `CollectorRegistry`, which
is what the standalone server does on its `/metrics`:

```python
from ltbridge.server import PrometheusTranslateObserver

router = create_router(config, llm_client,
                       observer=PrometheusTranslateObserver(my_registry))
```

An embedder maps its own variable to `Config.stats_headers`. `ltbridge.core.stats_headers` holds the names for a component that adds its own header.
See [Request statistics](#request-statistics).

## Loss-proof translation

From v0.2.0 every `/translate` answer is checked before it is served. An engine
answer fails when it was cut off (`finish_reason` other than `stop`), is empty or
far too short, holds a Markdown code fence that the source does not hold, lost
paragraphs or lines of the source, or lost or added HTML tags. A fence that only
wraps the whole answer is removed first. A text too long for the engine's context
(`max_model_len` from `/v1/models` or `/tokenize`, bounded by
`--split-max-tokens`) is cut into pieces sent in parallel.
A failed piece is repaired: retried once with a larger output limit when it was
cut off, else cut into smaller pieces at paragraph, line or sentence (HTML: block
or text-run) boundaries. When a piece is one sentence with lines without letters
before or after it (`~`, `---`, `12`), these lines are copied and only the sentence
is sent again. A piece that still fails is **filled** with its source
text, and the body is then marked with two extra keys, after the usual ones:
`"fallback"` (`incomplete`, `llm_error` or `llm_timeout`) and `"untranslatedChars"`
(the characters of `q` left untranslated). An answer that passed carries neither
key and is byte-identical to v0.1.6 (but for the removed tags below). A failure
after the 1 s grace (the echo of `q`) is always marked this way while the feature
is on. Limits per request:
`--split-parallel`, `--split-max-calls`, `--split-deadline-s` (see CLI Options).
On a long HTML text that had to be cut, the attribute texts of copied tags (and,
when you turn it on, the strings of scripts) are translated as optional pieces
from v0.3.0 (see [HTML texts](#html-texts)); they are never counted in
`untranslatedChars`.
`--no-split` (`LTBRIDGE_SPLIT=0`) sends each text whole in one call and checks
nothing, as v0.1.6 did; **it is not a rollback**: it removes the protection and
serves cut-off answers unchecked.

**Added formatting tags.** With `format=html` an engine can add formatting tags to
a good translation of a text without markup. When such an answer fails a check (and
was not cut off), LTBridge removes these tags and checks the answer again. It is
served when it passes every check; else the repair starts as usual. LTBridge does
this only when:

- the source text is one sentence. In a longer text the removal could hide a line or a
  sentence that the engine dropped, so such a text is repaired as before. A text without
  tags is then cut into its lines or sentences, and this rule applies to each of them. A
  text between the tags of a document can go on as a text run, where the rule does not
  apply;
- the source text can show no `<` (also not as `&lt;`): in a text that shows one, a
  tag of the answer can be a visible part of the text;
- each tag of the answer is a start or end tag without attributes of `b`, `strong`,
  `i`, `em`, `u`, `span`, `p`, `div`, `br`, `ul`, `li` or `h1` to `h6`, and the
  answer holds no other markup and no other `<`;
- the removal joins no character reference (`&<b>lt;</b>`).

A removed block tag between two words leaves a line break. The counter
`ltbridge_translate_untagged_answers_total` counts these answers, and each request
with one or more of them logs one `INFO` line with counts only.
Known limits: when a text names a tag without brackets (`Use the b tag`) and the
engine writes `<b>` for that name, the name is removed with the tag. As for an answer
without tags, a short answer is refused only for a text of 200 characters or more, so
missing words of a shorter sentence are not seen. In this count a Han character is three
characters, and a Kana character or a Hangul syllable is two.

## Style of the source text

From v0.7.0 LTBridge serves an answer as the engine wrote it, without its outer white
space. Up to v0.6.3 it copied the style of the source text to each answer, as the Rust
program does: the last punctuation mark and the case of the letters. That damages good
answers. For `water filter` the answer `Wasserfilter` became `wasserfilter`. For
`The 5th` the answer `Der 5.` lost its full stop. An answer that ends with `&quot;` lost
the last character of the reference.

`--copy-source-style` (`LTBRIDGE_COPY_SOURCE_STYLE`, or `Config.copy_source_style` of an
embedder) gives the old behaviour back. The answer of a piece (`"piece": true`) never
gets the style of the source. Where this file says that an answer is byte-identical to
v0.1.6 or to the Rust program, the switch must be on. The differential tests run with it
on.

Four things of v0.7.0 differ from the Rust program also with the switch on and with
`--no-split`:

- The request to the engine has the label `Text:` before each text. The Rust program (and
  LTBridge up to v0.6.3) writes the name of a named source language there, and models copied
  it into their answers.
- An echo of the labels of the request goes from the answer.
- A Markdown code fence around the answer goes when the source text has none.
- With `format=html` the language detection reads the visible text.

## HTML texts

From v0.3.0 LTBridge translates all texts of an HTML document that a person reads
and changes no markup. This applies to `format=html` texts that hold a tag, with
`--split` on (the default).

**Settings.** Two switches control the added texts:

| Switch | Variable | Default | What it translates |
|---|---|---|---|
| `--html-texts` / `--no-html-texts` | `LTBRIDGE_HTML_TEXTS` | on | The text attributes of copied tags |
| `--html-script-texts` / `--no-html-script-texts` | `LTBRIDGE_HTML_SCRIPT_TEXTS` | off | The strings of JavaScript and JSON-LD scripts (only with `--html-texts` on too) |

Each variable is on for `1`, `true`, `on` or `yes` and off for `0`, `false`, `off`
or `no` (any case, spaces around the value ignored). Unset or empty gives the
default. Any other value reads as **off** and logs one `WARNING` that names the
variable. With `LTBRIDGE_HTML_TEXTS` off, no optional request is sent: the text
attributes and the scripts of copied tags are copied as in v0.2.1. Off is not the
behaviour of v0.2.1 in each other part: the proofs of protected attributes and of
scripts (below) are checks, have no switch and run in each case with `--split` on,
and with script texts off a script body of a short HTML answer is the source body.

**What is translated in addition.** When LTBridge cuts an HTML text (a long text,
or the repair of a short text whose whole answer failed), it copies some tags
without sending them to the engine. For these copied tags:

- **Text attributes** with a quoted value that holds a letter: `title`, `alt`,
  `placeholder`, `label`, `summary`, `abbr`, `aria-label`, `aria-description`,
  `aria-placeholder`, `aria-roledescription`, `aria-valuetext` on any element
  (but not `title` on `<style>` and `<link>`); `value` on `<input>` with `type`
  `button`, `submit` or `reset` and no `name`; `content` on `<meta>` whose `name`
  or `property` is `description`, `keywords`, `og:title`, `og:description`,
  `og:site_name`, `twitter:title` or `twitter:description`. LTBridge decodes each
  value as a browser does and sends it as plain text. A request holds up to 20
  values (2,000 characters). One value goes alone; two or more values go as
  numbered lines (`[1] text`). Equal values are sent one time. In the answer,
  LTBridge escapes `&`, `<`, `>` and the quote of the attribute, so an answer
  cannot hold markup or end the attribute.
- **Scripts** (only with `--html-script-texts`): JavaScript (no `type`, an empty
  `type`, `module`, or a JavaScript MIME type such as `text/javascript`) and JSON-LD
  (`application/ld+json`). LTBridge sends the content of a script without its edge
  whitespace, and only when the script holds a string that it can take (below).
  The answer limit of a script is 1.5 times its size. LTBridge takes from the
  answer only the strings that it can prove.

**What is never sent.**

- A script of each other type: `application/json` (page data that the page code
  reads), templates, import maps and other data blocks.
- An attribute value with a template mark or code character (`{`, `}`, `<`, `>`,
  `\`, a backtick, `[[`, `]]`, `%` or `$` before a letter, a digit or `{`), an
  address (`://`), a tab or another control character. (A value with a line break
  is sent, alone in its request.)
- The `value` of a submit, button or reset `<input>` that has a `name`: the browser
  sends it to the server as form data.
- The `title` of `<style>` and `<link>`: it names a style sheet set.
- A text that holds `</think>`.

**When the optional phase runs.** These pieces are *optional pieces*. The
optional phase starts after all visible text, and only when no visible part was
filled and the join of the visible text passes. It ends after 60 s at most, and
it uses only the calls and the time that are left (`--split-max-calls`,
`--split-deadline-s`). An optional piece keeps its source text when its call
fails, when it gets no call, when the phase ends, or when its answer fails a
rule. An answer of numbered lines must keep each number, in order, and must not
give the same text to two values; else every value of that request keeps its
source text. An optional piece gets no repair and no `fallback` mark, and it is
not counted in `untranslatedChars`. An error in the optional phase keeps the
source text of the piece and logs one `WARNING` for each failed piece; it never
fails the request. If the join check fails after the optional pieces are put in,
LTBridge puts their source text back and checks again. The requests for visible
text are the requests of v0.2.1, byte for byte and in the same order, until an
answer fails a check that v0.2.1 did not have (the proof of protected attributes
or of scripts); after that, more requests follow (the repair). The optional
requests come last.

**What is never changed.**

- **Protected attributes.** Each attribute that is not a text attribute and not
  `lang`, `xml:lang` or `dir` is protected (`href`, `src`, `class`, `id`, `data-*`,
  also `data-title` and `data-tooltip`, ...). For every HTML answer that holds tags,
  LTBridge compares the start tags one by one (also `<script>` and `<style>`): the
  tag name, its protected attributes with their decoded values, and the names of
  its text attributes that have a value must be those of a start tag of the
  source, with counts, in any order of the tags. A difference fails the `tags`
  check and starts the usual repair. If the repair cannot complete, the response
  gets the `incomplete` mark: an answer with a changed address or class is never
  returned as complete.
- **The code of a script.** The *frame* of a script is its text with the content
  of every string and comment taken out. If the frame of the answer is not the
  frame of the source, byte for byte, the result is the source script. A script
  that LTBridge cannot read for sure (a `/` after `)`, `}`, `++` or `--`, a `<!--`
  or a `-->`) keeps its source. Else the result takes the string of the answer only
  when the source string is sentence-like (two or more words of letters with a
  space, none of `= { } < > / \ _ [ ] | & + * # @ ;`, and it starts with an
  upper-case letter or ends with `.`, `!`, `?` or `…`), the page code does not read
  it (a key, a bracket key, a compared value, a `case` label, the first argument
  of a lookup call, a value of a listed property), and the answer string has no
  `<`, `>` or control character, a backslash only before its own quote, two
  letters or more, and one fifth of the source text or more. A template string
  with `${...}` and every comment keep their source text. In JSON-LD, only the
  direct value of a key such as `name`, `description` or `headline` can be taken,
  and the result must parse.
- **Scripts of a short HTML answer.** LTBridge pairs each script of the answer
  with a script of the source by its start tag, then by its body, then by its
  frame when only one script on each side has that frame. Each script gets its
  source body (with `--html-script-texts`: the proven
  strings of the answer). When the scripts do not pair, the answer fails the
  `tags` check and the usual repair starts.
- `<style>` content and comments stay copied. A `format=html` text with scripts
  and no tag is sent whole as in v0.2.1, and its scripts are not proven. With
  `--no-split` no proof runs.

**Counters.** Five Prometheus counters, also in the request log line
(`attr=kept/texts script=kept/texts kept_chars=`):

| Metric | Counts |
|---|---|
| `ltbridge_translate_attr_texts_total` | Unique text-attribute values of copied tags that qualify for a call |
| `ltbridge_translate_attr_kept_total` | Of these, values kept as source text |
| `ltbridge_translate_script_texts_total` | Scripts that qualify for a call |
| `ltbridge_translate_script_kept_total` | Of these, scripts kept as source text |
| `ltbridge_translate_optional_kept_chars_total` | Characters of the kept attribute values and scripts |

**Known limits.**

- A source that a browser and LTBridge read in two ways (an unfinished tag, a
  stray `<`, CDATA in HTML) can get changed bytes in a text attribute.
- When two sentence strings change places inside one script, LTBridge does not
  see it.
- Page code can read a script string in a way that the rules do not know. Such a
  string can change, so script texts are opt-in.
- An organization name under the JSON-LD key `name` can be translated.
- When the engine does not keep the line numbers, batched attribute texts stay in
  the source language (`ltbridge_translate_attr_kept_total` counts them).
- With `--html-script-texts` off (the default), every script string stays in the
  source language, also on short HTML. In v0.2.1 a short HTML answer could carry
  the script strings of the engine, with no proof.
- A text that a script builds from parts (`'You have ' + n + ' items'`) is
  translated part by part; the word order of the target language can be wrong.
- A one-word string in a script (`'Remove'`, `'OK'`) is not translated: LTBridge
  cannot tell it from an event name or a class name. On short HTML the engine
  could translate such a string in v0.2.1, with no proof; from v0.3.0 it stays in
  the source language. A message in lower case without an end mark also stays in
  the source language, and a source language with no spaces between words
  (Chinese, Japanese) gets no script strings translated.
- When the proof of protected attributes fails for a piece that passes in v0.2.1,
  the piece is translated again in smaller parts, with less context.
- A short attribute text (`Next`, `Home`) is translated with no context.
- Text attributes inside a piece that the engine gets with its tags depend on the
  engine.
- A text that the engine moves into an attribute or a comment and that keeps all
  counts is not seen (a known limit of the guard).
- Scripts with the same start tag pair only on a proof: code that only one script
  on each side has, the one script that is left, or the same set of bodies on the
  two sides. When the engine changed scripts that no proof tells apart (also when
  the translation of one script is equal to the body of another), the answer fails
  the `tags` check; the text is then cut, which costs more engine calls.
- Texts of the same attribute that change places between two equal tags, or
  between two numbered lines of one request, are not seen.
- With `--html-script-texts` on, these strings can still change: a method name in
  quotes, the second argument of a tracking call, a format string with `%s` or
  `:name`, a key of a translation lookup, a font name, path data, a date format.

## Request statistics

From v0.4.0 a client can ask for the numbers of its `/translate` request. The client sends
the request header `X-Translate-Stats: 1`. Only the exact value `1` asks; each other value,
and no header, means "no". The JSON body does not change. A request that does not ask gets
the response of v0.3.0, byte for byte.

The numbers come as response headers on a `200` response (protocol version 1; the full text
is [docs/stats-headers.md](docs/stats-headers.md)):

| Header | Value |
|---|---|
| `X-Translate-Stats` | `1` (protocol version), in each statistics response |
| `X-Translate-Time-Ms` | whole milliseconds from the start of the `/translate` handler to the response |
| `X-Translate-Model` | the model name (characters outside `A-Z a-z 0-9 . _ : / @ + -` become `_`) |
| `X-Translate-Calls` | translation calls to the engine (`0` when source and target are equal) |
| `X-Translate-Units` | pieces that the text was cut into, plus the halves of each piece that the count rule cut again (`0` = not cut); split on only |
| `X-Translate-Repairs` | pieces that failed a check and were cut again; split on only |
| `X-Translate-Tokens-In` | sum of the prompt tokens that the engine counted |
| `X-Translate-Tokens-Out` | sum of the output tokens that the engine counted |

An absent header means "not known" or "does not apply", never zero. A run that failed after
the 1 s grace gives the fallback body of today with `X-Translate-Stats` and
`X-Translate-Time-Ms` only. A failure inside the 1 s grace gives the error of today, with no
statistics header.

Response headers go out before the body. Thus an asked request gets one complete response:
LTBridge waits up to **360 seconds** for the result, with no heartbeat in that time. Set the
read timeout of the client above 360 seconds. After 360 seconds LTBridge starts the heartbeat
stream of today, and that response has no statistics header.

If the client closes the connection during the wait, LTBridge cancels the engine calls and
the handler raises `asyncio.CancelledError`. When LTBridge runs alone under Granian, each
such closed connection writes one `ERROR` line with a traceback in the server log. An
embedder that wraps the handler can record the case itself.

The switch is `--stats-headers` / `--no-stats-headers` (`LTBRIDGE_STATS_HEADERS`, default on).
With the switch off, LTBridge ignores the request header.

### Cost headers

From v0.6.0 a statistics response also has the cost headers (cost protocol 1; the full text is
[docs/cost-headers.md](docs/cost-headers.md)). The request header is the same
`X-Translate-Stats: 1`, and the headers of protocol 1 do not change.

| Header | Value |
|---|---|
| `X-Translate-Cost-Protocol` | `1`, in each statistics response |
| `X-Translate-Tokens-In-Cached` | prompt tokens that the engine took from its cache |
| `X-Translate-Tokens-Reasoning` | output tokens that the model used to think |
| `X-Translate-Cost` | the estimated cost in whole nano-units (10^-9) of the currency |
| `X-Translate-Cost-Currency` | the currency of the price, 3 capital letters |
| `X-Translate-Cost-Source` | `config` (the `--prices` table) or `engine` (the engine's model list) |
| `X-Translate-Cost-Date` | the date of a configured price, only with `config` |

The cost is an estimate from the token counts and a price, not a bill. With no price, or with a
count that is not known, the cost group is absent. A request with no engine call gets
`X-Translate-Cost: 0` alone. LTBridge never converts a currency.

The price comes from `--prices` (`LTBRIDGE_PRICES`): a JSON table, or `@` and a file path. Each
row has the model id, the currency, the date, the three rates per 1,000,000 tokens as decimal
strings, and optional time bands in UTC:

```json
{"models": [{"id": "deepseek-flash", "currency": "USD", "effective": "2026-09-10",
             "input": "0.15", "cachedInput": "0.003", "output": "0.60"}]}
```

A table that is not valid gives no price of either source, and one `WARNING` names the setting
and the place of the error, not the value. With no configured price for the model id, LTBridge
uses the `pricing` object of that model's row in the engine's `GET /v1/models` (vLLM), read
again after 60 s. `GET /bridge/info` shows the price in its `price` field
([docs/bridge-api.md](docs/bridge-api.md)). The page shows the sum of its pieces as the Cost
figure, marked as an estimate.

## Long texts for the page

A client can cut a long text itself and send the pieces one by one. `POST /translate_plan`
takes the fields of `/translate` and answers with the pieces (offset, length, send or
copy) that fit into one `/translate` request. A piece is then sent with `"piece": true`,
so the server does not treat it as a whole text. `GET /bridge/info` gives the
limits, the features and the active model. `--char-limit` counts UTF-8 bytes, not
characters, and `--plan-char-limit` is the same limit for the plan route. The plan route
and `piece` need the split to be on; `GET /bridge/info` answers also with the split off.
The full description is in [docs/bridge-api.md](docs/bridge-api.md).

## Web page

The page at `/` is a React app. Its source is in `frontend/web/`. It needs Node 24 or later
and pnpm 12.28.0. Without an installed pnpm, write `npx --yes pnpm@12.28.0 <command>` in
place of `pnpm <command>`. Run these commands in that folder:

- `pnpm install --frozen-lockfile`: installs the exact versions of the lock file.
- `pnpm dev`: the page with live reload. API calls go to the server in `LTB_DEV_SERVER`
  (default `http://127.0.0.1:5050`).
- `pnpm test`: the unit tests.
- `pnpm lint`: the lint and type checks.
- `pnpm build`: writes the page to `frontend/src/ltbridge_frontend/static/`.
- `pnpm e2e`: the browser tests against a fake server, in four looks (desktop and phone, light
  and dark). Each run first builds the present source into `.e2e-dist/`. The time
  measurements run last, after the four looks. To run them alone:
  `pnpm exec playwright test --project desktop-light-perf --no-deps`.
- `pnpm e2e:real`: the browser tests against a real LTBridge with a stub engine behind it.
  Set `LTB_REAL_URL` first, or the run stops with an error. `playwright.real.config.ts` tells
  how to start the two servers.

The built files are committed, so the Python package needs no Node to install or run.
After a change in `frontend/web/`, run `pnpm build` and commit the result. No Python test
checks that the committed `static/` is the build of the present source: the release task
compares it with a build in a container.

## CLI Options

| Flag | Default | Description |
|---|---|---|
| `--llm-url` | *(required)* | OpenAI-compatible API base URL |
| `--llm-model` | *(auto)* | Model name (auto-resolved from `/v1/models` if empty) |
| `--llm-api-key` | `` | API key for the LLM server |
| `--host` | `0.0.0.0` | Bind host |
| `--port`, `-p` | `5050` | Bind port |
| `--char-limit` | `5000` | Largest text in UTF-8 bytes (not characters) that `POST /translate` accepts |
| `--api-key` | `` | Optional API key to protect this server |
| `--llm-max-tokens` | `0` | Maximum output tokens per LLM request (`0` = no limit, field omitted) |
| `--llm-chars-per-token` | `0.0` | Dynamic token-budget cap (opt-in): characters-per-token divisor. Active only when this, `--llm-max-tokens`, and `--llm-max-tokens-mult` are all `> 0` |
| `--llm-max-tokens-mult` | `0.0` | Dynamic token-budget cap (opt-in): output safety multiple |
| `--llm-max-tokens-floor` | `64` | Dynamic cap: minimum output tokens for tiny inputs (ceiling still wins over floor) |
| `--llm-timeout` | `120` | HTTP timeout in seconds for LLM API requests (`0` = no timeout) |
| `--llm-reasoning-effort` | `` | Send OpenAI's `reasoning_effort` verbatim (`none`, `minimal`, `low`, `medium`, `high`). `none` disables thinking on LM Studio and recent vLLM. Empty = field omitted (Rust byte-parity); servers that reject the field (older vLLM, non-reasoning OpenAI models) keep working |
| `--mark-fallback` | off | When the LLM call fails after the 1 s grace period (the chunked `200` is already sent, so the body echoes the original text), add `"fallback": "llm_timeout"` or `"llm_error"` to that body. Off = byte-identical to the Rust reference. Also on with `LTBRIDGE_MARK_FALLBACK=1`; an embedder sets `Config(mark_fallback=True)`. Every such fallback logs one `WARNING` on `ltbridge.server.streaming` either way (reason, error class, elapsed seconds, character count, language codes; never the text) |
| `--split` / `--no-split` | on | Check every answer, cut long texts into parallel pieces sized from the engine's limit, repair failed parts, mark what could not be translated (`fallback`, `untranslatedChars`). Off = one call, no checks, no extra keys, as v0.1.6; off is not a rollback, it removes the protection. Also `LTBRIDGE_SPLIT`, read fail-safe: off only for `0`, `false`, `off` or `no` (any case, surrounding spaces ignored); unset, empty or any other value is on, and an unrecognised value logs one `WARNING` naming the variable. |
| `--split-max-tokens` | `0` | Upper bound for the per-request token budget (prompt plus answer); 0 = the engine's `max_model_len` alone. Also `LTBRIDGE_SPLIT_MAX_TOKENS`. |
| `--split-expansion` | `3.5` | Answer tokens reserved per prompt token when sizing pieces and output limits. Also `LTBRIDGE_SPLIT_EXPANSION`. |
| `--split-parallel` | `4` | Engine calls of one request at a time; 1 = one after another. Also `LTBRIDGE_SPLIT_PARALLEL`. |
| `--split-max-calls` | `64` | Engine translate calls one request may make (helper calls not counted). Also `LTBRIDGE_SPLIT_MAX_CALLS`. |
| `--split-deadline-s` | `300` | Wall-time limit per request once more than one call is needed; unfinished parts are filled with source text and marked; 0 = no limit in LTBridge. Also `LTBRIDGE_SPLIT_DEADLINE_S`. |
| `--html-texts` / `--no-html-texts` | on | On HTML that is cut (a long text, or the repair of a failed short answer), also translate the text attributes of copied tags (`alt`, `title`, `placeholder`, ...), after all visible text, only when no visible part was filled, for at most 60 s. A piece that fails keeps its source text and gets no `fallback` mark; it is counted in the log line (`attr=`, `script=`, `kept_chars=`) and in the `ltbridge_translate_attr_*`, `ltbridge_translate_script_*` and `ltbridge_translate_optional_kept_chars` metrics. Off = these are copied as in v0.2.1. Also `LTBRIDGE_HTML_TEXTS`: on for `1`/`true`/`on`/`yes`, off for `0`/`false`/`off`/`no`, unset or empty is the default, any other value is off with one `WARNING`. See [HTML texts](#html-texts). |
| `--html-script-texts` / `--no-html-script-texts` | off | With `--html-texts`, also translate the proven sentence-like strings of JavaScript and JSON-LD scripts. Off = each script keeps its source body. Also `LTBRIDGE_HTML_SCRIPT_TEXTS`, read like `LTBRIDGE_HTML_TEXTS`. |
| `--copy-source-style` / `--no-copy-source-style` | off | Copy the last punctuation mark and the case of the source text to the answer, as the Rust reference does. Off = the answer as the engine wrote it, without its outer white space. Also `LTBRIDGE_COPY_SOURCE_STYLE`, read like `LTBRIDGE_HTML_TEXTS`. See [Style of the source text](#style-of-the-source-text). |
| `--stats-headers` / `--no-stats-headers` | on | A client that sends `X-Translate-Stats: 1` gets the numbers of its request as response headers (`docs/stats-headers.md`). Also `LTBRIDGE_STATS_HEADERS`, read fail-safe: off only for `0`/`false`/`off`/`no`, anything else is on. |
| `--prices` | empty | The price table for the cost headers: JSON, or `@` and a file path (`docs/cost-headers.md`). Empty = no configured price. Also `LTBRIDGE_PRICES`. |
| `--plan-char-limit` | `5000000` | Largest text in UTF-8 bytes that `POST /translate_plan` accepts; 0 = no limit. `/translate` keeps `--char-limit`. Also `LTBRIDGE_PLAN_CHAR_LIMIT`. |
| `--workers` | `1` | Granian worker processes. **Warning:** `N>1` currently breaks `/metrics` — each worker is a separate process with its own metrics registry, so scraped counters are not aggregated and are not monotonically increasing. Leave at `1` for any deployment that scrapes `/metrics`; raise it only for a concurrency benchmark |
| `--verbose`, `-v` | off | Verbose logging |

## Project Structure

```
LTBridge/
├── backend/                  # Python package: ltbridge
│   └── src/ltbridge/
│       ├── core/              # transport-free, importable without Litestar
│       │   ├── prompt.py        # Translation prompt builder
│       │   ├── languages.py     # Language registry + whatlang-parity detection
│       │   ├── whatlang.py      # Pure-Python port of the whatlang 0.18 detector
│       │   ├── _whatlang_data.py  # GENERATED detection tables (see scripts/)
│       │   ├── token_budget.py  # Dynamic max_tokens budget calculation
│       │   ├── formatting.py    # The last step of an answer: strip, or the style of the source
│       │   └── errors.py        # LlmError taxonomy
│       ├── pipeline/          # loss-proof translation
│       │   ├── cut.py           # The first cut of a text, shared by the runner and the plan
│       │   └── plan.py          # The plan of a long text (POST /translate_plan)
│       ├── server/            # transport layer
│       │   ├── app.py           # Litestar application (create_app/app_factory)
│       │   ├── boundary.py      # Exported request boundary (static/404/405, exact-path gate)
│       │   ├── banner.py        # Startup ASCII banner + build/runtime/token-budget info
│       │   ├── plan_queue.py    # The queue of /translate_plan: one plan at a time, a limit
│       │   ├── routes.py        # Route handlers (create_router)
│       │   └── streaming.py     # Grace-race + heartbeat streaming
│       ├── config.py          # Config dataclass (CLI args <-> env <-> Config)
│       ├── llm_client.py      # OpenAI-compatible HTTP client
│       └── __main__.py        # CLI entry point + Granian server startup
├── frontend/                  # Static web UI (own uv workspace package)
│   ├── web/                   # Source of the page (React, Vite; see "Web page")
│   └── src/ltbridge_frontend/
│       ├── static/            # The built page (committed, written by `pnpm build`)
│       │   ├── index.html
│       │   ├── favicon.ico
│       │   └── ui/            # Hashed .js, .css and .woff2 files
│       └── licenses/          # Licences of the two fonts
├── tests/
│   ├── unit/                   # Fast, no external process
│   ├── differential/            # Launches Rust oracle + Python server side by side
│   ├── live/                    # Needs a real vLLM container; `-m live`
│   └── fixtures/                # Recorded whatlang oracle outputs (detection sweep)
├── bench/                     # B1 (gated mock) + B2 (real vLLM) + sweep/real-bench extras
│   ├── bench_overhead.py    # B1 gated mock-upstream bench + B2 real-vLLM sanity bench
│   ├── real_bench.py        # Time-boxed ABAB real-vLLM throughput/latency bench
│   ├── sweep.py             # Wide-concurrency (up to C=64) mock characterization sweep
│   ├── texts.py             # Shared salted test corpus for the bench modules
│   └── REPORT.md            # Committed benchmark methodology + results
├── scripts/
│   ├── build_rust_ref.py       # Builds the Rust reference binary (WSL worktree)
│   ├── dump_rust_responses.py  # Manual debug: fires error cases at a running Rust server
│   ├── gen_whatlang_data.py    # Regenerates core/_whatlang_data.py from the crate
│   ├── sweep_detection_parity.py  # Zero-divergence gate for the detection port
│   ├── run_suite.py            # One-command suite runner (WSL-aware)
│   ├── release_version.py      # Proposes, sets and checks the release version
│   ├── changelog.py            # Writes one CHANGELOG.md section for each release
│   ├── release_files.py        # Checks the wheels and writes SHA256SUMS
│   ├── smoke_wheels.py         # Installs the wheels in a clean environment and runs them
│   ├── publish_release.py      # Makes the draft, checks its files, publishes it
│   └── build_page.py           # Builds the page in a pinned container (pnpm build:release)
└── docs/                      # Design specs and plans (local-only, gitignored)
```

## Development

**WSL is the supported development workflow.** The shipped server is pure Python — no
compiled extensions, no Rust. What still needs a native Rust toolchain is the
*differential test suite*, which proves byte-parity by running a compiled **Rust
reference binary** (the upstream [LTEngine](https://github.com/afanasjev82/LTEngine)
`development` branch, built locally into the gitignored `.rust-ref/`) side by side with
this Python server. On this project's dev environment the native Windows Rust/MSVC
toolchain is broken, so do all dependency installation, building, testing, and running
under **WSL (Ubuntu-20.04)**; Windows is edit-only (browsing/editing source, docs). Every
command below must be run from the **repo root** — the root `pyproject.toml`'s
`[tool.pytest.ini_options]`/`[tool.mypy]` paths are resolved relative to the current
working directory.

```bash
# Install dependencies
uv sync

# Build/refresh the Rust reference oracle in .rust-ref/ (idempotent; safe to re-run —
# run_suite.py below calls this automatically the first time it's needed)
uv run python scripts/build_rust_ref.py

# Run the full non-live differential + unit suite. One command works from EITHER side:
# on Windows it re-execs itself inside `wsl -d Ubuntu-20.04` automatically; under WSL/
# Linux it runs directly. Ensures the Rust oracle exists first, then fails loudly if the
# suite reports ANY skipped tests (a skip there means the oracle was missing/broken, not
# a clean pass).
uv run python scripts/run_suite.py

# Equivalent, once synced and the oracle is built:
uv run pytest tests

# Live sanity tests against a real vLLM container, excluded from
# the default run. Override the URL with LTBRIDGE_BENCH_LLM_URL when localhost:8000 isn't
# reachable from inside WSL on this host.
uv run --project backend pytest tests/live -m live -v

# B1 — wrapper-overhead benchmark against the Rust reference on a zero-delay mock
# upstream (no LLM needed). --runs sets the number of C=32 repeats used for the
# median-RPS gate; the amended gate requires >= 5 (enforced by the script).
uv run --project backend python bench/bench_overhead.py --runs 5

# B2 — end-to-end sanity benchmark against a real vLLM upstream (default
# http://localhost:8000, or --b2 URL for an explicit one; informational, not gated).
uv run --project backend python bench/bench_overhead.py --b2
uv run --project backend python bench/bench_overhead.py --b2 http://localhost:8000

# Extended mock-upstream concurrency sweep (C up to 64) — characterization only, does
# NOT touch bench_overhead.py's gate. One bounded, foreground call per concurrency:
uv run --project backend python -m bench.sweep --concurrencies 16 --results bench/_sweep.json
uv run --project backend python -m bench.sweep --report --results bench/_sweep.json --out bench/_sweep_out.md

# Real-vLLM ABAB throughput/latency bench (informational, not gated). One bounded,
# foreground call per (round, C) cell pair against $LTBRIDGE_BENCH_LLM_URL (default
# http://localhost:8000):
uv run --project backend python -m bench.real_bench --round 1 --c 1 --warmup --results bench/_real_bench.json
uv run --project backend python -m bench.real_bench --assemble --results bench/_real_bench.json --out bench/_real_bench_out.md

# Lint / type-check (must both be clean before merge)
uv run ruff check .
uv run mypy backend
```

### Language detection

Offline language detection is a **pure-Python port** of the Rust
[`whatlang`](https://crates.io/crates/whatlang) 0.18.0 crate, living in
`backend/src/ltbridge/core/whatlang.py`. It replaced a vendored PyO3/maturin binding, so
the repo now contains no Rust and `uv sync` needs no compiler.

All of its tables — trigram profiles, per-script Unicode ranges, alphabets, `Lang`
metadata, script→language mappings — are **generated**, never hand-transcribed:

```bash
# Regenerate backend/src/ltbridge/core/_whatlang_data.py from the crate source
# (auto-locates ~/.cargo/registry/src/*/whatlang-0.18.0; needs rustc only to snapshot
#  the Rust std case tables, and writes no Rust into this repo)
uv run python scripts/gen_whatlang_data.py

# Re-run the zero-divergence gate against the recorded oracle outputs
uv run python scripts/sweep_detection_parity.py

# Re-prove against the real crate and re-record the fixture. Only needed after a
# crate bump, and it requires temporarily reinstating the whatlang-py PyO3 binding
# as a uv workspace member (deleted in favour of the port).
uv run python scripts/sweep_detection_parity.py --oracle binding --dump
```

The generated module's header records the crate version, the rustc version and a
SHA-256 of every parsed crate file. Parity is guarded from two directions: the
differential suite fires `/detect` at the live Rust oracle, and
`tests/unit/test_detection_sweep.py` replays 16 369 recorded oracle outputs
(`tests/fixtures/detection_sweep.json.gz`) covering every script, all 49 profiled
languages, degenerate inputs and single characters across the range tables.

Two deliberate fidelity choices are documented in the module: sorting uses Python's
stable `sorted` (exact, because Rust's `sort_unstable` is stable at the slice lengths
involved), and lowercasing uses a snapshot of the **Rust** standard library's case
tables rather than `str.lower()` — rustc 1.96 ships Unicode 16.0 against CPython 3.12's
15.0, and pinning stops a future CPython Unicode bump from moving detection.

## Releases

- A person starts `/release` (Claude Code command, `.claude/commands/release.md`) on `master`. It runs the tests,
  proposes a version, asks for a yes, makes the release commit and the tag `vX.Y.Z`, and pushes `master`
  and then the tag after CI is green for that commit.
- The tag `vX.Y.Z` starts the workflow `release.yml`. It has four jobs. `verify` runs the tests and
  the checks. `page-browser` runs the browser tests of the page (Playwright and Chromium) against a
  fake server. `build` builds the two wheels, checks them, installs them in a clean environment and
  writes `SHA256SUMS`. `publish` makes a draft release, checks its files and publishes it.
- `publish` waits for an approval in the GitHub environment `release`. Only the owner approves it.
- Each release has two wheels (`ltbridge` and `ltbridge-frontend`) and `SHA256SUMS`.
  Check the files with `sha256sum -c SHA256SUMS`.
- Both packages have the same version from 0.5.0 on.
- An install from a git tag works as before, because the built page is in git.
- The comparison with the Rust program runs on the development machine only. CI runs the unit tests.
- A tag `rehearsal-vX.Y.Z` runs the same workflow and waits for the same approval, but it stops with a
  complete draft and never publishes.
- To change the pinned Node image: change the tag and the digest in `frontend/web/release.Dockerfile` and
  `node-version` in `.github/workflows/checks.yml`, run `pnpm build:release`, and commit all of it together.
  The comment in `release.Dockerfile` shows how to read the digest.
- To update an action: take a version that is at least 7 days old. Read the commit with
  `gh api repos/<owner>/<action>/commits/<tag> --jq .sha`. Change the SHA and the version comment together.

## Benchmarks

Results (methodology, environment, and raw numbers) are committed to
[`bench/REPORT.md`](bench/REPORT.md). Summary of the current gate:

- **B1 (wrapper overhead):** C=1 gated at `py_p50 <= rust_p50 + 3ms` — **PASS**. C=32
  gated on `median(py_rps) / median(rust_rps) >= 0.60` over >= 5 runs against an
  out-of-process mock upstream (re-anchored 2026-08-15 — the prior 0.70 bar was measured
  against an in-process mock that self-saturated and inflated the ratio to 0.84–0.91;
  the honest out-of-process ratio is ~0.66) — **PASS**. C=8 and C=32 p50/p95/p99 are
  printed as informational-only.
- **B2 (e2e sanity vs. real vLLM):** informational — latency parity within noise, model
  dominates end-to-end time. `bench/sweep.py` (wide mock-concurrency characterization)
  and `bench/real_bench.py` (time-boxed ABAB real-vLLM throughput) extend this further;
  both are characterization only, not gated.

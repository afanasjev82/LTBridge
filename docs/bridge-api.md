# Bridge API: plan, piece and info

This document is for the author of a client. It describes two paths and one request
field that LTBridge has in addition to the LibreTranslate API. They are not part of the
LibreTranslate API. A LibreTranslate client never uses them, and the answers of
`/translate`, `/detect`, `/languages` and `/frontend/settings` do not change for a client
that does not use them.

| Addition | What it is for |
|---|---|
| `GET /bridge/info` | The limits, the features and the active model, for the bundled page. |
| `POST /translate_plan` | The pieces into which a long text must be cut, so a client can send them one by one. |
| `"piece": true` in `POST /translate` | Says that the text is one piece of a longer text. |

The plan route and `piece` need the split (loss-proof translation) to be on. With
`--no-split` (`LTBRIDGE_SPLIT=0`) the plan route answers 501 and `piece` is ignored.
`/bridge/info` answers also with the split off, and says there that the two are off.

The Rust program has neither path: `/translate_plan` answers 405 there and `/bridge/info`
answers 404. These are decided differences and are pinned in
`tests/differential/test_bridge_paths.py`.

An application that mounts the LTBridge router gets the two paths with no step of its own:
`/translate_plan` does CPU work and `/tokenize` calls outside the admission and the cache of
that application, and `/bridge/info` gives the model name and the version without a key.

## GET /bridge/info

It needs no key. A page reads `keyRequired` here to know that it must ask for one.

```json
{
  "features": {"modelSelect": false, "piece": true, "plan": true},
  "keyRequired": false,
  "limits": {"parallel": 16, "planBytes": 5000000, "requestBytes": 131072},
  "model": {"id": "hy-mt3-7b", "maxModelLen": 8192},
  "price": {
    "source": "engine",
    "currency": "USD",
    "effective": null,
    "input": "0.15",
    "cachedInput": "0.003",
    "output": "0.6",
    "bands": [],
    "noBandDates": []
  },
  "version": "0.5.0"
}
```

| Field | Meaning |
|---|---|
| `features.plan`, `features.piece` | `true` when the split is on, `false` when it is off. |
| `features.modelSelect` | Always `false`. |
| `keyRequired` | `true` when the server has an API key. (`/frontend/settings` always says `false`, for parity with the Rust program, and stays so.) |
| `limits.parallel` | The `split_parallel` setting: how many calls the server makes at one time for one text. A page uses the same number for its piece requests at one time. Each piece request can make that many calls again, but only when the server must cut or repair the piece. |
| `limits.planBytes` | `--plan-char-limit`: the largest text, in UTF-8 bytes, that `/translate_plan` accepts. `0` = no limit. |
| `limits.requestBytes` | `--char-limit`: the largest text, in UTF-8 bytes, that `/translate` accepts. |
| `model.id` | The name of the model, as the server knows it. An empty string when it is not known yet. |
| `model.maxModelLen` | The context length that the engine reported, or `null` when the split is off or the engine did not report it. |
| `price` | The price of the model `model.id` (v0.6.0), or `null` when there is no price for that id or when the configured table (`--prices`) is not valid. The field is always present: a page can tell "no price" from an older server. The rules are in `docs/cost-headers.md`. |
| `price.source` | `config` (the `--prices` table) or `engine` (the `pricing` object of the model's row in the engine's `GET /v1/models`), as `X-Translate-Cost-Source`. A configured price wins over the engine's price for the same id. With the split off, only the configuration applies. |
| `price.currency` | The currency of the price, 3 capital letters. LTBridge never converts it. |
| `price.effective` | The configured date of the price (`YYYY-MM-DD`), or `null` for a price from the engine. |
| `price.input`, `price.cachedInput`, `price.output` | The base rates per 1,000,000 tokens, as decimal strings: a prompt token that the engine did not take from its cache, a cached prompt token, an output token. A configured price shows its strings as the configuration writes them. A price from the engine shows its rates per token multiplied by 1,000,000, with no exponent and no trailing zeros. |
| `price.bands` | The configured time bands (`days`, `startHour`, `endHour` in UTC, and their three rates), or `[]`. |
| `price.noBandDates` | The configured UTC dates on which no band applies, or `[]`. |
| `version` | The installed `ltbridge` version. |

The price is an estimate to show to a person, not for accounting. The cost of a request comes in
the response headers of `/translate` (`X-Translate-Cost` and its group, `docs/cost-headers.md`).
`GET /bridge/info` waits for the first read of the engine's model list as it does for
`maxModelLen`.

## POST /translate_plan

Request: the fields of `/translate` (`q`, `source`, `target`, `format`, `api_key`), in
the same three content types, with the same checks, in the same order and with the same
error texts. One difference: the length limit is `plan_char_limit` (`--plan-char-limit`,
`LTBRIDGE_PLAN_CHAR_LIMIT`, default 5,000,000 UTF-8 bytes, `0` = no limit; a negative
value is a bad value and gives the default with one warning). Other limits still apply
before it: the web server stops a body at 10,000,000 bytes with status 413. That body is
not in the `{"error": ...}` form, so use the status.

Answer, 200:

```json
{
  "bytes": 153890,
  "chars": 153202,
  "detectedLanguage": {"confidence": 99, "language": "en"},
  "keptAttributeTexts": 0,
  "keptScriptTexts": 0,
  "mode": "tokens",
  "offsetUnit": "utf16",
  "pieceChars": 6875,
  "pieces": [{"o": 0, "n": 6402, "t": true}, {"o": 6402, "n": 2, "t": false}],
  "requestBytes": 131072
}
```

| Field | Meaning |
|---|---|
| `chars` | The number of Unicode code points of `q`. |
| `bytes` | The length of `q` in UTF-8 bytes. |
| `requestBytes` | `--char-limit`. Each piece to send fits into it. |
| `pieceChars` | The target size of the first cut, in code points. It equals `chars` when the text is sent whole. |
| `detectedLanguage` | Only for `source: "auto"`. The detection reads at most the first 100,000 characters, so for a longer text it can differ from the one of `/translate`. For `html` it reads the visible text, not the markup (from v0.7.0), as `/translate` does. |
| `keptAttributeTexts`, `keptScriptTexts` | See "Known differences". |
| `mode` | How the piece size was chosen. See below. |
| `offsetUnit` | Always `utf16`. |
| `pieces` | The pieces. See below. |

The keys are in alphabetical order. A piece object has the keys `o`, `n`, `t` in this
order, and then `x` only when it is `true`.

### Pieces

- `pieces` covers `q` without a gap: each piece starts where the one before it ends.
- `o` is the offset and `n` is the length of the piece, both in UTF-16 code units,
  because JavaScript cuts a string with them. A character outside the Basic Multilingual
  Plane (an emoji, for example) counts as 2.
- `t: true`: send this piece to `/translate`. `t: false`: copy it as it is (whitespace,
  tags, scripts, styles, comments).
- `x: true`: the piece must be sent but is too long for `/translate` even after the
  server cut it again down to 200 characters (for example one HTML tag with a large
  embedded picture). Do not send it. Show it as "not translated, too long". An `x` piece
  has `t: true`.
- The server cuts a piece again, with half the target, only for the pieces that are too
  long, not for the whole text.
- The pieces of a plan and the first cut of one `/translate` request can differ: the
  smallest piece size of a plan is 200 characters, a text above 24,000 characters is sized
  from samples, and in the mode `fixed` one request sends the whole text. No text is lost:
  a piece can be above the limit of the engine, and then the server cuts it again inside the
  piece request (the header `X-Translate-Units` shows it).

### Modes

| `mode` | Meaning |
|---|---|
| `tokens` | The size comes from a token count of the engine. A text that fits by its bytes needs no count and also has this mode. |
| `bytes` | The engine did not count (a count call failed), so the pieces are smaller. |
| `fixed` | The engine limit is not known, or the budget is too small to cut. Each piece has about 2,000 characters, and a text of at most 2,000 stripped characters is one piece. |

For a text of up to 24,000 characters the server counts the whole text with one
`/tokenize` call. For a longer text it counts three samples of 8,000 characters (start,
middle, end) at the same time and uses the highest count per character.

### Errors

- The checks and the error texts of `/translate`, byte for byte (missing field, wrong
  type, unknown language code, bad `format`, text above the limit, wrong key). A test
  compares the two routes.
- A `q` with a lone surrogate (broken UTF-16) gives 400
  `{"error": "Invalid request: q is not well-formed Unicode"}`. `/translate` stays as it
  is.
- A `q` of only whitespace gives 400 "missing q parameter" here and on `/translate`, also
  with `piece`. Treat such a text as empty.
- 429 `{"error": "Too many plans are waiting. Try again later."}` with a `Retry-After`
  header (seconds), when eight plans wait already. Send the request again after that time.
- With the split off: 501 `{"error": "Not implemented"}`, as `/suggest` does.

### Time and memory

The plan is made in one worker thread, one plan at a time for each process, so a plan
does not delay `/translate` answers. Up to eight more plans wait. When a client closes the
connection, its waiting plan is not made. A plan that runs already goes on to its end.

The time and the memory of a plan depend on the shape of the text, not only on its size.
Measured on a desktop PC, with 2,000 characters for each piece:

| Text | Time | Memory of the process |
|---|---|---|
| 5 MB of prose | 1.5 s | 0.3 GB |
| 5 MB of lines with one letter each | 17 s | 1.0 GB |
| 5 MB of `a < b` in format `html` | 20 s | 1.0 GB |

Lower `--plan-char-limit` on a server with little memory or with clients that you do not
trust. The log line of a plan has counts and times only, never the text.

## The field `piece`

`"piece": true` in the JSON body of `POST /translate` says: "this text is one piece of a
longer text".

- Only the JSON value `true` counts. Any other value does not. The two form content
  types give strings, so a form cannot ask: `piece=true` in a form changes nothing.
- Without the field, or with the split off, `/translate` does exactly what it did
  before. The field is ignored like any other unknown field.
- Why it exists: a piece needs the rules of a part, not those of a whole text (the list
  below). With `--copy-source-style` (always on before v0.7.0) `/translate` also polishes
  each answer: the last punctuation mark and the case of the letters follow the source. For
  a piece that does damage (an HTML piece that ends with `&quot;` can come back with a
  broken `&quot.`).

With `piece: true` the server handles the text as the runner handles one unit of a cut
text:

- the check rules, the output cap, the repair, the one retry after an engine failure and
  the deadline of a unit, not those of a whole text;
- format `html` is always an HTML unit for a piece, with or without a tag in it. A piece
  that holds no tag also has the paragraph and line count checks, as one request of a
  text without a tag has them. So an answer that stops early is repaired or marked. The
  cost: when the engine joins the lines of a long text node, the server sends those lines
  again in smaller parts. With very many lines it can reach the call limit and mark the
  piece;
- the answer is never polished, also with `--copy-source-style`, on any path (result,
  identity, fallback echo);
- the check of a script in an `html` piece also runs: code in a script inside a sent
  piece is checked and kept;
- **one stricter check:** the answer to an `html` piece fails if it ends inside a tag or
  a comment that later text could still close. Without this rule, the end of one piece
  and the start of the next could join into a tag, and visible text would disappear with
  no mark. A stray `<` that later markup of the same answer closes (`<td</td>`) does not
  count, because it cannot join with the next piece. A source piece that itself ends so is
  repaired (text runs are escaped) or marked. If this check is the only reason for the
  mark, the answer is the source text, not the engine text. A piece that is marked can
  still end inside such an open `<`. Treat a marked piece as not translated.

The body form, the marks (`fallback`) and the statistics headers are those of
`/translate`. A cache in front of the server must use the whole request body as its key,
so that the answer to a piece is never given to a client that sent the same text without
the field.

The answer to a piece has no outer whitespace other than that of the text that was sent.
A sent piece of a plan has no outer whitespace (the plan copies it), so its answer has none.
A client that cuts a text itself keeps the outer whitespace of each piece and sends only the
text between.

An engine failure within the first second gives a 5xx status, as for each `/translate`
request. A later one gives a marked 200.

## How a client joins the pieces

1. Send `POST /translate_plan`.
2. For each piece with `t: true` and without `x`, cut `q` from `o` for `n` UTF-16 units,
   and send it to `/translate` with `"piece": true`. The calls can run at the same time,
   up to `limits.parallel`. Each piece request has the same `target` and `format` as the
   plan request. It also has the same `source`, except for `source: "auto"`: then use the
   detected code of the plan (`detectedLanguage.language`) for all pieces, so that they
   all use one language. Keep `auto` when the confidence is 0 or when the detected code
   equals `target` (with the same code for both, the server returns the text unchanged).
3. Copy each piece with `t: false` as it is.
4. Use each answer as it is. Keep the order of the plan, and join. When two sent pieces
   stand directly beside each other, a space can be missing between their answers: Chinese,
   Japanese or Thai sentences have no space between them, but their translation needs one
   (from v0.7.0 the server does this for the parts that it cuts itself). The rule is
   `space_between` in `backend/src/ltbridge/core/join.py`, and
   `tests/fixtures/join_space_examples.json` has examples for a test of your own code.
5. An answer with `fallback` is not complete. `translatedText` can hold source text, or a
   mix of translated and source text; `untranslatedChars` gives the number of source
   characters that count as not translated. Mark the piece as not translated, and for a
   retry send your own source piece again.
6. Show an `x` piece as not translated, too long.

## Known differences from one request

1. **Attributes of copied tags.** One `/translate` request also translates the text
   attributes (`title`, `alt`) of the tags that it copies, and, with a switch, the texts
   in scripts. In the plan way the copied parts are not sent, so these texts stay in the
   source language. The plan counts them with the function of the runner:
   `keptAttributeTexts` is the number of different attribute texts, and
   `keptScriptTexts` is the number of scripts with such texts. Each number is `0` when
   its switch is off, because then one request keeps them too. A piece request keeps the
   optional phase (attributes of tags that a repair copies inside the piece), so the
   counts can be a little too high. They do not depend on the number of sent pieces. A
   client shows them only when it sends pieces.
2. **Edges of the text.** The plan way keeps the outer whitespace of the source. One request
   removes it. With `--copy-source-style` one request also corrects the last punctuation
   mark and the case of the letters to follow the source. The plan way never does.
3. **Markup escapes in broken HTML.** When a source piece ends inside an open tag or
   comment, the repair escapes text (`<` becomes `&lt;`, for example). So for broken HTML
   the joined pieces can differ from `q` in such escapes, also where nothing was
   translated.

# Request statistics in response headers (protocol version 1)

This file states protocol version 1. LTBridge owns this text. Medusa's ADR-0056 links to it.
The code of the protocol is `backend/src/ltbridge/core/stats_headers.py`. Medusa has a twin of
the form check in `medusa/manager/worker_stats.py`. The two must change together.
The cost headers (`docs/cost-headers.md`) are a separate family. They do not change protocol 1.

## Request

A client sends `X-Translate-Stats: 1` to ask for the statistics of its request. Only the exact
value `1` asks. All other values, and no header, mean "no".

A client sends the request header one time. Two `X-Translate-Stats` lines in one request give a
result that is not defined.

## Response

The server sends the headers below only on a `200` response to `POST /translate`. It sends them
only when the request asked and the switch of the server permits it. The JSON body does not
change.

| Header | Value | Sent when |
|---|---|---|
| `X-Translate-Stats` | `1` (protocol version) | always in a statistics response |
| `X-Translate-Time-Ms` | whole milliseconds that the worker used for the request | always |
| `X-Translate-Model` | name of the model | an engine run gave the answer |
| `X-Translate-Calls` | number of translation calls to the engine (0 when source and target are equal) | not on a cache hit, not on a failed run |
| `X-Translate-Units` | number of pieces that the text was cut into (0 = not cut) | the split runner gave the answer |
| `X-Translate-Repairs` | number of pieces that failed a check and were cut again | the split runner gave the answer |
| `X-Translate-Tokens-In` | sum of the prompt tokens that the engine counted | see rule 2 |
| `X-Translate-Tokens-Out` | sum of the output tokens that the engine counted | see rule 2 |
| `X-Translate-Cache` | `hit`, `miss` or `bypass` | the worker has a response cache |

### Rules

1. A header that is absent means "not known" or "does not apply". It never means zero.
2. The token sums include each engine call that returned an answer. This includes an answer
   that the worker then refused (a failed check, a retry for length). The sums do not include
   a call that failed. If one of the answers has no prompt count or no output count, the two
   token headers are absent.
3. `X-Translate-Time-Ms` is the time of the component that answers. On an engine run it is the
   time of LTBridge from the start of its `/translate` handler to the moment it builds the
   response. On a cache hit it is the time of the worker's `Gate`.
4. A value is a decimal number of 1 to 9 digits, or one of the fixed words above. The model
   name uses only `A-Z a-z 0-9 . _ : / @ + -`, at most 96 characters. The sender replaces each
   other character with `_`.
5. A client reads header names without regard to case.
6. If `X-Translate-Stats` is absent, the response has no worker statistics. This is the case
   for a worker with an older version.

### Exact values

1. **Whole milliseconds.** Each sender uses `int(seconds * 1000)`. It never sends a negative
   number.
2. **A number above 999,999,999 is not sent.** The sender omits that header. It does not send a
   cut value, because rule 1 says that an absent header means "not known".
3. **`X-Translate-Units`** is the number of pieces that the worker sent to the engine after the
   first cut, plus the halves of each piece that the count rule cut again. It can be larger
   than the number of pieces in the final text. 0 means "not cut".
4. **Token headers** are sent only if at least one engine call returned an answer and each
   answer had the two counts. A run with no answer sends no token header.
5. **`X-Translate-Model`, `-Calls`, `-Units` and `-Repairs`** are sent for each run that
   returned a result. This includes a result with a fallback mark. `Model` is absent if the
   name is empty. `Calls` counts the calls that the worker started. This includes a call that
   failed.
6. **A run that raised** sends only `X-Translate-Stats` and `X-Translate-Time-Ms`.
7. **`X-Translate-Time-Ms`** in LTBridge starts at the first statement of the handler. It
   includes the time to read and parse the request body.
8. **The request header is sent one time.** Two `X-Translate-Stats` lines in one request give a
   result that is not defined.

Each `X-Translate-*` name is in a response at most one time.

## Headers added by a Medusa manager

A Medusa manager adds these headers to a statistics response. LTBridge does not send them.

| Header | Value |
|---|---|
| `X-Medusa-Time-Ms` | whole milliseconds from the start of Medusa's handler to its response |
| `X-Medusa-Queue-Ms` | whole milliseconds that the request waited for a free slot, as the sum of all waits (0 if none) |
| `X-Medusa-Attempts` | number of calls to workers that Medusa started for this request (1 = no failover) |
| `X-Medusa-Worker-PP-Tok-S` | prompt tokens per second of the worker that served, as a whole number (see "Speed") |
| `X-Medusa-Worker-TG-Tok-S` | generated tokens per second of the worker that served, as a whole number (see "Speed") |

Medusa checks each worker value alone against the forms of rule 4. It drops a value that does
not pass. It does not check rules between headers (for example "tokens as a pair").
`X-Medusa-Time-Ms` minus `X-Translate-Time-Ms` is the time for routing, queue, network and
failed attempts.

The two `X-Medusa-Worker-*-Tok-S` headers come from a Medusa manager later than version 1.49.0.
An older manager does not send them. A client must ignore a header name that it does not know.

## Speed

The protocol has no header for the speed of one request. A client computes it from the
headers of protocol 1.

**Speed of the completed request.** These values are approximate. They differ between workers
with different hardware and models.

```
request tok/s    = (X-Translate-Tokens-In + X-Translate-Tokens-Out) * 1000 / X-Translate-Time-Ms
generation tok/s =  X-Translate-Tokens-Out * 1000 / X-Translate-Time-Ms
```

1. Compute a speed only if the two token headers and `X-Translate-Time-Ms` are present and
   `X-Translate-Time-Ms` is above 0. If one is absent, the speed is not known.
2. Do not compute a speed if `X-Translate-Cache` is `hit`. A cache hit has no engine run and no
   token header.
3. `generation tok/s` is near the generation speed of the engine only if `X-Translate-Calls` is
   `1`. The time then includes the prompt processing, which is usually 1 to 3 percent of the
   time. If `X-Translate-Calls` is above 1, the calls can run in parallel and some answers can be
   refused. The value is then the token flow of the request, not the speed of the engine.
4. The protocol has no time to the first token. A client cannot compute a prompt-processing
   speed for one request.
5. Use `X-Translate-Time-Ms`, not `X-Medusa-Time-Ms`. The Medusa time includes queue, routing
   and failed attempts.

**Speed of the worker.** `X-Medusa-Worker-PP-Tok-S` and `X-Medusa-Worker-TG-Tok-S` are the last
rates that Medusa measured for the worker that served the request. They are the same values
that Medusa's dashboard shows.

1. Each value is the rate of the whole worker: the sum over all requests that the worker ran
   in the measured interval. It is not the speed of this request. A worker with 16 parallel
   requests shows a generation rate about 16 times that of one request.
2. Medusa measures the rates each few seconds. The value can be some seconds old.
3. The value is a decimal number of 1 to 9 digits (rule 4), rounded down. A header is absent
   when Medusa has no measured rate for that worker. `0` means that the worker processed no
   token in the measured interval.
4. Use these values to show how busy and how fast a worker is at this time. Do not use them to
   compare hardware, because they change with the load.

## The 360-second limit

A request that does not ask gets the response of today. After 1 second with no result, the
server starts a streamed response and sends spaces to keep the connection open.

A request that asks gets no streamed response in the first 360 seconds. The server waits up to 360 seconds for the
result, and then sends one complete response with the statistics headers. During this wait the
client gets no byte. The read timeout of the client must therefore be longer than 360 seconds.

A result that takes longer than 360 seconds gets the streamed response of today. That response
has no statistics header.

If the client closes the connection during the wait, the server cancels the work.

## The examples file

The file `tests/fixtures/stats_headers_examples.json` holds header pairs that must pass, pairs
that must fail, and full sets of headers. LTBridge and Medusa each hold a copy with the same
content. A test in each project pins the SHA-256 value of the file's content:

```
EXAMPLES_SHA256 = "dd51bcb4fae4e9fbc609a1c5f1c113a289f7216a176eb0d56b85fb03f5ee3e3d"
```

The value is the SHA-256 of `json.dumps(data, sort_keys=True, separators=(",", ":"),
ensure_ascii=True)` in ASCII. A change of the examples file changes this value in LTBridge and
in Medusa in the same release.

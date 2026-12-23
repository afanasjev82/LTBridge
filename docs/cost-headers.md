# Cost headers (cost protocol version 1)

This file states version 1 of the cost headers. LTBridge owns this text. The cost headers are a
family of response headers beside the statistics headers of protocol 1
(`docs/stats-headers.md`). Protocol 1 does not change: its names, its forms, its rules, its
examples file and its `EXAMPLES_SHA256` stay as they are.

The code of the family is `backend/src/ltbridge/core/cost_headers.py`. Medusa has a twin of the
form check in `medusa/manager/worker_cost.py`. The two must change together.

**The cost is an estimate to show to a person.** It is not for accounting. LTBridge computes it
from the token counts of the engine and from a price table that an operator or the engine
gives. The provider's bill can differ (see "The number is an estimate").

## Request

There is no new request header. A client sends `X-Translate-Stats: 1`, as in protocol 1. Only
the exact value `1` asks. The cost headers come with the statistics headers of protocol 1, or
they do not come.

## Response

The server sends the headers below only on a `200` response to `POST /translate`. It sends them
only when the request asked and the statistics switch of the server (`--stats-headers`,
`LTBRIDGE_STATS_HEADERS`) permits it. These are the conditions of protocol 1. There is no
separate switch. The JSON body does not change.

| Header | Value | Sent when |
|---|---|---|
| `X-Translate-Cost-Protocol` | `1` (version of this family) | always in a statistics response of a server that has this family |
| `X-Translate-Tokens-In-Cached` | sum of the prompt tokens that the engine took from its prefix cache | see rule 3 |
| `X-Translate-Tokens-Reasoning` | sum of the reasoning tokens that the engine counted | see rule 4 |
| `X-Translate-Cost` | estimated cost of the request, in whole nano-units of the currency | see rules 5 and 6 |
| `X-Translate-Cost-Currency` | code of the currency, 3 capital letters | with each cost that LTBridge computed from a price |
| `X-Translate-Cost-Source` | `config` or `engine`: where the price came from | with each cost that LTBridge computed from a price |
| `X-Translate-Cost-Date` | `YYYY-MM-DD`, the date of the price | with `X-Translate-Cost-Source: config` |

One nano-unit is 10^-9 of the currency unit. `X-Translate-Cost: 18010950` with
`X-Translate-Cost-Currency: USD` is 0.01801095 USD.

`X-Translate-Cost`, `-Cost-Currency`, `-Cost-Source` and `-Cost-Date` are the **cost group**.

### Rules

1. A header that is absent means "not known" or "does not apply". It never means zero. A `0`
   value means zero.
2. **The calls that count are the calls of protocol 1 rule 2.** These are the chat completion
   calls that returned an answer. This includes an answer that the worker then refused (a
   failed check, a retry for length). A call that failed is not in the sums and not in the
   cost. Helper calls (`/tokenize`, `GET /v1/models`) are not translation calls and do not
   count.
3. **`X-Translate-Tokens-In-Cached`** comes only with `X-Translate-Tokens-In`, and only when each
   answer had a known cached count. If one answer has no cached count, the header is absent.
   A missing detail field is "not known". It is never 0.
4. **`X-Translate-Tokens-Reasoning`** comes only with `X-Translate-Tokens-Out`, and only when each
   answer had a known reasoning count. Reasoning tokens are part of the output tokens. The
   header is information only. LTBridge does not price reasoning tokens apart.
5. **A cost from a price.** LTBridge sends `X-Translate-Cost` with `-Cost-Currency` and
   `-Cost-Source` when each counted call has a cost (see "The cost"). One call without a cost
   makes the whole cost group absent.
6. **A cost with no engine call.** A run can return a result with no chat completion call
   (`X-Translate-Calls: 0`, for example source and target are equal). The server then sends
   `X-Translate-Cost: 0` and no other header of the cost group. The worker's `Gate` does the
   same on a cache hit. A `X-Translate-Cost` without `X-Translate-Cost-Source` always has the
   value `0`. It means "no engine call, so no charge".
7. **The cost is absent** in each of these cases. Rule 7 applies only to a run with one or more
   engine calls. A run that returns a result with no engine call always follows rule 6, with or
   without a price. A run that raised follows exact value 7 (only the marker).
   - there is no price for the model id of the request (see "The price table").
   - one answer has no prompt count or no output count.
   - the price has a cached rate that is not equal to its input rate, and one answer has no
     cached count.
   - calls started, but no call returned an answer.
   - two counted calls have prices with different currencies or different sources (see "The
     engine's price").
   - the run raised, or the result came after the 360-second wait of protocol 1.
   - the rounded cost is above 999,999,999,999,999.
   - the configured price table is not valid (see "Configuration").
8. A client reads header names without regard to case.
9. If `X-Translate-Cost-Protocol` is absent, the response has no cost headers. This is the case
   for a worker with an older version.

### Exact values

Each form matches the whole value (`re.fullmatch` in Python). A value with a CR or an LF at the
end does not match.

1. **`X-Translate-Cost-Protocol`** is exactly `1`. The regex is `1`.
2. **The two token headers of this family** match `[0-9]{1,9}`, as the numbers of protocol 1. A sum above 999,999,999
   is not sent. A sum of cached tokens is never above `X-Translate-Tokens-In`. A sum of
   reasoning tokens is never above `X-Translate-Tokens-Out`.
3. **`X-Translate-Cost`** matches `[0-9]{1,15}`. It is a whole number of nano-units, never
   negative. 15 digits hold up to about 1,000,000 currency units. A JavaScript `Number` holds
   each such value exactly.
4. **`X-Translate-Cost-Currency`** matches `[A-Z]{3}`. It is the currency of the price as the
   price table writes it (for example `USD`, `CNY`, `EUR`). LTBridge never converts a currency.
5. **`X-Translate-Cost-Source`** is `config` or `engine`. No other word is valid.
6. **`X-Translate-Cost-Date`** matches `[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])`. It
   is the `effective` date of the configured price. A price from the engine has no date, so
   the header is absent with `X-Translate-Cost-Source: engine`.
7. **A run that raised** sends only `X-Translate-Cost-Protocol` from this family.
8. Each name of this family is in a response at most one time.

### The builder

`ltbridge.core.cost_headers` has this builder. Its name and its arguments are part of the
contract, because the worker's Gate imports it.

```python
def cost_headers(
    *,
    cost: int | None = None,
    currency: str | None = None,
    source: str | None = None,
    date: str | None = None,
    tokens_in_cached: int | None = None,
    tokens_reasoning: int | None = None,
) -> dict[str, str]: ...
```

- The result always has `X-Translate-Cost-Protocol: 1`. `cost_headers()` with no argument gives
  the headers of a run that raised (exact value 7).
- The builder omits a token count that is `None`, not an `int`, a `bool`, negative or above
  999,999,999. The caller gives a token count only when rules 3 and 4 permit it.
- `cost` is a whole number of nano-units. When `source` is `None`, the builder sends
  `X-Translate-Cost` only when `cost` is `0`, and it sends no other header of the cost group
  (rule 6). `cost_headers(cost=0)` gives the two hit headers of the Gate.
- When `source` is not `None`, the builder sends the cost group only when `cost`, `currency` and
  `source` each have a valid form. When one of these three values fails its form, the builder
  omits the whole cost group. With `source="config"` the date is required: a `date` that is
  `None` or of a bad form also makes the builder omit the whole cost group. With
  `source="engine"` the builder ignores `date` and sends no `X-Translate-Cost-Date`.

## The cost

### The formula

LTBridge computes a cost for each counted call, at the time of the call. Then it adds the costs
of the calls. It rounds one time, at the end.

For one call:

```
miss  = prompt_tokens - cached_tokens
cost  = cached_tokens * P_cached + miss * P_input + completion_tokens * P_output
```

- `P_input`, `P_cached` and `P_output` are the rates of the price that applies at the start of
  the call (see "Time bands"). Each rate is in nano-units per token. A rate of `r` per 1,000,000
  tokens is `r * 1000` nano-units per token. A rate of `r` per token is `r * 1,000,000,000`
  nano-units per token.
- `completion_tokens` includes the reasoning tokens. They have no rate of their own.
- When `P_cached` equals `P_input`, the cached count is not needed. The cost is then
  `prompt_tokens * P_input + completion_tokens * P_output`, and an unknown cached count does
  not make it absent.

**Exact decimals.** LTBridge reads each rate as an exact decimal from its decimal string. It
never uses binary floating point for a rate or a cost. In Python it uses `decimal.Decimal` with
a context precision of at least 60 digits. The products and the sum are then exact.

**Rounding.** LTBridge adds the exact costs of all counted calls of the request. Then it rounds
the sum one time to a whole number of nano-units, half up (`ROUND_HALF_UP`: 1.5 gives 2, 2.5
gives 3). It never rounds the cost of one call. A client that adds the costs of many responses
(for example the pieces of one text) adds the whole numbers of the headers. The sum then has an
error of at most half a nano-unit for each response.

### The counts of one answer

LTBridge reads these fields of `usage` in each chat completion answer. A count is valid only
when it is an integer, not a boolean, and not negative.

| Count | Field, in order | Not known when |
|---|---|---|
| prompt | `usage.prompt_tokens` | absent or not valid |
| output | `usage.completion_tokens` | absent or not valid |
| cached | `usage.prompt_tokens_details.cached_tokens`, then `usage.prompt_cache_hit_tokens` | both absent or not valid, or the value is above the prompt count |
| reasoning | `usage.completion_tokens_details.reasoning_tokens` | absent or not valid, or the value is above the output count |

The first field in order with a valid value gives the count. An empty detail object (`{}`) or
`null` gives "not known". Some OpenAI-compatible layers always send empty detail objects. A vLLM
engine sends the cached count only with `--enable-prompt-tokens-details` (vllm-serve v1.1.0
sets it). A vLLM engine sends a reasoning count only with a reasoning parser.

### Time bands

A price can have time bands. A band has its own three rates for some weekdays and hours in UTC.
The band applies to a call when the call starts inside it. The start of a call is the moment
when LTBridge sends the chat completion request. LTBridge reads the start from the system clock
in UTC. A call that crosses the end of a band keeps the rates of its start.

A call starts inside a band when all of these are true:

- the ISO weekday of the start in UTC (1 = Monday, 7 = Sunday) is in the `days` of the band.
- the hour of the start in UTC is at least `startHour` and less than `endHour`.
- the UTC date of the start is not in the `noBandDates` of the price.

Otherwise the base rates of the price apply. The bands of one price never overlap (see
"Configuration"), so at most one band applies.

### Computation cases

The LTBridge tests must hold these cases. Rates are per 1,000,000 tokens.

| Case | Input | Result |
|---|---|---|
| half up | 1 call: prompt 1, cached 1, output 0, `cachedInput` `0.0035` | 3.5 gives `X-Translate-Cost: 4` |
| round one time | 3 calls: prompt 1 each, cached not known, output 0, `input` and `cachedInput` `0.0005`, `output` `0` | 1.5 gives `2` (rounding each call would give 3) |
| cached needed | 1 call, cached not known, `cachedInput` `0.003`, `input` `0.15` | cost group absent, `-Tokens-In-Cached` absent |
| cached too large | 1 call: prompt 603, cached 700 | cached not known: as the case above |
| band start | price of the DeepSeek example below, a call that starts Monday 03:59:59 UTC | peak rates |
| band end | the same price, a call that starts Monday 04:00:00 UTC | base (off-peak) rates |
| weekend | the same price, a call that starts Saturday 02:00:00 UTC | base rates |
| no band date | the same price with `noBandDates` `["2027-01-04"]`, a call that starts Monday 2027-01-04 02:00:00 UTC | base rates |
| one answer without usage | 2 answers, one with no `usage` | the two token headers of protocol 1 absent, cost group absent |
| no call | source equals target, a model id with a price | `X-Translate-Cost-Protocol: 1`, `X-Translate-Cost: 0`, no other header of this family |
| no call, no price | source equals target, a model id with no price, or a configured table that is not valid | `X-Translate-Cost-Protocol: 1`, `X-Translate-Cost: 0`, no other header of this family |
| no price | one or more calls, a model id with no price | token headers of this family as rules 3 and 4, cost group absent |
| two currencies | 2 calls, the engine's price is `USD` at the start of the first call and `EUR` at the start of the second call | token headers of this family as rules 3 and 4, cost group absent |
| free price | all three rates `0` | `X-Translate-Cost: 0` with `-Cost-Currency` and `-Cost-Source` |
| too large | a rounded sum of 1,000,000,000,000,000 | cost group absent |

## The price table

A price belongs to one model id. The model id is the `model` value that LTBridge sends in each
chat completion request. This is the value of `X-Translate-Model` before the character
replacement of protocol 1. LTBridge compares the ids as exact strings, with regard to case. It
does not compare the `model` field of the answer.

LTBridge gets a price from two sources. It uses no other source.

1. **Configuration** (`config`): the `--prices` setting of LTBridge.
2. **The engine** (`engine`): the `pricing` object of the model's row in the engine's
   `GET /v1/models` answer.

**Which price applies.** A configured price for the model id wins over the engine's price for
the same id. LTBridge uses the whole configured price, not single rates of it. When no
configured price has the id, the engine's price applies. When neither source has a price for
the id, there is no cost.

**No price list from a third party.** A price list from an aggregator, a community file or a web
page is not a source. LTBridge never gets a price from a place other than the engine's own
`GET /v1/models`.

**A model swap.** When the model id changes and no source has a price for the new id, the
response has no cost. LTBridge never uses the price of another id.

### Configuration

The setting is `--prices` (environment `LTBRIDGE_PRICES`). The default is empty: no configured
price. The value is JSON text. A value that starts with `@` names a UTF-8 file: the rest of the
value is the path, and the file holds the JSON text. A relative path is relative to the working
directory of the process. LTBridge reads the value one time, at the
start of the process. A change needs a restart.

```json
{
  "models": [
    {
      "id": "deepseek-flash",
      "currency": "USD",
      "effective": "2026-09-10",
      "input": "0.15",
      "cachedInput": "0.003",
      "output": "0.60",
      "bands": [
        {"days": [1, 2, 3, 4, 5], "startHour": 1, "endHour": 4,
         "input": "0.30", "cachedInput": "0.006", "output": "1.20"},
        {"days": [1, 2, 3, 4, 5], "startHour": 6, "endHour": 10,
         "input": "0.30", "cachedInput": "0.006", "output": "1.20"}
      ],
      "noBandDates": []
    }
  ]
}
```

| Field | Form | Meaning |
|---|---|---|
| `models` | array, can be empty | the configured prices |
| `id` | string, not empty, unique in `models` | the model id of the price |
| `currency` | `[A-Z]{3}` | the currency of all rates of this price |
| `effective` | `YYYY-MM-DD`, a real calendar date | the date from which the operator knows the rates to be in force. LTBridge shows it. It does not compare it with the clock. |
| `input` | rate | cost of one prompt token that the engine did not take from its cache |
| `cachedInput` | rate | cost of one prompt token that the engine took from its cache |
| `output` | rate | cost of one output token (reasoning tokens included) |
| `bands` | array, optional, can be empty | time bands with their own rates |
| `noBandDates` | array of `YYYY-MM-DD`, each a real calendar date, optional | UTC dates on which no band applies (for example public holidays of the provider) |
| band `days` | array of distinct integers 1 to 7, not empty | ISO weekdays in UTC |
| band `startHour` | integer 0 to 23 | first hour of the band, UTC |
| band `endHour` | integer 1 to 24, above `startHour` | the band ends at the start of this hour, UTC |
| band `input`, `cachedInput`, `output` | rate | the rates in the band |

An **integer** in the table is a JSON number with no fraction and no exponent. A JSON `true` or
`false` is not a valid integer (in Python a `bool` is an `int`, so the check must test for it).

A **rate** is a JSON string that matches `[0-9]+(\.[0-9]+)?`, at most 32 characters. It is the
price of 1,000,000 tokens in the currency of the price. A JSON number is not a valid rate,
because a binary number can change the decimal value.

LTBridge refuses the whole value when one of these is true:

- the text is not JSON, or the `@` file cannot be read.
- a field is missing, has the wrong form, or is not in the table above (a typo such as
  `cached_input` is an error).
- one JSON object has the same key twice.
- two prices have the same `id`.
- two bands of one price share a weekday and an hour.
- a date in `noBandDates` is twice in the list, or is not a real calendar date (for example
  `2027-02-30`).

When LTBridge refuses the value, it logs one WARNING. The WARNING names the setting and the
place of the first error (for example `models[0].bands[1].endHour`). Then LTBridge uses no price
from either source, so no response has a cost from a price. A run with no engine call still
sends `X-Translate-Cost: 0` (rule 6). The server still starts. A table that LTBridge
reads only in part could give a wrong cost that nobody sees. A missing cost is visible.

### The engine's price

LTBridge reads the engine's price in the `GET /v1/models` answer that it already reads for
`max_model_len`. It reads the row whose `id` is the model id. It does not use the first row as
a fallback for the price.

The vllm-serve gateway (v1.1.0 and later) gives this object, with rates per token as decimal
strings. OpenRouter uses the same field names.

```json
"pricing": {"prompt": "0.00000015", "completion": "0.0000006",
            "input_cache_read": "0.000000003", "currency": "USD"}
```

| Member | Rate of the configuration |
|---|---|
| `prompt` | `input` |
| `input_cache_read` | `cachedInput` |
| `completion` | `output` |
| `currency` | `currency` |

The object is usable only when all of these are true:

- `prompt`, `completion` and `input_cache_read` are strings that match `[0-9]+(\.[0-9]+)?`, each
  with at most 32 characters, as a configured rate.
- `currency` is absent, or it is a string that matches `[A-Z]{3}`.
- each other member has the value `"0"` or `0`. A member with another value is a charge that
  LTBridge cannot compute (for example a charge per request). The object is then not usable.

An object without the member `currency` has the currency `USD`. OpenRouter sends no currency
member, and its rates are in US dollars. A `currency` member that is present with another form
(`null`, an empty string, lower case letters) makes the object not usable. For a server with
prices in another currency and no currency member, put the price in the configuration.

A price from the engine has no time bands and no date.

**When LTBridge reads it.** The read is the model-limit read of the split engine, with its
timeouts and its hold after a failure. LTBridge reads the list when it needs the price for the
first time. It reads it again when its last price read is older than 60 seconds. The price has
its own age: a limit that LTBridge gets from `/tokenize` does not make the price younger. A
read that fails keeps the last price. A read that succeeds with no usable price for the id
removes the price. `GET /bridge/info` uses the same read and waits for the first read as it
does for `maxModelLen`. With the split off (`--no-split`), LTBridge reads no model list for a
request, so only the configuration applies.

Each call uses the price that LTBridge holds at the start of the call. A price that changes
during a request applies to the calls that start after the change. If two counted calls of one
request have prices with different currencies or different sources, the cost group is absent
(rule 7). A sum of costs in two currencies has no meaning.

## GET /bridge/info

`GET /bridge/info` gets one more field, `price`. It is LTBridge's own endpoint, not part of the
LibreTranslate API. The field is always present. Its value is `null` when there is no price
for the model id of `model.id`, or when the configured table is not valid.

```json
"price": {
  "source": "config",
  "currency": "USD",
  "effective": "2026-09-10",
  "input": "0.15",
  "cachedInput": "0.003",
  "output": "0.60",
  "bands": [
    {"days": [1, 2, 3, 4, 5], "startHour": 1, "endHour": 4,
     "input": "0.30", "cachedInput": "0.006", "output": "1.20"},
    {"days": [1, 2, 3, 4, 5], "startHour": 6, "endHour": 10,
     "input": "0.30", "cachedInput": "0.006", "output": "1.20"}
  ],
  "noBandDates": []
}
```

| Field | Meaning |
|---|---|
| `source` | `config` or `engine`, as `X-Translate-Cost-Source` |
| `currency` | the currency of the price |
| `effective` | the configured date, or `null` for a price from the engine |
| `input`, `cachedInput`, `output` | the base rates per 1,000,000 tokens, as decimal strings |
| `bands` | the configured bands, or `[]` |
| `noBandDates` | the configured dates, or `[]` |

A configured price shows its strings as the configuration writes them. A price from the engine
shows its rates multiplied by 1,000,000, with no exponent and no trailing zeros (`"0.0000006"`
gives `"0.6"`). The page and a client can show the price beside a cost. The implementer adds
the field to `docs/bridge-api.md`.

## The page

The footer of the page shows a "Cost" figure after the token figures. The figure is the sum of
`X-Translate-Cost` of all pieces, divided by 10^9, with the currency code. A piece that is a
Gate cache hit adds 0. If one piece has no `X-Translate-Cost`, or two pieces have different
currencies, the figure shows "not reported". It never shows 0 for a cost that is not known.
When all pieces are cache hits, the figure shows 0. A piece with `X-Translate-Cost: 0` and no
currency does not count for the currency comparison. When no piece has a currency, the page
shows 0 with no currency code. The page marks the figure as an estimate
and shows the price date (`X-Translate-Cost-Date` or `price.effective`) when it has one. The
design of the page is not part of this document.

## The worker's Gate

The Gate is the response cache in front of LTBridge on a worker (`proxy/src/gate.py` of the
worker proxy).

- **On a miss** the Gate passes each response header of LTBridge through with no change. The
  cost headers reach the client with no change in the Gate. The cache keeps the body, the status
  and the media type only. It keeps no response header.
- **On a cache hit** of a request that asked, the Gate sends its three headers of protocol 1
  (`X-Translate-Stats`, `X-Translate-Cache: hit`, `X-Translate-Time-Ms`). It also sends
  `X-Translate-Cost-Protocol: 1` and `X-Translate-Cost: 0`, because nothing called the engine.
  It sends no other header of this family: no token header, no currency, no source and no date.
- The Gate builds the two hit headers with `cost_headers(cost=0)` of `ltbridge.core.cost_headers`,
  as it builds its protocol 1 headers with `stats_headers` of `ltbridge.core.stats_headers`. The
  Gate needs the LTBridge release that has the family.
- The Gate sends the hit headers under the conditions of its protocol 1 hit headers: its
  statistics switch is on and the request asked.

## Medusa

A Medusa manager drops each worker header that is not on its list. It gets a second list and a
second form check for this family: a twin of the LTBridge check, as `worker_stats.py` is for
protocol 1. The rules of the check:

1. The check keeps nothing unless the worker answer has `X-Translate-Stats: 1` and
   `X-Translate-Cost-Protocol: 1`, each with exactly that value. A line sent twice reads as
   `1, 1` and keeps nothing.
2. The check keeps only the seven names of this family, in their standard case. It does not
   keep the names of protocol 1 (the check of protocol 1 keeps those).
3. The check tests `X-Translate-Tokens-In-Cached` and `X-Translate-Tokens-Reasoning` one by one.
   It drops a bad value alone.
4. The check tests the cost group as one unit. If one present header of the group fails its form,
   the check drops the four headers of the group. A cost with a currency of a bad form must not
   reach a client. The check does not test which headers of the group are present (the worker
   owns that rule). So a worker value `X-Translate-Cost: 5` with no currency and no source
   reaches the client (see the sets of the examples file).
5. Medusa sends the kept headers only on a `200` to a client that asked, with the headers of
   protocol 1, under its setting `MEDUSA_TRANSLATE_STATS`. There is no separate setting.
6. Medusa adds no cost of its own and changes no value. The cost is that of the worker that
   served. A failed attempt on another worker (`X-Medusa-Attempts` above 1) can have a cost that
   no header reports.
7. The check runs outside the timed window that trains the learned line, and it cannot fail a
   served translation, as the check of protocol 1.

A response to a client that does not ask does not change. Fleet cost history in the Medusa
dashboard is a later step and is not part of this document.

## The examples file

The file `tests/fixtures/cost_headers_examples.json` holds header pairs that must pass, pairs
that must fail, and full sets of worker headers with the result of the Medusa check
(`kept`). It has the form of `tests/fixtures/stats_headers_examples.json`. LTBridge and Medusa
each hold a copy with the same content. A test in each project pins the SHA-256 value of the
file's content in its own constant:

```
COST_EXAMPLES_SHA256 = "dbe644a495d5be1fe88ca62511fe36abaca072599d018c8186ccdb529987d067"
```

The value is the SHA-256 of `json.dumps(data, sort_keys=True, separators=(",", ":"),
ensure_ascii=True)` in ASCII, as for protocol 1. A change of the examples file changes this
value in LTBridge and in Medusa in the same release. `EXAMPLES_SHA256` of protocol 1 does not
change.

In LTBridge, `valid_pair` of `cost_headers.py` must accept each `pass` pair and refuse each
`fail` pair. In Medusa, the twin must do the same, and its check must give `kept` for each set.
The form check of a date tests the form only: `2026-02-30` passes it. The token and cost values
in the sets are examples. Only the forms matter there.

The file content:

```json
{
  "protocol": 1,
  "pass": [
    {"name": "X-Translate-Cost-Protocol", "value": "1"},
    {"name": "X-Translate-Tokens-In-Cached", "value": "0"},
    {"name": "X-Translate-Tokens-In-Cached", "value": "576"},
    {"name": "X-Translate-Tokens-In-Cached", "value": "999999999"},
    {"name": "X-Translate-Tokens-Reasoning", "value": "0"},
    {"name": "X-Translate-Tokens-Reasoning", "value": "85754"},
    {"name": "X-Translate-Cost", "value": "0"},
    {"name": "X-Translate-Cost", "value": "365778"},
    {"name": "X-Translate-Cost", "value": "18010950"},
    {"name": "X-Translate-Cost", "value": "999999999999999"},
    {"name": "X-Translate-Cost-Currency", "value": "USD"},
    {"name": "X-Translate-Cost-Currency", "value": "CNY"},
    {"name": "X-Translate-Cost-Currency", "value": "EUR"},
    {"name": "X-Translate-Cost-Source", "value": "config"},
    {"name": "X-Translate-Cost-Source", "value": "engine"},
    {"name": "X-Translate-Cost-Date", "value": "2026-09-10"},
    {"name": "X-Translate-Cost-Date", "value": "2026-12-31"},
    {"name": "x-translate-cost", "value": "3"}
  ],
  "fail": [
    {"name": "X-Translate-Cost-Protocol", "value": "2"},
    {"name": "X-Translate-Cost-Protocol", "value": "true"},
    {"name": "X-Translate-Cost-Protocol", "value": "1, 1"},
    {"name": "X-Translate-Cost-Protocol", "value": ""},
    {"name": "X-Translate-Tokens-In-Cached", "value": ""},
    {"name": "X-Translate-Tokens-In-Cached", "value": "-1"},
    {"name": "X-Translate-Tokens-In-Cached", "value": "1234567890"},
    {"name": "X-Translate-Tokens-In-Cached", "value": "1.5"},
    {"name": "X-Translate-Tokens-Reasoning", "value": "12 "},
    {"name": "X-Translate-Tokens-Reasoning", "value": "null"},
    {"name": "X-Translate-Cost", "value": ""},
    {"name": "X-Translate-Cost", "value": "1000000000000000"},
    {"name": "X-Translate-Cost", "value": "0.018"},
    {"name": "X-Translate-Cost", "value": "1e9"},
    {"name": "X-Translate-Cost", "value": "-5"},
    {"name": "X-Translate-Cost", "value": "+5"},
    {"name": "X-Translate-Cost", "value": "18,010,950"},
    {"name": "X-Translate-Cost", "value": "١٢"},
    {"name": "X-Translate-Cost", "value": "12\n"},
    {"name": "X-Translate-Cost-Currency", "value": ""},
    {"name": "X-Translate-Cost-Currency", "value": "usd"},
    {"name": "X-Translate-Cost-Currency", "value": "US"},
    {"name": "X-Translate-Cost-Currency", "value": "USDT"},
    {"name": "X-Translate-Cost-Currency", "value": "$"},
    {"name": "X-Translate-Cost-Currency", "value": "USD\r\nX-Evil: 1"},
    {"name": "X-Translate-Cost-Source", "value": ""},
    {"name": "X-Translate-Cost-Source", "value": "Config"},
    {"name": "X-Translate-Cost-Source", "value": "provider"},
    {"name": "X-Translate-Cost-Source", "value": "cache"},
    {"name": "X-Translate-Cost-Date", "value": ""},
    {"name": "X-Translate-Cost-Date", "value": "2026-9-10"},
    {"name": "X-Translate-Cost-Date", "value": "2026-13-01"},
    {"name": "X-Translate-Cost-Date", "value": "2026-12-32"},
    {"name": "X-Translate-Cost-Date", "value": "20261210"},
    {"name": "X-Translate-Cost-Date", "value": "2026-12-10T00:00Z"},
    {"name": "X-Translate-Stats", "value": "1"},
    {"name": "X-Translate-Tokens-In", "value": "603"},
    {"name": "X-Translate-Price", "value": "1"},
    {"name": "X-Translate-Cost-Usd", "value": "1"},
    {"name": "Set-Cookie", "value": "a=b"}
  ],
  "sets": [
    {
      "about": "no protocol 1 marker: nothing is kept",
      "headers": {"X-Translate-Cost-Protocol": "1", "X-Translate-Cost": "5", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "engine"},
      "kept": {}
    },
    {
      "about": "no family marker: nothing is kept",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Cost": "5", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "engine"},
      "kept": {}
    },
    {
      "about": "a family marker that is not 1: nothing is kept",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Cost-Protocol": "2", "X-Translate-Cost": "5"},
      "kept": {}
    },
    {
      "about": "names in lower case come back in the standard case",
      "headers": {"x-translate-stats": "1", "x-translate-cost-protocol": "1", "x-translate-tokens-in-cached": "576", "x-translate-cost": "365778", "x-translate-cost-currency": "USD", "x-translate-cost-source": "engine"},
      "kept": {"X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "576", "X-Translate-Cost": "365778", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "engine"}
    },
    {
      "about": "a bad token value is dropped alone",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "x", "X-Translate-Tokens-Reasoning": "10", "X-Translate-Cost": "365778", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "engine"},
      "kept": {"X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-Reasoning": "10", "X-Translate-Cost": "365778", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "engine"}
    },
    {
      "about": "a bad value in the cost group drops the four cost headers",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "576", "X-Translate-Cost": "365778", "X-Translate-Cost-Currency": "usd", "X-Translate-Cost-Source": "engine"},
      "kept": {"X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "576"}
    },
    {
      "about": "protocol 1 names and unknown names are not kept by this check",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Cost-Protocol": "1", "X-Translate-Time-Ms": "12", "X-Translate-Tokens-In": "603", "X-Translate-Price": "1", "Set-Cookie": "a=b"},
      "kept": {"X-Translate-Cost-Protocol": "1"}
    },
    {
      "about": "a Gate cache hit",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Time-Ms": "3", "X-Translate-Cache": "hit", "X-Translate-Cost-Protocol": "1", "X-Translate-Cost": "0"},
      "kept": {"X-Translate-Cost-Protocol": "1", "X-Translate-Cost": "0"}
    },
    {
      "about": "a cost with no currency and no source passes: the check does not test which group headers are present",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Cost-Protocol": "1", "X-Translate-Cost": "5"},
      "kept": {"X-Translate-Cost-Protocol": "1", "X-Translate-Cost": "5"}
    },
    {
      "about": "a full set with a configured price",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Time-Ms": "41250", "X-Translate-Model": "deepseek-flash", "X-Translate-Calls": "13", "X-Translate-Tokens-In": "5985", "X-Translate-Tokens-Out": "28522", "X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "0", "X-Translate-Tokens-Reasoning": "17113", "X-Translate-Cost": "18010950", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "config", "X-Translate-Cost-Date": "2026-09-10"},
      "kept": {"X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "0", "X-Translate-Tokens-Reasoning": "17113", "X-Translate-Cost": "18010950", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "config", "X-Translate-Cost-Date": "2026-09-10"}
    },
    {
      "about": "a full set with the price of the engine",
      "headers": {"X-Translate-Stats": "1", "X-Translate-Time-Ms": "2310", "X-Translate-Model": "hy-mt3-7b", "X-Translate-Calls": "1", "X-Translate-Tokens-In": "603", "X-Translate-Tokens-Out": "600", "X-Translate-Cache": "miss", "X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "576", "X-Translate-Cost": "365778", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "engine"},
      "kept": {"X-Translate-Cost-Protocol": "1", "X-Translate-Tokens-In-Cached": "576", "X-Translate-Cost": "365778", "X-Translate-Cost-Currency": "USD", "X-Translate-Cost-Source": "engine"}
    }
  ]
}
```

## Worked examples

### A remote engine with a configured price

The price is the DeepSeek example of "Configuration". The run is a text of 13 pieces on a
Saturday (base rates all day). It has 5,985 prompt tokens, all of them cache misses, and 28,522
output tokens.

| Kind | Tokens | Nano-USD per token | Nano-USD |
|---|---|---|---|
| cached | 0 | 3 | 0 |
| miss | 5,985 | 150 | 897,750 |
| output | 28,522 | 600 | 17,113,200 |
| sum | | | 18,010,950 |

`X-Translate-Cost: 18010950` with `X-Translate-Cost-Currency: USD`,
`X-Translate-Cost-Source: config` and `X-Translate-Cost-Date: 2026-09-10`. This is 0.01801095
USD. In the peak band the same run is 36,021,900 nano-USD. The output tokens are 95 percent of
the cost. The result is the same for one request with 13 calls and for 13 piece requests.
The reason is that each rate here is a whole number of nano-units per token.

A check against the balance of a provider account used 78 calls in the base band. They had
47,736 prompt tokens, all misses, and 139,764 output tokens. The formula gave 91,018,800
nano-USD (0.0910188 USD). The balance, with two decimals, fell by 0.09 USD.

### A vLLM engine with the price of the engine

The engine is a vllm-serve gateway with the price of the example in "The engine's price" (0.15,
0.003 and 0.60 per 1,000,000 tokens). These are test prices of the operator, not a real cost.
The same text goes to the engine two times. The output count of 600 is an example value.

| Request | prompt | cached | output | Cost (nano-USD) |
|---|---|---|---|---|
| first | 603 | 0 | 600 | 603 x 150 + 600 x 600 = 450,450 |
| second | 603 | 576 | 600 | 576 x 3 + 27 x 150 + 600 x 600 = 365,778 |

The second response:

```
X-Translate-Tokens-In: 603
X-Translate-Tokens-Out: 600
X-Translate-Cost-Protocol: 1
X-Translate-Tokens-In-Cached: 576
X-Translate-Cost: 365778
X-Translate-Cost-Currency: USD
X-Translate-Cost-Source: engine
```

`X-Translate-Tokens-Reasoning` is absent: this engine has no reasoning parser. `-Cost-Date` is
absent: a price from the engine has no date.

## The number is an estimate

The cost is exact only for the token counts and the price table. These can make it differ from
the bill:

- a price table that is old, or a price change of the provider.
- a band boundary or a public holiday that the table does not know (up to 2 times the cost of
  the calls in that hour).
- the currency of the account (a provider can have a separate price list for each currency).
- calls that failed but that the provider bills.
- charges that the formula does not have (cache writes, service tiers, batch prices, charges
  per request).
- a provider that bills an id at the price of another id.
- an engine that serves another model under the same id while the configured price stays.

Do not use the cost for accounting. Use the bill of the provider.

## Security and privacy

- No header of this family holds text of the request or of the translation. The values are
  numbers, a currency code, a fixed word and a date.
- A price is configuration, not a secret. `--prices` holds no key. `GET /bridge/info` shows the
  price without a key.
- The WARNING for a table that is not valid names the setting and the place of the error. It
  does not log the value.
- The sender builds each value from a checked form, so a value cannot carry a CR or an LF.

## Compatibility

- A client that does not send `X-Translate-Stats: 1` gets the response of today, byte for byte.
- A client that asks but does not know this family gets more header names. Protocol 1 says: "A
  client must ignore a header name that it does not know" (`docs/stats-headers.md`, "Headers
  added by a Medusa manager").
- Protocol 1 does not change. Its headers, its examples file and `EXAMPLES_SHA256` stay the
  same.
- The 360-second limit of protocol 1 applies. A result after the wait has a streamed response
  with no statistics header and no cost header.
- An older worker sends no `X-Translate-Cost-Protocol`. An older Medusa manager drops the names
  of this family.

## Implementation map

This section is a guide. The rules above are the contract.

| Part | Files |
|---|---|
| LTBridge counts | `backend/src/ltbridge/llm_client.py` (`Completion` gets the cached count, the reasoning count, the call start and the cost), `backend/src/ltbridge/pipeline/runner.py` and `observer.py` (sums as the token pair) |
| LTBridge price | `backend/src/ltbridge/config.py` (`prices` field, appended last, `LTBRIDGE_PRICES`), `__main__.py` (`--prices`), a price module that reads the table and the engine object, `llm_client.py` `read_model_limit` (reads `pricing` of the same row) |
| LTBridge headers | `backend/src/ltbridge/core/cost_headers.py` (names, forms, `valid_pair`, the builder), `server/routes.py` (`headers_for` and the `calls=0` path), `GET /bridge/info` |
| LTBridge page | `frontend/web/src/core/api.ts`, `core/types.ts`, `core/figures.ts`, `ui/Footer.tsx` |
| Worker Gate | `proxy/src/gate.py` (the hit headers), the LTBridge pin |
| Medusa | `medusa/manager/worker_cost.py` (the twin), the dispatch trace and the header merge beside protocol 1, contract tests for the asked response |

## Decisions and rulings

OWNER marks a decision of the product owner (2026-12-19). RULING marks a decision of this
document where the owner decisions are silent.

| # | Mark | Decision | Reason |
|---|---|---|---|
| 1 | OWNER | Tokens by kind (cached, reasoning), a cost in whole nano-units, and a currency header. | One cached token of a cheap model costs 3 nano-USD, so a larger unit rounds small requests to 0. |
| 2 | OWNER | A new family beside protocol 1. Protocol 1, its examples file and its digest do not change. No protocol 2. | Clients and Medusa that know protocol 1 keep working with no change. |
| 3 | OWNER | No new request header. The family comes only with `X-Translate-Stats: 1`, under the conditions of protocol 1. | One question, one switch, one 360-second rule. |
| 4 | OWNER | A Gate cache hit has the cost 0. | The engine was not called. |
| 5 | OWNER | The cost is an estimate to show to a person, not for accounting. | The bill depends on things that LTBridge cannot see. |
| 6 | RULING | Version marker `X-Translate-Cost-Protocol: 1`, sent in each statistics response of a server with the family. | It tells "not known" apart from "older server", and lets the family change apart from protocol 1. |
| 7 | RULING | Names `X-Translate-Tokens-In-Cached`, `-Tokens-Reasoning`, `-Cost`, `-Cost-Currency`, `-Cost-Source`, `-Cost-Date`. | They follow the names of protocol 1 and show the family by their prefix. |
| 8 | RULING | `X-Translate-Cost` has up to 15 digits. | 9 digits stop at about 1 USD. 15 digits hold any request and stay exact in JavaScript. |
| 9 | RULING | Source and date headers are in the cost group. | A client behind a Medusa manager cannot read the worker's `/bridge/info`, so the date must ride with the cost. |
| 10 | RULING | A cost without `-Cost-Source` is always 0 and means "no engine call". This applies to `Calls: 0` in LTBridge and to a Gate hit. | It gives one meaning to each form and needs no currency for a zero. |
| 11 | RULING | The counted calls are those of protocol 1 rule 2. A failed call is not in the cost. | Tokens and cost then come from the same answers. A failed call has no usage to price. |
| 12 | RULING | A missing cached or reasoning count is "not known". A cached count above the prompt count is not valid. | Some layers send empty detail objects. A 0 there would be a false value. |
| 13 | RULING | An unknown cached count makes the cost absent only when the cached rate differs from the input rate. | The count is then not needed for an exact result. |
| 14 | RULING | `prompt_tokens_details.cached_tokens` first, then `prompt_cache_hit_tokens`. | The first is the portable field. The second is the DeepSeek field. |
| 15 | RULING | The band is the band at the start of the call, by the system clock in UTC. | LTBridge knows the start before the answer. Providers do not state their rule. |
| 16 | RULING | Exact decimals, sum of exact call costs, one rounding half up at the end. | It gives the same whole number in each language and no rounding drift over many calls. |
| 17 | RULING | Configuration is one JSON value in `--prices` / `LTBRIDGE_PRICES`, or `@path` to a file. Rates are decimal strings per 1,000,000 tokens. | A band table does not fit flat flags. Strings keep decimals exact. Per 1,000,000 is how providers publish prices. |
| 18 | RULING | LTBridge refuses a configuration with any error as a whole, with one WARNING. No source gives a cost then. The server starts. A run with no engine call still sends `X-Translate-Cost: 0`. | A table that LTBridge uses in part gives a wrong cost in silence. A missing cost is visible. |
| 19 | RULING | Unknown fields in the configuration are errors. | A typo in a rate name must not give a wrong cost. |
| 20 | RULING | `noBandDates` lists UTC dates on which no band applies. LTBridge has no built-in holiday list. | Providers publish no holiday list in a machine form. The operator can add the dates. |
| 21 | RULING | The configuration must give `effective`. LTBridge shows it and never compares it with the clock. | The date tells how old the price is. A switch at a date would add a second price per id. |
| 22 | RULING | A configured price wins over the engine's price for the same id, as a whole. | The operator's statement is explicit. The engine's price is a default. |
| 23 | RULING | The key is the model id that LTBridge sends, as an exact string. The `model` of the answer is not compared. | It is the id that LTBridge knows before the call. A provider can answer with a version name. |
| 24 | RULING | The engine's price comes from the same model-list read as `max_model_len`, refreshed after 60 seconds on its own age. No fallback to the first row. A failed read keeps the last price. | No new kind of engine call. The price of another model is never used. |
| 25 | RULING | With the split off there is no engine price. | That path reads no model list during a request. |
| 26 | OWNER | An engine object without the member `currency` has the currency `USD`. A `currency` of a bad form, or a member with a non-zero value that LTBridge does not know, makes the object not usable. | OpenRouter sends no currency member and its rates are in US dollars (owner, 2026-12-19). A charge that LTBridge cannot compute must not give a low cost in silence. |
| 27 | RULING | `/bridge/info` always has `price`, `null` when there is no price. | A page can tell "no price" from an older server that has no field. |
| 28 | RULING | The page shows "not reported" when one piece has no cost or the currencies differ. | A part sum shown as the whole is a false value. |
| 29 | RULING | On a hit the Gate sends only the marker and `Cost: 0`. It does not send the stored cost. | The stored cost is that of the first request, not of this one. |
| 30 | RULING | Medusa keeps the family only with both markers. Medusa checks each token header alone. The cost group is all or nothing on form. Medusa does not test which headers of the group are present. | A cost with a currency of a bad form must not reach a client. The worker owns the rule of which headers are present. The token counts do not depend on each other. |
| 31 | RULING | No separate switch in LTBridge, the Gate or Medusa. | The family follows the statistics switch. With no price, the cost is absent. |
| 32 | RULING | Names of the modules: `ltbridge.core.cost_headers` and `medusa/manager/worker_cost.py`. The builder is `cost_headers(*, cost, currency, source, date, tokens_in_cached, tokens_reasoning)`. Examples file `tests/fixtures/cost_headers_examples.json` with `COST_EXAMPLES_SHA256`. | The Gate imports the LTBridge builder, so its name and its arguments are part of the contract. |
| 33 | RULING | A run that raised sends only `X-Translate-Cost-Protocol` from this family. | Protocol 1 sends only its marker and the time there. The counts are not known. |
| 34 | RULING | Medusa reports the cost of the worker that served. A failed attempt on another worker is not in it. | Medusa runs no engine and adds no cost of its own. |
| 35 | RULING | A run with no engine call follows rule 6 (`X-Translate-Cost: 0`) with or without a price. Rule 7 applies only to a run with one or more calls. | No call means no charge, whatever the price table. |
| 36 | RULING | Two counted calls of one request with prices of different currencies or different sources make the cost group absent. | A sum of costs in two currencies has no meaning. One source header cannot name two sources. |
| 37 | RULING | An engine rate has the limit of a configured rate: at most 32 characters. | The engine is a remote input. The limit keeps the products and the sum exact at 60 digits. |
| 38 | RULING | Each `noBandDates` entry is a real calendar date. A relative `@` path is relative to the working directory. A JSON boolean is not a valid integer. | The implementer makes no choice about these inputs. |
| 39 | RULING | Each form matches the whole value (`re.fullmatch`). | A check with `$` accepts a value with an LF at the end. |

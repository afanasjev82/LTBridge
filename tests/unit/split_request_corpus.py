"""A fixed set of HTML inputs and the engine requests that the runner sends for each one.

``CASES`` is the input set of check 7 of the design "all texts of an HTML document": named
documents that hold the parts that v0.3.0 can translate in addition to the visible text
(``title`` and ``alt`` attributes, scripts, JSON-LD, styles, comments), plus 20 seeded
documents in the style of ``_markup`` of ``test_split_lossless_property.py``. Every text is
synthetic.

:func:`recorded_chats` runs one ``format=html`` request through the split runner against a
faithful :class:`~tests.unit.fake_engine.FakeEngine` (``max_model_len`` 8192, the limit of the
cut tests in ``test_split_runner.py``), one call at a time, and returns each chat request as
canonical JSON. ``scripts/dump_split_requests.py`` writes these requests for v0.2.1 to
``tests/fixtures/split_requests_v021.json.gz``. The generator below is a frozen copy: do not
change it, or the recording no longer matches its inputs.
"""

from __future__ import annotations

import json
import random

from ltbridge.config import Config

from tests.unit.fake_engine import FakeEngine, run

GENERATOR_SEED = 20261210
GENERATED_CASES = 20

_WORDS = [
    *("the", "tool", "list", "item", "page", "user", "panel", "button", "window", "file"),
    *("opens", "shows", "saves", "keeps", "moves", "checks", "small", "large", "blue", "green"),
    *("quickly", "slowly", "every", "first", "last", "new", "old", "settings", "report", "data"),
]
_WORDS_CYR = ["окно", "файл", "список", "кнопка", "панель", "отчет", "данные"]
_WORDS_CJK = ["翻訳", "機械", "言語", "文章", "試験", "東京", "学習"]
_ENDS = [". ", "! ", "? ", "; ", ", ", " "]
_ENTITIES = ["&amp;", "&nbsp;", "&quot;", "&#39;", "&lt;", "&gt;", "&copy;"]
_BLOCK = ["div", "p", "ul", "table", "section", "h2", "blockquote"]
_INLINE = ["b", "i", "a", "span", "em"]


def _sentence(rng: random.Random, words: int = 12) -> str:
    text = " ".join(rng.choice(_WORDS) for _ in range(words))
    return text[0].upper() + text[1:] + "."


def _paragraph(rng: random.Random, sentences: int = 4) -> str:
    return " ".join(_sentence(rng) for _ in range(sentences))


def _paragraphs(rng: random.Random, n: int, sentences: int = 4) -> str:
    return "\n".join(f"<p>{_paragraph(rng, sentences)}</p>" for _ in range(n))


# --- named cases ------------------------------------------------------------------------------


def _short_plain() -> str:
    return "<p>The tool opens the settings panel.</p>\n<p>Every new item is saved quickly.</p>"


def _short_attrs_script() -> str:
    return (
        '<div title="Open the settings panel"><p>The panel shows every item.</p></div>\n'
        '<img src="box.png" alt="A small blue box">\n'
        '<script>alert("Item removed from the list.");</script>'
    )


def _long_wrapper_title() -> str:
    rng = random.Random(101)
    pieces = "\n".join(
        f'<section id="s{i}">\n{_paragraphs(rng, 9, 6)}\n</section>' for i in range(4)
    )
    return f'<div title="Click to see details">\n{pieces}\n</div>'


def _long_lone_images() -> str:
    rng = random.Random(102)
    out = [f"<p>{_paragraph(rng, 2)}</p>"]
    for n in range(1, 31):
        out.append(f'<img src="p{n}.png" alt="Picture {n} of the tool">')
        out.append(f"<p>{_paragraph(rng, 6)}</p>")
    return "\n".join(out)


def _long_script_js() -> str:
    rng = random.Random(103)
    script = (
        "<script>\n"
        "function removeItem(id) {\n"
        '  const note = "Item removed from the list.";\n'
        "  if (id < 0) { return null; }\n"
        "  alert(note);\n"
        "}\n"
        "const labels = ['Save the report', 'Open the file', \"Close the window\"];\n"
        "</script>"
    )
    return f"{_paragraphs(rng, 16, 5)}\n{script}\n{_paragraphs(rng, 16, 5)}"


def _long_script_jsonld() -> str:
    rng = random.Random(104)
    data = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": "Small blue tool",
        "description": "The tool keeps every report and opens the settings panel.",
        "offers": {"@type": "Offer", "price": "12.50", "priceCurrency": "EUR"},
    }
    script = f'<script type="application/ld+json">\n{json.dumps(data, indent=2)}\n</script>'
    return f"{script}\n{_paragraphs(rng, 32, 5)}"


def _long_style_comment() -> str:
    rng = random.Random(105)
    style = (
        '<style>\n.panel > .item { color: blue }\n.note::after { content: "New item"; }\n</style>'
    )
    comment = "<!-- The old panel is kept here.\n\n<p>Not shown to the user.</p> -->"
    return f"{style}\n{_paragraphs(rng, 16, 5)}\n{comment}\n{_paragraphs(rng, 16, 5)}"


def _long_digit_table_titles() -> str:
    rng = random.Random(106)
    rows = []
    for r in range(60):
        cells = "".join(
            f'<td title="Value of row {r} and column {c}">{rng.randint(0, 99999)}</td>'
            for c in range(4)
        )
        rows.append(f"<tr>{cells}</tr>")
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def _long_malformed() -> str:
    rng = random.Random(107)
    return (
        f"<div>\n{_paragraphs(rng, 16, 5)}\n<div><p>{_paragraph(rng, 5)}\n{_paragraphs(rng, 16, 5)}"
    )


def _long_tagless_script() -> str:
    rng = random.Random(108)
    text = "\n\n".join(_paragraph(rng, 5) for _ in range(32))
    return f'{text}\n\n<script>alert("Item removed from the list.");</script>'


# --- generated cases, in the style of _markup of test_split_lossless_property.py ----------


def _gen_sentence(rng: random.Random) -> str:
    pool = rng.choice([_WORDS, _WORDS, _WORDS_CYR, _WORDS_CJK])
    joiner = "" if pool is _WORDS_CJK else " "
    words = [rng.choice(pool) for _ in range(rng.randint(1, 25))]
    return joiner.join(words) + rng.choice(_ENDS)


def _gen_inline(rng: random.Random, depth: int = 0) -> str:
    parts = []
    for _ in range(rng.randint(1, 4)):
        roll = rng.random()
        if roll < 0.55:
            parts.append(_gen_sentence(rng))
        elif roll < 0.65:
            parts.append(rng.choice(_ENTITIES))
        elif roll < 0.8:
            parts.append(
                rng.choice(
                    [
                        "<br>",
                        '<img src="a.png" alt="The blue panel">',
                        "<hr />",
                        '<img src="b.png">',
                    ]
                )
            )
        elif depth < 2:
            tag = rng.choice(_INLINE)
            attr = rng.choice(
                ["", ' href="/a?b=1&amp;c=2"', " class='k'", ' title="Open the new file"']
            )
            parts.append(f"<{tag}{attr}>{_gen_inline(rng, depth + 1)}</{tag}>")
    return "".join(parts)


def _gen_block(rng: random.Random, depth: int = 0) -> str:
    roll = rng.random()
    if roll < 0.08:
        return "<!-- note\n\nwith blank lines <p>not markup</p> -->"
    if roll < 0.14:
        return "<script>\nvar a = 'Save the report';\n\nif (a < 2) { b(); }\n</script>"
    if roll < 0.18:
        return "<style>\n.a > .b { color: red }\n\n</style>"
    tag = rng.choice(_BLOCK)
    if tag == "table":
        rows = "".join(
            "<tr>"
            + "".join(f"<td>{_gen_inline(rng)}</td>" for _ in range(rng.randint(1, 4)))
            + "</tr>"
            for _ in range(rng.randint(1, 12))
        )
        return f"<table>{rows}</table>"
    if tag == "ul":
        items = "".join(f"<li>{_gen_inline(rng)}</li>" for _ in range(rng.randint(1, 9)))
        return f"<ul>{items}</ul>"
    if depth < 2 and rng.random() < 0.35:
        joiner = rng.choice(["", "\n", "\n  "])
        inner = joiner.join(_gen_block(rng, depth + 1) for _ in range(rng.randint(1, 5)))
    else:
        inner = _gen_inline(rng)
    if rng.random() < 0.15:
        return f'<{tag} title="{_gen_sentence(rng).strip()}">{inner}</{tag}>'
    return f"<{tag}>{inner}</{tag}>"


def _gen_markup(rng: random.Random) -> str:
    parts = [_gen_block(rng) for _ in range(rng.randint(1, 40))]
    text = rng.choice(["", "\n", "\n\n", "\r\n", "  "]).join(parts)
    roll = rng.random()
    if roll < 0.1:
        text += "<div><p>unclosed " + _gen_sentence(rng)
    elif roll < 0.2:
        text = _gen_sentence(rng) + text + _gen_sentence(rng)
    return text


def _generated() -> list[tuple[str, str]]:
    rng = random.Random(GENERATOR_SEED)
    return [(f"gen-{i:02d}", _gen_markup(rng)) for i in range(GENERATED_CASES)]


CASES: list[tuple[str, str]] = [
    ("short-plain", _short_plain()),
    ("short-attrs-script", _short_attrs_script()),
    ("long-wrapper-title", _long_wrapper_title()),
    ("long-lone-images", _long_lone_images()),
    ("long-script-js", _long_script_js()),
    ("long-script-jsonld", _long_script_jsonld()),
    ("long-style-comment", _long_style_comment()),
    ("long-digit-table-titles", _long_digit_table_titles()),
    ("long-malformed", _long_malformed()),
    ("long-tagless-script", _long_tagless_script()),
    *_generated(),
]


async def recorded_chats(q: str, **config: object) -> list[str]:
    """The chat requests of one ``format=html`` request (``en`` to ``et``), in send order.

    Args:
        q: the HTML text.
        **config: extra :class:`~ltbridge.config.Config` fields (``split_parallel`` is 1).

    Returns:
        Each chat request body as JSON with sorted keys.
    """
    cfg = Config(llm_url="http://e", llm_model="m", split_parallel=1, **config)  # type: ignore[arg-type]
    fake = FakeEngine()
    await run(q, fmt="html", source="en", target="et", config=cfg, engine=fake)
    return [json.dumps(c, sort_keys=True) for c in fake.chats]

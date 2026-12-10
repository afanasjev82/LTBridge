"""The hidden-text guard: an ``html`` answer may not hide translated text in markup it made.

Every test runs :func:`ltbridge.pipeline.runner.run_translation` against the per-unit
:class:`~tests.unit.fake_engine.FakeEngine`; the engine's answers come from the fake, never from
stubbing a check. Three shapes used to return hidden text with no fallback mark:

- (a) a unit's answer starts with ``<!--`` and pairs with a comment copied later;
- (b) one answer ends in a lone ``<``, the next starts with ``!--``;
- (c) a whole answer puts ``<!--`` before the comment it copied: one comment swallows the text.

and the shapes a browser reads differently from the tokenizer: ``</`` before a character that
is not an ASCII letter (a bogus comment to the next ``>``) and a self-closed ``<script/>``
(script data to the end), and an answer that adds or drops a start tag, or drops or renames an
end tag (rule T: a dropped ``</details>`` or an added ``<details>`` hides the rest of the page;
an added end tag is allowed), and an answer that changes a protected attribute (proof C: a
changed ``href``; a changed ``lang`` is allowed). "Stopped" means
repaired to a result with nothing hidden, or returned with a fallback mark.

``fake_translate`` keeps the number of letters and digits, so with nothing hidden the result
shows at least as many (:func:`~ltbridge.core.html_tree.visible_alnum`) as ``q`` itself. Texts
are generated here; none is client text.
"""

from __future__ import annotations

import logging
import random
import re
import string
from typing import Any

import pytest
from ltbridge.config import Config
from ltbridge.core import html_tree
from ltbridge.pipeline import runner
from ltbridge.pipeline.runner import RunResult

from tests.unit.fake_engine import FakeEngine, Reply, fake_translate, run

_WORDS = [
    *("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "theta", "kappa", "lambda"),
    *("sigma", "omega", "tempus", "lorem", "ipsum", "dolor", "amet", "harbor", "river"),
]
_NOTE = "<!-- note -->"


def paragraph(seed: int, sentences: int = 4) -> str:
    rng = random.Random(seed)
    text = " ".join(
        " ".join(rng.choice(_WORDS) for _ in range(12)).capitalize() + "." for _ in range(sentences)
    )
    return f"P{seed}x {text}"


def long_text(chars: int) -> str:
    paras: list[str] = []
    while sum(len(p) + 2 for p in paras) < chars:
        paras.append(paragraph(len(paras)))
    return "\n\n".join(paras)


def letter_run(chars: int, seed: int = 3) -> str:
    """Letters without whitespace: cut at character boundaries only."""
    rng = random.Random(seed)
    return "".join(rng.choice(string.ascii_lowercase) for _ in range(chars))


def assert_nothing_hidden(q: str, translated: str, fallback: str | None) -> None:
    """Nothing the reader should see is markup: the result shows at least as many letters and
    digits as ``q``, holds exactly ``q``'s swallow markers and no more stray markup."""
    assert html_tree.visible_alnum(translated) >= html_tree.visible_alnum(q), translated[:200]
    assert html_tree.swallow_counts(translated) == html_tree.swallow_counts(q)
    assert html_tree.stray_markup_count(translated) <= html_tree.stray_markup_count(q)
    assert fallback in (None, "incomplete")


def assert_stopped(q: str, res: RunResult) -> None:
    """Repaired or marked, never unmarked with hidden text."""
    assert res.fallback in (None, "incomplete")
    if res.fallback is None:
        assert_nothing_hidden(q, res.translated, res.fallback)


# --- (a): a unit's answer opens a comment ---------------------------------------------------


@pytest.mark.parametrize("always", [True, False], ids=["every-call", "first-call-only"])
async def test_unit_answer_opening_a_comment_is_never_joined_unmarked(always: bool) -> None:
    q = long_text(20000) + "\n\n" + _NOTE
    marker = "P0x "
    bad_calls = 0

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        nonlocal bad_calls
        if marker in unit and (always or bad_calls == 0):
            bad_calls += 1
            return Reply(content="<!--" + fake_translate(unit))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.units) > 2  # cut into text units
    assert _NOTE not in "".join(fake.units)  # the comment is copied, never sent
    assert bad_calls >= 1
    assert_nothing_hidden(q, res.translated, res.fallback)
    assert res.stats.failed_checks.get("tags", 0) >= 1
    if always:
        assert res.fallback == "incomplete"
    else:
        assert res.fallback is None
        assert res.translated == fake_translate(q)


# --- (b): a lone "<" at the end of one answer, "!--" at the start of the next ------------------


async def test_answer_ending_in_less_than_before_one_opening_with_bang_dash_dash() -> None:
    q = letter_run(3000) + " " + _NOTE

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if q.startswith(unit):
            return Reply(content=fake_translate(unit) + "<")
        return Reply(content="!--" + fake_translate(unit))

    res, fake = await run(q, fmt="html", engine=FakeEngine(max_model_len=2048, reply=reply))
    assert len(fake.units) > 1  # cut at character boundaries: no whitespace between parts
    assert not any(u.endswith("<") for u in fake.units)
    # Each answer passes on its own (a "<" at the end opens nothing); the joined "<!--" is a
    # marker the source does not hold, so the join guard marks the result.
    assert_stopped(q, res)
    assert res.fallback == "incomplete"
    assert res.stats.failed_checks.get("join") == 1


# --- (c): a whole answer opens a comment before the comment it copied -----------------------


async def test_whole_answer_swallowing_the_text_in_a_comment_is_repaired() -> None:
    text = "Hello world. The weather is fine today."
    q = text + " " + _NOTE

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if _NOTE in unit:
            return Reply(content="<!-- " + fake_translate(text) + " " + _NOTE)
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert fake.units[0] == q  # sent whole first
    assert len(fake.units) > 1  # then repaired
    assert res.fallback is None
    assert res.translated.count(_NOTE) == 1
    visible = [
        res.translated[t.start : t.end]
        for t in html_tree.tokenize_html(res.translated)
        if t.kind == "text"
    ]
    assert any(fake_translate(text) in v for v in visible)
    assert_nothing_hidden(q, res.translated, res.fallback)


async def test_whole_html_answer_translating_a_comment_and_a_script_string_is_kept() -> None:
    """Measured on the production model: sent whole, an html text comes back with its comment
    text and the strings in its scripts translated, tags and code kept. That stays accepted.
    Proof D gives the script its source body: the one-word string "Hello" is not a sentence,
    so it stays "Hello". The translated comment stays as the engine wrote it.

    MUTATION: proof D off (return [done.text] in place of fix_scripts) -> observed red.
    """
    q = (
        "<p>Hello world.</p> <!-- checked daily --> "
        '<script>var t = "Hello";</script> <p>The weather is fine.</p>'
    )
    answer = (
        "<p>Tere maailm.</p> <!-- iga paev kontrollitud --> "
        '<script>var t = "Tere";</script> <p>Ilm on ilus.</p>'
    )

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=answer)

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert fake.units == [q]  # one engine call
    assert res.stats.repairs == 0
    assert res.fallback is None
    assert res.translated == answer.replace('"Tere"', '"Hello"')
    assert "<!-- iga paev kontrollitud -->" in res.translated
    assert res.stats.failed_checks == {}


async def test_whole_html_answer_hiding_text_in_a_script_is_repaired() -> None:
    q = "Hello world. The weather is fine today. <script>x()</script>"
    text = "Hello world. The weather is fine today."

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            return Reply(content="<script> " + fake_translate(text) + " <script>x()</script>")
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.units) > 1  # repaired
    assert res.stats.failed_checks.get("tags", 0) >= 1
    assert res.fallback is None
    assert res.translated.count("<script>x()</script>") == 1
    assert_nothing_hidden(q, res.translated, res.fallback)


@pytest.mark.parametrize("where", ["before", "after"])
async def test_whole_answer_adding_a_script_is_repaired(where: str) -> None:
    # The copied script stays and a second one is added: no script is rewritten in place.
    text = "Hello world. The weather is fine today."
    q = text + " <script>x()</script>"
    extra = '<script>var t = "x";</script>'

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            answer = fake_translate(q)
            return Reply(content=extra + " " + answer if where == "before" else answer + extra)
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.units) > 1  # repaired
    assert res.stats.failed_checks.get("tags", 0) >= 1
    assert res.fallback is None
    assert extra not in res.translated
    assert_nothing_hidden(q, res.translated, res.fallback)


# --- G2: every unit passes, but the join makes a tag -----------------------------------------


async def test_join_that_hides_text_is_marked_incomplete() -> None:
    # Find where the first character cut falls in a run without whitespace, then put "<" just
    # before it and "3" just after it: same length, so the same cuts, and "<3" opens nothing.
    probe = letter_run(3000)
    _res, seen = await run(probe, fmt="html", engine=FakeEngine(max_model_len=2048))
    first = next(u for u in seen.units if probe.startswith(u))
    p = len(first)
    q = probe[: p - 1] + "<3" + probe[p + 1 :]
    assert html_tree.visible_alnum(q) > 0 and not html_tree.has_tags(q)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit.startswith("3"):
            # Passes on its own; after the "<" that ends the part before, "<zehn20>" is a tag.
            return Reply(content="zehn20>" + fake_translate(unit))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(max_model_len=2048, reply=reply))
    assert fake.units[0].endswith("<") or any(u.endswith("<") for u in fake.units)
    assert any(u.startswith("3") for u in fake.units)
    assert res.stats.filled_units == 0
    assert res.fallback == "incomplete"
    assert res.stats.failed_checks.get("join") == 1
    assert res.untranslated_chars == len(q)
    assert "<zehn20>" in res.translated


# --- the join guard's html arm: every unit passes, only the joined text has a new marker -----


@pytest.mark.parametrize("head", ["/ h>", "!--"], ids=["bogus-end-tag", "comment"])
async def test_join_making_a_new_swallow_marker_is_marked_incomplete(head: str) -> None:
    # One answer ends in "<" (which opens nothing on its own), every later one starts with
    # ``head``: joined, "</ h>" is a bogus comment and "<!--" a comment, in a browser.
    q = letter_run(3000)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if q.startswith(unit):
            return Reply(content=fake_translate(unit) + "<")
        return Reply(content=head + fake_translate(unit))

    res, fake = await run(q, fmt="html", engine=FakeEngine(max_model_len=2048, reply=reply))
    assert len(fake.units) > 1
    assert res.stats.filled_units == 0
    assert res.stats.repairs == 0
    assert res.fallback == "incomplete"
    assert res.stats.failed_checks == {"join": 1}  # no unit failed
    assert ("<" + head) in res.translated


# --- B1, B2: "</" before a non-letter and "<script/>" at the end of a unit's answer ----------


@pytest.mark.parametrize("tail", [" </", " <script/>"], ids=["B1-bogus-end-tag", "B2-script"])
@pytest.mark.parametrize("always", [True, False], ids=["every-call", "first-call-only"])
async def test_unit_answer_ending_in_a_swallow_marker_is_stopped(tail: str, always: bool) -> None:
    # A cut html request without tags: the answer of one unit ends in ``tail``; joined, a
    # browser would hide every later unit (to the next ">", or to the end).
    q = long_text(20000)
    marker = "P0x "
    bad_calls = 0

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        nonlocal bad_calls
        if marker in unit and (always or bad_calls == 0):
            bad_calls += 1
            return Reply(content=fake_translate(unit) + tail)
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.units) > 2
    assert not html_tree.has_tags(q)
    assert bad_calls >= 1
    assert_stopped(q, res)
    assert res.stats.failed_checks.get("tags", 0) >= 1
    assert tail.strip() not in res.translated
    if always:
        assert res.fallback == "incomplete"
    else:
        assert res.fallback is None
        assert res.translated == fake_translate(q)


# --- honest answers stay one call -----------------------------------------------------------


async def test_whole_html_back_link_answered_with_a_trailing_less_than_passes() -> None:
    q = "< Back"

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="Tagasi <")

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert fake.units == [q]
    assert res.fallback is None
    assert res.translated == "Tagasi <"
    assert res.stats.failed_checks == {}


@pytest.mark.parametrize(
    "markup",
    ["<!-- " + "abcdefghij" * 25 + " -->", "<script>var s = '" + "abcdefghij" * 25 + "';</script>"],
    ids=["comment", "script"],
)
async def test_whole_html_text_with_long_markup_and_short_text_is_not_short(markup: str) -> None:
    # G4 denominator: the short check compares visible text with visible text; the letters in
    # the comment or script are not counted against the translated "Hello there."
    q = "Hello there. " + markup
    assert len(q) >= 250 and not html_tree.has_tags(q)
    res, fake = await run(q, fmt="html")
    assert fake.units == [q]
    assert res.fallback is None
    assert res.translated == fake_translate(q)
    assert res.stats.failed_checks == {}


# --- KIND_RUN: a text run's answer is escaped, so the marker rules do not apply to it --------


@pytest.mark.parametrize(
    ("q", "answers", "expected"),
    [
        pytest.param(
            "<p>Note: &lt;!-- x --&gt; here</p><p>Back &lt;</p>",
            {},
            "<p>Notë: &lt;!-- x --&gt; hërë</p><p>Bäck &lt;</p>",
            id="decoded-comment-and-trailing-less-than",
        ),
        pytest.param(
            "<p>Use the &lt;title&gt; element.</p>",
            {"Use the <title> element.": "Kasuta <pealkiri> elementi."},
            "<p>Kasuta &lt;pealkiri&gt; elementi.</p>",
            id="escaped-tag-name-translated",
        ),
    ],
)
async def test_text_run_answers_are_not_held_to_the_marker_rules(
    q: str, answers: dict[str, str], expected: str
) -> None:
    # Every unit that holds a <p> of q answers without one (fails tags), so the request is
    # repaired down to its text runs.
    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if "<p>" in unit:
            return Reply(content=fake_translate(unit.replace("<p>", "", 1)))
        return Reply(content=answers.get(unit))

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    runs = [u for u in fake.units if "<p>" not in u]
    assert runs  # the text runs were sent, decoded
    assert all("&lt;" not in u and "<" in u for u in runs)
    assert res.fallback is None
    assert res.translated == expected
    # Only the units holding a <p> failed; no run did.
    tagged = sum(1 for u in fake.units if "<p>" in u)
    assert res.stats.failed_checks == {"tags": tagged}


async def test_text_run_repair_escaping_a_comment_closer_is_not_a_false_alarm() -> None:
    # Every unit that holds a <p> drops it (fails tags), so the request is repaired down to its
    # text runs. The run's raw "-->" comes back escaped: the join finds one "-->" fewer than q.
    # The join guard's marker rule is one-sided, so a missing marker is no failure.
    q = "<p>Click here --> next page.</p><p>Second part.</p>"

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if "<p>" in unit:
            return Reply(content=fake_translate(unit.replace("<p>", "", 1)))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert [u for u in fake.units if "<p>" not in u]  # the text runs were sent
    assert res.fallback is None
    assert res.translated == "<p>Click hërë --&gt; nëxt pägë.</p><p>Sëcond pärt.</p>"
    tagged = sum(1 for u in fake.units if "<p>" in u)
    assert res.stats.failed_checks == {"tags": tagged}


# --- rule T: a start tag or an end tag added or dropped -------------------------------------


async def test_unit_answer_dropping_a_details_end_tag_is_stopped() -> None:
    # A cut html request of <details> blocks: every answer of a unit that holds the first
    # block drops one </details>; joined, a browser would fold the rest of the page into it.
    q = "\n".join(
        f"<details><summary>S{i}</summary><p>{paragraph(i)}</p></details>" for i in range(70)
    )
    marker = "P0x "
    bad_calls = 0

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        nonlocal bad_calls
        if marker in unit and "</details>" in unit:
            bad_calls += 1
            return Reply(content=fake_translate(unit).replace("</details>", "", 1))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.units) > 2  # cut
    assert bad_calls >= 1
    assert res.stats.failed_checks.get("tags", 0) >= 1
    assert_stopped(q, res)
    if res.fallback is None:
        assert html_tree.tag_counts(res.translated) == html_tree.tag_counts(q)


async def test_whole_tagless_answer_adding_a_details_tag_is_repaired() -> None:
    q = "Hello world. The weather is fine today."

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            return Reply(content="<details>" + fake_translate(q))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert fake.units[0] == q
    assert len(fake.units) > 1  # repaired
    assert res.stats.failed_checks.get("tags", 0) >= 1
    assert res.fallback is None
    assert "<details>" not in res.translated
    assert html_tree.tag_counts(res.translated) == html_tree.tag_counts(q)
    assert_nothing_hidden(q, res.translated, res.fallback)


async def test_whole_html_answer_renaming_an_end_tag_is_stopped() -> None:
    # E1: the answer keeps every "</" but renames one end tag; a browser keeps the <details>
    # open and folds the rest of the page into it. Only rule T sees it.
    q = "<details><summary>More</summary>Hidden part.</details> Rest of the page."
    bad = fake_translate(q).replace("</details>", "</section>")
    assert bad.count("</") == q.count("</")
    assert html_tree.swallow_counts(bad) == html_tree.swallow_counts(q)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            return Reply(content=bad)
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert fake.units[0] == q  # sent whole first
    assert res.stats.failed_checks.get("tags", 0) >= 1
    assert_stopped(q, res)
    if res.fallback is None:
        assert "</section>" not in res.translated
        assert html_tree.tag_counts(res.translated) == html_tree.tag_counts(q)


async def test_whole_html_answer_changing_an_address_is_repaired() -> None:
    """Proof C: the answer keeps every tag but changes the href of the link. The tags check
    fails the whole answer, and the repair copies every tag.

    MUTATION: proof C off (tags = False in place of the protected_attrs compare) -> observed
    red.
    """
    q = '<p>Read the <a href="/guide">user guide</a> first.</p><p>Then start the tool.</p>'

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        bad = fake_translate(unit).replace("/guide", "/juhend")
        return Reply(content=bad) if unit == q else Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert fake.units[0] == q  # sent whole first
    assert len(fake.units) > 1  # repaired
    assert 'href="/guide"' in res.translated and "/juhend" not in res.translated
    assert res.fallback is None and res.stats.failed_checks["tags"] >= 1


async def test_whole_html_answer_changing_the_lang_attribute_passes_in_one_call() -> None:
    # lang is a free attribute: a model that sets it to the target language starts no repair.
    q = '<html lang="en"><body><p>Start the tool now.</p></body></html>'
    answer = fake_translate(q).replace('lang="en"', 'lang="et"')
    assert answer != fake_translate(q)

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=answer)

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.units) == 1  # one engine call
    assert res.fallback is None
    assert res.stats.failed_checks == {}
    assert res.translated == answer


# --- proof D: a short html answer keeps the code of its scripts -----------------------------


async def test_whole_html_answer_keeps_script_code_and_takes_script_sentences() -> None:
    """Proof D with script texts on: the one-word string stays the source string; the
    sentence is taken. With the default (script texts off) the script keeps its source body.

    MUTATION: proof D off (return [done.text] in place of fix_scripts) -> observed red.
    MUTATION: fix_scripts gets texts=config.html_texts (the script switch not read) ->
    observed red.
    """
    q = (
        '<p>Choose a tool.</p><script>var n = "Remove"; '
        'function f() { alert("Item removed from the list."); }</script>'
    )
    answer = (
        '<p>Vali tööriist.</p><script>var n = "Eemalda"; '
        'function f() { alert("Kirje eemaldati loendist."); }</script>'
    )
    on = Config(llm_url="http://e", llm_model="m", html_script_texts=True)
    res, fake = await run(
        q, fmt="html", config=on, engine=FakeEngine(reply=lambda u, p: Reply(content=answer))
    )
    assert res.translated == (
        '<p>Vali tööriist.</p><script>var n = "Remove"; '
        'function f() { alert("Kirje eemaldati loendist."); }</script>'
    )
    assert len(fake.units) == 1 and res.fallback is None and res.stats.failed_checks == {}
    res, fake = await run(
        q, fmt="html", engine=FakeEngine(reply=lambda u, p: Reply(content=answer))
    )
    assert res.translated == (
        '<p>Vali tööriist.</p><script>var n = "Remove"; '
        'function f() { alert("Item removed from the list."); }</script>'
    )
    assert len(fake.units) == 1 and res.fallback is None and res.stats.failed_checks == {}


async def test_script_texts_need_the_html_texts_switch_too() -> None:
    """MUTATION: fix_scripts gets texts=config.html_script_texts (html_texts not read) ->
    observed red."""
    q = '<p>Choose a tool.</p><script>alert("Item removed from the list.");</script>'
    answer = '<p>Vali tööriist.</p><script>alert("Kirje eemaldati loendist.");</script>'
    off = Config(llm_url="http://e", llm_model="m", html_texts=False, html_script_texts=True)
    res, _ = await run(
        q, fmt="html", config=off, engine=FakeEngine(reply=lambda u, p: Reply(content=answer))
    )
    assert res.translated == (
        '<p>Vali tööriist.</p><script>alert("Item removed from the list.");</script>'
    )


async def test_whole_html_answer_that_swaps_two_scripts_keeps_each_script_in_place() -> None:
    """Scripts F1 reproducer 1 through the runner: two scripts with equal start tags change
    places with the words around them. Each answer script pairs with the source script of
    the same unique frame (fix E1), so each keeps its own code.

    MUTATION: fix_scripts pairs by position -> observed red.
    """
    q = "<p>Write to <script>mail('sales')</script> or call <script>phone('office')</script> today.</p>"
    answer = (
        "<p>Llame hoy al <script>phone('office')</script> o escriba a "
        "<script>mail('sales')</script>.</p>"
    )
    res, fake = await run(
        q, fmt="html", engine=FakeEngine(reply=lambda u, p: Reply(content=answer))
    )
    assert res.translated == answer
    assert len(fake.units) == 1 and res.fallback is None and res.stats.failed_checks == {}


async def test_whole_html_answer_whose_scripts_do_not_pair_fails_the_tags_check() -> None:
    """Ruling 11: two scripts of one start tag whose answer code both changed do not pair;
    the answer fails the tags check and the runner repairs, as for a failed proof C. The
    result never holds the changed code.

    MUTATION: fix_scripts pairs the leftovers of a group by position -> observed red.
    MUTATION: a None from fix_scripts serves done.text -> observed red.
    """
    q = (
        "<p>Write to us today.</p><script>mail('sales');</script>"
        "<p>Or call us now.</p><script>phone('office');</script>"
    )

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        if unit == q:
            return Reply(
                content="<p>Kirjuta meile.</p><script>post('müük');</script>"
                "<p>Või helista.</p><script>call('kontor');</script>"
            )
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert fake.units[0] == q and len(fake.units) > 1
    assert "mail('sales');" in res.translated and "phone('office');" in res.translated
    assert "post(" not in res.translated and "call(" not in res.translated
    assert res.stats.failed_checks["tags"] >= 1


async def test_whole_html_answer_whose_moved_scripts_share_one_frame_is_cut() -> None:
    """Core C-1 (re-review) through the runner: the engine moves the two phrases that hold two
    scripts with the same code and translates the strings of both. No proof tells the two
    scripts apart, so the whole answer fails the tags check; the text is cut, each script is
    copied, and each phrase keeps its own script.

    MUTATION: the frame step pairs a frame that is not unique (in order) -> observed red.
    """
    q = (
        '<p>Save: <button onclick="x()">S</button><script>note("The file was saved.")</script>'
        ' Delete: <script>note("The file was deleted.")</script></p>'
    )
    whole = (
        '<p>Borrar: <button onclick="x()">S</button>'
        '<script>note("El archivo fue borrado.")</script>'
        ' Guardar: <script>note("El archivo fue guardado.")</script></p>'
    )

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=whole) if unit == q else Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert fake.units[0] == q and len(fake.units) > 1
    assert all("<script" not in u for u in fake.units[1:])
    assert res.stats.failed_checks["tags"] >= 1
    assert res.fallback is None
    saved = res.translated.index('note("The file was saved.")')
    deleted = res.translated.index('note("The file was deleted.")')
    assert res.translated.index("Sävë:") < saved < res.translated.index("Dëlëtë:") < deleted
    assert "archivo" not in res.translated


@pytest.mark.parametrize("script_texts", [False, True])
async def test_whole_html_answer_whose_translation_equals_another_script_body_is_cut(
    script_texts: bool,
) -> None:
    """Check D, B1 (Critical) through the runner: the translation of the first script is equal
    to the source body of the second script (a mixed-language page). Equal body is no proof,
    so the whole answer fails the tags check and the text is cut; each script of the served
    document keeps its own body, in its own place. (Before fix E1 the two scripts were served
    exchanged, with one engine call and no mark.)

    MUTATION: step 4 of _pair pairs by equal body with no Counter test -> observed red.
    """
    q = '<p>Language: <script>label("Spanish")</script> or <script>label("Español")</script></p>'
    whole = '<p>Idioma: <script>label("Español")</script> o <script>label("Español")</script></p>'

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=whole) if unit == q else Reply()

    config = Config(llm_url="http://e", llm_model="m", html_script_texts=script_texts)
    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply), config=config)
    assert fake.units[0] == q and len(fake.units) > 1
    assert res.stats.failed_checks["tags"] >= 1
    first = res.translated.index('<script>label("Spanish")</script>')
    second = res.translated.index('<script>label("Español")</script>')
    assert first < second
    assert res.translated.count("<script>") == 2


async def test_an_error_in_the_script_fix_fails_the_tags_check_with_one_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Ruling 20: an exception in fix_scripts counts as a failed tags check; the WARNING names
    the exception type only.

    MUTATION: the exception of fix_scripts is not caught -> observed red.
    MUTATION: a None from fix_scripts serves done.text -> observed red.
    """
    q = '<p>Choose a tool.</p><script>alert("Item removed from the list.");</script>'

    def broken(source: str, answer: str, *, texts: bool) -> str | None:
        raise ValueError("secret text of the page")

    monkeypatch.setattr(runner, "fix_scripts", broken)
    with caplog.at_level(logging.WARNING, logger="ltbridge.split"):
        res, fake = await run(q, fmt="html")
    assert res.stats.failed_checks["tags"] >= 1 and len(fake.units) > 1
    lines = [r.getMessage() for r in caplog.records if "script fix" in r.getMessage()]
    assert lines and all("ValueError" in m and "secret" not in m for m in lines)


async def test_a_script_fix_output_that_fails_the_checks_fails_the_tags_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scripts F9: the output of fix_scripts is checked again; an output that fails the checks
    (here: it drops the end tag of the paragraph) counts as a failed tags check, and the runner
    repairs. ``fix_scripts`` is patched to give such an output: it is not a check.

    MUTATION: the output of fix_scripts is not checked again -> observed red.
    """
    q = '<p>Choose a tool.</p><script>alert("Item removed from the list.");</script>'
    calls: list[str] = []

    def drops_a_tag(source: str, answer: str, *, texts: bool) -> str | None:
        calls.append(answer)
        return answer.replace("</p>", "", 1)

    monkeypatch.setattr(runner, "fix_scripts", drops_a_tag)
    res, fake = await run(q, fmt="html")
    assert calls and len(fake.units) > 1
    assert res.stats.failed_checks["tags"] >= 1
    assert res.translated.count("</p>") == 1


async def test_whole_html_answer_with_changed_script_code_gets_the_source_script() -> None:
    """The answer renames the function f to g: the code is not the code of the source, so the
    script of the result is the script of q. The text outside the script stays translated.

    MUTATION: proof D off (return [done.text] in place of fix_scripts) -> observed red.
    """
    q = (
        '<p>Choose a tool.</p><script>var n = "Remove"; '
        'function f() { alert("Item removed from the list."); }</script>'
    )
    answer = (
        '<p>Vali tööriist.</p><script>var n = "Eemalda"; '
        'function g() { alert("Kirje eemaldati loendist."); }</script>'
    )
    res, fake = await run(
        q, fmt="html", engine=FakeEngine(reply=lambda u, p: Reply(content=answer))
    )
    assert res.translated == (
        '<p>Vali tööriist.</p><script>var n = "Remove"; '
        'function f() { alert("Item removed from the list."); }</script>'
    )
    assert len(fake.units) == 1 and res.fallback is None and res.stats.failed_checks == {}


async def test_whole_html_answer_keeps_the_source_body_of_a_template_and_a_json_script() -> None:
    """Task 5 (deferred minor): proof D end to end for scripts that are not JavaScript and not
    JSON-LD. The answer translates a ``text/template`` body and a string of an
    ``application/json`` body; also with script texts on, each one gets its source body, and
    the request is served with one call.

    MUTATION: a script of kind None keeps the answer body -> observed red.
    """
    template = '<script type="text/template"><li>Item was added to the cart.</li></script>'
    state = '<script type="application/json">{"note": "Item was added to the cart."}</script>'
    q = f"<p>Choose a tool.</p>{template}{state}"
    answer = (
        '<p>Vali tööriist.</p><script type="text/template"><li>Kirje lisati korvi.</li></script>'
        '<script type="application/json">{"note": "Kirje lisati korvi."}</script>'
    )
    on = Config(llm_url="http://e", llm_model="m", html_script_texts=True)
    res, fake = await run(
        q, fmt="html", config=on, engine=FakeEngine(reply=lambda u, p: Reply(content=answer))
    )
    assert res.translated == f"<p>Vali tööriist.</p>{template}{state}"
    assert len(fake.units) == 1 and res.fallback is None and res.stats.failed_checks == {}


def _add_closers(text: str) -> str:
    """Close every ``<li>`` and ``<p>`` after its text run, as an engine that writes the
    optional end tags does."""
    return re.sub(r"<(li|p)>([^<]*)", lambda m: f"<{m[1]}>{m[2]}</{m[1]}>", text)


async def test_cut_html_answers_adding_optional_end_tags_pass() -> None:
    # E2: the source leaves out </li> and </p>; every answer adds them. An added end tag can
    # only close an element early, so each unit passes at its first call.
    blocks: list[str] = []
    while sum(len(b) for b in blocks) < 20000:
        i = len(blocks)
        blocks.append(
            f"<p>{paragraph(i)}\n<ul><li>{paragraph(i + 500, 1)}<li>{paragraph(i + 900, 1)}</ul>\n"
        )
    q = "".join(blocks)
    assert "</li>" not in q and "</p>" not in q

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content=_add_closers(fake_translate(unit)))

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert res.stats.units_cut > 2  # cut
    assert len(fake.units) == res.stats.units_cut  # one engine call for each unit
    assert res.stats.repairs == 0
    assert res.stats.failed_checks == {}
    assert res.fallback is None
    assert "</li>" in res.translated and "</p>" in res.translated


@pytest.mark.parametrize(
    ("extra", "dropped"),
    [
        (" Next --> page.", "-->"),
        (" <title>Name</title> end.", "</title>"),
    ],
    ids=["comment-closer", "title-end-tag"],
)
async def test_cut_html_unit_answer_dropping_a_marker_fails_at_the_unit(
    extra: str, dropped: str
) -> None:
    # E3: the unit holds a "-->" or a "</title>"; its first answer drops it. The unit check is
    # two-sided, so that unit fails there and is repaired. The join's marker rule is one-sided
    # and would not see a dropped marker.
    q = "\n".join(f"<p>{paragraph(i)}{extra if i == 0 else ''}</p>" for i in range(70))
    marker = "P0x "
    bad_calls = 0

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        nonlocal bad_calls
        if marker in unit and dropped in unit and bad_calls == 0:
            bad_calls += 1
            return Reply(content=fake_translate(unit).replace(dropped, "", 1))
        return Reply()

    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=reply))
    assert len(fake.units) > 2  # cut
    assert bad_calls == 1
    assert res.stats.failed_checks.get("tags", 0) >= 1
    assert res.stats.repairs >= 1
    assert res.fallback is None
    assert res.translated == fake_translate(q)


# --- "</" and a letter with no ">" after it: text, whatever the letter -----------------------

_AND_OR = "and</or"
_AND_OR_RU = "и</или"


def _and_or_reply(unit: str, payload: dict[str, Any]) -> Reply:
    """Answer ``и</или`` in place of ``and</or``, the rest as :func:`fake_translate` does."""
    return Reply(content=fake_translate(unit.replace(_AND_OR, _AND_OR_RU)))


async def test_whole_tagless_and_or_answered_in_cyrillic_passes() -> None:
    # F1: "</or" has no ">" after it, so it is text, and so is "</или". The browser shows the
    # same text for both: no repair, no mark.
    q = "Choose red and</or blue. Then take the next one."
    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=_and_or_reply))
    assert len(fake.units) == 1  # one engine call
    assert res.fallback is None
    assert res.stats.repairs == 0
    assert res.translated == fake_translate(q.replace(_AND_OR, _AND_OR_RU))


async def test_cut_and_or_answered_in_cyrillic_passes() -> None:
    # F2: a cut html request (no ">" anywhere) whose first unit holds "and</or".
    q = "P0x Choose red and</or blue. " + long_text(20000)
    assert ">" not in q
    res, fake = await run(q, fmt="html", engine=FakeEngine(reply=_and_or_reply))
    assert res.stats.units_cut > 2  # cut
    assert res.stats.failed_checks == {}
    assert res.stats.repairs == 0
    assert res.fallback is None
    assert len(fake.units) == res.stats.units_cut  # one engine call for each unit
    assert sum(_AND_OR in u for u in fake.units) == 1  # in one unit
    assert res.translated == fake_translate(q.replace(_AND_OR, _AND_OR_RU))


# --- text requests are untouched --------------------------------------------------------------


async def test_text_request_answer_starting_with_a_comment_opener_is_unaffected() -> None:
    q = "Hello world. The weather is fine today."

    def reply(unit: str, payload: dict[str, Any]) -> Reply:
        return Reply(content="<!-- " + fake_translate(unit))

    res, fake = await run(q, fmt="text", engine=FakeEngine(reply=reply))
    assert len(fake.units) == 1
    assert res.fallback is None
    assert res.translated == "<!-- " + fake_translate(q)


# --- a comment at the start or end of q, copied by the engine -------------------------------


@pytest.mark.parametrize(
    "q",
    [
        _NOTE + " Hello world. The weather is fine.",
        "Hello world. The weather is fine. " + _NOTE,
        _NOTE + " hello world. the weather is fine.",
        "hello world. the weather is fine. " + _NOTE,
        "<!-- NOTE --> HELLO WORLD. THE WEATHER IS FINE.",
        "HELLO WORLD. THE WEATHER IS FINE. <!-- NOTE -->",
        _NOTE + "<p>Hello world.</p>",
        "<p>Hello world.</p>" + _NOTE,
        "Hello world.\n" + _NOTE + "\n",
    ],
)
async def test_edge_comment_copied_by_the_engine_passes(q: str) -> None:
    res, fake = await run(q, fmt="html")
    assert len(fake.units) == 1
    assert res.fallback is None
    assert res.translated == fake_translate(q)


@pytest.mark.parametrize("where", ["start", "end"])
@pytest.mark.parametrize("lower", [False, True])
async def test_edge_comment_of_a_cut_text_copied_passes(where: str, lower: bool) -> None:
    body = long_text(20000)
    if lower:
        body = body.lower()
    q = _NOTE + "\n\n" + body if where == "start" else body + "\n\n" + _NOTE
    res, fake = await run(q, fmt="html")
    assert len(fake.units) > 2
    assert res.fallback is None
    assert res.translated == fake_translate(q)

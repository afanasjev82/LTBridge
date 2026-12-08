from ltbridge.core.segments import (
    KIND_HTML,
    KIND_RUN,
    KIND_TEXT,
    Segment,
    copy,
    edge_split,
    render_answer,
    sent_text,
    unit,
)


def test_edge_split_covers_text() -> None:
    assert edge_split("  Hi.\n", KIND_TEXT) == [copy("  "), Segment("Hi.", True), copy("\n")]
    assert edge_split("Hi", KIND_TEXT) == [Segment("Hi", True)]


def test_unit_without_letters_is_copied() -> None:
    assert unit("123 \u2014 45", KIND_TEXT).send is False
    assert unit("<b>1</b>", KIND_HTML).send is False and unit("&amp;", KIND_RUN).send is False
    assert unit("<b>a</b>", KIND_HTML).send is True


def test_render_answer_strips_edges() -> None:
    assert render_answer(Segment("x", True), "  y \n") == "y"


def test_render_run_escapes_amp_lt_gt_only() -> None:
    assert render_answer(Segment("x", True, KIND_RUN), ' a < b & "c" ') == 'a &lt; b &amp; "c"'


def test_sent_text_run_decodes_entities() -> None:
    assert sent_text(Segment("x&amp;y&nbsp;", True, KIND_RUN)) == "x&y\xa0"
    assert sent_text(Segment("x&amp;y", True, KIND_HTML)) == "x&amp;y"

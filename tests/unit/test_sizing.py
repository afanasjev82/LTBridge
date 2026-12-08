from ltbridge.core import sizing as s


def test_budget_rules() -> None:
    assert s.budget(None, 0) is None and s.budget(0, 0) is None
    assert s.budget(32768, 8192) == 8192 and s.budget(32768, 0) == 32768
    assert (
        s.budget(None, 8192) == 8192 and s.budget(4096, 8192) == 4096 and s.budget(0, 8192) == 8192
    )


def test_prompt_share_8192_is_1820() -> None:
    assert s.prompt_share(8192, 3.5) == 1820


def test_fits_by_bytes_counts_utf8_bytes() -> None:
    assert s.fits_by_bytes("a" * 1564, 1820) and not s.fits_by_bytes("a" * 1565, 1820)
    assert s.fits_by_bytes("я" * 782, 1820) and not s.fits_by_bytes("я" * 783, 1820)
    assert s.utf8_len("\U0001f600") == 4 and s.byte_count("ab") == 258


def test_piece_chars() -> None:
    assert s.piece_chars(1820, 10000, 4000) == 3910
    assert s.piece_chars(200, 10000, 4000) == 1 and s.piece_chars(1820, 10, 0) == 15640


def test_first_call_cap() -> None:
    assert s.first_call_cap(16384, 8192, 7000) == 1192
    assert s.first_call_cap(1000, 8192, 7000) == 1000
    assert s.first_call_cap(None, 8192, 7000) is None
    assert (
        s.first_call_cap(16384, None, 7000) == 16384
        and s.first_call_cap(16384, 8192, None) == 16384
    )


def test_unit_cap() -> None:
    assert s.unit_cap(1000, 8192, 3.5, 64) == 3500
    assert s.unit_cap(2000, 8192, 3.5, 64) == 6192
    assert s.unit_cap(10, None, 3.5, 64) == 64


def test_unit_cap_unknown_budget_bounded_by_llm_max_tokens() -> None:
    assert s.unit_cap(2658, None, 3.5, 64, 4096) == 4096
    assert s.unit_cap(2658, None, 3.5, 64, 0) == 9303
    assert s.unit_cap(2658, None, 3.5, 64) == 9303
    assert s.unit_cap(10, None, 3.5, 64, 4096) == 64
    assert s.unit_cap(10, None, 3.5, 64, 32) == 32  # the operator's ceiling wins over the floor
    # A known budget stays the bound; llm_max_tokens does not apply then.
    assert s.unit_cap(2000, 8192, 3.5, 64, 1000) == 6192


def test_caps_clamp_to_one_when_the_budget_is_spent() -> None:
    assert s.unit_cap(8192, 8192, 3.5, 64) == 1
    assert s.unit_cap(9000, 8192, 3.5, 64) == 1
    assert s.first_call_cap(16384, 8192, 9000) == 1
    assert s.length_retry_cap(9000, 8192, 3.5, 16384) == 1


def test_prompt_share_negative_expansion_reads_as_zero() -> None:
    assert s.prompt_share(8192, -1.0) == 8192
    assert s.prompt_share(8192, 0.0) == 8192


def test_length_retry_cap() -> None:
    assert s.length_retry_cap(600, 8192, 3.5, 16384) == 2100
    assert s.length_retry_cap(2000, 8192, 3.5, 16384) == 6192
    assert s.length_retry_cap(600, None, 3.5, 16384) == 2100
    assert s.length_retry_cap(600, None, 3.5, 1000) == 1000
    assert s.length_retry_cap(600, None, 3.5, 0) == 2100

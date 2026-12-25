"""The last step of an answer: strip it, or copy the style of the source to it.

``improve_formatting`` was extracted from app.py's ``_improve_formatting`` (pure cut-paste,
renamed to drop the leading underscore now that it lives in its own public module).
"""

from __future__ import annotations

_PUNCTUATION = set("!?.,;。")


def improve_formatting(source: str, translation: str) -> str:
    """Post-process translation output to align punctuation and case with source.

    Direct port of improve_formatting() in LTEngine's main.rs.
    """
    t = translation.strip()

    if not source:
        return ""
    if not t:
        return source

    q_last = source[-1]
    t_last = t[-1]

    if q_last in _PUNCTUATION:
        if q_last != t_last:
            if t_last in _PUNCTUATION:
                t = t[:-1]
            t += q_last
    elif t_last in _PUNCTUATION:
        t = t[:-1]

    if source.islower():
        t = t.lower()
    elif source.isupper():
        t = t.upper()
    elif source and t:
        if source[0].islower() and t[0].isupper():
            t = t[0].lower() + t[1:]
        elif source[0].isupper() and t[0].islower():
            t = t[0].upper() + t[1:]

    return t.strip()


def finish(source: str, translation: str, *, copy_style: bool) -> str:
    """The text that a client gets for ``translation``, the answer to the whole text ``source``.

    Without ``copy_style`` it is the answer as the engine wrote it, stripped at both ends. With
    it, :func:`improve_formatting` copies the last mark and the case of ``source``. Both give
    ``""`` for an empty source, and the source as it came for an empty answer.
    """
    if copy_style:
        return improve_formatting(source, translation)
    if not source:
        return ""
    return translation.strip() or source

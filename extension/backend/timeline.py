"""Append-only branch events and plain-text transmission highlights."""

from __future__ import annotations

import unicodedata
from copy import deepcopy
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Literal, NamedTuple


Kind = Literal['dialogue', 'narration', 'thought']
_SURFACE_FIELDS = frozenset(('actor', 'act', 'object', 'place', 'time', 'intent'))
# Fixed expressions used by the transmission renderer.
_RENDER_WORDS = frozenset(('按规定', '可能', '也许', '听说', '早有迹象'))
_TRAILING_PARTICLES = frozenset(('的', '了'))


class _Token(NamedTuple):
    key: str
    start: int
    end: int


def _content(char: str) -> bool:
    return not char.isspace() and unicodedata.category(char)[0] not in 'PCZ'


def _word_char(char: str) -> bool:
    return unicodedata.category(char)[0] in 'LN' and not unicodedata.name(char, '').startswith(
        ('CJK ', 'HIRAGANA ', 'KATAKANA ', 'HANGUL ', 'IDEOGRAPHIC ')
    )


def _tokens(text: str, words: tuple[str, ...]) -> list[_Token]:
    tokens = []
    start = 0
    while start < len(text):
        char = text[start]
        if not _content(char):
            start += 1
            continue
        word = next((word for word in words if text.startswith(word, start)), None)
        end = start + (len(word) if word else 1)
        if word is None and _word_char(char):
            while end < len(text) and (
                _word_char(text[end]) or unicodedata.category(text[end]).startswith('M')
            ):
                end += 1
        else:
            while end < len(text) and unicodedata.category(text[end]).startswith('M'):
                end += 1
        tokens.append(_Token(unicodedata.normalize('NFC', text[start:end]), start, end))
        start = end
    return tokens


def _surface_words(records: list[dict[str, Any]]) -> tuple[tuple[str, ...], set[str]]:
    words = set(_RENDER_WORDS)
    omitted = set()
    for record in records:
        for diff in record.get('diffs', ()):
            if diff['field'] not in _SURFACE_FIELDS:
                continue
            before, after = diff['before'], diff['after']
            for value in (before, after):
                if isinstance(value, str) and len(value) > 1 and all(map(_content, value)):
                    words.add(value)
            if isinstance(before, str) and before and not after:
                omitted.add(unicodedata.normalize('NFC', before))
    # Let the matcher align a surviving shorter form inside a longer phrase.
    words = {word for word in words if not any(other != word and other in word for other in words)}
    return tuple(sorted(words, key=lambda word: (-len(word), word))), omitted


def _changed_ranges(tokens: list[_Token]) -> list[tuple[int, int]]:
    ranges = []
    start = 0
    while start < len(tokens):
        end = start + 1
        while end < len(tokens) and tokens[end - 1].end == tokens[end].start:
            end += 1
        last = end
        while last > start + 1 and tokens[last - 1].key in _TRAILING_PARTICLES:
            last -= 1
        ranges.append((tokens[start].start, tokens[last - 1].end))
        start = end
    return ranges


def _omission_anchor(tokens: list[_Token], pivot: int) -> tuple[int, int] | None:
    # Prefer the next visible word. With unsegmented CJK text, take a short
    # contiguous fragment and stop at punctuation or a known word boundary.
    for index, step in ((pivot, 1), (pivot - 1, -1)):
        if not 0 <= index < len(tokens):
            continue
        token = tokens[index]
        if token.key in _TRAILING_PARTICLES and 0 <= index + step < len(tokens):
            index += step
            token = tokens[index]
        start, end = token.start, token.end
        if len(token.key) == 1 and not _word_char(token.key) and token.key.isalpha():
            for _ in range(3):
                index += step
                if not 0 <= index < len(tokens):
                    break
                next_token = tokens[index]
                if len(next_token.key) != 1 or not next_token.key.isalpha() or _word_char(next_token.key):
                    break
                if next_token.key in _TRAILING_PARTICLES:
                    break
                if step == 1 and next_token.start == end:
                    end = next_token.end
                elif step == -1 and next_token.end == start:
                    start = next_token.start
                else:
                    break
        return start, end
    return None


def _spans(text: str, evidence: dict[str, Any]) -> list[dict[str, int]]:
    # source_text is the chain's origin. original is the input to this hop.
    source = evidence.get('original')
    if not isinstance(source, str):
        return []
    words, omitted = _surface_words([evidence])
    before, after = _tokens(source, words), _tokens(text, words)
    before_keys = [token.key for token in before]
    after_keys = [token.key for token in after]
    if ''.join(before_keys) == ''.join(after_keys):
        return []

    changes = [
        opcode for opcode in SequenceMatcher(None, before_keys, after_keys, autojunk=False).get_opcodes()
        if opcode[0] != 'equal'
    ]
    added = {index for _, _, _, start, end in changes for index in range(start, end)}
    ranges = [
        span for _, _, _, start, end in changes for span in _changed_ranges(after[start:end])
    ]
    recorded_fields = bool(evidence.get('diffs'))
    for kind, first, last, pivot, _ in changes:
        if kind != 'delete' or pivot - 1 in added or pivot in added:
            continue
        if added and recorded_fields:
            removed = ''.join(before_keys[first:last])
            if not any(word in removed for word in omitted):
                continue
        anchor = _omission_anchor(after, pivot)
        if anchor is not None and not any(anchor[0] < end and start < anchor[1] for start, end in ranges):
            ranges.append(anchor)

    return [{'start': start, 'end': end} for start, end in sorted(ranges)]


@dataclass(frozen=True)
class _Event:
    role: str | None
    payload: dict[str, Any]


@dataclass
class Timeline:
    _events: list[_Event] = field(default_factory=list)

    def append(
        self,
        stage_id: str,
        kind: Kind,
        speaker: str,
        text: str,
        evidence: dict[str, Any] | None = None,
        *,
        role: str | None = None,
        line_id: str | None = None,
    ) -> str:
        if (kind == 'thought') != (role is not None):
            raise ValueError('Only thought events have a required role scope')
        seq = len(self._events) + 1
        event_id = line_id if line_id is not None else f'{stage_id}-{kind}-{seq}'
        if evidence is not None:
            evidence = deepcopy(evidence)
            evidence['spans'] = _spans(text, evidence)
        self._events.append(_Event(role, {
            'id': event_id,
            'seq': seq,
            'stage_id': stage_id,
            'kind': kind,
            'speaker': speaker,
            'text': text,
            'evidence': evidence,
        }))
        return event_id

    def view(self, role: str) -> list[dict[str, Any]]:
        return [
            deepcopy(event.payload) for event in self._events
            if event.role is None or event.role == role
        ]

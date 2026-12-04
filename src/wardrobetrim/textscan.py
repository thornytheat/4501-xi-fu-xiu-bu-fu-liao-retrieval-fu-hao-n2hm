from dataclasses import dataclass
from itertools import pairwise
import re
import unicodedata as ud


BLOCKS = re.compile(r'[\u3400-\u9fff]+|[^\W_]+(?:[.\-/][^\W_]+)*', re.UNICODE)


@dataclass(frozen=True, slots=True)
class Piece:
    term: str
    start: int
    end: int


def map_text(source):
    letters, spans = [], []
    end = start = 0
    while start < len(source):
        end = start + 1
        while end < len(source) and ud.category(source[end]).startswith('M'):
            end += 1
        folded = ud.normalize('NFKC', source[start:end]).casefold()
        letters.append(folded)
        spans.extend([(start, end)] * len(folded))
        start = end
    return ''.join(letters), spans


def is_ideograph(letter):
    return '\u3400' <= letter <= '\u9fff'


def scan(source):
    text, positions = map_text(source)
    result = []
    for match in BLOCKS.finditer(text):
        term = match.group()
        first, last = match.span()
        result.append(Piece(term, positions[first][0], positions[last - 1][1]))
        if len(term) > 2 and all(map(is_ideograph, term)):
            for offset, letters in enumerate(pairwise(term), first):
                result.append(Piece(''.join(letters), positions[offset][0], positions[offset + 1][1]))
    return tuple(result)


def normalize(value):
    body, _ = map_text(value)
    return ' '.join(body.split())


def tokens(value):
    return tuple(dict.fromkeys(piece.term for piece in scan(value)))

"""Locate a short quote among source passages, tolerating PDF extraction noise and small
copying slips by the model.

Two checks, either is enough:
1. Characters: with everything but letters and digits removed ("P drop = 0.1" matches
   "Pdrop = 0.1"), the quote is contained in the text, or the longest shared run of
   characters covers most of the quote (a slip near the end).
2. Words: at least 80% of the quote's words appear in order inside a stretch of the text
   not much longer than the quote. This accepts a single changed word mid-quote
   ("Dynamic convolutions outperform..." for "DynamicConv outperforms...") while
   rejecting common words scattered across a passage.
"""

import re
import unicodedata
from difflib import SequenceMatcher

MIN_QUOTE_CHARS = 12  # shorter quotes ("0.1", "8 heads") are too ambiguous to locate
FUZZY_RATIO = 0.8
MIN_QUOTE_WORDS = 6
WORD_RATIO = 0.8
MAX_SPAN_FACTOR = 1.5


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKC", text).lower()


def normalize(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", _plain(text))


def words(text: str) -> list[str]:
    return re.findall(r"[0-9a-z]+", _plain(text))


def _chars_match(quote: str, text: str) -> bool:
    q, t = normalize(quote), normalize(text)
    if len(q) < MIN_QUOTE_CHARS:
        return False
    if q in t:
        return True
    m = SequenceMatcher(None, q, t, autojunk=False).find_longest_match(0, len(q), 0, len(t))
    return m.size / len(q) >= FUZZY_RATIO


def _words_match(quote: str, text: str) -> bool:
    q, t = words(quote), words(text)
    if len(q) < MIN_QUOTE_WORDS or not t:
        return False
    max_span = int(len(q) * MAX_SPAN_FACTOR) + 2
    # Slide a window a little longer than the quote across the text; align words inside it.
    for start in range(0, max(1, len(t) - len(q) + 1)):
        window = t[start:start + max_span]
        if window[0] not in q:  # a matching stretch starts on one of the quote's words
            continue
        matched = sum(b.size for b in SequenceMatcher(None, q, window, autojunk=False).get_matching_blocks())
        if matched / len(q) >= WORD_RATIO:
            return True
    return False


def quote_in(quote: str, text: str) -> bool:
    return _chars_match(quote, text) or _words_match(quote, text)


def locate(quote: str, texts: list[str]) -> list[int]:
    """Indexes of the texts that contain the quote."""
    return [i for i, t in enumerate(texts) if quote_in(quote, t)]

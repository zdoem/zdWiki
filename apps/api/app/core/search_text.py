"""Shared, offline text preparation for FTS indexing and queries.

Only the disposable search index receives segmented text. Markdown and the
display fields retain their original content, including Thai combining marks.
"""

import re
import unicodedata

from pythainlp.tokenize import word_tokenize


# Bump when segmentation or the bundled dictionary changes; existing indexes
# must be migrated with the same text preparation as incoming queries.
SEARCH_TEXT_VERSION = "thai-newmm-5.4.0-v1"
_THAI_RUN = re.compile(r"([\u0e00-\u0e7f]+)")


def search_tokens(text: str) -> list[str]:
    tokens = []
    for run in _THAI_RUN.split(text):
        parts = (
            word_tokenize(run, engine="newmm", keep_whitespace=False)
            if _THAI_RUN.fullmatch(run)
            else [run]
        )
        for part in parts:
            # Unlike regex \w, Unicode M includes Thai vowels and tone marks.
            # Keep hyphenated/underscored English terms as quoted FTS phrases.
            cleaned = "".join(
                char if unicodedata.category(char)[0] in "LNM"
                or unicodedata.category(char) == "Co" or char in "-_" else " "
                for char in part
            )
            tokens.extend(
                token for token in cleaned.split()
                if any(unicodedata.category(char)[0] in "LN"
                       or unicodedata.category(char) == "Co" for char in token)
            )
    return tokens


def index_text(text: str | None) -> str:
    return " ".join(search_tokens(text or ""))

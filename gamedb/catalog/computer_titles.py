"""Computer title spellings shared by the roster and disk matchers."""

import re
import unicodedata


def title_first(value):
    # Both (The) and trailing articles occur on European game lists.
    match = re.fullmatch(r"(.+?)(?:,\s*(the|an|a)|\s+\((The|An|A)\))", value, re.IGNORECASE)
    return (match[2] or match[3]) + " " + match[1] if match else value


def name_key(title):
    name = unicodedata.normalize("NFKC", title_first(title or "")).casefold().replace("ø", "o")
    return "".join(c for c in name if c.isalnum() or c == "+")

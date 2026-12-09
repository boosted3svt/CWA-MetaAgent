"""Extract checksum-valid ISBN candidates from labeled front matter."""

import re

LABEL = re.compile(
    r"\bISBN(?:[- ](?:13|10))?\s*[:\u00a0 ]*"
    r"((?:[0-9][ \t\u00a0-]*){12}[0-9]|(?:[0-9][ \t\u00a0-]*){9}[0-9Xx])"
    r"(?![ \t\u00a0-]*[0-9Xx])",
    re.IGNORECASE,
)


def canonical(value):
    compact = re.sub(r"[-\s]", "", value).upper()
    if re.fullmatch(r"[0-9]{9}[0-9X]", compact):
        digits = [10 if digit == "X" else int(digit) for digit in compact]
        if sum((10 - i) * digit for i, digit in enumerate(digits)) % 11:
            return None
        compact = "978" + compact[:9]
        return compact + str((-sum(int(d) * (1, 3)[i % 2] for i, d in enumerate(compact))) % 10)
    if re.fullmatch(r"97[89][0-9]{10}", compact):
        if sum(int(d) * (1, 3)[i % 2] for i, d in enumerate(compact)) % 10 == 0:
            return compact
    return None


def extract(text):
    return sorted({isbn for match in LABEL.finditer(text) if (isbn := canonical(match[1]))})

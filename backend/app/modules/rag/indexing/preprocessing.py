import re
import unicodedata

PREPROCESSING_VERSION = "infera-clean-v1"
_HORIZONTAL_WHITESPACE = re.compile(r"[ \t\f\v]+")
_EXCESS_BLANK_LINES = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)+")
_TRAILING_LINE_WHITESPACE = re.compile(r"[ \t]+\n")
_INLINE_CODE = re.compile(r"(`+.*?`+)")


def _normalize_horizontal_whitespace(text: str) -> str:
    lines = []
    in_fenced_code = False
    for line in text.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            in_fenced_code = not in_fenced_code
            lines.append(line)
            continue
        if in_fenced_code or len(line) - len(stripped) >= 4:
            lines.append(line)
            continue
        leading = line[: len(line) - len(stripped)]
        segments = _INLINE_CODE.split(stripped)
        for index in range(0, len(segments), 2):
            segments[index] = _HORIZONTAL_WHITESPACE.sub(" ", segments[index])
        lines.append(leading + "".join(segments))
    return "\n".join(lines)


def preprocess_page_text(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.replace("\x00", "").lstrip("\ufeff")
    normalized = "".join(
        character
        for character in normalized
        if character in "\n\t" or unicodedata.category(character) != "Cc"
    )
    normalized = _normalize_horizontal_whitespace(normalized)
    normalized = _TRAILING_LINE_WHITESPACE.sub("\n", normalized)
    normalized = _EXCESS_BLANK_LINES.sub("\n\n", normalized)
    return normalized.strip()

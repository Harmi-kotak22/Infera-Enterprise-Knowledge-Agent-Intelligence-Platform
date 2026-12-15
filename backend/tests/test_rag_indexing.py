import re

from app.modules.rag.indexing.chunking import chunk_page
from app.modules.rag.indexing.preprocessing import preprocess_page_text


class WhitespaceTokenizer:
    model_max_length = 512

    def num_special_tokens_to_add(self, pair: bool = False) -> int:
        return 2

    def __call__(
        self,
        text: str,
        *,
        add_special_tokens: bool,
        return_offsets_mapping: bool,
        truncation: bool,
    ) -> dict[str, list]:
        matches = list(re.finditer(r"\S+", text))
        return {
            "input_ids": list(range(len(matches))),
            "offset_mapping": [(match.start(), match.end()) for match in matches],
        }


def test_preprocess_page_text_preserves_meaningful_content() -> None:
    source = (
        "  A\u030a\tID-42\r\n\r\n\r\nDate: 2025-01-01\x00  "
        "\r\n    code  =  value\r\n`inline  code`"
    )

    assert preprocess_page_text(source) == (
        "Å ID-42\n\nDate: 2025-01-01\n    code  =  value\n`inline  code`"
    )


def test_fixed_size_chunking_keeps_final_window_and_source_offsets() -> None:
    text = "one two three four five"
    chunks = chunk_page(
        text=text,
        page_number=3,
        chunk_size=2,
        chunk_overlap=1,
        strategy="FIXED_SIZE",
        preprocessing_version="infera-clean-v1",
        tokenizer=WhitespaceTokenizer(),
    )

    assert [chunk.token_count for chunk in chunks] == [2, 2, 2, 2]
    assert chunks[-1].content.strip() == "four five"
    assert chunks[0].source_spans == [
        {"page_number": 3, "start_char": 0, "end_char": 8}
    ]
    assert all(chunk.page_start == chunk.page_end == 3 for chunk in chunks)


def test_recursive_chunking_prefers_paragraph_boundaries() -> None:
    text = "one two\n\nthree four five six"
    chunks = chunk_page(
        text=text,
        page_number=1,
        chunk_size=4,
        chunk_overlap=0,
        strategy="RECURSIVE",
        preprocessing_version="infera-clean-v1",
        tokenizer=WhitespaceTokenizer(),
    )

    assert [chunk.content.strip() for chunk in chunks] == [
        "one two",
        "three four five six",
    ]

import uuid
from itertools import pairwise

import pytest

from apps.api.app.indexing.chunking import ChunkingConfig, RecursivePageChunker
from apps.api.app.indexing.errors import IndexingError
from apps.api.app.indexing.models import SourceUnit


class CharacterCounter:
    def count(self, text: str) -> int:
        return len(text)


def chunker() -> RecursivePageChunker:
    return RecursivePageChunker(
        CharacterCounter(),
        ChunkingConfig(10, 15, 20, 0.2, "chunk-v1", "index-v1", "embed-v1"),
    )


def unit(index: int, page: int, text: str, start: int) -> SourceUnit:
    return SourceUnit(index, page, text, start, start + len(text), "native")


def test_chunking_preserves_page_and_original_ranges() -> None:
    first = "First sentence. Second sentence. Third sentence."
    second = "Another page has its own independent content."
    drafts = chunker().split(
        uuid.UUID(int=1),
        "a" * 64,
        "phase3-extraction-v1",
        [unit(0, 1, first, 0), unit(1, 2, second, len(first) + 2)],
    )
    assert {draft.page_number for draft in drafts} == {1, 2}
    for draft in drafts:
        source = first if draft.page_number == 1 else second
        base = 0 if draft.page_number == 1 else len(first) + 2
        assert draft.text == source[draft.char_start - base : draft.char_end - base]
        assert draft.token_count <= 20


def test_long_unbroken_text_uses_bounded_fallback_and_overlap() -> None:
    drafts = chunker().split(
        uuid.UUID(int=2),
        "b" * 64,
        "phase3-extraction-v1",
        [unit(0, 1, "x" * 55, 0)],
    )
    assert len(drafts) > 2
    assert all(1 <= draft.token_count <= 20 for draft in drafts)
    assert drafts[1].char_start < drafts[0].char_end


def test_chunk_and_vector_ids_are_deterministic_and_versioned() -> None:
    source = [unit(0, 1, "A stable sentence. " * 4, 0)]
    first = chunker().split(uuid.UUID(int=3), "c" * 64, "phase3-extraction-v1", source)
    second = chunker().split(uuid.UUID(int=3), "c" * 64, "phase3-extraction-v1", source)
    changed = RecursivePageChunker(
        CharacterCounter(),
        ChunkingConfig(10, 15, 20, 0.2, "chunk-v2", "index-v2", "embed-v1"),
    ).split(uuid.UUID(int=3), "c" * 64, "phase3-extraction-v1", source)
    assert [draft.id for draft in first] == [draft.id for draft in second]
    assert [draft.vector_id for draft in first] == [draft.vector_id for draft in second]
    assert first[0].id != changed[0].id
    assert first[0].vector_id != changed[0].vector_id


def test_whitespace_only_units_do_not_create_chunks() -> None:
    with pytest.raises(IndexingError) as captured:
        chunker().split(
            uuid.UUID(int=4),
            "d" * 64,
            "phase3-extraction-v1",
            [unit(0, 1, "   \n\n", 0)],
        )
    assert captured.value.code.value == "CHUNKING_FAILED"


def test_zero_overlap_produces_non_overlapping_ranges() -> None:
    no_overlap = RecursivePageChunker(
        CharacterCounter(),
        ChunkingConfig(10, 15, 20, 0, "chunk-v1", "index-v1", "embed-v1"),
    )
    drafts = no_overlap.split(
        uuid.UUID(int=5),
        "e" * 64,
        "phase3-extraction-v1",
        [unit(0, 1, "x" * 55, 0)],
    )
    assert all(
        current.char_end == following.char_start
        for current, following in pairwise(drafts)
    )

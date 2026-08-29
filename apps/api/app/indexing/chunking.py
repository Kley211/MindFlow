import re
import uuid
from dataclasses import dataclass

from .errors import IndexingError, IndexingErrorCode
from .models import ChunkDraft, SourceUnit
from .tokenization import TokenCounter

CHUNK_NAMESPACE = uuid.UUID("238a1ae7-d4d5-51ef-b7a4-474e7e8bf27b")
VECTOR_NAMESPACE = uuid.UUID("9c750969-8c8c-5a83-ad6a-d4cab31afbc8")


@dataclass(frozen=True)
class ChunkingConfig:
    min_tokens: int
    target_tokens: int
    max_tokens: int
    overlap_ratio: float
    chunking_version: str
    index_version: str
    embedding_model: str


class RecursivePageChunker:
    _boundaries = (
        re.compile(r"\n\s*\n"),
        re.compile(r"\n"),
        re.compile(r"(?<=[.!?。！？；;])"),
        re.compile(r"\s+"),
    )

    def __init__(self, counter: TokenCounter, config: ChunkingConfig) -> None:
        self.counter = counter
        self.config = config

    def split(
        self,
        document_id: uuid.UUID,
        source_checksum: str,
        extraction_version: str,
        units: list[SourceUnit],
    ) -> list[ChunkDraft]:
        drafts: list[ChunkDraft] = []
        for unit in units:
            self._validate_unit(unit)
            for local_start, local_end in self._split_text(unit.text):
                text = unit.text[local_start:local_end]
                if not text.strip():
                    continue
                char_start = unit.char_start + local_start
                char_end = unit.char_start + local_end
                chunk_index = len(drafts)
                identity = "|".join(
                    (
                        str(document_id),
                        source_checksum,
                        extraction_version,
                        self.config.chunking_version,
                        str(unit.page_number),
                        str(char_start),
                        str(char_end),
                        str(chunk_index),
                    )
                )
                chunk_id = uuid.uuid5(CHUNK_NAMESPACE, identity)
                vector_id = str(
                    uuid.uuid5(
                        VECTOR_NAMESPACE,
                        "|".join(
                            (
                                str(chunk_id),
                                self.config.embedding_model,
                                self.config.index_version,
                            )
                        ),
                    )
                )
                drafts.append(
                    ChunkDraft(
                        id=chunk_id,
                        page_number=unit.page_number,
                        chunk_index=chunk_index,
                        text=text,
                        char_start=char_start,
                        char_end=char_end,
                        token_count=self.counter.count(text),
                        vector_id=vector_id,
                    )
                )
        if not drafts:
            raise IndexingError(
                IndexingErrorCode.CHUNKING_FAILED,
                "The extracted document did not contain indexable text.",
            )
        return drafts

    def _validate_unit(self, unit: SourceUnit) -> None:
        if unit.char_end != unit.char_start + len(unit.text):
            raise IndexingError(
                IndexingErrorCode.EXTRACTION_ARTIFACT_INVALID,
                "The extraction artifact contains an invalid character range.",
            )

    def _split_text(self, text: str) -> list[tuple[int, int]]:
        if not text:
            return []
        spans: list[tuple[int, int]] = []
        start = 0
        while start < len(text):
            remaining = text[start:]
            if self.counter.count(remaining) <= self.config.max_tokens:
                spans.append((start, len(text)))
                break
            max_end = self._largest_end(text, start, self.config.max_tokens)
            target_end = self._largest_end(text, start, self.config.target_tokens)
            end = self._preferred_boundary(text, start, target_end, max_end)
            if end <= start:
                end = max_end
            spans.append((start, end))
            next_start = self._overlap_start(text, start, end)
            start = next_start if next_start > start else end
        return spans

    def _largest_end(self, text: str, start: int, token_limit: int) -> int:
        low = start + 1
        high = len(text)
        best = low
        while low <= high:
            middle = (low + high) // 2
            if self.counter.count(text[start:middle]) <= token_limit:
                best = middle
                low = middle + 1
            else:
                high = middle - 1
        return best

    def _preferred_boundary(
        self, text: str, start: int, target_end: int, max_end: int
    ) -> int:
        for pattern in self._boundaries:
            boundaries = [
                match.end()
                for match in pattern.finditer(text, start, max_end)
                if match.end() > start
            ]
            before = [value for value in boundaries if value <= target_end]
            if before:
                candidate = before[-1]
                if self.counter.count(text[start:candidate]) >= self.config.min_tokens:
                    return candidate
            after = [value for value in boundaries if value > target_end]
            if after:
                return after[0]
        return max_end

    def _overlap_start(self, text: str, start: int, end: int) -> int:
        if self.config.overlap_ratio == 0:
            return end
        chunk_tokens = self.counter.count(text[start:end])
        overlap_tokens = max(1, round(chunk_tokens * self.config.overlap_ratio))
        low = start + 1
        high = end
        best = end
        while low <= high:
            middle = (low + high) // 2
            suffix_tokens = self.counter.count(text[middle:end])
            if suffix_tokens <= overlap_tokens:
                best = middle
                high = middle - 1
            else:
                low = middle + 1
        return best

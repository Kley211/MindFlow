from dataclasses import dataclass

from .models import RetrievedChunk


@dataclass(frozen=True)
class EvidenceDecision:
    sufficient: bool
    evidence: tuple[RetrievedChunk, ...]
    reason: str | None = None


class EvidencePolicy:
    def __init__(
        self, min_chunks: int = 1, min_score: float = 0.0, max_chunks_per_page: int = 3
    ) -> None:
        self.min_chunks, self.min_score, self.max_chunks_per_page = (
            min_chunks,
            min_score,
            max_chunks_per_page,
        )

    def evaluate(self, evidence: tuple[RetrievedChunk, ...]) -> EvidenceDecision:
        valid = [item for item in evidence if item.score >= self.min_score]
        counts: dict[int | None, int] = {}
        selected = []
        for item in valid:
            count = counts.get(item.page_number, 0)
            if count >= self.max_chunks_per_page:
                continue
            counts[item.page_number] = count + 1
            selected.append(item)
        chosen = tuple(selected)
        return EvidenceDecision(
            bool(len(chosen) >= self.min_chunks),
            chosen,
            None if len(chosen) >= self.min_chunks else "insufficient_evidence",
        )

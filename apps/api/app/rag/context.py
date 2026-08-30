from .models import Context, RetrievedChunk


class ContextBuilder:
    def __init__(self, token_counter, max_chunks_per_page: int = 3) -> None:
        self.token_counter, self.max_chunks_per_page = (
            token_counter,
            max_chunks_per_page,
        )

    def build(self, evidence: tuple[RetrievedChunk, ...], budget: int) -> Context:
        parts: list[str] = []
        source_map: dict[str, RetrievedChunk] = {}
        counts: dict[int | None, int] = {}
        total = 0
        for index, item in enumerate(evidence, 1):
            if counts.get(item.page_number, 0) >= self.max_chunks_per_page:
                continue
            token_count = self.token_counter.count(item.text)
            if total + token_count > budget:
                continue
            token = f"S{index}"
            source_map[token] = item
            parts.append(f"[{token}] {item.text}")
            counts[item.page_number] = counts.get(item.page_number, 0) + 1
            total += token_count
        return Context("\n\n".join(parts), source_map, total)

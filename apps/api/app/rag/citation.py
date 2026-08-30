from collections.abc import Mapping

from .errors import RagError, RagErrorCode
from .models import Citation, LLMResponse, RetrievedChunk


class CitationBuilder:
    def build(
        self,
        response: LLMResponse,
        source_map: Mapping[str, RetrievedChunk],
        *,
        allow: bool = True,
    ) -> tuple[Citation, ...]:
        if not allow and response.source_tokens:
            raise RagError(
                RagErrorCode.CITATION_INVALID,
                "Citations are not allowed in this answer mode.",
            )
        citations = []
        seen = set()
        for token in response.source_tokens:
            if token in seen:
                continue
            source = source_map.get(token)
            if source is None:
                raise RagError(
                    RagErrorCode.CITATION_INVALID, "The answer cited an unknown source."
                )
            seen.add(token)
            citations.append(
                Citation(
                    token,
                    source.document_id,
                    source.chunk_id,
                    source.document_filename,
                    source.page_number,
                    source.char_start,
                    source.char_end,
                )
            )
        return tuple(citations)

import re
from collections.abc import Sequence
from typing import Protocol

import httpx

from .errors import RagError, RagErrorCode
from .models import Context, LLMResponse


class LLMProvider(Protocol):
    def generate(
        self,
        question: str,
        context: Context | None,
        source_tokens: Sequence[str],
        prompt_version: str,
    ) -> LLMResponse:
        raise NotImplementedError


class OpenAICompatibleLLMProvider:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: float,
        api_key: str | None = None,
    ) -> None:
        self.model = model
        self.client = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            timeout=timeout_seconds,
            headers={"Authorization": f"Bearer {api_key}"} if api_key else None,
            trust_env=False,
        )

    def generate(
        self,
        question: str,
        context: Context | None,
        source_tokens: Sequence[str],
        prompt_version: str,
    ) -> LLMResponse:
        system = "You answer conservatively. In knowledge-base mode cite only source tokens provided in the context."
        user = (
            question
            if context is None
            else f"Question:\n{question}\n\nContext:\n{context.text}\n\nAllowed source tokens: {', '.join(source_tokens)}"
        )
        try:
            response = self.client.post(
                "chat/completions",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": 0,
                },
            )
            response.raise_for_status()
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            usage = payload.get("usage") or {}
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty content")
            raw_tokens = payload.get("source_tokens")
            tokens = (
                tuple(token for token in raw_tokens if isinstance(token, str))
                if isinstance(raw_tokens, list) and raw_tokens
                else tuple(dict.fromkeys(re.findall(r"\bS\d+\b", content)))
            )
            return LLMResponse(
                content.strip(),
                tokens,
                payload.get("model", self.model),
                usage.get("prompt_tokens"),
                usage.get("completion_tokens"),
            )
        except httpx.TimeoutException as exc:
            raise RagError(
                RagErrorCode.LLM_PROVIDER_UNAVAILABLE,
                "The language model timed out.",
                retryable=True,
            ) from exc
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            retryable = isinstance(exc, httpx.HTTPStatusError) and (
                exc.response.status_code == 429 or exc.response.status_code >= 500
            )
            raise RagError(
                RagErrorCode.LLM_PROVIDER_UNAVAILABLE
                if retryable
                else RagErrorCode.LLM_RESPONSE_INVALID,
                "The language model response was unavailable."
                if retryable
                else "The language model returned an invalid response.",
                retryable=retryable,
            ) from exc

    def close(self) -> None:
        self.client.close()

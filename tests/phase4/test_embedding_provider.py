import httpx
import pytest

from apps.api.app.indexing.embedding import OpenAICompatibleEmbeddingProvider
from apps.api.app.indexing.errors import IndexingError


def provider(handler, expected_dimension: int | None = 2):
    instance = OpenAICompatibleEmbeddingProvider(
        "http://embedding.test/v1", "test-model", 1, "secret", expected_dimension
    )
    instance.client.close()
    instance.client = httpx.Client(
        base_url="http://embedding.test/v1/",
        transport=httpx.MockTransport(handler),
        headers={"Authorization": "Bearer secret"},
    )
    return instance


def test_provider_preserves_index_order_and_auth_header() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer secret"
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "data": [
                    {"index": 1, "embedding": [3, 4]},
                    {"index": 0, "embedding": [1, 2]},
                ],
            },
        )

    result = provider(handler).embed(["first", "second"])
    assert result.vectors == ((1.0, 2.0), (3.0, 4.0))


@pytest.mark.parametrize(
    "payload",
    [
        {"model": "wrong-model", "data": [{"index": 0, "embedding": [1, 2]}]},
        {"model": "test-model", "data": []},
        {
            "model": "test-model",
            "data": [{"index": 0, "embedding": ["nan", 2]}],
        },
    ],
)
def test_invalid_embedding_responses_are_rejected(payload) -> None:
    instance = provider(lambda _request: httpx.Response(200, json=payload))
    with pytest.raises(IndexingError) as captured:
        instance.embed(["text"])
    assert captured.value.retryable is False


@pytest.mark.parametrize("status", [429, 500, 503])
def test_transient_provider_errors_are_retryable(status: int) -> None:
    instance = provider(lambda _request: httpx.Response(status))
    with pytest.raises(IndexingError) as captured:
        instance.embed(["text"])
    assert captured.value.retryable is True

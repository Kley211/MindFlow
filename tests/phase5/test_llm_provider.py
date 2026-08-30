from apps.api.app.rag.llm import OpenAICompatibleLLMProvider


class Response:
    def raise_for_status(self) -> None:
        return None

    def json(self):
        return {
            "choices": [{"message": {"content": "Grounded answer [S2]."}}],
            "model": "test-model",
        }


class Client:
    def post(self, *_args, **_kwargs):
        return Response()

    def close(self) -> None:
        return None


def test_provider_extracts_source_tokens_from_content_when_field_is_absent() -> None:
    provider = OpenAICompatibleLLMProvider("http://example.test", "test-model", 1)
    provider.client.close()
    provider.client = Client()  # type: ignore[assignment]

    result = provider.generate("question", None, ("S2",), "v1")

    assert result.source_tokens == ("S2",)

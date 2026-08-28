from apps.api.app.ocr import StubOCRProvider


def test_provider_contract_returns_page_results():
    result = StubOCRProvider("umi").recognize("fixture.pdf", [1, 2])
    assert result.provider == "umi"
    assert [page.page_number for page in result.pages] == [1, 2]
    assert result.failed_pages == []

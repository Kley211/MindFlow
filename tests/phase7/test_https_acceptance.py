from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from apps.api.app.ops.https_acceptance import (
    CertificateDetails,
    run_acceptance,
)


def certificate(days: int = 30) -> CertificateDetails:
    now = datetime.now(UTC)
    return CertificateDetails(
        subject="commonName=mindflow.example.com",
        issuer="commonName=Test CA",
        not_before=(now - timedelta(days=1)).isoformat(),
        not_after=(now + timedelta(days=days)).isoformat(),
        days_remaining=days,
    )


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.scheme == "http":
        return httpx.Response(
            308, headers={"Location": "https://mindflow.example.com/"}
        )
    headers = {
        "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "SAMEORIGIN",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    }
    if request.url.path == "/api/v1/auth/login":
        cookie_headers = list(headers.items())
        cookie_headers.extend(
            [
                (
                    "Set-Cookie",
                    "mindflow_session=secret; Path=/; Secure; HttpOnly; SameSite=Lax",
                ),
                (
                    "Set-Cookie",
                    "mindflow_csrf=token; Path=/; Secure; SameSite=Lax",
                ),
            ]
        )
        return httpx.Response(
            200,
            headers=cookie_headers,
            json={"user": {"email": "admin@example.com"}},
        )
    if request.url.path == "/api/v1/auth/me":
        return httpx.Response(200, headers=headers, json={"email": "admin@example.com"})
    if request.url.path == "/api/v1/auth/logout":
        return httpx.Response(204, headers=headers)
    return httpx.Response(200, headers=headers, text="ok")


def test_acceptance_passes_and_writes_redacted_evidence(tmp_path: Path) -> None:
    output = tmp_path / "result.json"
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = run_acceptance(
            "https://mindflow.example.com",
            output_path=output,
            client=client,
            certificate_inspector=lambda *_args: certificate(),
            port_probe=lambda *_args: False,
            login_email="admin@example.com",
            login_password="SuperSecretPassword",
        )

    assert result["status"] == "passed"
    assert output.is_file()
    evidence = output.read_text(encoding="utf-8")
    assert "SuperSecretPassword" not in evidence
    assert "secret" not in evidence
    assert "token" not in evidence
    assert (
        next(
            check for check in result["checks"] if check["name"] == "real_mobile_tablet"
        )["status"]
        == "skipped"
    )


def test_acceptance_reports_certificate_headers_endpoint_and_port_failures(
    tmp_path: Path,
) -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        if request.url.scheme == "http":
            return httpx.Response(200)
        if request.url.path == "/ready":
            return httpx.Response(503, headers={"Server": "proxy"})
        return httpx.Response(200, headers={"Server": "proxy"})

    with httpx.Client(transport=httpx.MockTransport(failing_handler)) as client:
        result = run_acceptance(
            "https://mindflow.example.com",
            output_path=tmp_path / "failed.json",
            client=client,
            certificate_inspector=lambda *_args: certificate(days=3),
            port_probe=lambda _host, port, _timeout: port == 8000,
        )

    assert result["status"] == "failed"
    assert {
        "tls_certificate",
        "http_redirect",
        "endpoint_ready",
        "security_headers",
        "port_8000_closed",
    }.issubset(result["failed_checks"])


def test_acceptance_rejects_non_https_url_without_network_calls(tmp_path: Path) -> None:
    result = run_acceptance(
        "http://mindflow.example.com",
        output_path=tmp_path / "invalid.json",
        certificate_inspector=lambda *_args: (_ for _ in ()).throw(AssertionError()),
        port_probe=lambda *_args: (_ for _ in ()).throw(AssertionError()),
    )

    assert result["status"] == "failed"
    assert result["failed_checks"] == ["https_url"]

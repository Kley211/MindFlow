import argparse
import json
import os
import socket
import ssl
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

import httpx

SECURITY_HEADERS = {
    "strict-transport-security": "max-age=",
    "x-content-type-options": "nosniff",
    "x-frame-options": ("deny", "sameorigin"),
    "referrer-policy": None,
    "permissions-policy": None,
}
DEFAULT_INTERNAL_PORTS = (5173, 8000, 1224, 5432)
REDIRECT_STATUSES = {301, 302, 307, 308}


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    details: dict[str, Any]


@dataclass(frozen=True)
class CertificateDetails:
    subject: str
    issuer: str
    not_before: str
    not_after: str
    days_remaining: int


class AcceptanceError(RuntimeError):
    pass


def _distinguished_name(items: tuple[tuple[tuple[str, str], ...], ...]) -> str:
    return ", ".join(f"{key}={value}" for group in items for key, value in group)


def inspect_certificate(host: str, port: int, timeout: float) -> CertificateDetails:
    context = ssl.create_default_context()
    with (
        socket.create_connection((host, port), timeout=timeout) as raw_socket,
        context.wrap_socket(raw_socket, server_hostname=host) as tls_socket,
    ):
        certificate = tls_socket.getpeercert()
    if not certificate:
        raise AcceptanceError("TLS peer did not provide a complete certificate")
    not_before_value = certificate.get("notBefore")
    not_after_value = certificate.get("notAfter")
    if not isinstance(not_before_value, str) or not isinstance(not_after_value, str):
        raise AcceptanceError("TLS peer did not provide a complete certificate")
    not_before = datetime.fromtimestamp(ssl.cert_time_to_seconds(not_before_value), UTC)
    not_after = datetime.fromtimestamp(ssl.cert_time_to_seconds(not_after_value), UTC)
    now = datetime.now(UTC)
    return CertificateDetails(
        subject=_distinguished_name(
            cast(
                tuple[tuple[tuple[str, str], ...], ...], certificate.get("subject", ())
            )
        ),
        issuer=_distinguished_name(
            cast(tuple[tuple[tuple[str, str], ...], ...], certificate.get("issuer", ()))
        ),
        not_before=not_before.isoformat(),
        not_after=not_after.isoformat(),
        days_remaining=max(0, int((not_after - now).total_seconds() // 86400)),
    )


def port_is_open(host: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _result(name: str, passed: bool, **details: Any) -> CheckResult:
    return CheckResult(name, "passed" if passed else "failed", details)


def _skipped(name: str, reason: str) -> CheckResult:
    return CheckResult(name, "skipped", {"reason": reason})


def _origin(url: httpx.URL) -> str:
    default_port = 443 if url.scheme == "https" else 80
    port = f":{url.port}" if url.port and url.port != default_port else ""
    return f"{url.scheme}://{url.host}{port}"


def _cookie_attributes(response: httpx.Response, name: str) -> dict[str, Any] | None:
    for header in response.headers.get_list("set-cookie"):
        parts = [part.strip() for part in header.split(";")]
        if not parts or parts[0].partition("=")[0] != name:
            continue
        attributes: dict[str, Any] = {"secure": False, "httponly": False}
        for part in parts[1:]:
            key, separator, value = part.partition("=")
            normalized = key.lower()
            attributes[normalized] = value.lower() if separator else True
        return attributes
    return None


def run_acceptance(
    base_url: str,
    *,
    output_path: Path,
    minimum_certificate_days: int = 14,
    internal_ports: tuple[int, ...] = DEFAULT_INTERNAL_PORTS,
    timeout: float = 5.0,
    login_email: str | None = None,
    login_password: str | None = None,
    session_cookie_name: str = "mindflow_session",
    csrf_cookie_name: str = "mindflow_csrf",
    client: httpx.Client | None = None,
    certificate_inspector: Callable[
        [str, int, float], CertificateDetails
    ] = inspect_certificate,
    port_probe: Callable[[str, int, float], bool] = port_is_open,
) -> dict[str, Any]:
    parsed = httpx.URL(base_url)
    checks: list[CheckResult] = []
    is_https = parsed.scheme == "https" and bool(parsed.host)
    checks.append(_result("https_url", is_https, url=str(parsed)))
    if not is_https:
        payload = _payload(base_url, checks)
        _write_result(output_path, payload)
        return payload

    origin = _origin(parsed)
    host = parsed.host
    tls_port = parsed.port or 443
    try:
        certificate = certificate_inspector(host, tls_port, timeout)
        checks.append(
            _result(
                "tls_certificate",
                certificate.days_remaining >= minimum_certificate_days,
                **asdict(certificate),
                minimum_days=minimum_certificate_days,
                hostname_verified=True,
            )
        )
    except (OSError, ssl.SSLError, AcceptanceError, ValueError) as error:
        checks.append(_result("tls_certificate", False, error=str(error)))

    owns_client = client is None
    active_client = client or httpx.Client(timeout=timeout, follow_redirects=False)
    try:
        http_url = urlunsplit(("http", host, "/", "", ""))
        try:
            response = active_client.get(http_url)
            location = response.headers.get("location", "")
            target = urlsplit(location)
            redirect_ok = (
                response.status_code in REDIRECT_STATUSES
                and target.scheme == "https"
                and target.hostname == host
            )
            checks.append(
                _result(
                    "http_redirect",
                    redirect_ok,
                    status_code=response.status_code,
                    location=location,
                )
            )
        except httpx.HTTPError as error:
            checks.append(_result("http_redirect", False, error=str(error)))

        frontend_response: httpx.Response | None = None
        for name, path in (
            ("frontend", "/"),
            ("health", "/health"),
            ("ready", "/ready"),
        ):
            try:
                response = active_client.get(f"{origin}{path}")
                if name == "frontend":
                    frontend_response = response
                checks.append(
                    _result(
                        f"endpoint_{name}",
                        response.status_code == 200,
                        status_code=response.status_code,
                        content_type=response.headers.get("content-type", ""),
                    )
                )
            except httpx.HTTPError as error:
                checks.append(_result(f"endpoint_{name}", False, error=str(error)))

        if frontend_response is None:
            checks.append(
                _result("security_headers", False, error="frontend request failed")
            )
        else:
            missing: list[str] = []
            invalid: dict[str, str] = {}
            for header, expected in SECURITY_HEADERS.items():
                value = frontend_response.headers.get(header)
                if not value:
                    missing.append(header)
                elif (isinstance(expected, str) and expected not in value.lower()) or (
                    isinstance(expected, tuple) and value.lower() not in expected
                ):
                    invalid[header] = value
            server = frontend_response.headers.get("server")
            checks.append(
                _result(
                    "security_headers",
                    not missing and not invalid and server is None,
                    missing=missing,
                    invalid=invalid,
                    server_header=server,
                )
            )

        if login_email and login_password:
            _check_login(
                active_client,
                origin,
                login_email,
                login_password,
                session_cookie_name,
                csrf_cookie_name,
                checks,
            )
        elif login_email or login_password:
            checks.append(
                _result(
                    "authenticated_session",
                    False,
                    error="both login email and password are required",
                )
            )
        else:
            checks.append(
                _skipped("authenticated_session", "login credentials were not supplied")
            )
    finally:
        if owns_client:
            active_client.close()

    for port in internal_ports:
        open_to_probe = port_probe(host, port, timeout)
        checks.append(
            _result(f"port_{port}_closed", not open_to_probe, host=host, port=port)
        )

    checks.append(
        _skipped(
            "real_mobile_tablet",
            "requires manual access from physical phone and tablet on the target network",
        )
    )
    payload = _payload(base_url, checks)
    _write_result(output_path, payload)
    return payload


def _check_login(
    client: httpx.Client,
    origin: str,
    email: str,
    password: str,
    session_cookie_name: str,
    csrf_cookie_name: str,
    checks: list[CheckResult],
) -> None:
    try:
        response = client.post(
            f"{origin}/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        session = _cookie_attributes(response, session_cookie_name)
        csrf = _cookie_attributes(response, csrf_cookie_name)
        cookie_ok = bool(
            response.status_code == 200
            and session
            and session.get("secure") is True
            and session.get("httponly") is True
            and session.get("samesite") in {"lax", "strict"}
            and csrf
            and csrf.get("secure") is True
            and csrf.get("httponly") is False
            and csrf.get("samesite") in {"lax", "strict"}
        )
        me = (
            client.get(f"{origin}/api/v1/auth/me")
            if response.status_code == 200
            else None
        )
        checks.append(
            _result(
                "authenticated_session",
                cookie_ok and me is not None and me.status_code == 200,
                login_status=response.status_code,
                me_status=me.status_code if me else None,
                session_cookie_attributes=session,
                csrf_cookie_attributes=csrf,
            )
        )
        csrf_value = client.cookies.get(csrf_cookie_name)
        if response.status_code == 200 and csrf_value:
            client.post(
                f"{origin}/api/v1/auth/logout",
                headers={"X-CSRF-Token": csrf_value},
            )
    except httpx.HTTPError as error:
        checks.append(_result("authenticated_session", False, error=str(error)))


def _payload(base_url: str, checks: list[CheckResult]) -> dict[str, Any]:
    failed = [check.name for check in checks if check.status == "failed"]
    return {
        "schema_version": 1,
        "checked_at": datetime.now(UTC).isoformat(),
        "target": base_url,
        "status": "passed" if not failed else "failed",
        "failed_checks": failed,
        "checks": [asdict(check) for check in checks],
    }


def _write_result(output_path: Path, payload: dict[str, Any]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify a public MindFlow HTTPS deployment"
    )
    parser.add_argument(
        "url", help="public HTTPS origin, for example https://mindflow.example.com"
    )
    parser.add_argument("--output", type=Path, required=True, help="JSON evidence path")
    parser.add_argument("--minimum-certificate-days", type=int, default=14)
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--login-email")
    parser.add_argument("--login-password-env", default="MINDFLOW_ACCEPTANCE_PASSWORD")
    args = parser.parse_args()
    password = os.environ.get(args.login_password_env) if args.login_email else None
    if args.login_email and password is None:
        parser.error(
            f"{args.login_password_env} must be set when --login-email is used"
        )
    result = run_acceptance(
        args.url,
        output_path=args.output,
        minimum_certificate_days=args.minimum_certificate_days,
        timeout=args.timeout,
        login_email=args.login_email,
        login_password=password,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if result["status"] == "passed" else 1)


if __name__ == "__main__":
    main()

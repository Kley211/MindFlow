from collections.abc import Callable
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DependencyStatus:
    status: str
    reason: str | None = None
    provider: str | None = None


Checker = Callable[[], DependencyStatus]


class DependencyCheckError(RuntimeError):
    pass


def check_dependency(checker: Checker) -> DependencyStatus:
    try:
        return checker()
    except (ConnectionError, DependencyCheckError, OSError, TimeoutError):
        return DependencyStatus(status="error", reason="unavailable")


def serialize_status(status: DependencyStatus) -> dict[str, str]:
    return {key: value for key, value in asdict(status).items() if value is not None}

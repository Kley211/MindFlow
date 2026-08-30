import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from ..db.models import AuthSession, Invitation, SecurityEvent, User
from ..services import UnitOfWorkFactory
from .errors import AuthError


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SessionGrant:
    user: User
    session_token: str
    csrf_token: str
    expires_at: datetime


class AuthService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        session_ttl_hours: int,
        invitation_ttl_hours: int,
    ) -> None:
        self.uow_factory = uow_factory
        self.session_ttl = timedelta(hours=session_ttl_hours)
        self.invitation_ttl = timedelta(hours=invitation_ttl_hours)
        self.passwords = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)

    def ensure_initial_admin(self, email: str, password: str) -> None:
        self._validate_password(password)
        with self.uow_factory() as uow:
            admin = uow.users.get(uuid.UUID("00000000-0000-0000-0000-000000000001"))
            if admin is None:
                admin = uow.users.add(
                    User(
                        id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
                        email=email.strip().lower(),
                        password_hash=self.passwords.hash(password),
                        is_admin=True,
                    )
                )
            elif admin.password_hash == "!bootstrap-required":
                admin.email = email.strip().lower()
                admin.password_hash = self.passwords.hash(password)
                admin.password_changed_at = datetime.now(UTC)
            uow.commit()

    def authenticate(
        self, email: str, password: str, request_id: str | None = None
    ) -> SessionGrant:
        with self.uow_factory() as uow:
            user = uow.users.find_by_email(email)
            now = datetime.now(UTC)
            if (
                user is not None
                and user.locked_until is not None
                and user.locked_until > now
            ):
                raise AuthError(
                    429, "ACCOUNT_LOCKED", "Too many failed attempts. Try again later."
                )
            if (
                user is None
                or not user.is_active
                or not self._verify(user.password_hash, password)
            ):
                if user is not None:
                    user.failed_login_count += 1
                    if user.failed_login_count >= 5:
                        user.locked_until = now + timedelta(minutes=15)
                uow.security_events.add(
                    SecurityEvent(
                        event_type="login_failed",
                        request_id=request_id,
                        details_json={"email_hash": _digest(email.strip().lower())},
                    )
                )
                uow.commit()
                raise AuthError(
                    401, "INVALID_CREDENTIALS", "The email or password is incorrect."
                )
            user.failed_login_count = 0
            user.locked_until = None
            grant = self._create_session(uow, user)
            uow.security_events.add(
                SecurityEvent(
                    event_type="login_succeeded",
                    actor_user_id=user.id,
                    request_id=request_id,
                )
            )
            uow.commit()
            return grant

    def resolve_session(self, token: str | None) -> tuple[User, AuthSession]:
        if not token:
            raise AuthError(401, "AUTH_REQUIRED", "Please sign in to continue.")
        now = datetime.now(UTC)
        with self.uow_factory() as uow:
            session = uow.auth_sessions.find_by_token_hash(_digest(token))
            if (
                session is None
                or session.revoked_at is not None
                or session.expires_at <= now
            ):
                raise AuthError(
                    401,
                    "SESSION_EXPIRED",
                    "Your session has expired. Please sign in again.",
                )
            user = uow.users.get(session.user_id)
            if user is None or not user.is_active:
                raise AuthError(401, "ACCOUNT_DISABLED", "This account is unavailable.")
            session.last_seen_at = now
            uow.commit()
            return user, session

    def logout(self, token: str | None, request_id: str | None = None) -> None:
        if not token:
            return
        with self.uow_factory() as uow:
            session = uow.auth_sessions.find_by_token_hash(_digest(token))
            if session is not None and session.revoked_at is None:
                session.revoked_at = datetime.now(UTC)
                uow.security_events.add(
                    SecurityEvent(
                        event_type="logout",
                        actor_user_id=session.user_id,
                        request_id=request_id,
                    )
                )
                uow.commit()

    def change_password(
        self,
        user_id: uuid.UUID,
        current_password: str,
        new_password: str,
        request_id: str | None = None,
    ) -> None:
        self._validate_password(new_password)
        with self.uow_factory() as uow:
            user = uow.users.get(user_id)
            if user is None or not self._verify(user.password_hash, current_password):
                raise AuthError(
                    400,
                    "CURRENT_PASSWORD_INVALID",
                    "The current password is incorrect.",
                )
            now = datetime.now(UTC)
            user.password_hash = self.passwords.hash(new_password)
            user.password_changed_at = now
            user.updated_at = now
            uow.auth_sessions.revoke_for_user(user.id, now)
            uow.security_events.add(
                SecurityEvent(
                    event_type="password_changed",
                    actor_user_id=user.id,
                    request_id=request_id,
                )
            )
            uow.commit()

    def create_invitation(
        self,
        actor: User,
        email: str,
        expires_in_hours: int | None,
        request_id: str | None = None,
    ) -> tuple[Invitation, str]:
        if not actor.is_admin:
            raise AuthError(403, "ADMIN_REQUIRED", "Administrator access is required.")
        token = secrets.token_urlsafe(32)
        expires_at = datetime.now(UTC) + (
            timedelta(hours=expires_in_hours)
            if expires_in_hours
            else self.invitation_ttl
        )
        with self.uow_factory() as uow:
            if uow.users.find_by_email(email) is not None:
                raise AuthError(
                    409, "USER_EXISTS", "An account already exists for this email."
                )
            invitation = uow.invitations.add(
                Invitation(
                    email=email.strip().lower(),
                    token_hash=_digest(token),
                    created_by=actor.id,
                    expires_at=expires_at,
                )
            )
            uow.security_events.add(
                SecurityEvent(
                    event_type="invitation_created",
                    actor_user_id=actor.id,
                    request_id=request_id,
                    details_json={"invitation_id": str(invitation.id)},
                )
            )
            uow.commit()
            return invitation, token

    def list_users(self, actor: User) -> list[User]:
        if not actor.is_admin:
            raise AuthError(403, "ADMIN_REQUIRED", "Administrator access is required.")
        with self.uow_factory() as uow:
            return list(uow.users.list_recent())

    def set_user_active(
        self,
        actor: User,
        target_id: uuid.UUID,
        is_active: bool,
        request_id: str | None = None,
    ) -> User:
        if not actor.is_admin:
            raise AuthError(403, "ADMIN_REQUIRED", "Administrator access is required.")
        if actor.id == target_id and not is_active:
            raise AuthError(
                409,
                "CANNOT_DISABLE_SELF",
                "You cannot disable your own administrator account.",
            )
        with self.uow_factory() as uow:
            target = uow.users.get(target_id)
            if target is None:
                raise AuthError(404, "USER_NOT_FOUND", "The user was not found.")
            target.is_active = is_active
            target.updated_at = datetime.now(UTC)
            if not is_active:
                uow.auth_sessions.revoke_for_user(target.id, datetime.now(UTC))
            uow.security_events.add(
                SecurityEvent(
                    event_type="user_enabled" if is_active else "user_disabled",
                    actor_user_id=actor.id,
                    target_user_id=target.id,
                    request_id=request_id,
                )
            )
            uow.commit()
            return target

    def register(
        self, token: str, email: str, password: str, request_id: str | None = None
    ) -> SessionGrant:
        self._validate_password(password)
        now = datetime.now(UTC)
        with self.uow_factory() as uow:
            invitation = uow.invitations.find_by_token_hash(_digest(token), lock=True)
            if (
                invitation is None
                or invitation.revoked_at is not None
                or invitation.redeemed_at is not None
                or invitation.expires_at <= now
            ):
                raise AuthError(
                    400,
                    "INVITATION_INVALID",
                    "The invitation is invalid or has expired.",
                )
            if invitation.email.lower() != email.strip().lower():
                raise AuthError(
                    400,
                    "INVITATION_EMAIL_MISMATCH",
                    "Use the email address that was invited.",
                )
            if uow.users.find_by_email(email) is not None:
                raise AuthError(
                    409, "USER_EXISTS", "An account already exists for this email."
                )
            user = uow.users.add(
                User(
                    email=email.strip().lower(),
                    password_hash=self.passwords.hash(password),
                )
            )
            uow.flush()
            invitation.redeemed_at = now
            invitation.redeemed_by = user.id
            grant = self._create_session(uow, user)
            uow.security_events.add(
                SecurityEvent(
                    event_type="invitation_redeemed",
                    actor_user_id=user.id,
                    target_user_id=user.id,
                    request_id=request_id,
                    details_json={"invitation_id": str(invitation.id)},
                )
            )
            uow.commit()
            return grant

    def _create_session(self, uow, user: User) -> SessionGrant:
        session_token = secrets.token_urlsafe(48)
        csrf_token = secrets.token_urlsafe(32)
        expires_at = datetime.now(UTC) + self.session_ttl
        uow.auth_sessions.add(
            AuthSession(
                user_id=user.id,
                token_hash=_digest(session_token),
                csrf_hash=_digest(csrf_token),
                expires_at=expires_at,
            )
        )
        return SessionGrant(user, session_token, csrf_token, expires_at)

    def verify_csrf(
        self, session: AuthSession, cookie_token: str | None, header_token: str | None
    ) -> None:
        if (
            not cookie_token
            or not header_token
            or not secrets.compare_digest(cookie_token, header_token)
            or not secrets.compare_digest(session.csrf_hash, _digest(header_token))
        ):
            raise AuthError(
                403, "CSRF_INVALID", "The request security token is invalid."
            )

    def _verify(self, password_hash: str, password: str) -> bool:
        try:
            return self.passwords.verify(password_hash, password)
        except (VerifyMismatchError, InvalidHashError):
            return False

    @staticmethod
    def _validate_password(password: str) -> None:
        if (
            len(password) < 10
            or not any(c.isalpha() for c in password)
            or not any(c.isdigit() for c in password)
        ):
            raise AuthError(
                422,
                "WEAK_PASSWORD",
                "Use at least 10 characters with letters and numbers.",
            )

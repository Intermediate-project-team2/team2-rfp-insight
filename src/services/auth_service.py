"""password 확인과 session token. cookie와 HTTP 응답은 endpoint가 다룬다."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.db import crud
from src.db.models import Consultant

SESSION_MAX_AGE_SECONDS = 7 * 24 * 60 * 60
# 계정을 등록하는 모든 경로(CLI, 이후 회원가입 API 등)가 이 규칙을 따른다.
MIN_PASSWORD_LENGTH = 8

_hasher = PasswordHasher()
# 없는 email이어도 hash를 한 번 확인해, 응답 시간으로 계정이 있는지 알 수 없게 한다.
_UNKNOWN_EMAIL_HASH = _hasher.hash("unknown-email")


class DuplicateEmailError(ValueError):
    """이미 등록된 email."""


class InvalidPasswordError(ValueError):
    """규칙에 맞지 않는 비밀번호. message는 화면에 그대로 표시할 수 있다."""


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _password_matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def _serializer(secret: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret, salt="session")


def sign_session(consultant_id: int, secret: str) -> str:
    """consultant id와 발급 시각을 서명한 cookie 값."""
    return _serializer(secret).dumps({"id": consultant_id})


def read_session(token: str, secret: str) -> int | None:
    """서명이 맞고 발급한 지 7일이 지나지 않았으면 consultant id, 아니면 None."""
    try:
        data = _serializer(secret).loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except BadSignature:
        return None
    consultant_id = data.get("id") if isinstance(data, dict) else None
    return consultant_id if type(consultant_id) is int else None


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def login(self, email: str, password: str) -> Consultant | None:
        """email과 password가 맞으면 consultant. 없는 email과 틀린 password를 구분하지 않는다."""
        consultant = await crud.get_consultant_by_email(self._session, normalize_email(email))
        if consultant is None:
            _password_matches(_UNKNOWN_EMAIL_HASH, password)
            return None
        return consultant if _password_matches(consultant.password_hash, password) else None

    async def get_consultant(self, consultant_id: int) -> Consultant | None:
        return await crud.get_consultant(self._session, consultant_id)

    async def add_consultant(self, email: str, name: str, password: str) -> Consultant:
        """계정 등록. password는 hash만 저장한다."""
        if len(password) < MIN_PASSWORD_LENGTH:
            raise InvalidPasswordError(f"비밀번호는 {MIN_PASSWORD_LENGTH}자 이상이어야 합니다.")
        try:
            consultant = await crud.add_consultant(
                self._session, normalize_email(email), name.strip(), _hasher.hash(password)
            )
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()
            raise DuplicateEmailError("이미 등록된 email입니다.") from None
        return consultant

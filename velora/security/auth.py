"""Security primitives: bcrypt HashManager, Fernet Encrypter, python-jose/Sanctum AuthManager, and Gate."""

from __future__ import annotations

import base64
import hashlib
import hmac
import inspect
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Request
from jose import JWTError, jwt
from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..database.eloquent import Base, TimestampMixin
from ..http.exceptions import AuthenticationException, AuthorizationException


class HashManager:
    def __init__(self, rounds: int = 12) -> None:
        self.rounds = rounds

    def make(self, value: str) -> str:
        salt = bcrypt.gensalt(rounds=self.rounds)
        return bcrypt.hashpw(str(value).encode("utf-8"), salt).decode("utf-8")

    def check(self, value: str, hashed_value: str) -> bool:
        if not hashed_value:
            return False
        try:
            return bcrypt.checkpw(str(value).encode("utf-8"), hashed_value.encode("utf-8"))
        except Exception:
            return False


class Encrypter:
    def __init__(self, key: str | bytes) -> None:
        self.fernet = Fernet(self._normalize_key(key))

    @staticmethod
    def _normalize_key(key: str | bytes) -> bytes:
        if isinstance(key, bytes):
            raw = key if len(key) == 32 else hashlib.sha256(key).digest()
        else:
            s = str(key)
            if s.startswith("base64:"):
                dec = base64.b64decode(s[7:])
                raw = dec if len(dec) == 32 else hashlib.sha256(dec).digest()
            else:
                b = s.encode("utf-8")
                raw = b if len(b) == 32 else hashlib.sha256(b).digest()
        return base64.urlsafe_b64encode(raw)

    @staticmethod
    def generate_key() -> str:
        return "base64:" + base64.b64encode(secrets.token_bytes(32)).decode("ascii")

    def encrypt(self, value: Any, serialize: bool = True) -> str:
        raw = json.dumps(value) if serialize else str(value)
        return self.fernet.encrypt(raw.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str, unserialize: bool = True) -> Any:
        try:
            raw = self.fernet.decrypt(token.encode("ascii")).decode("utf-8")
            return json.loads(raw) if unserialize else raw
        except InvalidToken as exc:
            raise ValueError("The payload is invalid or tampered.") from exc


class PersonalAccessToken(Base, TimestampMixin):
    __tablename__ = "personal_access_tokens"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tokenable_type: Mapped[str] = mapped_column(String(120), nullable=False)
    tokenable_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    abilities: Mapped[str] = mapped_column(Text, default='["*"]')
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TokenGuard:
    def __init__(self, name: str, model_cls: Any, app: Any) -> None:
        self.name = name
        self.model_cls = model_cls
        self.app = app
        self._user: Any = None
        self._current_token: Any = None

    def _secret(self) -> str:
        return str(self.app.make("config").get("app.key", "velora-secret"))

    def issue_token(self, user: Any, name: str = "api-token", abilities: list[str] | None = None, expires_in_seconds: int = 86400 * 7) -> str:
        uid = getattr(user, "id", None)
        ab = abilities or ["*"]
        db = self.app.make("db")
        schema = self.app.make("schema")
        if schema.has_table("personal_access_tokens"):
            plain = secrets.token_hex(32)
            hashed = hashlib.sha256(plain.encode("utf-8")).hexdigest()
            exp = datetime.now(timezone.utc) + timedelta(seconds=expires_in_seconds) if expires_in_seconds else None
            rec = PersonalAccessToken(
                tokenable_type=user.__class__.__name__,
                tokenable_id=uid,
                name=name,
                token=hashed,
                abilities=json.dumps(ab),
                expires_at=exp,
            )
            sess = db.session()
            sess.add(rec)
            sess.commit()
            sess.refresh(rec)
            return f"{rec.id}|{plain}"

        now = int(time.time())
        payload: dict[str, Any] = {"sub": str(uid), "name": name, "abilities": ab, "iat": now}
        if expires_in_seconds:
            payload["exp"] = now + expires_in_seconds
        return jwt.encode(payload, self._secret(), algorithm="HS256")

    def revoke_current_token(self) -> None:
        if isinstance(self._current_token, PersonalAccessToken):
            sess = self.app.make("db").session()
            sess.delete(self._current_token)
            sess.commit()

    def user(self) -> Any:
        if self._user is not None:
            return self._user
        req: Request | None = self.app.make("request") if self.app.bound("request") else None
        if req is None:
            return None
        auth_hdr = req.headers.get("authorization", "")
        if not auth_hdr.startswith("Bearer "):
            return None
        token = auth_hdr[7:].strip()

        if "|" in token and self.app.make("schema").has_table("personal_access_tokens"):
            tid, plain = token.split("|", 1)
            hashed = hashlib.sha256(plain.encode("utf-8")).hexdigest()
            sess = self.app.make("db").session()
            rec = sess.get(PersonalAccessToken, int(tid))
            if rec is None or not hmac.compare_digest(rec.token, hashed):
                return None
            if rec.expires_at and rec.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
                return None
            self._current_token = rec
            self._user = self.model_cls.find(rec.tokenable_id)
            return self._user

        try:
            payload = jwt.decode(token, self._secret(), algorithms=["HS256"])
            self._current_token = payload
            self._user = self.model_cls.find(int(payload["sub"]))
            return self._user
        except JWTError:
            return None

    def check(self) -> bool: return self.user() is not None
    def set_user(self, user: Any) -> TokenGuard: self._user = user; return self

    def attempt(self, credentials: dict[str, Any]) -> bool:
        email = credentials.get("email")
        password = credentials.get("password")
        if not email or not password:
            return False
        u = self.model_cls.first_where(email=email)
        if u and self.app.make("hash").check(password, u.password):
            self._user = u
            return True
        return False


class AuthManager:
    def __init__(self, app: Any) -> None:
        self.app = app
        self._user_model: Any = None
        self._default_guard = "api"

    def set_user_model(self, model_cls: Any) -> AuthManager:
        self._user_model = model_cls
        return self

    def should_use(self, name: str | None) -> AuthManager:
        if name:
            self._default_guard = name
        return self

    def guard(self, name: str | None = None) -> TokenGuard:
        gname = name or self._default_guard
        store = self.app.get_scoped_store()
        skey = f"__auth_guard_{gname}"
        if store is not None and skey in store:
            return store[skey]
        if self._user_model is None:
            raise RuntimeError("Auth user model not configured.")
        g = TokenGuard(gname, self._user_model, self.app)
        if store is not None:
            store[skey] = g
        return g

    def user(self) -> Any: return self.guard().user()
    def check(self) -> bool: return self.guard().check()
    def attempt(self, creds: dict[str, Any]) -> bool: return self.guard().attempt(creds)
    def set_user(self, user: Any) -> Any: return self.guard().set_user(user)
    def issue_token(self, user: Any, **opts: Any) -> str: return self.guard("api").issue_token(user, **opts)

    def require(self, guard: str | None = None) -> Callable[[], Any]:
        """FastAPI Depends()-compatible dependency returning the authenticated user."""
        def _dep():
            u = self.guard(guard).user()
            if u is None:
                raise AuthenticationException("Unauthenticated.")
            return u
        return _dep


class Gate:
    def __init__(self, app: Any, user_resolver: Callable[[], Any] | None = None) -> None:
        self.app = app
        self.user_resolver = user_resolver or (lambda: app.make("auth").user())
        self.abilities: dict[str, Callable[..., Any]] = {}
        self.policies: dict[type, Any] = {}

    def for_user(self, user: Any) -> Gate:
        g = Gate(self.app, lambda: user)
        g.abilities = self.abilities
        g.policies = self.policies
        return g

    def define(self, ability: str, cb: Callable[..., Any]) -> Gate:
        self.abilities[ability] = cb
        return self

    def policy(self, model_cls: type, policy_cls: Any) -> Gate:
        self.policies[model_cls] = policy_cls
        return self

    def allows(self, ability: str, *args: Any) -> bool:
        user = self.user_resolver()
        if args:
            target = args[0]
            pcls = self.policies.get(target if inspect.isclass(target) else type(target))
            if pcls is not None:
                pol = self.app.make(pcls) if inspect.isclass(pcls) else pcls
                if hasattr(pol, "before"):
                    pre = pol.before(user, ability, *args)
                    if pre is not None:
                        return bool(pre)
                if hasattr(pol, ability):
                    return bool(getattr(pol, ability)(user, *args))
        if ability in self.abilities:
            return bool(self.abilities[ability](user, *args))
        return False

    def denies(self, ability: str, *args: Any) -> bool:
        return not self.allows(ability, *args)

    def authorize(self, ability: str, *args: Any) -> None:
        if not self.allows(ability, *args):
            raise AuthorizationException("This action is unauthorized.")

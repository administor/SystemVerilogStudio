# ============================================================================
# SystemVerilogStudio
# Copyright (c) 2026 Simon. All Rights Reserved By Simon.
# Author: Simon
# Version: 0.1.0
# Developed: 2026-12
# Contact: 1470240938@qq.com
# License: Non-commercial use only. Commercial use requires permission.
# Notice: Developed with the assistance of AI. Development is in progress.
# ============================================================================
"""Authentication providers (P0 placeholders).

The gateway resolves an incoming request's bearer token into a :class:`Claim`
via an :class:`AuthProvider`.  P0 ships two implementations:

* :class:`NoneAuthProvider` — pass-through: always returns an ``anonymous``
  claim (default for ``cloud_env=local``).  Useful for local dev and tests.
* :class:`JwtAuthProvider` — validates a JWT ``Bearer`` token (HS256) and
  extracts the subject as the user.  It is a *placeholder*: it validates
  signature/expiry but is **not** wired to any IdP / token issuer (P0 open
  question #1).  Missing/invalid tokens raise :class:`CloudError` (401).

``pyjwt`` is a default dependency (not in the lazy-import list), so importing
this module is always safe.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Protocol, runtime_checkable

import jwt

from ..config import Settings
from ..schemas import CloudError


@dataclass
class Claim:
    """Identity derived from a request, used for audit / ownership."""

    user: str
    scopes: List[str] = field(default_factory=lambda: ["*"])


@runtime_checkable
class AuthProvider(Protocol):
    """Resolves a bearer token (or absence thereof) into a :class:`Claim`."""

    async def resolve(self, token: Optional[str]) -> Claim: ...


class NoneAuthProvider:
    """Pass-through auth: everyone is ``anonymous`` with full scopes."""

    async def resolve(self, token: Optional[str] = None) -> Claim:
        # A developer may override the user via a fake bearer token of the
        # form ``user:<name>``; otherwise we stay anonymous.  This keeps the
        # audit trail meaningful in local dev without a real IdP.
        if token and token.startswith("user:"):
            return Claim(user=token[len("user:"):].strip() or "anonymous")
        return Claim(user="anonymous", scopes=["*"])


class JwtAuthProvider:
    """JWT bearer validation (placeholder, HS256, no IdP integration)."""

    def __init__(self, secret: str, algorithm: str = "HS256"):
        self._secret = secret
        self._algorithm = algorithm

    async def resolve(self, token: Optional[str] = None) -> Claim:
        if not token:
            raise CloudError(401, "missing bearer token", http_status=401)
        try:
            payload = jwt.decode(token, self._secret, algorithms=[self._algorithm])
        except jwt.PyJWTError as exc:  # type: ignore[attr-defined]
            raise CloudError(401, f"invalid token: {exc}", http_status=401) from exc
        user = payload.get("sub") or payload.get("user") or "anonymous"
        scopes = payload.get("scopes") or ["*"]
        return Claim(user=user, scopes=list(scopes))


def create_auth_provider(settings: Settings) -> AuthProvider:
    """Factory: pick an implementation from :class:`Settings`."""
    if settings.auth_mode == "jwt":
        return JwtAuthProvider(
            secret=settings.auth_jwt_secret, algorithm=settings.auth_jwt_algorithm
        )
    return NoneAuthProvider()


__all__ = [
    "Claim",
    "AuthProvider",
    "NoneAuthProvider",
    "JwtAuthProvider",
    "create_auth_provider",
]

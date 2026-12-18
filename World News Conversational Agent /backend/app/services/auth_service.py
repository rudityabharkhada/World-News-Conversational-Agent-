"""
Auth0 authentication / authorization for the FastAPI backend.

Frontend login is handled by Auth0 Universal Login through the Auth0 React SDK.
The frontend sends an access token to FastAPI as:

    Authorization: Bearer <token>

This module validates that JWT using Auth0 JWKS, audience and issuer. It also
extracts roles from the namespaced claim added by the Auth0 Post Login Action.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict, Optional

import requests
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.core.settings import (
    AUTH0_ALLOW_DEV_FALLBACK,
    AUTH0_ALGORITHMS,
    AUTH0_AUDIENCE,
    AUTH0_DOMAIN,
    AUTH0_ROLES_CLAIM,
    AUTH_DEV_MODE,
)
from app.utils.logger import logger

_bearer_scheme = HTTPBearer(auto_error=False)

_JWKS_CACHE: Dict[str, object] = {"keys": None, "fetched_at": 0.0}
_JWKS_TTL_SECONDS = 60 * 60


@dataclass
class CurrentUser:
    sub: str
    username: str
    email: Optional[str]
    role: str  # "Admin" or "User"


def _issuer() -> str:
    return f"https://{AUTH0_DOMAIN}/"


def _get_jwks() -> dict:
    now = time.time()

    if _JWKS_CACHE["keys"] and (now - _JWKS_CACHE["fetched_at"] < _JWKS_TTL_SECONDS):
        return _JWKS_CACHE["keys"]

    url = f"{_issuer()}.well-known/jwks.json"

    try:
        response = requests.get(url, timeout=8)
        response.raise_for_status()
        jwks = response.json()
        _JWKS_CACHE["keys"] = jwks
        _JWKS_CACHE["fetched_at"] = now
        return jwks

    except requests.exceptions.RequestException as exc:
        logger.error(f"Unable to fetch Auth0 JWKS: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to reach the authentication provider.",
        )


def _select_signing_key(token: str) -> dict:
    jwks = _get_jwks()

    try:
        unverified_header = jwt.get_unverified_header(token)
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token header.",
        ) from exc

    kid = unverified_header.get("kid")

    for key in jwks.get("keys", []):
        if key.get("kid") == kid:
            return key

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unable to find matching Auth0 signing key.",
    )


def _normalize_role(role: object) -> str:
    return "Admin" if str(role).strip().lower() == "admin" else "User"


def _extract_role(claims: dict) -> str:
    roles = claims.get(AUTH0_ROLES_CLAIM)

    # Backward-compatible fallback if old examples used another namespace.
    if roles is None:
        roles = claims.get("https://world-news-agent.app/roles")

    if isinstance(roles, list) and roles:
        return _normalize_role(roles[0])

    if isinstance(roles, str) and roles:
        return _normalize_role(roles)

    return "User"


def _decode_token(token: str) -> dict:
    signing_key = _select_signing_key(token)

    try:
        return jwt.decode(
            token,
            signing_key,
            algorithms=AUTH0_ALGORITHMS,
            audience=AUTH0_AUDIENCE,
            issuer=_issuer(),
        )

    except JWTError as exc:
        logger.warning(f"JWT validation failed: {exc}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        )


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> CurrentUser:
    if AUTH_DEV_MODE:
        return CurrentUser(sub="dev-user", username="Dev User", email=None, role="User")

    if credentials is None or not credentials.credentials:
        if AUTH0_ALLOW_DEV_FALLBACK:
            return CurrentUser(sub="dev-user", username="Dev User", email=None, role="User")

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token. Please log in via Auth0.",
        )

    claims = _decode_token(credentials.credentials)
    username = claims.get("name") or claims.get("nickname") or claims.get("email") or claims.get("sub")

    return CurrentUser(
        sub=claims.get("sub", "unknown"),
        username=username,
        email=claims.get("email"),
        role=_extract_role(claims),
    )


def require_role(*allowed_roles: str):
    async def _dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted to access this resource.",
            )

        return user

    return _dependency

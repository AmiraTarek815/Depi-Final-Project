"""
SERS — JWT authentication helpers + RBAC.
"""
import os
import hmac
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from database import get_db, User, RoleEnum

logger = logging.getLogger(__name__)

_DEFAULT_KEY = "sers-jwt-secret-key-replace-in-production"
SECRET_KEY   = os.getenv("SECRET_KEY", _DEFAULT_KEY)
ALGORITHM    = "HS256"
TOKEN_EXPIRE_MINUTES = 60 * 24   # 24-hour sessions

if SECRET_KEY == _DEFAULT_KEY:
    logger.warning(
        "[SERS] WARNING: Using default SECRET_KEY. "
        "Set the SECRET_KEY environment variable before deploying to production."
    )

bearer_scheme = HTTPBearer(auto_error=False)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_token(credentials.credentials)
    raw_id  = payload.get("sub")
    try:
        user_id = int(raw_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid token payload")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def require_roles(*roles: RoleEnum):
    """FastAPI dependency — 403 if the authenticated user's role is not in `roles`."""
    def checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required roles: {[r.value for r in roles]}",
            )
        return current_user
    return checker


def create_note_token(alert_id: int, incident_id: int) -> str:
    """Sign (alert_id, incident_id) so only the originating report session can attach a note."""
    msg = f"note:{alert_id}:{incident_id}".encode()
    return hmac.new(SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()


def verify_note_token(alert_id: int, incident_id: int, token: str) -> bool:
    expected = create_note_token(alert_id, incident_id)
    return hmac.compare_digest(expected, token or "")

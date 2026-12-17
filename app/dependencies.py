"""鉴权依赖：JWT + 角色 + session 归属"""
from __future__ import annotations
from datetime import datetime
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.db.base import get_db
from app.db.models import User, TrainingSession

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def create_access_token(sub: str | int, role: str) -> str:
    payload = {
        "sub": str(sub),
        "role": role,
        "iat": datetime.utcnow(),
        "exp": datetime.utcnow() + __import__("datetime").timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def _decode(token: str) -> dict:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    except JWTError as e:
        raise HTTPException(status_code=401, detail=f"token invalid: {e}")


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not token:
        raise HTTPException(status_code=401, detail="no token")
    data = _decode(token)
    user_id = int(data.get("sub", "0"))
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=401, detail="user not found")
    return user


def require_teacher(current: User = Depends(get_current_user)) -> User:
    if current.role != "teacher":
        raise HTTPException(status_code=403, detail="teacher only")
    return current


def require_student(current: User = Depends(get_current_user)) -> User:
    if current.role != "student":
        raise HTTPException(status_code=403, detail="student only")
    return current


def require_session_owner(
    session_id: int,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrainingSession:
    """学生仅能访问自己的 session；教师可访问所有"""
    sess = db.get(TrainingSession, session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="session not found")
    if current.role == "student" and sess.user_id != current.id:
        raise HTTPException(status_code=403, detail="forbidden")
    return sess

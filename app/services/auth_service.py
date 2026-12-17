"""Auth service"""
from passlib.context import CryptContext
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.db.models import User, Class
from app.schemas.common import RegisterReq, LoginReq
from app.dependencies import create_access_token

ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")

VALID_ROLES = {"student", "teacher"}


def register(db: Session, req: RegisterReq) -> User:
    if db.query(User).filter_by(username=req.username).first():
        raise HTTPException(status_code=400, detail="username already exists")
    if req.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="bad role")
    klass = None
    if req.class_id is not None:
        klass = db.get(Class, req.class_id)
    user = User(
        username=req.username,
        password_hash=ctx.hash(req.password),
        name=req.name,
        role=req.role,
        class_id=req.class_id,
        student_no=req.student_no,
        phone=req.phone,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def login(db: Session, req: LoginReq) -> tuple[str, User]:
    user = db.query(User).filter_by(username=req.username).first()
    if not user or not ctx.verify(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid credentials")
    token = create_access_token(user.id, user.role)
    return token, user

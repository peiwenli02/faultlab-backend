from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.schemas.common import RegisterReq, LoginReq, TokenOut, UserOut
from app.services.auth_service import register, login
from app.dependencies import get_current_user

router = APIRouter()


@router.post("/register", response_model=UserOut)
def register_endpoint(req: RegisterReq, db: Session = Depends(get_db)):
    return register(db, req)


@router.post("/login", response_model=TokenOut)
def login_endpoint(req: LoginReq, db: Session = Depends(get_db)):
    token, user = login(db, req)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(current=Depends(get_current_user)):
    return UserOut.model_validate(current)

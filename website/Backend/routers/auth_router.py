"""SERS — Authentication router (UC-01)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db, User, verify_password
from auth import create_access_token, get_current_user

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    email:    str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type:   str = "bearer"
    role:         str
    full_name:    str
    hospital_id:  Optional[int] = None


@router.post("/login", response_model=LoginResponse, summary="Login and get JWT")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    # Normalize email — trim whitespace and lowercase
    email = body.email.strip().lower()
    user  = db.query(User).filter(User.email == email).first()

    # bcrypt constant-time comparison prevents timing attacks
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token({"sub": str(user.id), "role": user.role.value})
    return LoginResponse(
        access_token=token,
        role=user.role.value,
        full_name=user.full_name,
        hospital_id=user.hospital_id,
    )


@router.get("/me", summary="Get current user info (route-guard check)")
def me(current_user: User = Depends(get_current_user)):
    return {
        "id":          current_user.id,
        "full_name":   current_user.full_name,
        "email":       current_user.email,
        "role":        current_user.role.value,
        "hospital_id": current_user.hospital_id,
    }

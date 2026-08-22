"""认证路由：注册 / 登录（JWT）/ 当前用户。"""
from fastapi import APIRouter, Depends, Request
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, UnauthorizedError
from app.repositories.audit import add_audit
from app.repositories.db import get_db
from app.repositories.users import create_user, get_user_by_username, verify_password
from app.web.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut
from app.web.security import create_token, get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])
limiter = Limiter(key_func=get_remote_address)
settings = get_settings()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> UserOut:
    if get_user_by_username(db, body.username):
        raise AppError("用户名已存在", code="username_taken", status_code=409)
    user = create_user(db, body.username, body.password, role="user")
    add_audit(db, username=body.username, action="auth.register", detail="用户注册")
    return UserOut.model_validate(user)


@router.post("/login", response_model=TokenResponse)
@limiter.limit(settings.rate_limit_login)
def login(request: Request, body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = get_user_by_username(db, body.username)
    ip = _client_ip(request)
    if user is None or not verify_password(body.password, str(user.hashed_password)):
        add_audit(db, username=body.username, action="auth.login_failed", detail="登录失败", ip=ip)
        raise UnauthorizedError("用户名或密码错误")
    add_audit(db, user_id=int(user.id), username=str(user.username), action="auth.login", detail="登录成功", ip=ip)
    return TokenResponse(access_token=create_token(user))


@router.get("/me", response_model=UserOut)
def me(user=Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)

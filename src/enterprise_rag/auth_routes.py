from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from enterprise_rag import recovery
from enterprise_rag.auth import (
    AuthError,
    create_access_token,
    decode_access_token,
    verify_password,
)
from enterprise_rag.auth_service import (
    AuthenticationError,
    UserAlreadyExistsError,
    authenticate_user,
    list_user_knowledge_bases,
    register_user,
)
from enterprise_rag.db import get_db
from enterprise_rag.models import User
from enterprise_rag.observability import audit_log
from enterprise_rag.rate_limit import enforce_rate_limit, env_int

router = APIRouter(prefix="/auth", tags=["auth"])
bearer_scheme = HTTPBearer(auto_error=False)


class RegisterRequest(BaseModel):
    username: str = Field(
        min_length=3,
        max_length=64,
        pattern=r"^[A-Za-z0-9_.-]+$",
    )
    email: str = Field(
        min_length=3,
        max_length=255,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class KnowledgeBaseSummary(BaseModel):
    id: int
    name: str
    role: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int
    username: str
    knowledge_bases: list[KnowledgeBaseSummary]


class CurrentUserResponse(BaseModel):
    user_id: int
    username: str
    email: str
    knowledge_bases: list[KnowledgeBaseSummary]


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    session: Annotated[Session, Depends(get_db)],
) -> User:
    if credentials is None:
        raise HTTPException(status_code=401, detail="缺少认证 Token")

    try:
        payload = decode_access_token(credentials.credentials)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    user = session.get(User, int(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=401, detail="用户不存在")
    if payload.get("version", 0) != user.auth_version:
        raise HTTPException(status_code=401, detail="密码已变更，请重新登录")
    return user


def _auth_response(
    session: Session,
    user: User,
) -> AuthResponse:
    knowledge_bases = list_user_knowledge_bases(session, user.id)
    return AuthResponse(
        access_token=create_access_token(
            user.id, user.username, version=user.auth_version
        ),
        user_id=user.id,
        username=user.username,
        knowledge_bases=[
            KnowledgeBaseSummary(
                id=knowledge_base.id,
                name=knowledge_base.name,
                role=role,
            )
            for knowledge_base, role in knowledge_bases
        ],
    )


@router.post("/register", response_model=AuthResponse)
def register(
    request: RegisterRequest,
    http_request: Request,
    session: Annotated[Session, Depends(get_db)],
) -> AuthResponse:
    enforce_rate_limit(
        http_request,
        bucket="auth-register",
        limit=env_int("RATE_LIMIT_REGISTER_PER_HOUR", 5),
        window_seconds=3600,
    )
    try:
        account = register_user(
            session=session,
            username=request.username,
            email=request.email,
            password=request.password,
        )
    except UserAlreadyExistsError as exc:
        audit_log(
            event="auth",
            action="register",
            outcome="denied",
            request_id=http_request.state.request_id,
        )
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    audit_log(
        event="auth",
        action="register",
        outcome="success",
        request_id=http_request.state.request_id,
        actor_user_id=account.user.id,
    )
    return _auth_response(session, account.user)


@router.post("/login", response_model=AuthResponse)
def login(
    request: LoginRequest,
    http_request: Request,
    session: Annotated[Session, Depends(get_db)],
) -> AuthResponse:
    enforce_rate_limit(
        http_request,
        bucket="auth-login",
        limit=env_int("RATE_LIMIT_LOGIN_PER_MINUTE", 10),
        window_seconds=60,
    )
    try:
        user = authenticate_user(
            session=session,
            username=request.username,
            password=request.password,
        )
    except AuthenticationError as exc:
        audit_log(
            event="auth",
            action="login",
            outcome="denied",
            request_id=http_request.state.request_id,
        )
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    audit_log(
        event="auth",
        action="login",
        outcome="success",
        request_id=http_request.state.request_id,
        actor_user_id=user.id,
    )
    return _auth_response(session, user)


class CurrentPassword(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)


class ChangePassword(CurrentPassword):
    new_password: str = Field(min_length=8, max_length=128)


class ResetPassword(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    code: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


DB = Annotated[Session, Depends(get_db)]
Current = Annotated[User, Depends(get_current_user)]


def check_password(request: Request, user: User, password: str):
    enforce_rate_limit(
        request,
        bucket="password-check",
        limit=6,
        window_seconds=300,
        subject=f"user:{user.id}",
    )
    if not verify_password(password, user.password_hash):
        raise HTTPException(400, "当前密码不正确")


@router.post("/recovery-code")
def create_code(
    payload: CurrentPassword,
    request: Request,
    response: Response,
    user: Current,
    session: DB,
):
    check_password(request, user, payload.current_password)
    response.headers["Cache-Control"] = "no-store"
    try:
        return {"code": recovery.issue(session, user)}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/change-password", status_code=204)
def change_password(
    payload: ChangePassword, request: Request, user: Current, session: DB
) -> None:
    check_password(request, user, payload.current_password)
    if payload.current_password == payload.new_password:
        raise HTTPException(400, "新密码不能与当前密码相同")
    if not recovery.replace_password(session, user, payload.new_password):
        raise HTTPException(409, "账号状态已改变，请重新登录")


@router.post("/reset-password", status_code=204)
def reset_password(payload: ResetPassword, request: Request, session: DB) -> None:
    enforce_rate_limit(request, bucket="password-reset", limit=10, window_seconds=300)
    name = payload.username.strip()
    user = session.scalar(
        select(User).where(
            User.email == name.lower() if "@" in name else User.username == name
        )
    )
    if not user or not recovery.replace_password(
        session, user, payload.new_password, payload.code.strip()
    ):
        raise HTTPException(400, "账号或恢复码无效，或恢复码已过期")


@router.get("/me", response_model=CurrentUserResponse)
def me(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db)],
) -> CurrentUserResponse:
    knowledge_bases = list_user_knowledge_bases(session, user.id)
    return CurrentUserResponse(
        user_id=user.id,
        username=user.username,
        email=user.email,
        knowledge_bases=[
            KnowledgeBaseSummary(
                id=knowledge_base.id,
                name=knowledge_base.name,
                role=role,
            )
            for knowledge_base, role in knowledge_bases
        ],
    )

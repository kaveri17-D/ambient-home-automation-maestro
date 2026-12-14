"""Google OAuth 2.0 / OIDC and logout endpoints under /api/v1/auth."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.schemas.domain import (
    GoogleAuthStatusResponse,
    GoogleLoginUrlResponse,
    TokenResponse,
    UserRead,
)
from app.services.google_oauth import (
    GOOGLE_SCOPES,
    OAUTH_COOKIE_PATH,
    OAUTH_HANDOFF_COOKIE_NAME,
    OAUTH_HANDOFF_TTL_SECONDS,
    OAUTH_STATE_COOKIE_NAME,
    OAUTH_STATE_TTL_SECONDS,
    GoogleOAuthError,
    build_google_authorization,
    decode_oauth_cookie_fallback,
    exchange_code_for_google_id_token,
    exchange_oauth_handoff_cookie,
    is_https_origin,
    resolve_frontend_origin,
    resolve_or_link_google_user,
    resolve_redirect_uri,
    resolve_request_origin,
    sanitize_return_path,
    verify_google_id_token,
    verify_oauth_state_and_cookie,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _clear_google_oauth_cookies(response: Response, *, request_origin: str, settings: Settings) -> None:
    secure = is_https_origin(request_origin) or settings.ENVIRONMENT in {"staging", "production"}
    response.delete_cookie(
        key=OAUTH_STATE_COOKIE_NAME,
        path=OAUTH_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=secure,
    )
    response.delete_cookie(
        key=OAUTH_HANDOFF_COOKIE_NAME,
        path=OAUTH_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=secure,
    )


def _error_redirect(
    *,
    frontend_origin: str,
    return_path: str,
    error_code: str,
    request_origin: str,
    settings: Settings,
) -> RedirectResponse:
    query = urlencode({"oauth_error": error_code})
    target = f"{frontend_origin.rstrip('/')}{return_path}?{query}"
    response = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
    _clear_google_oauth_cookies(response, request_origin=request_origin, settings=settings)
    return response


@router.get("/google/status", response_model=GoogleAuthStatusResponse)
def google_auth_status(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> GoogleAuthStatusResponse:
    request_origin = resolve_request_origin(request.headers, request.url)
    return GoogleAuthStatusResponse(
        enabled=settings.google_oauth_configured,
        client_configured=settings.google_oauth_configured,
        redirect_uri=resolve_redirect_uri(settings, request_origin),
        scopes=list(GOOGLE_SCOPES),
    )


@router.get("/google/login")
def google_login(
    request: Request,
    redirect: bool = Query(default=True),
    return_to: str | None = Query(default="/login"),
    frontend_origin: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> Response:
    request_origin = resolve_request_origin(request.headers, request.url)
    safe_frontend = resolve_frontend_origin(
        settings,
        request_origin=request_origin,
        requested_origin=frontend_origin,
    )
    safe_return_path = sanitize_return_path(return_to)

    try:
        auth_start = build_google_authorization(
            settings,
            request_origin=request_origin,
            requested_frontend_origin=safe_frontend,
            return_path=safe_return_path,
        )
    except GoogleOAuthError as exc:
        if not redirect:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        return _error_redirect(
            frontend_origin=safe_frontend,
            return_path=safe_return_path,
            error_code=exc.code,
            request_origin=request_origin,
            settings=settings,
        )

    if redirect:
        response: Response = RedirectResponse(
            url=auth_start.authorization_url,
            status_code=status.HTTP_302_FOUND,
        )
    else:
        payload = GoogleLoginUrlResponse(
            authorization_url=auth_start.authorization_url,
            redirect_uri=auth_start.redirect_uri,
        )
        response = JSONResponse(content=payload.model_dump())

    response.set_cookie(
        key=OAUTH_STATE_COOKIE_NAME,
        value=auth_start.cookie_value,
        max_age=OAUTH_STATE_TTL_SECONDS,
        path=OAUTH_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=auth_start.secure_cookie,
    )
    return response


@router.get("/google/callback")
async def google_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    ziva_google_oauth: str | None = Cookie(default=None, alias=OAUTH_STATE_COOKIE_NAME),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    request_origin = resolve_request_origin(request.headers, request.url)
    fallback_origin, fallback_path = decode_oauth_cookie_fallback(
        settings,
        cookie_value=ziva_google_oauth,
        request_origin=request_origin,
    )

    if error:
        mapped_error = "access_denied" if error == "access_denied" else "provider_error"
        return _error_redirect(
            frontend_origin=fallback_origin,
            return_path=fallback_path,
            error_code=mapped_error,
            request_origin=request_origin,
            settings=settings,
        )

    try:
        verified_session = verify_oauth_state_and_cookie(
            settings,
            state_param=state,
            cookie_value=ziva_google_oauth,
            request_origin=request_origin,
        )
        if not code:
            return _error_redirect(
                frontend_origin=verified_session.frontend_origin,
                return_path=verified_session.return_path,
                error_code="missing_code",
                request_origin=request_origin,
                settings=settings,
            )

        raw_id_token = await exchange_code_for_google_id_token(
            settings,
            code=code,
            code_verifier=verified_session.code_verifier,
            redirect_uri=verified_session.redirect_uri,
        )
        identity_info = await verify_google_id_token(
            settings,
            raw_id_token=raw_id_token,
            expected_nonce=verified_session.oidc_nonce,
        )
        user = resolve_or_link_google_user(db, identity_info=identity_info)
    except GoogleOAuthError as exc:
        target_origin = fallback_origin
        target_path = fallback_path
        if "verified_session" in locals():
            target_origin = verified_session.frontend_origin
            target_path = verified_session.return_path
        return _error_redirect(
            frontend_origin=target_origin,
            return_path=target_path,
            error_code=exc.code,
            request_origin=request_origin,
            settings=settings,
        )

    from app.services.google_oauth import create_oauth_handoff_cookie_value

    handoff_value = create_oauth_handoff_cookie_value(settings, user=user)
    secure = is_https_origin(request_origin) or settings.ENVIRONMENT in {"staging", "production"}
    success_url = (
        f"{verified_session.frontend_origin.rstrip('/')}"
        f"{verified_session.return_path}?oauth=success"
    )
    response = RedirectResponse(url=success_url, status_code=status.HTTP_302_FOUND)
    response.delete_cookie(
        key=OAUTH_STATE_COOKIE_NAME,
        path=OAUTH_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=secure,
    )
    response.set_cookie(
        key=OAUTH_HANDOFF_COOKIE_NAME,
        value=handoff_value,
        max_age=OAUTH_HANDOFF_TTL_SECONDS,
        path=OAUTH_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=secure,
    )
    return response


@router.post("/google/exchange", response_model=TokenResponse)
def google_exchange(
    request: Request,
    response: Response,
    ziva_oauth_handoff: str | None = Cookie(default=None, alias=OAUTH_HANDOFF_COOKIE_NAME),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    request_origin = resolve_request_origin(request.headers, request.url)
    secure = is_https_origin(request_origin) or settings.ENVIRONMENT in {"staging", "production"}
    try:
        user, access_token = exchange_oauth_handoff_cookie(
            settings,
            db,
            cookie_value=ziva_oauth_handoff,
        )
    except GoogleOAuthError as exc:
        response.delete_cookie(
            key=OAUTH_HANDOFF_COOKIE_NAME,
            path=OAUTH_COOKIE_PATH,
            httponly=True,
            samesite="lax",
            secure=secure,
        )
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    response.delete_cookie(
        key=OAUTH_HANDOFF_COOKIE_NAME,
        path=OAUTH_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=secure,
    )
    return TokenResponse(
        access_token=access_token,
        user=UserRead.model_validate(user),
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_tok = auth_header.split(" ", 1)[1].strip()
        try:
            from app.core.security import decode_access_token, revoke_token_jti

            payload = decode_access_token(raw_tok)
            revoke_token_jti(payload.get("jti"), payload.get("exp"))
        except Exception:
            pass
    request_origin = resolve_request_origin(request.headers, request.url)
    _clear_google_oauth_cookies(response, request_origin=request_origin, settings=settings)
    return {"detail": "Signed out successfully."}

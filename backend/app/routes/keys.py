"""Bring-your-own LLM keys, encrypted at rest (AD-15), for several providers (AD-158)."""
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import providers
from app.auth import require_owner
from app.config import Settings
from app.crypto import last4
from app.deps import get_app_settings, get_db
from app.errors import ApiError, not_found
from app.keys import target_for
from app.models import LlmKey, User
from app.runners import RunnerError
from app.schemas import KeyCreate, KeyOut, KeyTestError, KeyTestResult, KeyUpdate, ProviderOut

router = APIRouter(prefix="/api/keys", tags=["keys"])

OLLAMA_HOSTED = "Ollama runs on your own computer, so it works only when AgentDesk runs there too, not on a hosted server."


def _get_key(db: Session, user: User, key_id: int) -> LlmKey:
    key = db.get(LlmKey, key_id)
    if key is None or key.user_id != user.id:
        raise not_found("Key", key_id)
    return key


def _make_default(db: Session, user: User, key: LlmKey) -> None:
    db.execute(update(LlmKey).where(LlmKey.user_id == user.id, LlmKey.id != key.id).values(is_default=False))
    key.is_default = True


def _out(key: LlmKey, settings: Settings) -> KeyOut:
    return KeyOut(
        id=key.id,
        provider=key.provider,
        model=providers.model_for(key.provider, key.model, settings.llm_model),
        base_url=key.base_url,
        last4=key.last4,
        is_default=key.is_default,
        created_at=key.created_at,
    )


def _field_error(field: str, message: str) -> ApiError:
    """The same shape as a validation error, so the form can show it under the right field."""
    return ApiError(422, "validation_error", message, [{"field": f"body.{field}", "message": message, "type": "value_error"}])


@router.get("/providers", response_model=list[ProviderOut])
def list_providers(settings: Settings = Depends(get_app_settings), user: User = Depends(require_owner)):
    """What the Add a key form offers (AD-158)."""
    return [
        ProviderOut(
            id=p.id,
            name=p.name,
            default_model=providers.model_for(p.id, None, settings.llm_model),
            needs_key=p.needs_key,
            takes_base_url=p.takes_base_url,
            default_base_url=p.base_url if p.takes_base_url else "",
            available=not (p.takes_base_url and settings.hosted),
            free=p.free,
        )
        for p in providers.PROVIDERS.values()
    ]


@router.get("", response_model=list[KeyOut])
def list_keys(db: Session = Depends(get_db), user: User = Depends(require_owner), settings: Settings = Depends(get_app_settings)):
    return [_out(k, settings) for k in db.scalars(select(LlmKey).where(LlmKey.user_id == user.id).order_by(LlmKey.id))]


@router.post("", response_model=KeyOut, status_code=201)
def add_key(
    body: KeyCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
    settings: Settings = Depends(get_app_settings),
):
    provider = providers.get(body.provider)
    plain = body.api_key if provider.needs_key else ""
    if provider.needs_key and len(plain) < 8:
        raise _field_error("api_key", f"Paste your {provider.name} API key.")
    if not body.model and not provider.default_model and provider.id != providers.ANTHROPIC.id:
        raise _field_error("model", f"Enter the {provider.name} model your agents should use.")
    base_url = None
    if provider.takes_base_url:
        if settings.hosted:
            raise _field_error("base_url", OLLAMA_HOSTED)
        base_url = (body.base_url or provider.base_url).rstrip("/")
        problem = providers.check_base_url(base_url)
        if problem:
            raise _field_error("base_url", problem)
    elif body.base_url:
        raise _field_error("base_url", f"{provider.name} doesn't take a server address.")

    key = LlmKey(
        user_id=user.id,
        provider=provider.id,
        model=body.model or None,
        base_url=base_url,
        encrypted_key=request.app.state.cipher.encrypt(plain),
        last4=last4(plain) if plain else "",
        is_default=False,
    )
    db.add(key)
    db.flush()
    has_default = db.scalar(select(LlmKey.id).where(LlmKey.user_id == user.id, LlmKey.is_default.is_(True)))
    if body.is_default or not has_default:
        _make_default(db, user, key)
    db.commit()
    return _out(key, settings)


@router.patch("/{key_id}", response_model=KeyOut)
def change_model(
    key_id: int,
    body: KeyUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_owner),
    settings: Settings = Depends(get_app_settings),
):
    """AD-158: point a saved key at another model. The key itself stays as it is."""
    key = _get_key(db, user, key_id)
    key.model = body.model
    db.commit()
    return _out(key, settings)


@router.post("/{key_id}/default", response_model=KeyOut)
def set_default(
    key_id: int, db: Session = Depends(get_db), user: User = Depends(require_owner), settings: Settings = Depends(get_app_settings)
):
    key = _get_key(db, user, key_id)
    _make_default(db, user, key)
    db.commit()
    return _out(key, settings)


@router.post("/{key_id}/test", response_model=KeyTestResult)
def test_key(key_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_owner)):
    """One cheap provider call with this key (AD-16). The key itself never leaves the server."""
    key = _get_key(db, user, key_id)
    runner = request.app.state.runner_factory(request.app.state.cipher.decrypt(key.encrypted_key), target_for(key))
    try:
        model = runner.check()
    except RunnerError as exc:
        return KeyTestResult(ok=False, error=KeyTestError(code=exc.code, message=exc.message))
    return KeyTestResult(ok=True, model=model)


@router.delete("/{key_id}", status_code=204)
def delete_key(key_id: int, db: Session = Depends(get_db), user: User = Depends(require_owner)):
    db.delete(_get_key(db, user, key_id))
    db.commit()
    return Response(status_code=204)

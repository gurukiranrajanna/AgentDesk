"""Bring-your-own LLM keys, encrypted at rest (AD-15)."""
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.crypto import last4
from app.deps import get_db
from app.errors import not_found
from app.models import LlmKey, User
from app.runners import RunnerError
from app.schemas import KeyCreate, KeyOut, KeyTestError, KeyTestResult

router = APIRouter(prefix="/api/keys", tags=["keys"])


def _get_key(db: Session, user: User, key_id: int) -> LlmKey:
    key = db.get(LlmKey, key_id)
    if key is None or key.user_id != user.id:
        raise not_found("Key", key_id)
    return key


def _make_default(db: Session, user: User, key: LlmKey) -> None:
    db.execute(update(LlmKey).where(LlmKey.user_id == user.id, LlmKey.id != key.id).values(is_default=False))
    key.is_default = True


@router.get("", response_model=list[KeyOut])
def list_keys(db: Session = Depends(get_db), user: User = Depends(require_owner)):
    return db.scalars(select(LlmKey).where(LlmKey.user_id == user.id).order_by(LlmKey.id)).all()


@router.post("", response_model=KeyOut, status_code=201)
def add_key(body: KeyCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(require_owner)):
    plain = body.api_key
    key = LlmKey(
        user_id=user.id,
        provider=body.provider,
        encrypted_key=request.app.state.cipher.encrypt(plain),
        last4=last4(plain),
        is_default=False,
    )
    db.add(key)
    db.flush()
    has_default = db.scalar(select(LlmKey.id).where(LlmKey.user_id == user.id, LlmKey.is_default.is_(True)))
    if body.is_default or not has_default:
        _make_default(db, user, key)
    db.commit()
    return key


@router.post("/{key_id}/default", response_model=KeyOut)
def set_default(key_id: int, db: Session = Depends(get_db), user: User = Depends(require_owner)):
    key = _get_key(db, user, key_id)
    _make_default(db, user, key)
    db.commit()
    return key


@router.post("/{key_id}/test", response_model=KeyTestResult)
def test_key(key_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(require_owner)):
    """One cheap provider call with this key (AD-16). The key itself never leaves the server."""
    key = _get_key(db, user, key_id)
    runner = request.app.state.runner_factory(request.app.state.cipher.decrypt(key.encrypted_key))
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

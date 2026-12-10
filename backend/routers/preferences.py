from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

import db_models
from database import get_db
from models import UserPreferences
from routers.deps import require_csrf_if_cookie, require_current_user
from services.preferences import load_preferences, save_preferences

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


@router.get("", response_model=UserPreferences)
def get_preferences(
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    return load_preferences(db, current_user.id)


@router.put("", response_model=UserPreferences)
def put_preferences(
    payload: UserPreferences,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    return save_preferences(db, current_user.id, payload)

from fastapi import APIRouter, Depends, Request

from .. import config
from ..auth import require_auth
from ..services.weeks import build_weeks

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/meta")
def meta(request: Request, user=Depends(require_auth)):
    return {
        "user": {k: user[k] for k in ("id", "username", "display_name", "role")},
        "can_edit": user["role"] in config.EDITOR_ROLES,
        "is_admin": user["role"] == "admin",
        "weeks": build_weeks(),
        "clients": [{k: c[k] for k in ("name", "color", "text")} for c in config.CLIENTS],
        "methods": config.METHODS,
        "method_filters": ["PAUT", "TOFD", "AUT", "UTT", "MT", "PT", "VT", "PMI"],
        "cert_types": config.CERT_TYPES,
        "cert_filters": config.CERT_FILTERS,
        "training_statuses": config.TRAINING_STATUSES,
        "expiring_soon_days": config.EXPIRING_SOON_DAYS,
        "shifts": config.SHIFTS,
        "equipment_categories": config.EQUIPMENT_CATEGORIES,
        "equipment_statuses": config.EQUIPMENT_STATUSES,
        "roles": config.ROLES,
        "block_conflicts": request.app.state.settings.block_conflicts,
    }

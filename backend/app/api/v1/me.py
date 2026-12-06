from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.responses import envelope
from app.db.session import get_db
from app.modules.audit.models import record_audit
from app.modules.auth.dependencies import get_current_principal
from app.modules.auth.service import Principal, load_principal, touch_last_login
from app.modules.organizations.service import review_states
from app.modules.users.schemas import MeResponse, MeUpdate

router = APIRouter()


@router.get("/me")
def read_me(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict:
    touch_last_login(db, principal.user)
    states = review_states(db, [m.organization_id for m in principal.memberships])
    return envelope(MeResponse.from_principal(principal, states).model_dump(mode="json"))


@router.patch("/me")
def update_me(
    payload: MeUpdate, principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)
) -> dict:
    user = principal.user
    changes = payload.model_dump(exclude_unset=True)
    if "display_name" in changes and changes["display_name"] is None:
        changes.pop("display_name")
    before = {k: getattr(user, k) for k in changes}
    for key, value in changes.items():
        setattr(user, key, value.strip() if isinstance(value, str) else value)
    if changes:
        record_audit(
            db,
            action="USER_PROFILE_UPDATED",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=user.id,
            actor_type="USER",
            before=before,
            after={k: getattr(user, k) for k in changes},
        )
    db.commit()
    return envelope(MeResponse.from_principal(load_principal(db, user)).model_dump(mode="json"))

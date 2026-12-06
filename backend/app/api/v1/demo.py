import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.responses import envelope
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_principal
from app.modules.auth.service import Principal
from app.modules.demo.service import handover_code, start_session

router = APIRouter()


class DemoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["DONOR", "NGO", "VOLUNTEER"]


@router.post("/demo/session", status_code=201)
def demo_session(body: DemoIn, db: Session = Depends(get_db)) -> dict:
    return envelope(start_session(db, body.role))


@router.post("/demo/volunteer/tasks/{task_id}/handover-code")
def demo_handover_code(
    task_id: uuid.UUID, p: Principal = Depends(get_current_principal), db: Session = Depends(get_db)
) -> dict:
    data = handover_code(db, p, task_id)
    db.commit()
    return envelope(data)

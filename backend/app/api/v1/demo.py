from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.responses import envelope
from app.db.session import get_db
from app.modules.demo.service import start_session

router = APIRouter()


class DemoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["DONOR", "NGO", "VOLUNTEER"]


@router.post("/demo/session", status_code=201)
def demo_session(body: DemoIn, db: Session = Depends(get_db)) -> dict:
    return envelope(start_session(db, body.role))

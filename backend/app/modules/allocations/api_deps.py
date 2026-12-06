import uuid

from fastapi import Depends, Header

from app.modules.allocations import service as svc
from app.modules.auth.dependencies import get_current_principal
from app.modules.auth.service import Principal


def connection_scope(
    principal: Principal = Depends(get_current_principal),
    x_active_organization_id: uuid.UUID | None = Header(default=None),
) -> uuid.UUID | None:
    return svc.connection_scope(principal, x_active_organization_id)

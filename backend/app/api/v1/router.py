from fastapi import APIRouter

from app.api.v1 import allocations, demo, donations, internal, logistics, me, notifications, organizations, system

api_router = APIRouter()
api_router.include_router(system.router, tags=["system"])
api_router.include_router(me.router, tags=["identity"])
api_router.include_router(organizations.router, tags=["organizations"])
api_router.include_router(notifications.router, tags=["notifications"])
api_router.include_router(donations.router, tags=["donations"])
api_router.include_router(allocations.router, tags=["allocations"])
api_router.include_router(internal.router, tags=["internal"])
api_router.include_router(logistics.router, tags=["logistics"])
api_router.include_router(demo.router, tags=["demo"])

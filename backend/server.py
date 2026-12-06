"""Process entrypoint used by the container supervisor: `uvicorn server:app`."""

from app.main import app

__all__ = ["app"]

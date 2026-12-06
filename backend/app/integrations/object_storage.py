import logging

import requests

from app.core.config import get_settings
from app.core.errors import AppError

log = logging.getLogger(__name__)
APP_PREFIX = "bhojanmitra"
_storage_key: str | None = None


def _url() -> str:
    base = (get_settings().integration_proxy_url or "").strip() or "https://integrations.emergentagent.com"
    return base.rstrip("/") + "/objstore/api/v1/storage"


def _init(force: bool = False) -> str:
    global _storage_key
    if _storage_key and not force:
        return _storage_key
    key = get_settings().emergent_llm_key
    if not key:
        raise AppError("STORAGE_UNAVAILABLE", "File storage is not configured.", 503)
    resp = requests.post(f"{_url()}/init", json={"emergent_key": key}, timeout=30)
    if resp.status_code != 200:
        log.error("object storage init failed: %s", resp.status_code)
        raise AppError("STORAGE_UNAVAILABLE", "File storage is unavailable.", 503)
    _storage_key = resp.json()["storage_key"]
    return _storage_key


def _call(method: str, path: str, **kw) -> requests.Response:  # type: ignore[no-untyped-def]
    for attempt in (0, 1):
        headers = {"X-Storage-Key": _init(force=attempt == 1), **kw.pop("headers", {})}
        resp = requests.request(method, f"{_url()}/objects/{path}", headers=headers, timeout=120, **kw)
        if resp.status_code != 404 or attempt == 1:
            break
    if resp.status_code >= 400:
        log.error("object storage %s failed: %s", method, resp.status_code)
        raise AppError("STORAGE_UNAVAILABLE", "File storage request failed.", 503)
    return resp


def put_object(path: str, data: bytes, content_type: str) -> str:
    resp = _call("PUT", path, data=data, headers={"Content-Type": content_type})
    return str(resp.json()["path"])


def get_object(path: str) -> bytes:
    return _call("GET", path).content

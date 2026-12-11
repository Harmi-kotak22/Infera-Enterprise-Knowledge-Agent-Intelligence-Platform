import logging
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import quote

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


class DocumentStorageError(Exception):
    pass


class SupabaseDocumentStorage:
    def __init__(self, settings: Settings):
        if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
            raise DocumentStorageError(
                "Private document storage is not configured on the backend"
            )
        self._base_url = settings.SUPABASE_URL.rstrip("/")
        self._bucket = settings.SUPABASE_DOCUMENT_BUCKET
        self._service_key = settings.SUPABASE_SERVICE_ROLE_KEY.get_secret_value()

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self._service_key,
            "Authorization": f"Bearer {self._service_key}",
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _object_url(self, storage_path: str) -> str:
        bucket = quote(self._bucket, safe="")
        path = quote(storage_path, safe="/")
        return f"{self._base_url}/storage/v1/object/{bucket}/{path}"

    async def upload(self, storage_path: str, file_path: Path) -> None:
        async def chunks() -> AsyncIterator[bytes]:
            with file_path.open("rb") as source:
                while chunk := source.read(64 * 1024):
                    yield chunk

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(
                    self._object_url(storage_path),
                    content=chunks(),
                    headers={
                        **self._headers("application/pdf"),
                        "x-upsert": "false",
                    },
                )
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Could not upload the document to private storage"
            ) from exc
        if not response.is_success:
            logger.warning(
                "Private document upload rejected with status %s",
                response.status_code,
            )
            raise DocumentStorageError(
                "Private document storage rejected the upload"
            )

    async def retrieve(self, storage_path: str) -> bytes:
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.get(
                    self._object_url(storage_path), headers=self._headers()
                )
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Could not retrieve the document from private storage"
            ) from exc
        if not response.is_success:
            raise DocumentStorageError(
                "Private document storage could not retrieve the object"
            )
        return response.content

    async def delete(self, storage_path: str) -> None:
        bucket = quote(self._bucket, safe="")
        url = f"{self._base_url}/storage/v1/object/{bucket}"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    url,
                    json={"prefixes": [storage_path]},
                    headers=self._headers("application/json"),
                )
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Could not remove the object from private storage"
            ) from exc
        if not response.is_success:
            logger.error(
                "Private storage cleanup failed for object path %s with status %s",
                storage_path,
                response.status_code,
            )
            raise DocumentStorageError("Private storage cleanup failed")


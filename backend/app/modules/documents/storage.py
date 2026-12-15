import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


class DocumentStorageError(Exception):
    pass


class DocumentObjectNotFound(DocumentStorageError):
    pass


class DocumentRangeNotSatisfiable(DocumentStorageError):
    def __init__(self, content_range: str | None):
        self.content_range = content_range
        super().__init__("The requested byte range is not satisfiable")


@dataclass
class DocumentObjectStream:
    client: httpx.AsyncClient
    response: httpx.Response

    async def close(self) -> None:
        try:
            await self.response.aclose()
        finally:
            await self.client.aclose()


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

    async def ensure_bucket(self) -> None:
        bucket_url = (
            f"{self._base_url}/storage/v1/bucket/{quote(self._bucket, safe='')}"
        )
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    bucket_url,
                    headers=self._headers(),
                )
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Could not verify private document storage"
            ) from exc

        if response.status_code == 200:
            try:
                details = response.json()
            except ValueError:
                details = {}
            if isinstance(details, dict) and details.get("public") is True:
                raise DocumentStorageError(
                    "The configured document bucket must be private"
                )
            return
        if response.status_code not in {400, 404}:
            logger.warning(
                "Private document bucket check rejected with status %s",
                response.status_code,
            )
            raise DocumentStorageError("Could not verify private document storage")

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{self._base_url}/storage/v1/bucket",
                    json={
                        "id": self._bucket,
                        "name": self._bucket,
                        "public": False,
                    },
                    headers=self._headers("application/json"),
                )
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Could not create private document storage"
            ) from exc
        if not response.is_success:
            logger.warning(
                "Private document bucket creation rejected with status %s",
                response.status_code,
            )
            raise DocumentStorageError("Could not create the private document bucket")

    async def upload(self, storage_path: str, file_path: Path) -> None:
        async def chunks() -> AsyncIterator[bytes]:
            with file_path.open("rb") as source:
                while chunk := source.read(64 * 1024):
                    yield chunk

        await self.ensure_bucket()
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
            raise DocumentStorageError("Private document storage rejected the upload")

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

    async def download_to_file(self, storage_path: str, file_path: Path) -> int:
        stream = await self.open_download(storage_path)
        total_bytes = 0
        try:
            with file_path.open("wb") as target:
                async for chunk in stream.response.aiter_raw():
                    target.write(chunk)
                    total_bytes += len(chunk)
        except (OSError, httpx.HTTPError) as exc:
            raise DocumentStorageError(
                "Could not stage the private document for processing"
            ) from exc
        finally:
            await stream.close()
        return total_bytes

    async def open_download(
        self,
        storage_path: str,
        range_header: str | None = None,
    ) -> DocumentObjectStream:
        client = httpx.AsyncClient(timeout=60.0)
        headers = self._headers()
        if range_header:
            headers["Range"] = range_header
        try:
            request = client.build_request(
                "GET",
                self._object_url(storage_path),
                headers=headers,
            )
            response = await client.send(request, stream=True)
        except httpx.RequestError as exc:
            await client.aclose()
            raise DocumentStorageError(
                "Could not retrieve the document from private storage"
            ) from exc

        if response.status_code == 404:
            await response.aclose()
            await client.aclose()
            raise DocumentObjectNotFound("The stored document object was not found")
        if response.status_code == 416:
            content_range = response.headers.get("Content-Range")
            await response.aclose()
            await client.aclose()
            raise DocumentRangeNotSatisfiable(content_range)
        if response.status_code not in {200, 206}:
            logger.warning(
                "Private storage stream failed with status %s",
                response.status_code,
            )
            await response.aclose()
            await client.aclose()
            raise DocumentStorageError(
                "Private document storage could not retrieve the object"
            )
        return DocumentObjectStream(client=client, response=response)

    async def delete(self, storage_path: str) -> None:
        bucket = quote(self._bucket, safe="")
        url = f"{self._base_url}/storage/v1/object/{bucket}/{quote(storage_path, safe='/')}"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.delete(
                    url,
                    headers=self._headers("application/json"),
                )
        except httpx.RequestError as exc:
            raise DocumentStorageError(
                "Could not remove the object from private storage"
            ) from exc
        if response.status_code == 404:
            try:
                body = response.json()
            except ValueError:
                body = {}
            error_text = " ".join(
                str(body.get(key, ""))
                for key in ("error", "message", "code")
                if isinstance(body, dict)
            ).casefold()
            if "object not found" in error_text or "nosuchkey" in error_text:
                return
        if not response.is_success:
            logger.error(
                "Private storage cleanup failed for object path %s with status %s",
                storage_path,
                response.status_code,
            )
            raise DocumentStorageError("Private storage cleanup failed")

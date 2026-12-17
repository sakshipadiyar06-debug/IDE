from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol
from uuid import UUID

import httpx

from app.config import get_settings


class ObjectStorageError(RuntimeError):
    """A source object could not be read or written."""


class ObjectNotFound(ObjectStorageError):
    """The requested source object does not exist."""


class ObjectStorage(Protocol):
    def put(self, key: str, content: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...


def _validate_key(key: str) -> tuple[str, str]:
    parts = key.split("/")
    if len(parts) != 2:
        raise ObjectStorageError("Invalid storage object key")
    try:
        project_id = str(UUID(parts[0]))
        object_id = str(UUID(parts[1]))
    except (TypeError, ValueError) as exc:
        raise ObjectStorageError("Invalid storage object key") from exc
    return project_id, object_id


class LocalObjectStorage:
    """Persistent local adapter used by Compose; object keys are server-generated UUIDs."""

    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        project_id, object_id = _validate_key(key)
        path = (self.root / project_id / object_id).resolve()
        if self.root not in path.parents:
            raise ObjectStorageError("Invalid storage object key")
        return path

    def put(self, key: str, content: bytes) -> None:
        destination = self._path(key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: str | None = None
        try:
            with NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
                temporary_path = temporary.name
                temporary.write(content)
                temporary.flush()
            Path(temporary_path).replace(destination)
        except OSError as exc:
            if temporary_path:
                Path(temporary_path).unlink(missing_ok=True)
            raise ObjectStorageError("Could not store project file") from exc

    def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise ObjectNotFound("Project file content was not found") from exc
        except OSError as exc:
            raise ObjectStorageError("Could not read project file") from exc

    def delete(self, key: str) -> None:
        path = self._path(key)
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise ObjectStorageError("Could not remove project file") from exc


class SupabaseObjectStorage:
    """Private Supabase Storage adapter. The service role key stays on the backend."""

    def __init__(self, project_url: str, bucket: str, service_role_key: str) -> None:
        if not service_role_key:
            raise ObjectStorageError("SUPABASE_SERVICE_ROLE_KEY is required for Supabase Storage")
        self.base_url = project_url.rstrip("/")
        self.bucket = bucket
        self.headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
        }

    def _object_url(self, key: str) -> str:
        project_id, object_id = _validate_key(key)
        return f"{self.base_url}/storage/v1/object/{self.bucket}/{project_id}/{object_id}"

    @staticmethod
    def _raise_for_storage(response: httpx.Response) -> None:
        if response.status_code == 404:
            raise ObjectNotFound("Project file content was not found")
        if response.is_error:
            raise ObjectStorageError("Supabase Storage request failed")

    def put(self, key: str, content: bytes) -> None:
        try:
            response = httpx.post(
                self._object_url(key),
                content=content,
                headers={**self.headers, "Content-Type": "application/octet-stream", "x-upsert": "false"},
                timeout=20,
            )
        except httpx.HTTPError as exc:
            raise ObjectStorageError("Supabase Storage is unavailable") from exc
        self._raise_for_storage(response)

    def get(self, key: str) -> bytes:
        try:
            response = httpx.get(self._object_url(key), headers=self.headers, timeout=20)
        except httpx.HTTPError as exc:
            raise ObjectStorageError("Supabase Storage is unavailable") from exc
        self._raise_for_storage(response)
        return response.content

    def delete(self, key: str) -> None:
        project_id, object_id = _validate_key(key)
        try:
            response = httpx.delete(
                f"{self.base_url}/storage/v1/object/{self.bucket}",
                json={"prefixes": [f"{project_id}/{object_id}"]},
                headers=self.headers,
                timeout=20,
            )
        except httpx.HTTPError as exc:
            raise ObjectStorageError("Supabase Storage is unavailable") from exc
        self._raise_for_storage(response)


@lru_cache(maxsize=1)
def get_object_storage() -> ObjectStorage:
    settings = get_settings()
    backend = settings.storage_backend.lower()
    if backend == "local":
        return LocalObjectStorage(settings.storage_root)
    if backend == "supabase":
        return SupabaseObjectStorage(
            project_url=settings.supabase_url,
            bucket=settings.supabase_storage_bucket,
            service_role_key=settings.supabase_service_role_key,
        )
    raise ObjectStorageError("Unsupported storage backend")

import hashlib
import logging
import signal
import threading
import uuid
from datetime import datetime, timedelta, timezone

import docker
from docker.errors import APIError, DockerException, NotFound
from sqlalchemy import select, update

from app.config import get_settings
from app.database import SessionLocal
from app.models import BuildArtifact, BuildJob
from app.storage.object_store import ObjectStorageError, get_object_storage
from app.workers.build_executor import BuildExecutionError, BuildTimedOut, DockerBuildExecutor, plan_from_snapshot

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)
stop_event = threading.Event()


def claim_build() -> uuid.UUID | None:
    with SessionLocal() as db:
        job = db.scalar(
            select(BuildJob)
            .where(BuildJob.status == "queued")
            .order_by(BuildJob.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        db.commit()
        return job.id


def _write_failure(job_id: uuid.UUID, message: str, logs: str, timed_out: bool = False) -> None:
    with SessionLocal() as db:
        job = db.get(BuildJob, job_id)
        if job is None:
            return
        log_key = f"{job.project_id}/{uuid.uuid4()}"
        try:
            get_object_storage().put(log_key, logs.encode("utf-8", errors="replace")[-1_000_000:])
            job.log_object_key = log_key
        except ObjectStorageError:
            logger.exception("Could not persist failed build logs for build_id=%s", job_id)
        job.status = "timed_out" if timed_out else "failed"
        job.error_summary = message[:4000]
        job.finished_at = datetime.now(timezone.utc)
        snapshot = job.toolchain_snapshot or {}
        source_key = snapshot.get("source_archive_key")
        db.commit()
    if source_key:
        try:
            get_object_storage().delete(source_key)
        except ObjectStorageError:
            logger.warning("Could not remove completed build snapshot for build_id=%s", job_id)


def execute_build(job_id: uuid.UUID) -> None:
    logs = ""
    with SessionLocal() as db:
        job = db.get(BuildJob, job_id)
        if job is None:
            return
        snapshot = dict(job.toolchain_snapshot or {})
        project_id = job.project_id
    source_key = snapshot.get("source_archive_key")
    storage = None
    try:
        storage = get_object_storage()
        if not isinstance(source_key, str):
            raise BuildExecutionError("Build job is missing its source snapshot")
        source_archive = storage.get(source_key)
        plan = plan_from_snapshot(snapshot)
        executor = DockerBuildExecutor()
        try:
            logs, artifacts, success = executor.execute(job_id, plan, source_archive)
        finally:
            executor.close()
        if not success:
            _write_failure(job_id, "Compiler returned an error", logs)
            return

        stored_keys: list[str] = []
        try:
            with SessionLocal() as db:
                job = db.get(BuildJob, job_id)
                if job is None:
                    return
                for name, artifact_type, content in artifacts:
                    artifact_key = f"{project_id}/{uuid.uuid4()}"
                    storage.put(artifact_key, content)
                    stored_keys.append(artifact_key)
                    record = BuildArtifact(
                        build_id=job.id,
                        name=name,
                        artifact_type=artifact_type,
                        object_key=artifact_key,
                        size_bytes=len(content),
                        sha256=hashlib.sha256(content).hexdigest(),
                    )
                    db.add(record)
                log_key = f"{project_id}/{uuid.uuid4()}"
                storage.put(log_key, logs.encode("utf-8", errors="replace")[-1_000_000:])
                stored_keys.append(log_key)
                job.log_object_key = log_key
                job.status = "succeeded"
                if not artifacts:
                    job.error_summary = "Compilation completed without a registered firmware artifact"
                job.finished_at = datetime.now(timezone.utc)
                db.commit()
        except Exception:
            for key in stored_keys:
                try:
                    storage.delete(key)
                except ObjectStorageError:
                    logger.warning("Could not remove uncommitted build output object")
            raise
    except BuildTimedOut as exc:
        _write_failure(job_id, str(exc), exc.logs or logs, timed_out=True)
    except (BuildExecutionError, ObjectStorageError) as exc:
        error_logs = exc.logs if isinstance(exc, BuildExecutionError) else ""
        _write_failure(job_id, str(exc), error_logs or logs or f"Build failed: {exc}\n")
    except Exception as exc:
        logger.exception("Unexpected build worker error for build_id=%s", job_id)
        _write_failure(job_id, "Build worker encountered an unexpected error", logs or f"Build failed: {exc}\n")
    finally:
        if storage is not None and isinstance(source_key, str):
            try:
                storage.delete(source_key)
            except ObjectStorageError:
                logger.warning("Could not remove build source snapshot for build_id=%s", job_id)


def recover_stale_builds() -> None:
    """Mark jobs abandoned by a terminated worker and remove their Docker scratch resources."""
    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.build_timeout_seconds + 120)
    stale: list[tuple[uuid.UUID, str | None]] = []
    with SessionLocal() as db:
        candidates = db.scalars(
            select(BuildJob).where(BuildJob.status == "running", BuildJob.started_at < cutoff)
        ).all()
        for candidate in candidates:
            log_key = f"{candidate.project_id}/{uuid.uuid4()}"
            try:
                get_object_storage().put(log_key, b"Build worker stopped before recording a final result.\n")
            except ObjectStorageError:
                log_key = None
            changed = db.execute(
                update(BuildJob)
                .where(BuildJob.id == candidate.id, BuildJob.status == "running", BuildJob.started_at < cutoff)
                .values(
                    status="timed_out",
                    error_summary="Build worker stopped before recording a final result",
                    finished_at=datetime.now(timezone.utc),
                    log_object_key=log_key,
                )
            )
            if changed.rowcount == 1:
                stale.append((candidate.id, (candidate.toolchain_snapshot or {}).get("source_archive_key")))
        db.commit()

    if not stale:
        return
    try:
        client = docker.from_env(timeout=10)
    except DockerException:
        client = None
    for build_id, source_key in stale:
        if source_key:
            try:
                get_object_storage().delete(source_key)
            except ObjectStorageError:
                logger.warning("Could not remove abandoned source snapshot for build_id=%s", build_id)
        if client is None:
            continue
        filters = {"label": [f"build-id={build_id}"]}
        try:
            containers = client.containers.list(all=True, filters=filters)
            volumes = client.volumes.list(filters=filters)
            for container in containers:
                container.remove(force=True)
            for volume in volumes:
                volume.remove(force=True)
        except (APIError, DockerException, NotFound):
            logger.warning("Could not remove all abandoned Docker resources for build_id=%s", build_id)
    if client is not None:
        client.close()


def run_worker() -> None:
    def stop(*_args) -> None:
        stop_event.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    settings = get_settings()
    recover_stale_builds()
    logger.info("Build worker started; polling database for queued jobs")
    while not stop_event.is_set():
        try:
            job_id = claim_build()
            if job_id is None:
                stop_event.wait(settings.build_worker_poll_seconds)
                continue
            logger.info("Processing build_id=%s", job_id)
            execute_build(job_id)
        except Exception:
            logger.exception("Build worker loop error")
            stop_event.wait(settings.build_worker_poll_seconds)
    logger.info("Build worker stopped")


if __name__ == "__main__":
    run_worker()

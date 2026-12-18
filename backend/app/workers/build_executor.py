import fnmatch
import io
import logging
import re
import tarfile
import threading
import uuid
import zipfile
from pathlib import PurePosixPath
from time import monotonic
from typing import Any

import docker
from docker.errors import APIError, DockerException, ImageNotFound, NotFound
from docker.models.containers import Container

from app.compiler.contracts import BuildPlan
from app.config import get_settings

logger = logging.getLogger(__name__)
PINNED_IMAGE = re.compile(r"^[A-Za-z0-9./:_-]+@sha256:[a-fA-F0-9]{64}$")
MAX_LOG_BYTES = 1_000_000
ARTIFACT_EXTENSIONS = {".bin", ".hex", ".elf", ".uf2", ".mpy"}


class BuildExecutionError(RuntimeError):
    """The isolated compiler container could not complete a build."""

    def __init__(self, message: str, logs: str = "") -> None:
        super().__init__(message)
        self.logs = logs


class BuildTimedOut(BuildExecutionError):
    """The configured wall clock limit stopped a build."""


def plan_from_snapshot(snapshot: dict[str, Any]) -> BuildPlan:
    def commands(key: str) -> tuple[tuple[str, ...], ...]:
        values = snapshot.get(key)
        if not isinstance(values, list) or any(
            not isinstance(command, list)
            or not command
            or any(not isinstance(argument, str) or "\x00" in argument for argument in command)
            for command in values
        ):
            raise BuildExecutionError(f"Build snapshot contains invalid {key}")
        return tuple(tuple(command) for command in values)

    image = snapshot.get("toolchain_image")
    if not isinstance(image, str) or not PINNED_IMAGE.fullmatch(image):
        raise BuildExecutionError("The build snapshot does not use an immutable SHA-256 toolchain image")
    environment = snapshot.get("environment")
    profile_key = snapshot.get("profile_key")
    if not isinstance(environment, str) or not isinstance(profile_key, str):
        raise BuildExecutionError("Build snapshot is missing its environment or profile")
    env_rows = snapshot.get("environment_variables", [])
    if not isinstance(env_rows, list) or any(
        not isinstance(row, list) or len(row) != 2 or any(not isinstance(part, str) for part in row)
        for row in env_rows
    ):
        raise BuildExecutionError("Build snapshot contains invalid environment variables")
    dependencies = snapshot.get("approved_dependencies", [])
    globs = snapshot.get("artifact_globs", [])
    artifact_types = snapshot.get("artifact_types", [])
    if not all(isinstance(values, list) and all(isinstance(value, str) for value in values)
               for values in (dependencies, globs, artifact_types)):
        raise BuildExecutionError("Build snapshot contains invalid dependency or artifact metadata")
    return BuildPlan(
        environment=environment,
        profile_key=profile_key,
        toolchain_image=image,
        preparation_commands=commands("preparation_commands"),
        compile_commands=commands("compile_commands"),
        environment_variables=tuple((row[0], row[1]) for row in env_rows),
        approved_dependencies=tuple(dependencies),
        artifact_globs=tuple(globs),
        artifact_types=tuple(artifact_types),
        deployment_required=bool(snapshot.get("deployment_required", False)),
    )


def _safe_source_tar(archive_bytes: bytes, max_bytes: int) -> bytes:
    output = io.BytesIO()
    total_size = 0
    seen: set[str] = set()
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive, tarfile.open(fileobj=output, mode="w") as tar:
        for directory in ("project", "build", "output"):
            member = tarfile.TarInfo(name=f"{directory}/")
            member.type = tarfile.DIRTYPE
            member.mode = 0o755
            member.uid = 10001
            member.gid = 10001
            tar.addfile(member)
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            path = PurePosixPath(entry.filename)
            if (
                path.is_absolute()
                or not path.parts
                or any(part in {"", ".", ".."} for part in path.parts)
                or "\\" in entry.filename
                or any(ord(character) < 32 or ord(character) == 127 for character in entry.filename)
                or entry.filename in seen
                or ((entry.external_attr >> 16) & 0o170000) == 0o120000
            ):
                raise BuildExecutionError("Source snapshot contains an unsafe or duplicate path")
            seen.add(entry.filename)
            total_size += entry.file_size
            if total_size > max_bytes:
                raise BuildExecutionError("Source snapshot exceeds the configured build size limit")
            content = archive.read(entry)
            if len(content) != entry.file_size:
                raise BuildExecutionError("Source snapshot contains a truncated file")
            member = tarfile.TarInfo(name=f"project/{entry.filename}")
            member.size = len(content)
            member.mode = 0o644
            member.uid = 10001
            member.gid = 10001
            tar.addfile(member, io.BytesIO(content))
    return output.getvalue()


def _matches_artifact_glob(relative: str, pattern: str) -> bool:
    """Match POSIX globs where '**/' also matches zero directory segments."""
    if fnmatch.fnmatchcase(relative, pattern):
        return True
    if "/**/" in pattern:
        collapsed = pattern.replace("/**/", "/")
        if fnmatch.fnmatchcase(relative, collapsed):
            return True
    regex = "^" + re.escape(pattern)
    regex = regex.replace(r"/\*\*/", r"(?:/|/.+/)")
    regex = regex.replace(r"\*\*", r".*")
    regex = regex.replace(r"\*", r"[^/]*")
    regex = regex.replace(r"\?", r"[^/]")
    regex += "$"
    return re.match(regex, relative) is not None


class DockerBuildExecutor:
    """Run trusted argv plans in a network-disabled, per-build Docker container."""

    def __init__(self, client: docker.DockerClient | None = None) -> None:
        self.client = client or docker.from_env(timeout=get_settings().build_timeout_seconds + 60)

    def close(self) -> None:
        self.client.close()

    @staticmethod
    def _append_tail(buffer: bytearray, data: bytes) -> None:
        if not data:
            return
        buffer.extend(data)
        if len(buffer) > MAX_LOG_BYTES:
            del buffer[:len(buffer) - MAX_LOG_BYTES]

    def _collect_stream(self, exec_id: str, logs: bytearray) -> int:
        stream = self.client.api.exec_start(exec_id, stream=True, demux=True)
        for stdout, stderr in stream:
            self._append_tail(logs, stdout or b"")
            self._append_tail(logs, stderr or b"")
        result = self.client.api.exec_inspect(exec_id)
        return int(result.get("ExitCode") or 0)

    @staticmethod
    def _collect_allowed_artifacts(container: Container, plan: BuildPlan) -> list[tuple[str, str, bytes]]:
        allowed_globs = []
        for pattern in plan.artifact_globs:
            if not pattern.startswith(("/workspace/output/", "/workspace/build/")) or ".." in PurePosixPath(pattern).parts:
                raise BuildExecutionError("Build snapshot contains an unsafe artifact path")
            allowed_globs.append(pattern.removeprefix("/workspace/"))
        if not allowed_globs:
            return []
        find_exec = container.client.exec_create(
            container.id,
            cmd=["find", "/workspace/output", "/workspace/build", "-type", "f", "-print0"],
            stdout=True,
            stderr=True,
            workdir="/workspace/project",
            user="10001:10001",
        )
        path_output = bytearray()
        for stdout, _stderr in container.client.exec_start(find_exec["Id"], stream=True, demux=True):
            if stdout:
                path_output.extend(stdout)
                if len(path_output) > 1_000_000:
                    raise BuildExecutionError("Build produced too many candidate output files")
        find_status = container.client.exec_inspect(find_exec["Id"])
        if int(find_status.get("ExitCode") or 0) != 0:
            return []

        candidates: list[str] = []
        allowed_types = set(plan.artifact_types)
        for raw_path in path_output.split(b"\x00"):
            if not raw_path:
                continue
            path = raw_path.decode("utf-8", errors="strict")
            if not path.startswith(("/workspace/output/", "/workspace/build/")):
                continue
            relative = path.removeprefix("/workspace/")
            if any(ord(character) < 32 or ord(character) == 127 for character in relative):
                continue
            suffix = PurePosixPath(relative).suffix.lower()
            if suffix not in ARTIFACT_EXTENSIONS or suffix.lstrip(".") not in allowed_types:
                continue
            if any(_matches_artifact_glob(relative, pattern) for pattern in allowed_globs):
                candidates.append(path)
                if len(candidates) > 128:
                    raise BuildExecutionError("Build produced too many firmware artifacts")

        found: list[tuple[str, str, bytes]] = []
        total_size = 0
        max_artifact = get_settings().max_build_artifact_bytes
        for path in candidates:
            chunks, _ = container.get_archive(path)
            archive_data = bytearray()
            for chunk in chunks:
                archive_data.extend(chunk)
                if len(archive_data) > max_artifact + 1_000_000:
                    raise BuildExecutionError("Artifact transfer exceeded its size limit")
            with tarfile.open(fileobj=io.BytesIO(archive_data), mode="r:*") as archive:
                member = next((item for item in archive.getmembers() if item.isfile() and not item.issym() and not item.islnk()), None)
                if member is None or member.size < 0 or member.size > max_artifact:
                    raise BuildExecutionError("A generated artifact has an invalid size or file type")
                file_object = archive.extractfile(member)
                if file_object is None:
                    continue
                content = file_object.read(max_artifact + 1)
                if len(content) != member.size or len(content) > max_artifact:
                    raise BuildExecutionError("A generated artifact has an invalid size")
                total_size += len(content)
                if total_size > max_artifact * 4:
                    raise BuildExecutionError("The build generated too much artifact data")
                suffix = PurePosixPath(path).suffix.lower().lstrip(".")
                found.append((PurePosixPath(path).name, suffix, content))
        return found

    def execute(self, job_id: uuid.UUID, plan: BuildPlan, source_archive: bytes) -> tuple[str, list[tuple[str, str, bytes]], bool]:
        if not PINNED_IMAGE.fullmatch(plan.toolchain_image):
            raise BuildExecutionError("Builds require a toolchain image pinned by immutable SHA-256 digest")
        try:
            self.client.images.get(plan.toolchain_image)
        except ImageNotFound as exc:
            raise BuildExecutionError("The pinned toolchain image is not cached on this worker") from exc
        except DockerException as exc:
            raise BuildExecutionError("Docker Engine is unavailable on this worker") from exc
        source_tar = _safe_source_tar(source_archive, get_settings().max_build_source_bytes)
        volume = None
        container = None
        logs = bytearray()
        timed_out = threading.Event()
        deadline = monotonic() + get_settings().build_timeout_seconds
        timer = None
        try:
            volume = self.client.volumes.create(
                name=f"cfs-build-{job_id.hex}",
                labels={"app": "cloud-firmware-studio", "build-id": str(job_id)},
            )
            container = self.client.containers.create(
                image=plan.toolchain_image,
                command=["/bin/sh", "-c", "while :; do sleep 3600; done"],
                name=f"cfs-build-{job_id.hex[:16]}",
                labels={"app": "cloud-firmware-studio", "build-id": str(job_id)},
                user="10001:10001",
                working_dir="/workspace/project",
                environment=dict(plan.environment_variables),
                network_mode="none",
                read_only=True,
                cap_drop=["ALL"],
                security_opt=["no-new-privileges:true"],
                pids_limit=256,
                mem_limit="2g",
                nano_cpus=2_000_000_000,
                tmpfs={"/tmp": "rw,noexec,nosuid,size=256m"},
                volumes={volume.name: {"bind": "/workspace", "mode": "rw"}},
                detach=True,
            )
            container.start()
            if not container.put_archive("/workspace", source_tar):
                raise BuildExecutionError("Could not copy the immutable project snapshot into the build container")

            def stop_at_deadline() -> None:
                timed_out.set()
                try:
                    container.kill()
                except (APIError, DockerException, NotFound):
                    pass

            timer = threading.Timer(get_settings().build_timeout_seconds, stop_at_deadline)
            timer.daemon = True
            timer.start()
            commands = (*plan.preparation_commands, *plan.compile_commands)
            for command in commands:
                if timed_out.is_set() or monotonic() >= deadline:
                    raise BuildTimedOut("Build exceeded the configured wall-clock limit")
                self._append_tail(logs, ("$ " + " ".join(command) + "\n").encode())
                exec_info = self.client.api.exec_create(
                    container.id,
                    cmd=list(command),
                    stdout=True,
                    stderr=True,
                    workdir="/workspace/project",
                    user="10001:10001",
                    environment=dict(plan.environment_variables),
                )
                exit_code = self._collect_stream(exec_info["Id"], logs)
                if timed_out.is_set():
                    raise BuildTimedOut("Build exceeded the configured wall-clock limit")
                if exit_code != 0:
                    self._append_tail(logs, f"\nCompiler command exited with status {exit_code}.\n".encode())
                    return logs.decode("utf-8", errors="replace"), [], False
            artifacts = self._collect_allowed_artifacts(container, plan)
            if not artifacts:
                self._append_tail(logs, b"\nBuild completed without any registered firmware artifacts.\n")
            return logs.decode("utf-8", errors="replace"), artifacts, True
        except BuildExecutionError as exc:
            if not exc.logs:
                exc.logs = logs.decode("utf-8", errors="replace")
            raise
        except (APIError, DockerException) as exc:
            if timed_out.is_set():
                raise BuildTimedOut("Build exceeded the configured wall-clock limit", logs.decode("utf-8", errors="replace")) from exc
            raise BuildExecutionError("The isolated Docker build worker could not run the pinned image", logs.decode("utf-8", errors="replace")) from exc
        finally:
            if timer is not None:
                timer.cancel()
            if container is not None:
                try:
                    container.remove(force=True)
                except (APIError, DockerException, NotFound):
                    logger.warning("Could not remove build container for build_id=%s", job_id)
            if volume is not None:
                try:
                    volume.remove(force=True)
                except (APIError, DockerException, NotFound):
                    logger.warning("Could not remove build volume for build_id=%s", job_id)

from dataclasses import dataclass
from typing import Protocol


PROJECT_ROOT = "/workspace/project"
BUILD_ROOT = "/workspace/build"
OUTPUT_ROOT = "/workspace/output"


@dataclass(frozen=True)
class BuildProfile:
    """Server-curated SDK/profile values; never populate this from project input."""

    key: str
    environment: str
    toolchain_image: str
    board_key: str
    approved_dependencies: tuple[str, ...] = ()
    board_fqbn: str | None = None
    platformio_environment: str | None = None
    esp_idf_target: str | None = None
    cmake_toolchain_file: str | None = None
    pico_sdk_path: str | None = None
    pico_board: str | None = None
    compile_mpy: bool = False


@dataclass(frozen=True)
class BuildPlan:
    environment: str
    profile_key: str
    toolchain_image: str
    preparation_commands: tuple[tuple[str, ...], ...]
    compile_commands: tuple[tuple[str, ...], ...]
    environment_variables: tuple[tuple[str, str], ...]
    approved_dependencies: tuple[str, ...]
    artifact_globs: tuple[str, ...]
    artifact_types: tuple[str, ...]
    deployment_required: bool = False


class BuildAdapter(Protocol):
    key: str

    def validate_project(self, files: frozenset[str], profile: BuildProfile) -> None: ...

    def resolve_dependencies(self, files: frozenset[str], profile: BuildProfile) -> tuple[str, ...]: ...

    def prepare_environment(self, profile: BuildProfile) -> tuple[tuple[str, ...], ...]: ...

    def environment_variables(self, profile: BuildProfile) -> tuple[tuple[str, str], ...]: ...

    def requires_device_deployment(self, profile: BuildProfile) -> bool: ...

    def compile_project(self, files: frozenset[str], profile: BuildProfile) -> tuple[tuple[str, ...], ...]: ...

    def collect_artifacts(self, profile: BuildProfile) -> tuple[tuple[str, ...], tuple[str, ...]]: ...

    def retrieve_build_logs(self, stdout: str, stderr: str, max_bytes: int = 1_000_000) -> str: ...

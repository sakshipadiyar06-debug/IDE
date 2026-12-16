from app.compiler.contracts import BUILD_ROOT, OUTPUT_ROOT, PROJECT_ROOT, BuildProfile


class AdapterError(ValueError):
    """Raised when a project does not match its selected build profile."""


class BaseAdapter:
    key = "base"

    def validate_project(self, files: frozenset[str], profile: BuildProfile) -> None:
        if profile.environment != self.key:
            raise AdapterError("SDK profile environment does not match the project")
        if not files:
            raise AdapterError("Project has no files")
        for path in files:
            parts = path.split("/")
            if (
                not path
                or path.startswith("/")
                or "\\" in path
                or any(part in ("", ".", "..") for part in parts)
                or any(ord(character) < 32 for character in path)
            ):
                raise AdapterError("Project manifest contains an unsafe path")

    def resolve_dependencies(self, files: frozenset[str], profile: BuildProfile) -> tuple[str, ...]:
        # Dependencies must be pinned in the trusted SDK/profile catalog before
        # the worker image is built. User manifests are never shell commands.
        return profile.approved_dependencies

    def prepare_environment(self, profile: BuildProfile) -> tuple[tuple[str, ...], ...]:
        return (("mkdir", "-p", BUILD_ROOT, OUTPUT_ROOT),)

    def environment_variables(self, profile: BuildProfile) -> tuple[tuple[str, str], ...]:
        return ()

    def requires_device_deployment(self, profile: BuildProfile) -> bool:
        return False

    def retrieve_build_logs(self, stdout: str, stderr: str, max_bytes: int = 1_000_000) -> str:
        output = "".join(("[stdout]\n", stdout, "\n[stderr]\n", stderr))
        encoded = output.encode("utf-8", errors="replace")
        if len(encoded) <= max_bytes:
            return output
        return "[log truncated; showing tail]\n" + encoded[-max_bytes:].decode("utf-8", errors="replace")

    @staticmethod
    def require(files: frozenset[str], *paths: str) -> None:
        missing = [path for path in paths if path not in files]
        if missing:
            raise AdapterError(f"Required project file(s) missing: {', '.join(missing)}")

    @staticmethod
    def source_files(files: frozenset[str]) -> tuple[str, ...]:
        return tuple(path for path in files if path.lower().endswith((".c", ".cc", ".cpp", ".cxx", ".ino")))

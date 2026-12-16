import hashlib

from app.compiler.adapters.common import AdapterError, BaseAdapter
from app.compiler.contracts import OUTPUT_ROOT, PROJECT_ROOT, BuildProfile


class MicroPythonAdapter(BaseAdapter):
    key = "micropython"

    def validate_project(self, files: frozenset[str], profile: BuildProfile) -> None:
        super().validate_project(files, profile)
        if not any(path.lower().endswith(".py") for path in files):
            raise AdapterError("MicroPython projects need at least one .py source file")

    def compile_project(self, files: frozenset[str], profile: BuildProfile) -> tuple[tuple[str, ...], ...]:
        self.validate_project(files, profile)
        if not profile.compile_mpy:
            return ()
        return tuple(
            (
                "mpy-cross", "-o",
                f"{OUTPUT_ROOT}/{hashlib.sha256(path.encode('utf-8')).hexdigest()[:12]}-{path.rsplit('/', 1)[-1][:-3]}.mpy",
                f"{PROJECT_ROOT}/{path}",
            )
            for path in sorted(files)
            if path.lower().endswith(".py")
        )

    def collect_artifacts(self, profile: BuildProfile) -> tuple[tuple[str, ...], tuple[str, ...]]:
        if not profile.compile_mpy:
            return ((), ())
        return ((f"{OUTPUT_ROOT}/*.mpy",), ("mpy",))

    def requires_device_deployment(self, profile: BuildProfile) -> bool:
        return True

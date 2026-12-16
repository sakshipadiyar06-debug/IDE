from app.compiler.adapters.common import AdapterError, BaseAdapter
from app.compiler.contracts import BUILD_ROOT, PROJECT_ROOT, BuildProfile


class PlatformIOAdapter(BaseAdapter):
    key = "platformio"

    def validate_project(self, files: frozenset[str], profile: BuildProfile) -> None:
        super().validate_project(files, profile)
        self.require(files, "platformio.ini")
        if not any(path.startswith("src/") for path in files):
            raise AdapterError("PlatformIO projects need a src/ directory with source files")
        if not profile.platformio_environment:
            raise AdapterError("The selected SDK profile has no registered PlatformIO environment")

    def compile_project(self, files: frozenset[str], profile: BuildProfile) -> tuple[tuple[str, ...], ...]:
        self.validate_project(files, profile)
        return ((
            "pio", "run", "--project-dir", PROJECT_ROOT,
            "--environment", profile.platformio_environment or "",
        ),)

    def environment_variables(self, profile: BuildProfile) -> tuple[tuple[str, str], ...]:
        return (("PLATFORMIO_BUILD_DIR", BUILD_ROOT),)

    def collect_artifacts(self, profile: BuildProfile) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return ((f"{BUILD_ROOT}/**/*.bin", f"{BUILD_ROOT}/**/*.hex", f"{BUILD_ROOT}/**/*.elf"), ("bin", "hex", "elf"))

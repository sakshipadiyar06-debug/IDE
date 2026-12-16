from app.compiler.adapters.common import AdapterError, BaseAdapter
from app.compiler.contracts import BUILD_ROOT, PROJECT_ROOT, BuildProfile


class EspIdfAdapter(BaseAdapter):
    key = "esp_idf"

    def validate_project(self, files: frozenset[str], profile: BuildProfile) -> None:
        super().validate_project(files, profile)
        self.require(files, "CMakeLists.txt")
        if not any(path.startswith("main/") for path in files):
            raise AdapterError("ESP-IDF projects need a main/ component")
        if not profile.esp_idf_target:
            raise AdapterError("The SDK profile has no registered ESP-IDF target")

    def compile_project(self, files: frozenset[str], profile: BuildProfile) -> tuple[tuple[str, ...], ...]:
        self.validate_project(files, profile)
        target = ("idf.py", "-C", PROJECT_ROOT, "-B", BUILD_ROOT, "set-target", profile.esp_idf_target or "")
        build = ("idf.py", "-C", PROJECT_ROOT, "-B", BUILD_ROOT, "build")
        return (target, build)

    def collect_artifacts(self, profile: BuildProfile) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return ((f"{BUILD_ROOT}/**/*.bin", f"{BUILD_ROOT}/**/*.elf"), ("bin", "elf"))

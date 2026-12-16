from app.compiler.adapters.common import AdapterError, BaseAdapter
from app.compiler.contracts import BUILD_ROOT, OUTPUT_ROOT, PROJECT_ROOT, BuildProfile


class ArduinoCliAdapter(BaseAdapter):
    key = "arduino"

    def validate_project(self, files: frozenset[str], profile: BuildProfile) -> None:
        super().validate_project(files, profile)
        if not any(path.lower().endswith(".ino") for path in files):
            raise AdapterError("Arduino CLI projects need an .ino sketch; .cpp and .h files may accompany it")
        if not profile.board_fqbn:
            raise AdapterError("The selected SDK profile has no registered Arduino FQBN")

    def compile_project(self, files: frozenset[str], profile: BuildProfile) -> tuple[tuple[str, ...], ...]:
        self.validate_project(files, profile)
        return ((
            "arduino-cli", "compile", "--fqbn", profile.board_fqbn or "",
            "--build-path", BUILD_ROOT, "--output-dir", OUTPUT_ROOT, PROJECT_ROOT,
        ),)

    def collect_artifacts(self, profile: BuildProfile) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return ((f"{OUTPUT_ROOT}/**/*.bin", f"{OUTPUT_ROOT}/**/*.hex", f"{OUTPUT_ROOT}/**/*.elf"), ("bin", "hex", "elf"))

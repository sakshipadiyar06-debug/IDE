from app.compiler.adapters.common import AdapterError, BaseAdapter
from app.compiler.contracts import BUILD_ROOT, PROJECT_ROOT, BuildProfile


class PicoAdapter(BaseAdapter):
    key = "pico"

    def validate_project(self, files: frozenset[str], profile: BuildProfile) -> None:
        super().validate_project(files, profile)
        self.require(files, "CMakeLists.txt")
        if not self.source_files(files):
            raise AdapterError("Pico projects need at least one C/C++ source file")
        if not profile.pico_sdk_path:
            raise AdapterError("The SDK profile has no registered Pico SDK path")
        if not profile.pico_board:
            raise AdapterError("The SDK profile has no registered Pico board target")

    def compile_project(self, files: frozenset[str], profile: BuildProfile) -> tuple[tuple[str, ...], ...]:
        self.validate_project(files, profile)
        configure = (
            "cmake", "-S", PROJECT_ROOT, "-B", BUILD_ROOT,
            f"-DPICO_SDK_PATH={profile.pico_sdk_path}",
            f"-DPICO_BOARD={profile.pico_board}",
        )
        return (configure, ("cmake", "--build", BUILD_ROOT, "--parallel", "2"))

    def collect_artifacts(self, profile: BuildProfile) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return ((f"{BUILD_ROOT}/**/*.uf2", f"{BUILD_ROOT}/**/*.elf", f"{BUILD_ROOT}/**/*.bin"), ("uf2", "elf", "bin"))

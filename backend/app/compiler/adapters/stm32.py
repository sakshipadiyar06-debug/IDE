from app.compiler.adapters.common import AdapterError, BaseAdapter
from app.compiler.contracts import BUILD_ROOT, PROJECT_ROOT, BuildProfile


class Stm32Adapter(BaseAdapter):
    key = "stm32"

    def validate_project(self, files: frozenset[str], profile: BuildProfile) -> None:
        super().validate_project(files, profile)
        if "CMakeLists.txt" not in files and "Makefile" not in files:
            raise AdapterError("STM32 projects need CMakeLists.txt or Makefile")
        if not self.source_files(files):
            raise AdapterError("STM32 project has no C/C++ source files")
        if not any(path.lower().endswith((".s", ".asm")) for path in files):
            raise AdapterError("STM32 projects need a startup assembly file")
        if not any(path.lower().endswith(".ld") for path in files):
            raise AdapterError("STM32 projects need a linker script")
        if "CMakeLists.txt" in files and not profile.cmake_toolchain_file:
            raise AdapterError("The SDK profile has no registered ARM CMake toolchain file")

    def compile_project(self, files: frozenset[str], profile: BuildProfile) -> tuple[tuple[str, ...], ...]:
        self.validate_project(files, profile)
        if "CMakeLists.txt" in files:
            configure = (
                "cmake", "-S", PROJECT_ROOT, "-B", BUILD_ROOT,
                f"-DCMAKE_TOOLCHAIN_FILE={profile.cmake_toolchain_file}",
            )
            return (configure, ("cmake", "--build", BUILD_ROOT, "--parallel", "2"))
        return (("make", "-C", PROJECT_ROOT, "-j2"),)

    def collect_artifacts(self, profile: BuildProfile) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return ((f"{BUILD_ROOT}/**/*.elf", f"{BUILD_ROOT}/**/*.hex", f"{BUILD_ROOT}/**/*.bin"), ("elf", "hex", "bin"))

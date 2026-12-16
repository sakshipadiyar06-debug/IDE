import re

from app.compiler.adapters.arduino import ArduinoCliAdapter
from app.compiler.adapters.common import AdapterError
from app.compiler.adapters.esp_idf import EspIdfAdapter
from app.compiler.adapters.micropython import MicroPythonAdapter
from app.compiler.adapters.pico import PicoAdapter
from app.compiler.adapters.platformio import PlatformIOAdapter
from app.compiler.adapters.stm32 import Stm32Adapter
from app.compiler.contracts import BuildAdapter, BuildPlan, BuildProfile

PINNED_IMAGE = re.compile(r"^[A-Za-z0-9./:_-]+@sha256:[a-fA-F0-9]{64}$")


class CompilerManager:
    """Selects a trusted adapter and creates an argv-only plan for an isolated worker."""

    def __init__(self, adapters: dict[str, BuildAdapter] | None = None) -> None:
        self.adapters = adapters or {
            "arduino": ArduinoCliAdapter(),
            "platformio": PlatformIOAdapter(),
            "esp_idf": EspIdfAdapter(),
            "stm32": Stm32Adapter(),
            "micropython": MicroPythonAdapter(),
            "pico": PicoAdapter(),
        }

    def create_plan(self, environment: str, project_paths: set[str], profile: BuildProfile) -> BuildPlan:
        if environment != profile.environment:
            raise AdapterError("Project environment and selected SDK profile do not match")
        if not PINNED_IMAGE.fullmatch(profile.toolchain_image):
            raise AdapterError("Toolchain image must be pinned by immutable SHA-256 digest")
        adapter = self.adapters.get(environment)
        if adapter is None:
            raise AdapterError("No build adapter is registered for this environment")

        paths = frozenset(project_paths)
        adapter.validate_project(paths, profile)
        # Resolution returns only dependencies already approved/pinned in the
        # server-side SDK registry. The runner consumes a prebuilt image/cache.
        dependencies = adapter.resolve_dependencies(paths, profile)
        commands = adapter.compile_project(paths, profile)
        globs, artifact_types = adapter.collect_artifacts(profile)
        return BuildPlan(
            environment=environment,
            profile_key=profile.key,
            toolchain_image=profile.toolchain_image,
            preparation_commands=adapter.prepare_environment(profile),
            compile_commands=commands,
            environment_variables=adapter.environment_variables(profile),
            approved_dependencies=dependencies,
            artifact_globs=globs,
            artifact_types=artifact_types,
            deployment_required=adapter.requires_device_deployment(profile),
        )


compiler_manager = CompilerManager()

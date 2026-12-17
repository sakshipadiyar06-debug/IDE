from sqlalchemy import select
from sqlalchemy.orm import Session

from app.compiler.contracts import BuildPlan, BuildProfile
from app.compiler.manager import compiler_manager
from app.models import Project, ProjectSdkMapping, SdkBoardCompatibility, SdkRegistry
from app.compiler.adapters.common import AdapterError


def resolve_project_build_profile(db: Session, project: Project) -> BuildProfile:
    """Resolve the saved project mapping into a server-owned compiler profile."""
    mapping = db.scalar(
        select(ProjectSdkMapping).where(
            ProjectSdkMapping.project_id == project.id,
            ProjectSdkMapping.is_default.is_(True),
        )
    )
    if mapping is None:
        raise AdapterError("Select a board and compatible SDK build profile before building")
    sdk = db.get(SdkRegistry, mapping.sdk_id)
    if sdk is None or not sdk.is_active:
        raise AdapterError("The selected SDK version is no longer active")
    board = project.board
    if board is None or not board.is_active:
        raise AdapterError("Select an active target board before building")
    if project.environment not in board.metadata_json.get("supported_environments", []):
        raise AdapterError("The target board does not support this project's environment")
    compatible = db.scalar(
        select(SdkBoardCompatibility).where(
            SdkBoardCompatibility.sdk_id == sdk.id,
            SdkBoardCompatibility.board_id == board.id,
        )
    )
    if compatible is None:
        raise AdapterError("The selected SDK version no longer supports this board")

    selected_key = (mapping.configuration or {}).get("profile_key")
    profiles = sdk.build_profiles.get("profiles", [])
    selected = next(
        (
            profile for profile in profiles
            if isinstance(profile, dict)
            and profile.get("key") == selected_key
            and profile.get("board_key") == board.key
        ),
        None,
    )
    if sdk.build_profiles.get("environment") != project.environment or selected is None:
        raise AdapterError("The saved SDK profile no longer matches the project environment and board")

    settings = selected.get("settings", {})
    if not isinstance(settings, dict):
        raise AdapterError("The registered SDK profile has invalid settings")
    return BuildProfile(
        key=selected["key"],
        environment=project.environment,
        toolchain_image=sdk.toolchain_image or "",
        board_key=board.key,
        approved_dependencies=tuple(sdk.required_dependencies or []),
        board_fqbn=settings.get("board_fqbn"),
        platformio_environment=settings.get("platformio_environment"),
        esp_idf_target=settings.get("esp_idf_target"),
        cmake_toolchain_file=settings.get("cmake_toolchain_file"),
        pico_sdk_path=settings.get("pico_sdk_path"),
        pico_board=settings.get("pico_board"),
        compile_mpy=bool(settings.get("compile_mpy", False)),
    )


def create_project_build_plan(db: Session, project: Project, project_paths: set[str]) -> BuildPlan:
    """Use only the saved registry mapping; build settings from the browser are not trusted."""
    profile = resolve_project_build_profile(db, project)
    return compiler_manager.create_plan(project.environment, project_paths, profile)

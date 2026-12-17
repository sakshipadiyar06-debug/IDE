from fastapi import APIRouter

from app.api.routes import auth, build_profiles, builds, catalog, files, projects

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(catalog.router)
api_router.include_router(build_profiles.router)
api_router.include_router(builds.project_router)
api_router.include_router(builds.build_router)
api_router.include_router(files.router)

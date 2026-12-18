export type Environment = "arduino" | "platformio" | "esp_idf" | "stm32" | "micropython" | "pico";

export type Project = {
  id: string;
  name: string;
  description: string | null;
  environment: Environment;
  language: string;
  board_id: string | null;
  created_at: string;
  updated_at: string;
};

export type UserProfile = { id: string; email: string | null };

export type ProjectInput = {
  name: string;
  description?: string;
  environment: Environment;
  language: string;
  template?: "blank" | "starter";
};

export type ProjectFile = {
  id: string;
  path: string;
  name: string;
  is_directory: boolean;
  size_bytes: number;
  sha256: string | null;
  created_at: string;
  updated_at: string;
};

export type ProjectFileContent = ProjectFile & { content: string };

export type Board = {
  id: string;
  key: string;
  vendor: string;
  name: string;
  mcu: string;
  metadata_json: Record<string, unknown>;
};

export type BuildProfileOption = {
  key: string;
  board_key: string;
  label: string;
  settings: Record<string, unknown>;
  build_ready: boolean;
};

export type Sdk = {
  id: string;
  name: string;
  version: string;
  framework: string;
  toolchain: string;
  compiler_version: string | null;
  toolchain_location: string | null;
  required_dependencies: string[];
  output_artifacts: string[];
  build_profiles: BuildProfileOption[];
  build_ready: boolean;
};

export type ProjectBuildProfile = {
  project_id: string;
  board: Board | null;
  sdk: Sdk | null;
  profile: BuildProfileOption | null;
  configuration: Record<string, unknown>;
};

export type BuildArtifact = {
  id: string;
  name: string;
  artifact_type: "bin" | "hex" | "elf" | "uf2" | "mpy";
  size_bytes: number;
  sha256: string;
  created_at: string;
};

export type BuildJob = {
  id: string;
  project_id: string;
  project_name: string;
  board_name: string | null;
  environment: string;
  sdk_name: string | null;
  sdk_version: string | null;
  status: "queued" | "running" | "succeeded" | "failed" | "timed_out" | "cancelled";
  error_summary: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  artifacts: BuildArtifact[];
};

export type BuildLogs = { build_id: string; logs: string };

export type FlashImageEntry = {
  artifact_id: string;
  name: string;
  artifact_type: "bin" | "hex" | "elf" | "uf2" | "mpy";
  role: string;
  offset: string | null;
  size_bytes: number;
  sha256: string;
  download_path: string;
};

export type FlashManifest = {
  build_id: string;
  project_id: string;
  environment: string;
  board_key: string;
  board_name: string;
  mcu: string;
  architecture: string;
  sdk_name: string | null;
  sdk_version: string | null;
  protocol: string;
  transport: string;
  flash_mode: string;
  requires_existing_firmware: boolean;
  reset_strategy: string;
  recommended_baud: number;
  browser_driver_status: string;
  images: FlashImageEntry[];
  warnings: string[];
};

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

const API_BASE = (import.meta.env.VITE_API_URL || "/api/v1").replace(/\/$/, "");
let refreshPromise: Promise<boolean> | undefined;

async function rawRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  headers.set("X-Requested-With", "CloudFirmwareStudio");
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers, credentials: "include" });
  } catch {
    throw new ApiError("The API is unreachable. Start the backend, then try again.", 0);
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const payload = await response.json() as { detail?: string; message?: string };
      message = payload.detail || payload.message || message;
    } catch {
      // Keep the generic status when the server doesn't return JSON.
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

async function refreshCookies(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = rawRequest<{ authenticated: boolean }>("/auth/refresh", { method: "POST" })
      .then((result) => result.authenticated)
      .catch(() => false)
      .finally(() => { refreshPromise = undefined; });
  }
  return refreshPromise;
}

async function request<T>(path: string, init: RequestInit = {}, retryAfterRefresh = true): Promise<T> {
  try {
    return await rawRequest<T>(path, init);
  } catch (error) {
    const isAuthRoute = path.startsWith("/auth/");
    if (retryAfterRefresh && !isAuthRoute && error instanceof ApiError && error.status === 401 && await refreshCookies()) {
      return rawRequest<T>(path, init);
    }
    throw error;
  }
}

export const api = {
  me: () => request<UserProfile>("/auth/me"),

  signIn: (email: string, password: string) => rawRequest<{ authenticated: boolean }>("/auth/token", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  }),

  signUp: (email: string, password: string) => rawRequest<{ authenticated: boolean; message: string }>("/auth/signup", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  }),

  signOut: () => rawRequest<void>("/auth/logout", { method: "POST" }),

  listProjects: () => request<Project[]>("/projects"),

  createProject: (project: ProjectInput) => request<Project>("/projects", {
    method: "POST",
    body: JSON.stringify(project),
  }),

  updateProject: (projectId: string, changes: { name?: string; description?: string | null }) => request<Project>(`/projects/${projectId}`, {
    method: "PUT",
    body: JSON.stringify(changes),
  }),

  duplicateProject: (projectId: string, name?: string) => request<Project>(`/projects/${projectId}/duplicate`, {
    method: "POST",
    body: JSON.stringify(name ? { name } : {}),
  }),

  deleteProject: (projectId: string) => request<void>(`/projects/${projectId}`, { method: "DELETE" }),

  listProjectFiles: (projectId: string) => request<ProjectFile[]>(`/projects/${projectId}/files`),

  getProjectFile: (projectId: string, fileId: string) => request<ProjectFileContent>(`/projects/${projectId}/files/${fileId}`),

  createProjectFile: (projectId: string, file: { path: string; is_directory: boolean; content?: string }) => request<ProjectFile>(`/projects/${projectId}/files`, {
    method: "POST",
    body: JSON.stringify(file),
  }),

  updateProjectFile: (projectId: string, fileId: string, content: string, revision: string) => request<ProjectFileContent>(`/projects/${projectId}/files/${fileId}`, {
    method: "PUT",
    headers: { "If-Match": `"${revision}"` },
    body: JSON.stringify({ content }),
  }),

  renameProjectFile: (projectId: string, fileId: string, path: string) => request<ProjectFile>(`/projects/${projectId}/files/${fileId}`, {
    method: "PATCH",
    body: JSON.stringify({ path }),
  }),

  deleteProjectFile: (projectId: string, fileId: string) => request<void>(`/projects/${projectId}/files/${fileId}`, { method: "DELETE" }),

  listBoards: (environment: Environment) => request<Board[]>(`/boards?environment=${encodeURIComponent(environment)}`),

  listSdks: (environment: Environment, boardId?: string) => {
    const query = new URLSearchParams({ environment });
    if (boardId) query.set("board_id", boardId);
    return request<Sdk[]>(`/sdks?${query.toString()}`);
  },

  getProjectBuildProfile: (projectId: string) => request<ProjectBuildProfile>(`/projects/${projectId}/sdk`),

  setProjectBuildProfile: (projectId: string, profile: { board_id: string; sdk_id: string; profile_key: string }) => request<ProjectBuildProfile>(`/projects/${projectId}/sdk`, {
    method: "PUT",
    body: JSON.stringify(profile),
  }),

  submitBuild: (projectId: string) => request<BuildJob>(`/projects/${projectId}/builds`, { method: "POST" }),

  listBuilds: (projectId: string) => request<BuildJob[]>(`/projects/${projectId}/builds`),

  getBuild: (buildId: string) => request<BuildJob>(`/builds/${buildId}`),

  getBuildLogs: (buildId: string) => request<BuildLogs>(`/builds/${buildId}/logs`),

  cancelBuild: (buildId: string) => request<BuildJob>(`/builds/${buildId}/cancel`, { method: "POST" }),

  getFlashManifest: (buildId: string) => request<FlashManifest>(`/builds/${buildId}/flash-manifest`),

  fetchArtifactBytes: async (artifactId: string): Promise<ArrayBuffer> => {
    const path = `/artifacts/${artifactId}/download`;
    const perform = () => fetch(`${API_BASE}${path}`, {
      headers: { "X-Requested-With": "CloudFirmwareStudio" },
      credentials: "include",
    });
    let response = await perform();
    if (response.status === 401 && await refreshCookies()) response = await perform();
    if (!response.ok) {
      let message = `Artifact download failed (${response.status})`;
      try {
        const payload = await response.json() as { detail?: string; message?: string };
        message = payload.detail || payload.message || message;
      } catch {
        // Keep the generic status when the server doesn't return JSON.
      }
      throw new ApiError(message, response.status);
    }
    return response.arrayBuffer();
  },

  downloadArtifact: async (artifactId: string) => {
    const path = `/artifacts/${artifactId}/download`;
    const perform = () => fetch(`${API_BASE}${path}`, {
      headers: { "X-Requested-With": "CloudFirmwareStudio" },
      credentials: "include",
    });
    let response = await perform();
    if (response.status === 401 && await refreshCookies()) response = await perform();
    if (!response.ok) {
      let message = `Artifact download failed (${response.status})`;
      try {
        const payload = await response.json() as { detail?: string; message?: string };
        message = payload.detail || payload.message || message;
      } catch {
        // Keep the generic status when the server doesn't return JSON.
      }
      throw new ApiError(message, response.status);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    const filename = response.headers.get("Content-Disposition")?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
    anchor.download = filename ? decodeURIComponent(filename) : "firmware-artifact";
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};

export async function restoreSession(): Promise<UserProfile> {
  try {
    return await api.me();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401 && await refreshCookies()) return api.me();
    throw error;
  }
}

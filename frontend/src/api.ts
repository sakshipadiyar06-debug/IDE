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
};

export async function restoreSession(): Promise<UserProfile> {
  try {
    return await api.me();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401 && await refreshCookies()) return api.me();
    throw error;
  }
}

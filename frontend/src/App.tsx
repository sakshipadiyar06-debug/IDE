import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import Editor from "@monaco-editor/react";
import {
  Activity, ArrowDownToLine, Bell, Bolt, BookOpen, Braces,
  ChevronDown, ChevronRight, CircleAlert, CircleCheck, CircleDot, Cpu,
  FileCode2, FilePlus2, Folder, FolderOpen, FolderPlus, GitBranch,
  History, Layers3, LoaderCircle, LogOut, PanelBottom, Play, Plus, Search, Settings2,
  ShieldCheck, SlidersHorizontal, TerminalSquare, Trash2, Pencil, X,
} from "lucide-react";
import { ApiError, api, restoreSession, type Environment, type Project, type ProjectFile, type ProjectInput, type UserProfile } from "./api";

type EditorFile = ProjectFile & { content?: string; language: string };
type FileDialogMode = "file" | "folder" | "rename";
type SaveState = "saved" | "unsaved" | "saving" | "error" | "conflict";

function languageForPath(path: string): string {
  const extension = path.split(".").pop()?.toLowerCase() ?? "";
  if (["c"].includes(extension)) return "c";
  if (["cpp", "cc", "cxx", "h", "hpp", "ino", "s", "S"].includes(extension)) return "cpp";
  if (["py"].includes(extension)) return "python";
  if (["md", "markdown"].includes(extension)) return "markdown";
  if (["ini", "cfg", "config", "toml"].includes(extension)) return "ini";
  if (["json"].includes(extension)) return "json";
  if (["yml", "yaml"].includes(extension)) return "yaml";
  if (["cmake"].includes(extension) || path.endsWith("CMakeLists.txt")) return "cmake";
  if (["xml"].includes(extension)) return "xml";
  return "plaintext";
}

const codeTheme = {
  base: "vs-dark" as const,
  inherit: true,
  rules: [
    { token: "keyword", foreground: "FF7B72" },
    { token: "type", foreground: "79C0FF" },
    { token: "string", foreground: "A5D6FF" },
    { token: "number", foreground: "79C0FF" },
    { token: "comment", foreground: "8B949E", fontStyle: "italic" },
    { token: "function", foreground: "D2A8FF" },
  ],
  colors: {
    "editor.background": "#0D1117",
    "editor.foreground": "#E6EDF3",
    "editorLineNumber.foreground": "#484F58",
    "editorLineNumber.activeForeground": "#8B949E",
    "editorCursor.foreground": "#58A6FF",
    "editor.selectionBackground": "#264F78",
    "editor.lineHighlightBackground": "#161B22",
    "editorIndentGuide.background1": "#21262D",
  },
};

const environments = ["PlatformIO", "Arduino CLI", "ESP-IDF", "STM32", "MicroPython", "Pico SDK"];
const environmentLabels: Record<Environment, string> = {
  arduino: "Arduino CLI",
  platformio: "PlatformIO",
  esp_idf: "ESP-IDF",
  stm32: "STM32",
  micropython: "MicroPython",
  pico: "Pico SDK",
};
function App() {
  const [sessionStatus, setSessionStatus] = useState<"loading" | "signed-out" | "signed-in">("loading");
  const [user, setUser] = useState<UserProfile | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [authError, setAuthError] = useState("");
  const [authMessage, setAuthMessage] = useState("");
  const [projectError, setProjectError] = useState("");
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [files, setFiles] = useState<EditorFile[]>([]);
  const [dirtyFileIds, setDirtyFileIds] = useState<string[]>([]);
  const [activeFileId, setActiveFileId] = useState("");
  const [openTabs, setOpenTabs] = useState<string[]>([]);
  const [openFolders, setOpenFolders] = useState<string[]>(["root"]);
  const [fileLoadingId, setFileLoadingId] = useState("");
  const [fileLoadError, setFileLoadError] = useState("");
  const [saveStates, setSaveStates] = useState<Record<string, SaveState>>({});
  const [saveMessages, setSaveMessages] = useState<Record<string, string>>({});
  const [fileDialog, setFileDialog] = useState<{ mode: FileDialogMode; target?: EditorFile } | null>(null);
  const [fileDialogPath, setFileDialogPath] = useState("");
  const [fileDialogError, setFileDialogError] = useState("");
  const [fileDialogBusy, setFileDialogBusy] = useState(false);
  const [activePanel, setActivePanel] = useState("Build Output");
  const [page, setPage] = useState<"workspace" | "dashboard">("dashboard");
  const [inspectorTab, setInspectorTab] = useState("profile");
  const [environment, setEnvironment] = useState("PlatformIO");
  const [board, setBoard] = useState("ESP32 Dev Module");
  const [notice, setNotice] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const filesRef = useRef<EditorFile[]>([]);
  const dirtyRef = useRef<string[]>([]);
  const activeProjectRef = useRef<Project | null>(null);
  const saveTimers = useRef(new Map<string, number>());
  const inFlightSaves = useRef(new Map<string, Promise<boolean>>());
  const queuedSaves = useRef(new Set<string>());
  const saveStatesRef = useRef<Record<string, SaveState>>({});
  filesRef.current = files;
  dirtyRef.current = dirtyFileIds;
  activeProjectRef.current = activeProject;

  function replaceFiles(update: (current: EditorFile[]) => EditorFile[]) {
    const next = update(filesRef.current);
    filesRef.current = next;
    setFiles(next);
  }

  function markDirty(fileId: string, dirty: boolean) {
    const next = dirty
      ? Array.from(new Set([...dirtyRef.current, fileId]))
      : dirtyRef.current.filter((id) => id !== fileId);
    dirtyRef.current = next;
    setDirtyFileIds(next);
  }

  function setFileSaveState(fileId: string, state: SaveState, message = "") {
    saveStatesRef.current = { ...saveStatesRef.current, [fileId]: state };
    setSaveStates(saveStatesRef.current);
    setSaveMessages((current) => ({ ...current, [fileId]: message }));
  }

  useEffect(() => () => {
    for (const timer of saveTimers.current.values()) window.clearTimeout(timer);
    saveTimers.current.clear();
  }, []);

  useEffect(() => {
    let mounted = true;
    void (async () => {
      try {
        const currentUser = await restoreSession();
        if (!mounted) return;
        setUser(currentUser);
        setSessionStatus("signed-in");
        setProjectsLoading(true);
        try {
          setProjects(await api.listProjects());
        } catch (error) {
          if (mounted) setProjectError(error instanceof Error ? error.message : "Could not load projects.");
        } finally {
          if (mounted) setProjectsLoading(false);
        }
      } catch (error) {
        if (!mounted) return;
        setAuthError(error instanceof ApiError && error.status === 401 ? "" : error instanceof Error ? error.message : "Could not restore your session.");
        setSessionStatus("signed-out");
      }
    })();
    return () => { mounted = false; };
  }, []);

  const activeFile = files.find((file) => file.id === activeFileId);
  const sourceValue = activeFile?.content ?? "";
  const activeSaveState = activeFile ? saveStates[activeFile.id] ?? (dirtyFileIds.includes(activeFile.id) ? "unsaved" : "saved") : "saved";

  function scheduleSave(fileId: string, delay = 700) {
    const existing = saveTimers.current.get(fileId);
    if (existing !== undefined) window.clearTimeout(existing);
    const timer = window.setTimeout(() => {
      saveTimers.current.delete(fileId);
      void saveFile(fileId);
    }, delay);
    saveTimers.current.set(fileId, timer);
  }

  async function saveFile(fileId: string, manual = false): Promise<boolean> {
    const running = inFlightSaves.current.get(fileId);
    if (running) {
      if (!manual) queuedSaves.current.add(fileId);
      const result = await running;
      if (manual && result && dirtyRef.current.includes(fileId)) return saveFile(fileId, true);
      return result;
    }
    const timer = saveTimers.current.get(fileId);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      saveTimers.current.delete(fileId);
    }
    const file = filesRef.current.find((item) => item.id === fileId);
    const project = activeProjectRef.current;
    if (!file || file.is_directory || file.content === undefined || !project) return false;
    if (!file.sha256) {
      setFileSaveState(fileId, "conflict", "Reload this file before saving because its revision is unavailable.");
      return false;
    }
    const revision = file.sha256;
    const content = file.content;
    const projectId = project.id;
    const run = (async () => {
      let requestSucceeded = false;
      setFileSaveState(fileId, "saving");
      try {
        const saved = await api.updateProjectFile(projectId, fileId, content, revision);
        requestSucceeded = true;
        const latest = filesRef.current.find((item) => item.id === fileId);
        const unchanged = latest?.content === content;
        replaceFiles((current) => current.map((item) => item.id === fileId
          ? { ...item, ...saved, language: item.language, content: unchanged ? saved.content : item.content }
          : item));
        if (unchanged) {
          markDirty(fileId, false);
          setFileSaveState(fileId, "saved");
        } else {
          markDirty(fileId, true);
          setFileSaveState(fileId, "unsaved");
          queuedSaves.current.add(fileId);
        }
        return true;
      } catch (error) {
        const isConflict = error instanceof ApiError && error.status === 412;
        setFileSaveState(fileId, isConflict ? "conflict" : "error", error instanceof Error ? error.message : "Could not save this file.");
        if (manual || isConflict) showNotice(isConflict ? "This file changed on the server. Reload it to resolve the conflict." : "Save failed. Your edits are still in the editor.");
        return false;
      } finally {
        inFlightSaves.current.delete(fileId);
        const queued = queuedSaves.current.delete(fileId);
        if (queued && requestSucceeded && dirtyRef.current.includes(fileId) && saveStatesRef.current[fileId] !== "conflict") scheduleSave(fileId, 180);
      }
    })();
    inFlightSaves.current.set(fileId, run);
    return run;
  }

  async function saveDirtyFiles(fileIds = dirtyRef.current): Promise<boolean> {
    for (const fileId of [...fileIds]) {
      if (!await saveFile(fileId, true)) return false;
    }
    return !fileIds.some((fileId) => dirtyRef.current.includes(fileId));
  }

  async function reloadFile(fileId: string) {
    const project = activeProjectRef.current;
    if (!project) return;
    try {
      const loaded = await api.getProjectFile(project.id, fileId);
      replaceFiles((current) => current.map((item) => item.id === fileId ? { ...item, ...loaded, language: item.language } : item));
      markDirty(fileId, false);
      setFileSaveState(fileId, "saved");
      showNotice("Reloaded the latest saved version.");
    } catch (error) {
      showNotice(error instanceof Error ? error.message : "Could not reload this file.");
    }
  }

  async function openFile(fileId: string) {
    const file = filesRef.current.find((item) => item.id === fileId);
    if (!file || file.is_directory) return;
    setActiveFileId(fileId);
    setOpenTabs((tabs) => tabs.includes(fileId) ? tabs : [...tabs, fileId]);
    if (file.content !== undefined) return;
    const project = activeProjectRef.current;
    if (!project) return;
    setFileLoadingId(fileId);
    setFileLoadError("");
    try {
      const loaded = await api.getProjectFile(project.id, fileId);
      if (activeProjectRef.current?.id !== project.id) return;
      replaceFiles((current) => current.map((item) => item.id === fileId ? { ...item, ...loaded, language: item.language } : item));
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not load this file.";
      setFileLoadError(message);
      showNotice(message);
    } finally {
      setFileLoadingId((current) => current === fileId ? "" : current);
    }
  }

  function closeTab(fileId: string) {
    const next = openTabs.filter((tab) => tab !== fileId);
    setOpenTabs(next);
    if (activeFileId === fileId) setActiveFileId(next[next.length - 1] ?? "");
  }

  function updateCode(value?: string) {
    if (!activeFile) return;
    const nextContent = value ?? "";
    if (nextContent === activeFile.content) return;
    replaceFiles((current) => current.map((file) => file.id === activeFile.id ? { ...file, content: nextContent } : file));
    markDirty(activeFile.id, true);
    if (saveStatesRef.current[activeFile.id] !== "conflict") {
      setFileSaveState(activeFile.id, "unsaved");
      scheduleSave(activeFile.id);
    }
  }

  function showNotice(message: string) {
    setNotice(message);
    window.setTimeout(() => setNotice(""), 3600);
  }

  async function requestBuild() {
    if (!await saveDirtyFiles()) {
      showNotice("Save or reload modified files before starting a build.");
      return;
    }
    setActivePanel("Build Output");
    showNotice("Build queue is not connected yet. No code was compiled.");
  }

  async function handleSignIn(email: string, password: string) {
    setAuthError("");
    setAuthMessage("");
    try {
      await api.signIn(email, password);
      const currentUser = await api.me();
      setUser(currentUser);
      setSessionStatus("signed-in");
      setProjectsLoading(true);
      try {
        setProjects(await api.listProjects());
        setProjectError("");
      } catch (error) {
        setProjectError(error instanceof Error ? error.message : "Could not load projects.");
      }
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Sign in failed.");
      setSessionStatus("signed-out");
      throw error;
    } finally {
      setProjectsLoading(false);
    }
  }

  async function handleSignUp(email: string, password: string) {
    setAuthError("");
    setAuthMessage("");
    try {
      const result = await api.signUp(email, password);
      if (result.authenticated) {
        const currentUser = await api.me();
        setUser(currentUser);
        setSessionStatus("signed-in");
        try {
          setProjects(await api.listProjects());
          setProjectError("");
        } catch (error) {
          setProjectError(error instanceof Error ? error.message : "Could not load projects.");
        }
      } else {
        setAuthMessage(result.message || "Account created. Check your email, then sign in.");
      }
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Sign up failed.");
      throw error;
    }
  }

  async function handleSignOut() {
    if (!await saveDirtyFiles()) {
      showNotice("Save or reload your unsaved files before signing out.");
      return;
    }
    try { await api.signOut(); } catch { /* Clear the app view even if the provider is unreachable. */ }
    setUser(null);
    setProjects([]);
    setActiveProject(null);
    activeProjectRef.current = null;
    replaceFiles(() => []);
    setActiveFileId("");
    setOpenTabs([]);
    setPage("dashboard");
    setSessionStatus("signed-out");
    setAuthMessage("");
  }

  async function handleCreateProject(payload: ProjectInput) {
    const created = await api.createProject(payload);
    setProjects((current) => [created, ...current.filter((project) => project.id !== created.id)]);
    setProjectError("");
    showNotice(`Created ${created.name}. Add its source and configuration files in the IDE.`);
  }

  async function leaveWorkspace() {
    if (!await saveDirtyFiles()) {
      showNotice("Save or reload your unsaved files before leaving the workspace.");
      return;
    }
    setPage("dashboard");
  }

  async function openProject(project: Project) {
    if (!await saveDirtyFiles()) {
      showNotice("Save or reload your unsaved files before switching projects.");
      return;
    }
    for (const timer of saveTimers.current.values()) window.clearTimeout(timer);
    saveTimers.current.clear();
    activeProjectRef.current = project;
    setActiveProject(project);
    replaceFiles(() => []);
    dirtyRef.current = [];
    setDirtyFileIds([]);
    setSaveStates({});
    saveStatesRef.current = {};
    setSaveMessages({});
    setActiveFileId("");
    setOpenTabs([]);
    setOpenFolders(["root"]);
    setFileLoadError("");
    setPage("workspace");
    setEnvironment(environmentLabels[project.environment]);
    setBoard("Board not selected");
    await loadProjectFiles(project);
  }

  async function loadProjectFiles(project: Project) {
    setFileLoadError("");
    try {
      const metadata = await api.listProjectFiles(project.id);
      if (activeProjectRef.current?.id !== project.id) return;
      replaceFiles(() => metadata.map((file) => ({ ...file, language: languageForPath(file.path) })));
    } catch (error) {
      if (activeProjectRef.current?.id === project.id) setFileLoadError(error instanceof Error ? error.message : "Could not load project files.");
    }
  }

  function showFileDialog(mode: FileDialogMode, target?: EditorFile, parentPath = "") {
    setFileDialog({ mode, target });
    setFileDialogPath(mode === "rename" && target ? target.path : parentPath ? `${parentPath}/` : "");
    setFileDialogError("");
  }

  async function submitFileDialog(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!fileDialog || !activeProject) return;
    const path = fileDialogPath.trim();
    setFileDialogBusy(true);
    setFileDialogError("");
    try {
      let created: ProjectFile | undefined;
      if (fileDialog.mode === "rename" && fileDialog.target) {
        const targetPath = fileDialog.target.path;
        const idsToSave = dirtyRef.current.filter((id) => {
          const item = filesRef.current.find((file) => file.id === id);
          return item && (item.path === targetPath || (fileDialog.target?.is_directory && item.path.startsWith(`${targetPath}/`)));
        });
        if (!await saveDirtyFiles(idsToSave)) throw new Error("Save or reload modified files below this item before renaming it.");
        await api.renameProjectFile(activeProject.id, fileDialog.target.id, path);
      } else {
        created = await api.createProjectFile(activeProject.id, {
          path,
          is_directory: fileDialog.mode === "folder",
          content: "",
        });
      }
      const metadata = await api.listProjectFiles(activeProject.id);
      const previous = new Map(filesRef.current.map((file) => [file.id, file]));
      replaceFiles(() => metadata.map((file) => ({
        ...file,
        language: languageForPath(file.path),
        content: previous.get(file.id)?.content,
      })));
      setOpenFolders((current) => Array.from(new Set([...current, "root", ...(path.includes("/") ? path.split("/").slice(0, -1).map((_, index, parts) => parts.slice(0, index + 1).join("/")) : [])])));
      setFileDialog(null);
      if (created && !created.is_directory) await openFile(created.id);
      else showNotice(fileDialog.mode === "rename" ? "File path updated." : `Created folder ${path}.`);
    } catch (error) {
      setFileDialogError(error instanceof Error ? error.message : "Could not update project files.");
    } finally {
      setFileDialogBusy(false);
    }
  }

  async function deleteFileEntry(file: EditorFile) {
    const removed = filesRef.current.filter((item) => item.path === file.path || (file.is_directory && item.path.startsWith(`${file.path}/`)));
    const removedIds = new Set(removed.map((item) => item.id));
    const hasUnsaved = dirtyRef.current.some((id) => removedIds.has(id));
    const prompt = hasUnsaved
      ? `Delete ${file.path} and its contents? Unsaved edits in this item will be discarded.`
      : `Delete ${file.path}${file.is_directory ? " and its contents" : ""}?`;
    if (!window.confirm(prompt) || !activeProject) return;
    try {
      await api.deleteProjectFile(activeProject.id, file.id);
      replaceFiles((current) => current.filter((item) => !removedIds.has(item.id)));
      const nextDirty = dirtyRef.current.filter((id) => !removedIds.has(id));
      dirtyRef.current = nextDirty;
      setDirtyFileIds(nextDirty);
      setOpenTabs((tabs) => tabs.filter((id) => !removedIds.has(id)));
      if (removedIds.has(activeFileId)) setActiveFileId(openTabs.filter((id) => !removedIds.has(id)).at(-1) ?? "");
      for (const id of removedIds) {
        const timer = saveTimers.current.get(id);
        if (timer !== undefined) window.clearTimeout(timer);
        saveTimers.current.delete(id);
      }
      showNotice(`Deleted ${file.path}.`);
    } catch (error) {
      showNotice(error instanceof Error ? error.message : "Could not delete this item.");
    }
  }

  function renderFileTree(parentPath = "", depth = 0): ReactNode {
    const children = files
      .filter((file) => (file.path.includes("/") ? file.path.slice(0, file.path.lastIndexOf("/")) : "") === parentPath)
      .sort((left, right) => Number(right.is_directory) - Number(left.is_directory) || left.name.localeCompare(right.name));
    return children.map((file) => {
      const active = activeFileId === file.id;
      const dirty = dirtyFileIds.includes(file.id);
      if (file.is_directory) {
        const expanded = openFolders.includes(file.path);
        return <div className="tree-entry" key={file.id}>
          <div className={`tree-row ${expanded ? "expanded" : ""}`} style={{ paddingLeft: `${8 + depth * 14}px` }}>
            <button className="tree-folder" onClick={() => setOpenFolders((current) => expanded ? current.filter((path) => path !== file.path) : [...current, file.path])}>
              {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}{expanded ? <FolderOpen size={15} /> : <Folder size={15} />}<span>{file.name}</span>
            </button>
            <span className="tree-actions">
              <button title="New file in folder" onClick={() => showFileDialog("file", undefined, file.path)}><FilePlus2 size={12} /></button>
              <button title="New folder inside folder" onClick={() => showFileDialog("folder", undefined, file.path)}><FolderPlus size={12} /></button>
              <button title="Rename folder" onClick={() => showFileDialog("rename", file)}><Pencil size={12} /></button>
              <button title="Delete folder" onClick={() => void deleteFileEntry(file)}><Trash2 size={12} /></button>
            </span>
          </div>
          {expanded && renderFileTree(file.path, depth + 1)}
        </div>;
      }
      return <div className={`tree-row file-row ${active ? "active" : ""}`} style={{ paddingLeft: `${25 + depth * 14}px` }} key={file.id}>
        <button className="tree-file" onClick={() => void openFile(file.id)}><FileIcon path={file.path} /><span>{file.name}</span>{dirty && <i className="modified-dot" />}</button>
        <span className="tree-actions">
          <button title="Rename file" onClick={() => showFileDialog("rename", file)}><Pencil size={12} /></button>
          <button title="Delete file" onClick={() => void deleteFileEntry(file)}><Trash2 size={12} /></button>
        </span>
      </div>;
    });
  }

  if (sessionStatus === "loading") return <LoadingScreen />;
  if (sessionStatus === "signed-out") {
    return <AuthScreen error={authError} message={authMessage} onSignIn={handleSignIn} onSignUp={handleSignUp} />;
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-lockup">
          <div className="brand-mark"><Cpu size={17} strokeWidth={2.1} /></div>
          <span className="brand-name">forge<span>cloud</span></span>
          <span className="topbar-divider" />
          <button className={`nav-mode ${page === "dashboard" ? "selected" : ""}`} onClick={() => void leaveWorkspace()}>Projects</button>
          <ChevronRight size={13} className="crumb-chevron" />
          <button className={`nav-mode ${page === "workspace" ? "selected" : ""}`} onClick={() => activeProject ? setPage("workspace") : showNotice("Create or open a project to enter the IDE.")}>Workspace</button>
        </div>
        <div className="topbar-center">
          <button className="project-select" onClick={() => void leaveWorkspace()}>
            <span className="tiny-project-dot" />{activeProject?.name ?? "Select project"}<ChevronDown size={13} />
          </button>
          <span className="git-branch"><GitBranch size={13} /> Project</span>
        </div>
        <div className="topbar-actions">
          <span className={`save-indicator save-${activeSaveState}`} title={activeFile ? saveMessages[activeFile.id] || "Changes save to project storage automatically." : "Open a project file to edit."}>
            {activeSaveState === "saving" ? <LoaderCircle size={13} className="spinning" /> : activeSaveState === "saved" ? <CircleCheck size={13} /> : <CircleDot size={13} />}
            {activeSaveState === "saving" ? "Saving…" : activeSaveState === "saved" ? "Saved to project" : activeSaveState === "conflict" ? "Save conflict" : activeSaveState === "error" ? "Save failed" : "Unsaved changes"}
          </span>
          <button className="icon-button" aria-label="Search" onClick={() => setSearchOpen((value) => !value)}><Search size={16} /></button>
          <button className="icon-button" aria-label="Notifications" onClick={() => showNotice("You're all caught up.")}><Bell size={16} /></button>
          <span className="topbar-divider vertical" />
          <button className="avatar" title={`Sign out${user?.email ? ` ${user.email}` : ""}`} onClick={() => void handleSignOut()}><LogOut size={13} /></button>
        </div>
      </header>

      {page === "dashboard" ? (
        <Dashboard
          projects={projects}
          loading={projectsLoading}
          error={projectError}
          onOpen={openProject}
          onCreate={handleCreateProject}
        />
      ) : (
        <>
          <div className="commandbar">
            <div className="command-left">
              <div className="environment-picker">
                <span className="picker-label">ENVIRONMENT</span>
                <select value={environment} disabled aria-label="Build environment" title="The project environment is selected when the project is created.">
                  {environments.map((item) => <option key={item}>{item}</option>)}
                </select>
              </div>
              <span className="command-separator" />
              <div className="board-picker">
                <Cpu size={14} />
                <select value={board} disabled aria-label="Target board" title="Board selection will be enabled with the board registry phase.">
                  <option>Board not selected</option><option>ESP32 Dev Module</option><option>Raspberry Pi Pico</option><option>NUCLEO-F446RE</option><option>Arduino Uno R4 WiFi</option>
                </select>
                <span className="board-ready pending-board"><span />BOARD NOT CONFIGURED</span>
              </div>
            </div>
            <div className="command-right">
              <button className="toolbar-button" disabled={!activeFile || !dirtyFileIds.includes(activeFile.id)} onClick={() => activeFile && (activeSaveState === "conflict" ? void reloadFile(activeFile.id) : void saveFile(activeFile.id, true))} title={activeSaveState === "conflict" ? "Discard local changes and reload the saved revision" : "Save this file now"}>
                {activeSaveState === "conflict" ? <CircleAlert size={14} /> : activeSaveState === "saving" ? <LoaderCircle size={14} className="spinning" /> : <Braces size={14} />}
                {activeSaveState === "conflict" ? "Reload" : activeSaveState === "saving" ? "Saving" : "Save"}
              </button>
              <button className="toolbar-button flash-button" onClick={() => showNotice("Connect a board in the browser to use Web Serial in a later phase.")}><Bolt size={14} /> Flash</button>
              <button className="build-button" onClick={requestBuild}><Play size={13} fill="currentColor" /> Build <span>⌘ B</span></button>
              <button className="toolbar-button settings-button" aria-label="Project settings" onClick={() => setInspectorTab("profile")}><Settings2 size={15} /></button>
            </div>
          </div>

          <div className="workspace-grid">
            <aside className="activity-rail">
              <button className="rail-button active" title="Explorer"><PanelBottom size={18} /></button>
              <button className="rail-button" title="Search" onClick={() => setSearchOpen((value) => !value)}><Search size={18} /></button>
              <button className="rail-button" title="Boards" onClick={() => setInspectorTab("hardware")}><Cpu size={18} /></button>
              <button className="rail-button" title="Build history" onClick={() => setInspectorTab("builds")}><History size={18} /></button>
              <div className="rail-spacer" />
              <button className="rail-button" title="Settings" onClick={() => showNotice("Workspace settings are part of a later phase.")}><SlidersHorizontal size={18} /></button>
            </aside>

            <aside className="explorer">
              <div className="explorer-heading"><span>EXPLORER</span><div><button title="New file" onClick={() => showFileDialog("file")}><FilePlus2 size={15} /></button><button title="New folder" onClick={() => showFileDialog("folder")}><FolderPlus size={15} /></button></div></div>
              <button className="project-root" onClick={() => setOpenFolders((open) => open.includes("root") ? open.filter((f) => f !== "root") : [...open, "root"])}>
                {openFolders.includes("root") ? <ChevronDown size={14} /> : <ChevronRight size={14} />}<FolderOpen size={15} className="folder-glyph" /><span>{activeProject?.name.toUpperCase() ?? "WORKSPACE PREVIEW"}</span><span className="root-menu">•••</span>
              </button>
              {openFolders.includes("root") && <div className="tree-list">
                {renderFileTree()}
                {!files.length && !fileLoadError && <div className="tree-empty">No files yet. Create a source or config file to get started.</div>}
                {fileLoadError && <div className="tree-error">{fileLoadError}</div>}
              </div>}
              <div className="explorer-divider" />
              <button className="sidebar-section"><ChevronRight size={13} /><span>OUTLINE</span></button>
              <button className="sidebar-section"><ChevronRight size={13} /><span>TIMELINE</span></button>
              <div className="explorer-bottom"><ShieldCheck size={14} /><span>PROJECT FILES · PHASE 2</span></div>
            </aside>

            <main className="editor-column">
              <div className="tab-strip">
                <div className="editor-tabs">
                  {openTabs.map((fileId) => {
                    const file = files.find((item) => item.id === fileId);
                    if (!file) return null;
                    return <button className={`editor-tab ${activeFileId === fileId ? "active" : ""}`} key={fileId} onClick={() => void openFile(fileId)}>
                      <FileIcon path={file.path} /><span>{file.name}</span>{dirtyFileIds.includes(fileId) && <i className="tab-dirty-dot" onClick={(event) => event.stopPropagation()} />}
                      <span className="tab-close" onClick={(event) => { event.stopPropagation(); closeTab(fileId); }}><X size={13} /></span>
                    </button>;
                  })}
                </div>
                <button className="tab-action" title="Editor actions" onClick={() => showNotice("Editor actions are ready for API integration.")}><Layers3 size={15} /></button>
              </div>
              <div className="breadcrumbs"><span>{activeProject?.name ?? "IDE"}</span><ChevronRight size={12} /><span>{activeFile?.path.split("/").slice(0, -1).join(" / ") || "root"}</span><ChevronRight size={12} /><strong>{activeFile?.name ?? "No file open"}</strong><span className="breadcrumb-spacer" /></div>
              <div className="editor-surface">
                {activeFile && activeFile.content !== undefined ? <Editor key={activeFile.id} height="100%" theme="forge-dark" language={activeFile.language} value={sourceValue} onChange={updateCode} beforeMount={(monaco) => monaco.editor.defineTheme("forge-dark", codeTheme)} options={{ minimap: { enabled: false }, fontSize: 13, lineHeight: 21, fontFamily: "'Cascadia Code', 'SFMono-Regular', Consolas, monospace", fontLigatures: true, padding: { top: 15 }, scrollBeyondLastLine: false, smoothScrolling: true, cursorBlinking: "smooth", renderLineHighlight: "line", bracketPairColorization: { enabled: true }, automaticLayout: true, overviewRulerBorder: false, scrollbar: { verticalScrollbarSize: 8, horizontalScrollbarSize: 8 } }} />
                  : fileLoadingId ? <div className="empty-editor"><LoaderCircle size={17} className="spinning" /> Loading {files.find((file) => file.id === fileLoadingId)?.name}…</div>
                  : fileLoadError && activeFile ? <div className="empty-editor"><CircleAlert size={22} /><strong>Could not load {activeFile.name}</strong><span>{fileLoadError}</span><button className="build-button" onClick={() => void openFile(activeFile.id)}>Retry</button></div>
                    : fileLoadError ? <div className="empty-editor"><CircleAlert size={22} /><strong>Could not load project files</strong><span>{fileLoadError}</span><button className="build-button" onClick={() => activeProject && void loadProjectFiles(activeProject)}>Retry</button></div>
                    : <div className="empty-editor"><FileCode2 size={24} /><strong>{files.length ? "Choose a file to open" : "This project is empty"}</strong><span>{files.length ? "Select a source or configuration file in Explorer." : "Create your first source or configuration file."}</span>{!files.length && <button className="build-button" onClick={() => showFileDialog("file")}><FilePlus2 size={14} /> New file</button>}</div>}
              </div>
              <div className="panel-resizer" />
              <section className="bottom-panel">
                <div className="panel-tabs">
                  {["Problems", "Output", "Build Output", "Terminal", "Artifacts"].map((tab) => <button className={activePanel === tab ? "active" : ""} key={tab} onClick={() => setActivePanel(tab)}>{tab}{tab === "Problems" && <span className="problem-count">0</span>}</button>)}
                  <div className="panel-tab-spacer" />
                  <button className="panel-icon" title="Maximize panel"><PanelBottom size={14} /></button>
                  <button className="panel-icon" title="Close panel" onClick={() => showNotice("The bottom panel stays available for build history.")}><X size={14} /></button>
                </div>
                <div className="panel-content">
                  {activePanel === "Build Output" ? <BuildOutput environment={environment} board={board} onBuild={requestBuild} /> : activePanel === "Terminal" ? <TerminalView /> : activePanel === "Artifacts" ? <ArtifactsView /> : <OutputView activePanel={activePanel} />}
                </div>
              </section>
            </main>

            <aside className="inspector">
              <div className="inspector-header"><span>DEVICE & BUILD</span><span className="preview-badge">PHASE 2</span><button onClick={() => showNotice("Board and SDK registries are part of the next setup phase.")}><SlidersHorizontal size={15} /></button></div>
              <div className="inspector-tabs"><button className={inspectorTab === "profile" ? "active" : ""} onClick={() => setInspectorTab("profile")}>Profile</button><button className={inspectorTab === "hardware" ? "active" : ""} onClick={() => setInspectorTab("hardware")}>Hardware</button><button className={inspectorTab === "builds" ? "active" : ""} onClick={() => setInspectorTab("builds")}>History</button></div>
              {inspectorTab === "profile" ? <ProfilePanel environment={environment} board={board} /> : inspectorTab === "hardware" ? <HardwarePanel board={board} onConnect={() => showNotice("Web Serial flashing is not connected yet.")} /> : <HistoryPanel />}
            </aside>
          </div>
          <footer className="statusbar"><div className="status-left"><span><GitBranch size={13} /> Project</span><span><CircleDot size={12} /> No build diagnostics</span><span><Activity size={13} /> {files.length} project file{files.length === 1 ? "" : "s"}</span></div><div className="status-right"><span>UTF-8</span><span>LF</span><span>{activeFile?.language.toUpperCase() ?? "TEXT"}</span><span><Bell size={13} /></span></div></footer>
        </>
      )}

      {fileDialog && <div className="project-create-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !fileDialogBusy) setFileDialog(null); }}>
        <section className="project-create-dialog file-dialog" role="dialog" aria-modal="true" aria-labelledby="file-dialog-title">
          <div className="dialog-heading"><div><span className="eyebrow">PROJECT FILES</span><h2 id="file-dialog-title">{fileDialog.mode === "rename" ? "Rename item" : fileDialog.mode === "folder" ? "Create folder" : "Create file"}</h2></div><button aria-label="Close" disabled={fileDialogBusy} onClick={() => setFileDialog(null)}><X size={17} /></button></div>
          <p className="dialog-intro">Use a project relative path such as <code>src/main.cpp</code> or <code>include</code>.</p>
          <form className="project-form" onSubmit={(event) => void submitFileDialog(event)}>
            <label>Path<input autoFocus value={fileDialogPath} onChange={(event) => setFileDialogPath(event.target.value)} required maxLength={1024} placeholder={fileDialog.mode === "folder" ? "src/drivers" : "src/main.cpp"} /></label>
            {fileDialogError && <div className="form-error"><CircleAlert size={14} />{fileDialogError}</div>}
            <div className="dialog-actions"><button className="cancel-button" type="button" disabled={fileDialogBusy} onClick={() => setFileDialog(null)}>Cancel</button><button className="build-button" type="submit" disabled={fileDialogBusy || !fileDialogPath.trim()}>{fileDialogBusy ? <LoaderCircle size={14} className="spinning" /> : <Plus size={14} />}{fileDialogBusy ? "Working…" : fileDialog.mode === "rename" ? "Rename" : "Create"}</button></div>
          </form>
        </section>
      </div>}
      {searchOpen && <div className="search-overlay"><div className="search-box"><Search size={16} /><input autoFocus placeholder="Search files, symbols, and commands…" onKeyDown={(event) => { if (event.key === "Escape") setSearchOpen(false); }} /><kbd>ESC</kbd><button onClick={() => setSearchOpen(false)}><X size={14} /></button></div><div className="search-hint">Search within the open project.</div></div>}
      {notice && <div className="toast"><CircleAlert size={16} /><span>{notice}</span><button onClick={() => setNotice("")}><X size={14} /></button></div>}
    </div>
  );
}

function FileIcon({ path }: { path: string }) {
  const ext = path.split(".").pop()?.toLowerCase();
  const color = ext === "cpp" || ext === "h" || ext === "ino" || ext === "c" ? "#519ABA" : ext === "ini" ? "#E8AB53" : ext === "md" ? "#8B949E" : "#A371F7";
  return <FileCode2 size={14} style={{ color, flexShrink: 0 }} />;
}

function Dashboard({
  projects,
  loading,
  error,
  onOpen,
  onCreate,
}: {
  projects: Project[];
  loading: boolean;
  error: string;
  onOpen: (project: Project) => void;
  onCreate: (project: ProjectInput) => Promise<void>;
}) {
  const [query, setQuery] = useState("");
  const [environmentFilter, setEnvironmentFilter] = useState<Environment | "all">("all");
  const [createOpen, setCreateOpen] = useState(false);
  const filteredProjects = projects.filter((project) => {
    const matchesQuery = `${project.name} ${project.description ?? ""}`.toLowerCase().includes(query.toLowerCase());
    return matchesQuery && (environmentFilter === "all" || project.environment === environmentFilter);
  });

  return <main className="dashboard">
    <div className="dash-heading">
      <div><div className="eyebrow">YOUR WORKSPACE</div><h1>Projects</h1><p>Private firmware project metadata for your account.</p></div>
      <button className="build-button new-project" onClick={() => setCreateOpen(true)}><Plus size={15} /> New project</button>
    </div>
    <div className="dash-toolbar">
      <label className="dash-search"><Search size={15} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Find a project…" /></label>
      <label className="filter-control"><SlidersHorizontal size={14} /><select value={environmentFilter} onChange={(event) => setEnvironmentFilter(event.target.value as Environment | "all")} aria-label="Filter projects by environment">
        <option value="all">All environments</option>
        {Object.entries(environmentLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <span className="dash-project-count">{projects.length} PROJECT{projects.length === 1 ? "" : "S"}</span>
    </div>
    {error && <div className="dash-error"><CircleAlert size={15} /><span>{error}</span></div>}
    {loading ? <div className="dash-loading"><LoaderCircle size={17} /> Loading your projects…</div> : filteredProjects.length ? <div className="project-grid">
      {filteredProjects.map((project) => {
        const color = project.environment === "pico" || project.environment === "micropython" ? "purple" : project.environment === "stm32" ? "orange" : "blue";
        return <button className="project-card" key={project.id} onClick={() => onOpen(project)}>
          <div className="card-top"><div className={`board-avatar ${color}`}><Cpu size={19} /></div><span className="project-open-hint">OPEN PROJECT <ChevronRight size={13} /></span></div>
          <h2>{project.name}</h2>
          <p className="card-board"><Cpu size={13} />{project.board_id ? "Board configured" : "Board not selected"}</p>
          <div className="card-rule" />
          <div className="card-meta"><span className={`env-pill ${color}`}>{environmentLabels[project.environment]}</span><span>{relativeDate(project.updated_at)}</span></div>
          <div className="card-status"><span className="status-dot" /> No builds yet <span>{project.language.toUpperCase()}</span></div>
        </button>;
      })}
    </div> : <div className="dash-empty">
      <div className="empty-project-icon"><FolderOpen size={21} /></div>
      <strong>{projects.length ? "No projects match this search" : "Your workspace is ready"}</strong>
      <span>{projects.length ? "Try another name or environment filter." : "Create a project to start building your firmware workspace."}</span>
      {!projects.length && <button className="build-button" onClick={() => setCreateOpen(true)}><Plus size={14} /> Create your first project</button>}
    </div>}
    <div className="dash-footnote"><ShieldCheck size={15} /><span>Project ownership and file access are checked by the API. Cloud builds and USB flashing are later phases.</span><BookOpen size={14} /></div>
    {createOpen && <CreateProjectDialog onClose={() => setCreateOpen(false)} onCreate={async (project) => { await onCreate(project); setCreateOpen(false); }} />}
  </main>;
}

function relativeDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Recently updated";
  return `Updated ${new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date)}`;
}

function CreateProjectDialog({ onClose, onCreate }: { onClose: () => void; onCreate: (project: ProjectInput) => Promise<void> }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [environment, setEnvironment] = useState<Environment>("platformio");
  const [language, setLanguage] = useState("cpp");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      await onCreate({ name, description: description.trim() || undefined, environment, language });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Project could not be created.");
    } finally {
      setSaving(false);
    }
  }

  return <div className="project-create-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="project-create-dialog" role="dialog" aria-modal="true" aria-labelledby="create-project-title">
      <div className="dialog-heading"><div><span className="eyebrow">NEW WORKSPACE</span><h2 id="create-project-title">Create project</h2></div><button aria-label="Close" onClick={onClose}><X size={17} /></button></div>
      <p className="dialog-intro">Choose the development environment, then add its source and configuration files in Explorer.</p>
      <form className="project-form" onSubmit={(event) => void submit(event)}>
        <label>Project name<input value={name} onChange={(event) => setName(event.target.value)} required minLength={1} maxLength={120} autoFocus placeholder="e.g. ESP32 sensor node" /></label>
        <label>Description <span>Optional</span><textarea value={description} onChange={(event) => setDescription(event.target.value)} maxLength={4000} rows={3} placeholder="What will this firmware do?" /></label>
        <div className="form-row">
          <label>Environment<select value={environment} onChange={(event) => {
            const next = event.target.value as Environment;
            setEnvironment(next);
            setLanguage(next === "micropython" ? "python" : next === "stm32" || next === "esp_idf" ? "c" : "cpp");
          }}>{Object.entries(environmentLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          <label>Language<select value={language} onChange={(event) => setLanguage(event.target.value)}><option value="cpp">C++</option><option value="c">C</option><option value="python">Python</option></select></label>
        </div>
        {error && <div className="form-error"><CircleAlert size={14} />{error}</div>}
        <div className="dialog-actions"><button className="cancel-button" type="button" onClick={onClose}>Cancel</button><button className="build-button" type="submit" disabled={saving || !name.trim()}>{saving ? <LoaderCircle size={14} className="spinning" /> : <Plus size={14} />}{saving ? "Creating…" : "Create project"}</button></div>
      </form>
    </section>
  </div>;
}

function LoadingScreen() {
  return <main className="loading-shell"><LoaderCircle size={19} className="spinning" /><span>Connecting to your workspace…</span></main>;
}

function AuthScreen({
  error,
  message,
  onSignIn,
  onSignUp,
}: {
  error: string;
  message: string;
  onSignIn: (email: string, password: string) => Promise<void>;
  onSignUp: (email: string, password: string) => Promise<void>;
}) {
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setFormError("");
    try {
      if (mode === "signin") await onSignIn(email, password);
      else await onSignUp(email, password);
    } catch (cause) {
      setFormError(cause instanceof Error ? cause.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="auth-shell">
    <header className="auth-nav"><div className="brand-mark"><Cpu size={17} strokeWidth={2.1} /></div><span className="brand-name">forge<span>cloud</span></span><span className="auth-nav-divider" /><span>Embedded development workspace</span></header>
    <div className="auth-layout">
      <section className="auth-story"><div className="eyebrow">CLOUD FIRMWARE STUDIO</div><h1>Your firmware workspace,<br /><span>ready to grow.</span></h1><p>Manage embedded projects with an IDE built around real boards, SDKs, and cloud builds.</p><div className="auth-capabilities"><div><ShieldCheck size={16} /><span>Private projects scoped to your account</span></div><div><Layers3 size={16} /><span>Separate project configuration for six environments</span></div><div><Activity size={16} /><span>Cloud builds and browser flashing are staged for later phases</span></div></div></section>
      <section className="auth-card"><div className="auth-card-heading"><span className="auth-kicker">{mode === "signin" ? "WELCOME BACK" : "GET STARTED"}</span><h2>{mode === "signin" ? "Sign in" : "Create your account"}</h2><p>{mode === "signin" ? "Sign in to open your project workspace." : "Your projects will be private to your account."}</p></div>
        <form className="auth-form" onSubmit={(event) => void submit(event)}>
          <label>Email address<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required placeholder="you@example.com" /></label>
          <label>Password<input type="password" autoComplete={mode === "signin" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} required minLength={8} placeholder="At least 8 characters" /></label>
          {(formError || error) && <div className="form-error"><CircleAlert size={14} /><span>{formError || error}</span></div>}
          {message && <div className="form-success"><CircleCheck size={14} /><span>{message}</span></div>}
          <button className="auth-submit" type="submit" disabled={busy}>{busy ? <LoaderCircle size={15} className="spinning" /> : null}{busy ? "Please wait…" : mode === "signin" ? "Sign in" : "Create account"}</button>
        </form>
        <div className="auth-switch">{mode === "signin" ? "New to Cloud Firmware Studio?" : "Already have an account?"}<button onClick={() => { setMode(mode === "signin" ? "signup" : "signin"); setFormError(""); }}>{mode === "signin" ? "Create an account" : "Sign in"}</button></div>
        <p className="auth-security"><ShieldCheck size={13} /> Session tokens stay in HttpOnly cookies.</p>
      </section>
    </div>
    <footer className="auth-footer">Supabase Auth · PostgreSQL metadata · Persistent project files · Local development</footer>
  </main>;
}

function ProfilePanel({ environment, board }: { environment: string; board: string }) {
  return <div className="inspector-body"><div className="panel-label">PROJECT CONFIGURATION</div><div className="device-card"><div className="device-icon"><Cpu size={20} /></div><div><strong>{board}</strong><small>{board === "Board not selected" ? "Choose a board in a later phase" : "Board profile selected"}</small></div><span className="pending-dot" /></div><div className="detail-row"><span>Environment</span><strong>{environment}</strong></div><div className="detail-row"><span>Framework</span><strong>Not configured</strong></div><div className="detail-row"><span>SDK version</span><strong className="mono">Not selected</strong></div><div className="detail-row"><span>Compiler</span><strong className="mono">Not assigned</strong></div><div className="detail-row"><span>Build profile</span><strong className="profile-name">Pending SDK registry</strong></div><div className="inspector-separator" /><div className="panel-label">BUILD SETTINGS</div><div className="config-pending">Build settings become available when SDK profiles are connected.</div><button className="manage-button" disabled title="Available in the SDK registry phase"><Settings2 size={14} /> SDK profiles <ChevronRight size={14} /></button><div className="profile-note"><ShieldCheck size={14} /><span>Cloud build workers are not connected yet</span></div></div>;
}

function HardwarePanel({ board, onConnect }: { board: string; onConnect: () => void }) {
  return <div className="inspector-body"><div className="panel-label">BOARD DETAILS</div><div className="hardware-card"><div className="board-illustration"><Cpu size={30} /><span className="pin pin-a" /><span className="pin pin-b" /><span className="pin pin-c" /></div><strong>{board}</strong><small>{board === "Board not selected" ? "No target board configured" : "Board target"}</small></div><div className="detail-row"><span>Microcontroller</span><strong>Not configured</strong></div><div className="detail-row"><span>Architecture</span><strong>Not configured</strong></div><div className="detail-row"><span>USB device</span><strong>No connection</strong></div><div className="inspector-separator" /><div className="device-connect"><span className="connect-icon"><Bolt size={17} /></span><div><strong>Browser flashing unavailable</strong><small>Web Serial support comes later</small></div><button onClick={onConnect}>Details</button></div><p className="muted-note">No USB device has been requested or accessed. Board-specific flashing is a later phase.</p></div>;
}

function HistoryPanel() {
  return <div className="inspector-body"><div className="panel-label history-label">BUILD HISTORY</div><div className="history-empty"><History size={18} /><strong>No builds yet</strong><span>Cloud build jobs will appear here when workers are connected.</span></div></div>;
}

function BuildOutput({ environment, board, onBuild }: { environment: string; board: string; onBuild: () => void }) {
  return <div className="build-output"><div className="build-status-line"><span className="build-empty-icon"><Activity size={12} /></span><strong>Build worker not connected</strong><span className="build-output-spacer" /><span className="build-chip">{environment}</span><span className="build-chip board-chip">{board}</span></div><div className="output-placeholder"><div className="terminal-mark"><TerminalSquare size={22} /></div><strong>No cloud build has run</strong><span>Connect an isolated worker to compile this project.</span><button onClick={onBuild}><Play size={12} fill="currentColor" /> Build unavailable</button></div></div>;
}

function TerminalView() {
  return <div className="terminal-view"><div className="terminal-line"><span className="terminal-prompt">$</span><span>cloud-firmware-studio <span className="terminal-comment"># workspace terminal preview</span></span></div><div className="terminal-line terminal-subdued">Server shell access is disabled. Build logs are shown in the Build Output panel.</div><div className="terminal-input"><span>›</span><i /></div></div>;
}

function ArtifactsView() {
  return <div className="artifacts-empty"><ArrowDownToLine size={18} /><strong>No artifacts available</strong><span>Firmware downloads appear after a successful cloud build.</span></div>;
}
function OutputView({ activePanel }: { activePanel: string }) {
  return <div className="output-message">{activePanel === "Problems" ? <><CircleCheck size={16} /><span>No problems have been reported in this local preview.</span></> : <><Activity size={16} /><span>Build output is retained with its build ID when the worker service is connected.</span></>}</div>;
}

export default App;

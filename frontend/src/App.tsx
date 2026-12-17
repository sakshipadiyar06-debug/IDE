import { useEffect, useMemo, useState, type FormEvent } from "react";
import Editor from "@monaco-editor/react";
import {
  Activity, ArrowDownToLine, Bell, Bolt, BookOpen, Braces,
  ChevronDown, ChevronRight, CircleAlert, CircleCheck, CircleDot, Cpu,
  FileCode2, FilePlus2, Folder, FolderOpen, GitBranch,
  History, Layers3, LoaderCircle, LogOut, Menu, PanelBottom, Play, Plus, Search, Settings2,
  ShieldCheck, SlidersHorizontal, TerminalSquare, X,
} from "lucide-react";
import { ApiError, api, restoreSession, type Environment, type Project, type ProjectInput, type UserProfile } from "./api";

type ProjectFile = { path: string; name: string; language: string; content: string };

const initialFiles: ProjectFile[] = [
  { path: "src/main.cpp", name: "main.cpp", language: "cpp", content: `#include <Arduino.h>\n#include <Wire.h>\n\nconstexpr uint8_t SENSOR_ADDRESS = 0x48;\nconstexpr int STATUS_LED = 2;\n\nvoid setup() {\n  pinMode(STATUS_LED, OUTPUT);\n  Wire.begin();\n  Serial.begin(115200);\n  Serial.println("Sensor node ready");\n}\n\nvoid loop() {\n  digitalWrite(STATUS_LED, HIGH);\n  delay(250);\n  digitalWrite(STATUS_LED, LOW);\n  delay(750);\n}` },
  { path: "include/config.h", name: "config.h", language: "cpp", content: `#pragma once\n\n#define DEVICE_NAME "field-node-01"\n#define SAMPLE_INTERVAL_MS 1000\n#define I2C_SDA_PIN 21\n#define I2C_SCL_PIN 22` },
  { path: "platformio.ini", name: "platformio.ini", language: "ini", content: `[env:esp32dev]\nplatform = espressif32\nboard = esp32dev\nframework = arduino\nmonitor_speed = 115200\nbuild_flags =\n  -D CORE_DEBUG_LEVEL=3\nlib_deps =\n  adafruit/Adafruit BusIO` },
  { path: "README.md", name: "README.md", language: "markdown", content: `# ESP32 Field Sensor\n\nLow power sensor node built with PlatformIO.\n\n## Target\n- Board: ESP32 Dev Module\n- Framework: Arduino\n- Serial: 115200 baud\n\n## Build\nBuilds run in the isolated server worker when that service is connected.` },
  { path: "sdkconfig", name: "sdkconfig", language: "ini", content: `# SDK configuration snapshot\nCONFIG_IDF_TARGET=\"esp32\"\nCONFIG_COMPILER_OPTIMIZATION_DEFAULT=y` },
];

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
  const [files, setFiles] = useState(initialFiles);
  const [dirtyPaths, setDirtyPaths] = useState<string[]>([]);
  const [activePath, setActivePath] = useState("src/main.cpp");
  const [openTabs, setOpenTabs] = useState(["src/main.cpp", "platformio.ini", "include/config.h"]);
  const [openFolders, setOpenFolders] = useState<string[]>(["src", "include"]);
  const [activePanel, setActivePanel] = useState("Build Output");
  const [page, setPage] = useState<"workspace" | "dashboard">("dashboard");
  const [inspectorTab, setInspectorTab] = useState("profile");
  const [environment, setEnvironment] = useState("PlatformIO");
  const [board, setBoard] = useState("ESP32 Dev Module");
  const [notice, setNotice] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);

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

  const activeFile = files.find((file) => file.path === activePath) ?? files[0];
  const sourceValue = activeFile?.content ?? "";
  const folders = useMemo(() => Array.from(new Set(files.map((file) => file.path.split("/")[0]))), [files]);

  function openFile(path: string) {
    setActivePath(path);
    setOpenTabs((tabs) => tabs.includes(path) ? tabs : [...tabs, path]);
  }

  function closeTab(path: string) {
    const next = openTabs.filter((tab) => tab !== path);
    setOpenTabs(next);
    if (activePath === path && next.length) setActivePath(next[next.length - 1]);
  }

  function updateCode(value?: string) {
    const nextContent = value ?? "";
    setFiles((current) => current.map((file) => file.path === activePath ? { ...file, content: nextContent } : file));
    const original = initialFiles.find((file) => file.path === activePath)?.content;
    setDirtyPaths((current) => nextContent === original ? current.filter((path) => path !== activePath) : current.includes(activePath) ? current : [...current, activePath]);
  }

  function showNotice(message: string) {
    setNotice(message);
    window.setTimeout(() => setNotice(""), 3600);
  }

  function requestBuild() {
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
    try { await api.signOut(); } catch { /* Clear the app view even if the provider is unreachable. */ }
    setUser(null);
    setProjects([]);
    setActiveProject(null);
    setPage("dashboard");
    setSessionStatus("signed-out");
    setAuthMessage("");
  }

  async function handleCreateProject(payload: ProjectInput) {
    const created = await api.createProject(payload);
    setProjects((current) => [created, ...current.filter((project) => project.id !== created.id)]);
    setProjectError("");
    showNotice(`Created ${created.name}. Project source files are the next setup phase.`);
  }

  function openProject(project: Project) {
    if (activeProject?.id !== project.id) {
      setFiles(initialFiles);
      setDirtyPaths([]);
      setActivePath("src/main.cpp");
      setOpenTabs(["src/main.cpp", "platformio.ini", "include/config.h"]);
    }
    setActiveProject(project);
    setEnvironment(environmentLabels[project.environment]);
    setBoard("Board not selected");
    setPage("workspace");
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
          <button className={`nav-mode ${page === "dashboard" ? "selected" : ""}`} onClick={() => setPage("dashboard")}>Projects</button>
          <ChevronRight size={13} className="crumb-chevron" />
          <button className={`nav-mode ${page === "workspace" ? "selected" : ""}`} onClick={() => activeProject ? setPage("workspace") : showNotice("Create or open a project to enter the IDE.")}>Workspace</button>
        </div>
        <div className="topbar-center">
          <button className="project-select" onClick={() => setPage("dashboard")}>
            <span className="tiny-project-dot" />{activeProject?.name ?? "Select project"}<ChevronDown size={13} />
          </button>
          <span className="git-branch"><GitBranch size={13} /> Project</span>
        </div>
        <div className="topbar-actions">
          <span className="save-indicator">{dirtyPaths.length ? <CircleDot size={13} /> : <CircleCheck size={13} />}{dirtyPaths.length ? "Unsaved local draft" : "Sample editor content"}</span>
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
              <button className="toolbar-button" onClick={() => showNotice("Project source files are not connected to cloud storage yet. This editor content is only a local preview.")}><Braces size={14} /> Save</button>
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
              <div className="explorer-heading"><span>EXPLORER</span><div><button title="New file" onClick={() => showNotice("File creation will be connected to the file API.")}><FilePlus2 size={15} /></button><button title="More actions" onClick={() => showNotice("Project actions are not connected yet.")}><Menu size={15} /></button></div></div>
              <button className="project-root" onClick={() => setOpenFolders((open) => open.includes("root") ? open.filter((f) => f !== "root") : [...open, "root"])}>
                {openFolders.includes("root") ? <ChevronDown size={14} /> : <ChevronRight size={14} />}<FolderOpen size={15} className="folder-glyph" /><span>{activeProject?.name.toUpperCase() ?? "WORKSPACE PREVIEW"}</span><span className="root-menu">•••</span>
              </button>
              {openFolders.includes("root") && <div className="tree-list">
                {folders.map((folder) => {
                  const members = files.filter((file) => file.path.startsWith(`${folder}/`));
                  const isOpen = openFolders.includes(folder);
                  return <div key={folder}>
                    <button className="tree-folder" onClick={() => setOpenFolders((open) => isOpen ? open.filter((name) => name !== folder) : [...open, folder])}>
                      {isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}{isOpen ? <FolderOpen size={15} /> : <Folder size={15} />}<span>{folder}</span>
                    </button>
                    {isOpen && members.map((file) => <button className={`tree-file ${activePath === file.path ? "active" : ""}`} key={file.path} onClick={() => openFile(file.path)}>
                      <FileIcon path={file.path} /><span>{file.name}</span>{dirtyPaths.includes(file.path) && <i className="modified-dot" />}
                    </button>)}
                  </div>;
                })}
                {files.filter((file) => !file.path.includes("/")).map((file) => <button className={`tree-file root-file ${activePath === file.path ? "active" : ""}`} key={file.path} onClick={() => openFile(file.path)}><FileIcon path={file.path} /><span>{file.name}</span></button>)}
              </div>}
              <div className="explorer-divider" />
              <button className="sidebar-section"><ChevronRight size={13} /><span>OUTLINE</span></button>
              <button className="sidebar-section"><ChevronRight size={13} /><span>TIMELINE</span></button>
              <div className="explorer-bottom"><ShieldCheck size={14} /><span>PROJECT FILES · PHASE 2</span></div>
            </aside>

            <main className="editor-column">
              <div className="tab-strip">
                <div className="editor-tabs">
                  {openTabs.map((path) => {
                    const file = files.find((item) => item.path === path);
                    if (!file) return null;
                    return <button className={`editor-tab ${activePath === path ? "active" : ""}`} key={path} onClick={() => setActivePath(path)}>
                      <FileIcon path={path} /><span>{file.name}</span>{dirtyPaths.includes(path) && <i className="tab-dirty-dot" onClick={(event) => event.stopPropagation()} />}
                      <span className="tab-close" onClick={(event) => { event.stopPropagation(); closeTab(path); }}><X size={13} /></span>
                    </button>;
                  })}
                </div>
                <button className="tab-action" title="Editor actions" onClick={() => showNotice("Editor actions are ready for API integration.")}><Layers3 size={15} /></button>
              </div>
              <div className="breadcrumbs"><span>{activeProject?.name ?? "IDE preview"}</span><ChevronRight size={12} /><span>{activeFile?.path.split("/").slice(0, -1).join(" / ") || "root"}</span><ChevronRight size={12} /><strong>{activeFile?.name}</strong><span className="breadcrumb-spacer" /><span className="cursor-position">Ln 8, Col 18</span></div>
              <div className="editor-surface">
                {activeFile ? <Editor height="100%" theme="forge-dark" language={activeFile.language} value={sourceValue} onChange={updateCode} beforeMount={(monaco) => monaco.editor.defineTheme("forge-dark", codeTheme)} options={{ minimap: { enabled: false }, fontSize: 13, lineHeight: 21, fontFamily: "'Cascadia Code', 'SFMono-Regular', Consolas, monospace", fontLigatures: true, padding: { top: 15 }, scrollBeyondLastLine: false, smoothScrolling: true, cursorBlinking: "smooth", renderLineHighlight: "line", bracketPairColorization: { enabled: true }, automaticLayout: true, overviewRulerBorder: false, scrollbar: { verticalScrollbarSize: 8, horizontalScrollbarSize: 8 } }} /> : <div className="empty-editor">Open a file from the explorer</div>}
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
              <div className="inspector-header"><span>DEVICE & BUILD</span><span className="preview-badge">PHASE 1</span><button onClick={() => showNotice("Board and SDK registries are part of the next setup phase.")}><SlidersHorizontal size={15} /></button></div>
              <div className="inspector-tabs"><button className={inspectorTab === "profile" ? "active" : ""} onClick={() => setInspectorTab("profile")}>Profile</button><button className={inspectorTab === "hardware" ? "active" : ""} onClick={() => setInspectorTab("hardware")}>Hardware</button><button className={inspectorTab === "builds" ? "active" : ""} onClick={() => setInspectorTab("builds")}>History</button></div>
              {inspectorTab === "profile" ? <ProfilePanel environment={environment} board={board} /> : inspectorTab === "hardware" ? <HardwarePanel board={board} onConnect={() => showNotice("Web Serial flashing is not connected yet.")} /> : <HistoryPanel />}
            </aside>
          </div>
          <footer className="statusbar"><div className="status-left"><span><GitBranch size={13} /> Project</span><span><CircleDot size={12} /> No build diagnostics</span><span><Activity size={13} /> {activeProject ? "Editor source is a local sample" : "API connected"}</span></div><div className="status-right"><span>UTF-8</span><span>LF</span><span>{activeFile?.language.toUpperCase()}</span><span><Bell size={13} /></span></div></footer>
        </>
      )}

      {searchOpen && <div className="search-overlay"><div className="search-box"><Search size={16} /><input autoFocus placeholder="Search files, symbols, and commands…" onKeyDown={(event) => { if (event.key === "Escape") setSearchOpen(false); }} /><kbd>ESC</kbd><button onClick={() => setSearchOpen(false)}><X size={14} /></button></div><div className="search-hint">Search is local to this preview.</div></div>}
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
    <div className="dash-footnote"><ShieldCheck size={15} /><span>Project ownership is checked by the API. Source files, cloud builds, and USB flashing are the next implementation phases.</span><BookOpen size={14} /></div>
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
      <p className="dialog-intro">Choose the development environment. You can add source files and configure a board in the next phase.</p>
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
    <footer className="auth-footer">Phase 1 · Supabase Auth and PostgreSQL metadata · Local development</footer>
  </main>;
}

function ProfilePanel({ environment, board }: { environment: string; board: string }) {
  return <div className="inspector-body"><div className="panel-label">PROJECT CONFIGURATION</div><div className="device-card"><div className="device-icon"><Cpu size={20} /></div><div><strong>{board}</strong><small>{board === "Board not selected" ? "Choose a board in a later phase" : "Board profile selected"}</small></div><span className="pending-dot" /></div><div className="detail-row"><span>Environment</span><strong>{environment}</strong></div><div className="detail-row"><span>Framework</span><strong>Not configured</strong></div><div className="detail-row"><span>SDK version</span><strong className="mono">Not selected</strong></div><div className="detail-row"><span>Compiler</span><strong className="mono">Not assigned</strong></div><div className="detail-row"><span>Build profile</span><strong className="profile-name">Pending SDK registry</strong></div><div className="inspector-separator" /><div className="panel-label">BUILD SETTINGS</div><div className="config-pending">Build settings become available when SDK profiles are connected.</div><button className="manage-button" disabled title="Available in the SDK registry phase"><Settings2 size={14} /> SDK profiles <ChevronRight size={14} /></button><div className="profile-note"><ShieldCheck size={14} /><span>Toolchain images are not loaded in Phase 1</span></div></div>;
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

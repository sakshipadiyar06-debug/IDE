import { useMemo, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  Activity, ArrowDownToLine, Bell, Bolt, BookOpen, Braces,
  ChevronDown, ChevronRight, CircleAlert, CircleCheck, CircleDot, Cpu,
  FileCode2, FilePlus2, Folder, FolderOpen, GitBranch,
  History, Layers3, Menu, PanelBottom, Play, Plus, Search, Settings2,
  ShieldCheck, SlidersHorizontal, TerminalSquare, X,
} from "lucide-react";

type ProjectFile = { path: string; name: string; language: string; content: string };

const initialFiles: ProjectFile[] = [
  { path: "src/main.cpp", name: "main.cpp", language: "cpp", content: `#include <Arduino.h>\n#include <Wire.h>\n\nconstexpr uint8_t SENSOR_ADDRESS = 0x48;\nconstexpr int STATUS_LED = 2;\n\nvoid setup() {\n  pinMode(STATUS_LED, OUTPUT);\n  Wire.begin();\n  Serial.begin(115200);\n  Serial.println("Sensor node ready");\n}\n\nvoid loop() {\n  digitalWrite(STATUS_LED, HIGH);\n  delay(250);\n  digitalWrite(STATUS_LED, LOW);\n  delay(750);\n}` },
  { path: "include/config.h", name: "config.h", language: "cpp", content: `#pragma once\n\n#define DEVICE_NAME "field-node-01"\n#define SAMPLE_INTERVAL_MS 1000\n#define I2C_SDA_PIN 21\n#define I2C_SCL_PIN 22` },
  { path: "platformio.ini", name: "platformio.ini", language: "ini", content: `[env:esp32dev]\nplatform = espressif32\nboard = esp32dev\nframework = arduino\nmonitor_speed = 115200\nbuild_flags =\n  -D CORE_DEBUG_LEVEL=3\nlib_deps =\n  adafruit/Adafruit BusIO` },
  { path: "README.md", name: "README.md", language: "markdown", content: `# ESP32 Field Sensor\n\nLow power sensor node built with PlatformIO.\n\n## Target\n- Board: ESP32 Dev Module\n- Framework: Arduino\n- Serial: 115200 baud\n\n## Build\nBuilds run in the isolated server worker when that service is connected.` },
  { path: "sdkconfig", name: "sdkconfig", language: "ini", content: `# SDK configuration snapshot\nCONFIG_IDF_TARGET=\"esp32\"\nCONFIG_COMPILER_OPTIMIZATION_DEFAULT=y` },
];

const projectCards = [
  { name: "ESP32 Field Sensor", board: "ESP32 Dev Module", env: "PlatformIO", modified: "4 min ago", color: "blue", icon: "ESP32" },
  { name: "Pico LED Matrix", board: "Raspberry Pi Pico", env: "Pico SDK", modified: "Yesterday", color: "purple", icon: "RP2040" },
  { name: "STM32 Motor Control", board: "NUCLEO-F446RE", env: "STM32 / CMake", modified: "Dec 12", color: "orange", icon: "STM32" },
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

function App() {
  const [files, setFiles] = useState(initialFiles);
  const [activePath, setActivePath] = useState("src/main.cpp");
  const [openTabs, setOpenTabs] = useState(["src/main.cpp", "platformio.ini", "include/config.h"]);
  const [openFolders, setOpenFolders] = useState<string[]>(["src", "include"]);
  const [activePanel, setActivePanel] = useState("Build Output");
  const [page, setPage] = useState<"workspace" | "dashboard">("workspace");
  const [inspectorTab, setInspectorTab] = useState("profile");
  const [environment, setEnvironment] = useState("PlatformIO");
  const [board, setBoard] = useState("ESP32 Dev Module");
  const [notice, setNotice] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);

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
    setFiles((current) => current.map((file) => file.path === activePath ? { ...file, content: value ?? "" } : file));
  }

  function showNotice(message: string) {
    setNotice(message);
    window.setTimeout(() => setNotice(""), 3600);
  }

  function requestBuild() {
    setActivePanel("Build Output");
    showNotice("Build queue is not connected yet. No code was compiled.");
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
          <button className={`nav-mode ${page === "workspace" ? "selected" : ""}`} onClick={() => setPage("workspace")}>Workspace</button>
        </div>
        <div className="topbar-center">
          <button className="project-select" onClick={() => setPage("dashboard")}>
            <span className="tiny-project-dot" />ESP32 Field Sensor<ChevronDown size={13} />
          </button>
          <span className="git-branch"><GitBranch size={13} /> main <span className="git-clean" /></span>
        </div>
        <div className="topbar-actions">
          <span className="save-indicator"><CircleCheck size={13} /> Draft only</span>
          <button className="icon-button" aria-label="Search" onClick={() => setSearchOpen((value) => !value)}><Search size={16} /></button>
          <button className="icon-button" aria-label="Notifications" onClick={() => showNotice("You're all caught up.")}><Bell size={16} /></button>
          <span className="topbar-divider vertical" />
          <button className="avatar" title="Account menu">SA</button>
        </div>
      </header>

      {page === "dashboard" ? (
        <Dashboard onOpen={() => setPage("workspace")} onNew={() => showNotice("Project creation exists in the API, but this preview is not connected to it yet.")} />
      ) : (
        <>
          <div className="commandbar">
            <div className="command-left">
              <div className="environment-picker">
                <span className="picker-label">ENVIRONMENT</span>
                <select value={environment} onChange={(event) => setEnvironment(event.target.value)} aria-label="Build environment">
                  {environments.map((item) => <option key={item}>{item}</option>)}
                </select>
              </div>
              <span className="command-separator" />
              <div className="board-picker">
                <Cpu size={14} />
                <select value={board} onChange={(event) => setBoard(event.target.value)} aria-label="Target board">
                  <option>ESP32 Dev Module</option><option>Raspberry Pi Pico</option><option>NUCLEO-F446RE</option><option>Arduino Uno R4 WiFi</option>
                </select>
                <span className="board-ready"><span />CONNECTED PROFILE</span>
              </div>
            </div>
            <div className="command-right">
              <button className="toolbar-button" onClick={() => showNotice("Changes are held in this browser preview; API autosave is not connected yet.")}><Braces size={14} /> Save</button>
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
                {openFolders.includes("root") ? <ChevronDown size={14} /> : <ChevronRight size={14} />}<FolderOpen size={15} className="folder-glyph" /><span>ESP32 FIELD SENSOR</span><span className="root-menu">•••</span>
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
                      <FileIcon path={file.path} /><span>{file.name}</span>{file.path === "src/main.cpp" && <i className="modified-dot" />}
                    </button>)}
                  </div>;
                })}
                {files.filter((file) => !file.path.includes("/")).map((file) => <button className={`tree-file root-file ${activePath === file.path ? "active" : ""}`} key={file.path} onClick={() => openFile(file.path)}><FileIcon path={file.path} /><span>{file.name}</span></button>)}
              </div>}
              <div className="explorer-divider" />
              <button className="sidebar-section"><ChevronRight size={13} /><span>OUTLINE</span></button>
              <button className="sidebar-section"><ChevronRight size={13} /><span>TIMELINE</span></button>
              <div className="explorer-bottom"><ShieldCheck size={14} /><span>ISOLATED BUILD WORKSPACE</span></div>
            </aside>

            <main className="editor-column">
              <div className="tab-strip">
                <div className="editor-tabs">
                  {openTabs.map((path) => {
                    const file = files.find((item) => item.path === path);
                    if (!file) return null;
                    return <button className={`editor-tab ${activePath === path ? "active" : ""}`} key={path} onClick={() => setActivePath(path)}>
                      <FileIcon path={path} /><span>{file.name}</span>{path === activePath && <i className="tab-dirty-dot" onClick={(event) => event.stopPropagation()} />}
                      <span className="tab-close" onClick={(event) => { event.stopPropagation(); closeTab(path); }}><X size={13} /></span>
                    </button>;
                  })}
                </div>
                <button className="tab-action" title="Editor actions" onClick={() => showNotice("Editor actions are ready for API integration.")}><Layers3 size={15} /></button>
              </div>
              <div className="breadcrumbs"><span>ESP32 Field Sensor</span><ChevronRight size={12} /><span>{activeFile?.path.split("/").slice(0, -1).join(" / ") || "root"}</span><ChevronRight size={12} /><strong>{activeFile?.name}</strong><span className="breadcrumb-spacer" /><span className="cursor-position">Ln 8, Col 18</span></div>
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
              <div className="inspector-header"><span>DEVICE & BUILD</span><span className="preview-badge">PREVIEW DATA</span><button onClick={() => showNotice("Inspector options are coming with the SDK registry.")}><SlidersHorizontal size={15} /></button></div>
              <div className="inspector-tabs"><button className={inspectorTab === "profile" ? "active" : ""} onClick={() => setInspectorTab("profile")}>Profile</button><button className={inspectorTab === "hardware" ? "active" : ""} onClick={() => setInspectorTab("hardware")}>Hardware</button><button className={inspectorTab === "builds" ? "active" : ""} onClick={() => setInspectorTab("builds")}>History</button></div>
              {inspectorTab === "profile" ? <ProfilePanel environment={environment} board={board} /> : inspectorTab === "hardware" ? <HardwarePanel board={board} onConnect={() => showNotice("Web Serial flashing is not connected yet.")} /> : <HistoryPanel />}
            </aside>
          </div>
          <footer className="statusbar"><div className="status-left"><span><GitBranch size={13} /> main*</span><span><CircleDot size={12} /> 0 errors</span><span><Activity size={13} /> API foundation</span></div><div className="status-right"><span>UTF-8</span><span>LF</span><span>{activeFile?.language.toUpperCase()}</span><span><Bell size={13} /></span></div></footer>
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

function Dashboard({ onOpen, onNew }: { onOpen: () => void; onNew: () => void }) {
  return <main className="dashboard"><div className="dash-heading"><div><div className="eyebrow">YOUR WORKSPACE</div><h1>Projects</h1><p>Build firmware in isolated cloud environments.</p></div><button className="build-button new-project" onClick={onNew}><Plus size={15} /> New project</button></div>
    <div className="dash-toolbar"><div className="dash-search"><Search size={15} /><input placeholder="Find a project…" /></div><button className="filter-button"><SlidersHorizontal size={14} /> Filter <ChevronDown size={13} /></button><span className="dash-project-count">3 PROJECTS</span></div>
    <div className="project-grid">{projectCards.map((project) => <button className="project-card" key={project.name} onClick={onOpen}><div className="card-top"><div className={`board-avatar ${project.color}`}><Cpu size={19} /></div><span className="card-more">•••</span></div><h2>{project.name}</h2><p className="card-board"><Cpu size={13} />{project.board}</p><div className="card-rule" /><div className="card-meta"><span className={`env-pill ${project.color}`}>{project.env}</span><span>{project.modified}</span></div><div className="card-status"><span className="status-dot green" /> Last build successful <span>#{project.icon === "ESP32" ? "042" : project.icon === "RP2040" ? "019" : "008"}</span></div></button>)}</div>
    <div className="dash-footnote"><ShieldCheck size={15} /><span>Build execution is planned for isolated, resource-limited workers. The current UI uses preview data.</span><button><BookOpen size={14} /> Architecture</button></div>
  </main>;
}

function ProfilePanel({ environment, board }: { environment: string; board: string }) {
  return <div className="inspector-body"><div className="panel-label">ACTIVE TARGET</div><div className="device-card"><div className="device-icon"><Cpu size={20} /></div><div><strong>{board}</strong><small>ESP32 · Xtensa LX6</small></div><span className="online-dot" /></div><div className="detail-row"><span>Environment</span><strong>{environment}</strong></div><div className="detail-row"><span>Framework</span><strong>Arduino</strong></div><div className="detail-row"><span>SDK version</span><strong className="mono">6.10.0</strong></div><div className="detail-row"><span>Compiler</span><strong className="mono">xtensa-esp32-elf</strong></div><div className="detail-row"><span>Profile</span><strong className="profile-name">esp32dev-release</strong></div><div className="inspector-separator" /><div className="panel-label">BUILD SETTINGS</div><div className="setting-row"><span>Optimization</span><select defaultValue="-Os"><option>-Os</option><option>-O2</option><option>-O0</option></select></div><div className="setting-row"><span>Debug symbols</span><button className="toggle"><i /></button></div><div className="setting-row"><span>Clean before build</span><button className="toggle on"><i /></button></div><button className="manage-button"><Settings2 size={14} /> Manage SDK profile <ChevronRight size={14} /></button><div className="profile-note"><ShieldCheck size={14} /><span>Toolchain image pinned by digest</span></div></div>;
}

function HardwarePanel({ board, onConnect }: { board: string; onConnect: () => void }) {
  return <div className="inspector-body"><div className="panel-label">BOARD DETAILS</div><div className="hardware-card"><div className="board-illustration"><Cpu size={30} /><span className="pin pin-a" /><span className="pin pin-b" /><span className="pin pin-c" /></div><strong>{board}</strong><small>Espressif Systems</small></div><div className="detail-row"><span>Microcontroller</span><strong>ESP32-D0WDQ6</strong></div><div className="detail-row"><span>Architecture</span><strong>Xtensa 32-bit</strong></div><div className="detail-row"><span>Flash</span><strong>4 MB</strong></div><div className="detail-row"><span>RAM</span><strong>520 KB SRAM</strong></div><div className="detail-row"><span>Voltage</span><strong>3.3 V</strong></div><div className="inspector-separator" /><div className="device-connect"><span className="connect-icon"><Bolt size={17} /></span><div><strong>No device connected</strong><small>Connect over Web Serial to flash</small></div><button onClick={onConnect}>Connect</button></div><p className="muted-note">Device access requires your browser's permission and a local USB connection.</p></div>;
}

function HistoryPanel() {
  return <div className="inspector-body"><div className="panel-label history-label">RECENT BUILDS <button><History size={13} /> View all</button></div>{[{id:"#042",time:"Today, 09:42",state:"Succeeded",cls:"success",hash:"8fa21d"},{id:"#041",time:"Today, 09:18",state:"Succeeded",cls:"success",hash:"f7a30c"},{id:"#040",time:"Yesterday, 16:05",state:"Failed",cls:"failed",hash:"c0198b"}].map((build) => <div className="history-item" key={build.id}><span className={`history-state ${build.cls}`}>{build.cls === "success" ? <CircleCheck size={14} /> : <CircleAlert size={14} />}</span><div><strong>Build {build.id}</strong><small>{build.time} · {build.hash}</small></div><button title="Open build"><ChevronRight size={14} /></button></div>)}<div className="inspector-separator" /><div className="panel-label">LATEST ARTIFACTS</div><div className="artifact-mini"><span className="artifact-tag">BIN</span><div><strong>firmware.bin</strong><small>1.24 MB · Build #042</small></div><button title="Download"><ArrowDownToLine size={14} /></button></div><div className="artifact-mini"><span className="artifact-tag elf">ELF</span><div><strong>firmware.elf</strong><small>3.81 MB · Build #042</small></div><button title="Download"><ArrowDownToLine size={14} /></button></div></div>;
}

function BuildOutput({ environment, board, onBuild }: { environment: string; board: string; onBuild: () => void }) {
  return <div className="build-output"><div className="build-status-line"><span className="build-empty-icon"><Play size={11} fill="currentColor" /></span><strong>Ready to build</strong><span className="build-output-spacer" /><span className="build-chip">{environment}</span><span className="build-chip board-chip">{board}</span></div><div className="output-placeholder"><div className="terminal-mark"><TerminalSquare size={22} /></div><strong>No build running</strong><span>Build logs, warnings, and errors will appear here.</span><button onClick={onBuild}><Play size={12} fill="currentColor" /> Start a build</button></div></div>;
}

function TerminalView() {
  return <div className="terminal-view"><div className="terminal-line"><span className="terminal-prompt">$</span><span>cloud-firmware-studio <span className="terminal-comment"># workspace terminal preview</span></span></div><div className="terminal-line terminal-subdued">Server shell access is disabled. Build logs are shown in the Build Output panel.</div><div className="terminal-input"><span>›</span><i /></div></div>;
}

function ArtifactsView() {
  return <div className="artifacts-view"><div className="artifact-row"><span className="artifact-tag">BIN</span><div><strong>firmware.bin</strong><small>Last successful build · 1.24 MB</small></div><button><ArrowDownToLine size={14} /> Download</button></div><div className="artifact-row"><span className="artifact-tag elf">ELF</span><div><strong>firmware.elf</strong><small>Last successful build · 3.81 MB</small></div><button><ArrowDownToLine size={14} /> Download</button></div></div>;
}

function OutputView({ activePanel }: { activePanel: string }) {
  return <div className="output-message">{activePanel === "Problems" ? <><CircleCheck size={16} /><span>No problems have been reported in this local preview.</span></> : <><Activity size={16} /><span>Build output is retained with its build ID when the worker service is connected.</span></>}</div>;
}

export default App;

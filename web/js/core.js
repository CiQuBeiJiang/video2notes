// Shared helpers and app state. Loaded first; the other files in web/js/ use these globals.
window.addEventListener("error", (event) => (window.__jsErrors ||= []).push(String(event.message)));

const $ = (id) => document.getElementById(id);
const APP_NAME = "课刻";
const isMac = /Mac/.test(navigator.platform);
if (!isMac) {
  document.documentElement.classList.add("not-mac");
  document.querySelectorAll("[title]").forEach((el) => {
    el.title = el.title.replace("⌃⌘S", "Ctrl+Shift+S").replace("⌘N", "Ctrl+N");
  });
  $("lesson-reveal").textContent = /Win/.test(navigator.platform) ? "在资源管理器中显示" : "打开所在文件夹";
}

const statusLabels = {
  idle: "空闲", running: "运行中", stopping: "正在停止",
  stopped: "已停止", completed: "已完成", failed: "失败",
};

let view = "new";
let lessons = [];
let selectedLesson = -1;
let currentLesson = null;
let lastState = { status: "idle", logs: [] };
let desktop = null;
let previewVersion = 0;
let sourceInspectVersion = 0;
let sourceInfo = null;
let readingMode = localStorage.getItem("keke-reading-mode") || "stream";

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "请求失败：" + response.status);
  return data;
}

const number = (value) => new Intl.NumberFormat("zh-CN").format(value || 0);
const fileName = (path) => path.split(/[\\/]/).filter(Boolean).pop() || path;
const assetUrl = (index, path) => "/lesson/" + index + "/" +
  String(path).split("/").map(encodeURIComponent).join("/");
const formatTime = (seconds) => {
  const value = Math.max(0, Math.round(Number(seconds) || 0));
  const h = Math.floor(value / 3600);
  const m = Math.floor((value % 3600) / 60);
  const s = value % 60;
  return h ? h + ":" + String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0")
    : m + ":" + String(s).padStart(2, "0");
};

function setTone(element, base, label, tone) {
  element.textContent = label;
  element.className = (base + " " + tone).trim();
}

function setTitle(text) {
  $("view-title").textContent = APP_NAME;
  document.title = text && text !== "新笔记" ? text + " · " + APP_NAME : APP_NAME;
  desktop?.set_title(APP_NAME);
}

function show(next) {
  view = next;
  for (const name of ["new", "run", "lesson", "study", "search"]) $("view-" + name).hidden = name !== next;
  $("nav-new").classList.toggle("selected", next === "new" || next === "run");
  $("nav-study").classList.toggle("selected", next === "study");
  document.querySelectorAll("#lessons button").forEach((button, index) => {
    button.classList.toggle("selected", next === "lesson" && index === selectedLesson);
  });
  setTitle(next === "lesson" ? (lessons[selectedLesson]?.title || "课程笔记")
    : { run: "正在生成笔记", study: "复习", search: "搜索" }[next] || "新笔记");
}

function goHome() {
  show(["running", "stopping"].includes(lastState.status) ? "run" : "new");
}

$("nav-new").addEventListener("click", goHome);
$("lesson-home").addEventListener("click", goHome);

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

// ---- Video choice and real local preview ----
window.setVideo = (path) => {
  $("source-url").value = "";
  sourceInfo = null;
  $("video").value = path || "";
  renderVideo();
  if (path) show("new");
};

function isWebUrl(value) {
  return /^https?:\/\//i.test(value.trim());
}

function showEmptySource() {
  $("dropzone").classList.remove("chosen");
  $("drop-empty").hidden = false;
  $("drop-chosen").hidden = true;
  $("source-chosen").hidden = true;
  $("selected-meta").hidden = true;
  $("privacy-text").textContent = "视频不会上传；转写文字和候选截图会发给 AI 整理";
}

async function inspectSource() {
  const url = $("source-url").value.trim();
  if (!url) {
    sourceInfo = null;
    renderVideo();
    return null;
  }
  if (!isWebUrl(url)) {
    $("form-message").textContent = "请输入以 http:// 或 https:// 开头的完整网址。";
    return null;
  }
  const version = ++sourceInspectVersion;
  $("form-message").textContent = "";
  $("source-url").closest(".source-entry").classList.add("loading");
  try {
    const info = await request("/api/source-info?url=" + encodeURIComponent(url));
    if (version !== sourceInspectVersion) return null;
    sourceInfo = info;
    $("video").value = "";
    $("dropzone").classList.add("chosen");
    $("drop-empty").hidden = true;
    $("drop-chosen").hidden = true;
    $("source-chosen").hidden = false;
    $("selected-meta").hidden = false;
    $("video-name").textContent = info.title;
    $("video-duration").textContent = info.kind === "video"
      ? (info.duration || "在线视频") + (info.has_subtitles ? " · 有人工字幕" : " · 需语音识别")
      : "网页文章 · " + number(info.characters) + " 字";
    $("run-filename").textContent = info.title;
    $("source-card-title").textContent = info.title;
    $("source-card-site").textContent = info.site || (info.kind === "video" ? "公开视频" : "网页文章");
    const thumbnail = $("source-thumbnail");
    const card = $("source-chosen");
    if (info.thumbnail) {
      thumbnail.src = info.thumbnail;
      card.classList.add("has-thumbnail");
    } else {
      thumbnail.removeAttribute("src");
      card.classList.remove("has-thumbnail");
    }
    $("run-preview").src = info.thumbnail || "";
    $("privacy-text").textContent = info.kind === "video"
      ? "公开视频会先下载到这台电脑，再用现有流程处理"
      : "网页正文会由这台电脑 读取，并发送给当前文字模型整理";
    return info;
  } catch (error) {
    if (version === sourceInspectVersion) {
      sourceInfo = null;
      showEmptySource();
      $("form-message").textContent = error.message;
    }
    return null;
  } finally {
    if (version === sourceInspectVersion) $("source-url").closest(".source-entry").classList.remove("loading");
  }
}

async function renderVideo() {
  const path = $("video").value.trim();
  if (path && $("source-url").value.trim()) {
    $("source-url").value = "";
    sourceInfo = null;
  } else if ($("source-url").value.trim()) {
    return;
  }
  const chosen = Boolean(path);
  const version = ++previewVersion;
  $("dropzone").classList.toggle("chosen", chosen);
  $("drop-empty").hidden = chosen;
  $("drop-chosen").hidden = !chosen;
  $("source-chosen").hidden = true;
  $("selected-meta").hidden = !chosen;
  $("video").classList.toggle("has-value", chosen);
  if (!chosen) {
    $("video-preview").removeAttribute("src");
    $("run-preview").removeAttribute("src");
    $("video-duration").textContent = "";
    $("video-duration-player").textContent = "--:--";
    showEmptySource();
    return;
  }

  $("video-name").textContent = fileName(path);
  $("run-filename").textContent = fileName(path);
  $("video-duration").textContent = "读取时长…";
  $("preview-loading").hidden = false;
  $("video-preview").classList.remove("loaded");
  const preview = "/api/video-preview?path=" + encodeURIComponent(path) + "&v=" + version;
  $("video-preview").src = preview;
  $("run-preview").src = preview;
  try {
    const meta = await request("/api/video-meta?path=" + encodeURIComponent(path));
    if (version !== previewVersion) return;
    $("video-duration").textContent = meta.duration;
    $("video-duration-player").textContent = meta.duration;
    $("run-time").textContent = meta.duration;
  } catch {
    if (version === previewVersion) $("video-duration").textContent = "无法读取时长";
  }
}

$("inspect-source").addEventListener("click", inspectSource);
$("source-url").addEventListener("input", () => {
  sourceInspectVersion += 1;
  sourceInfo = null;
  if (!$("source-url").value.trim()) renderVideo();
});
$("source-url").addEventListener("paste", () => {
  window.setTimeout(() => { if (isWebUrl($("source-url").value)) inspectSource(); }, 0);
});
$("change-video").addEventListener("click", (event) => {
  if ($("source-url").value.trim()) {
    event.stopImmediatePropagation();
    $("source-url").value = "";
    sourceInfo = null;
    showEmptySource();
    $("source-url").focus();
  } else if (!desktop) {
    $("video").value = "";
    renderVideo();
  }
});

$("video-preview").addEventListener("load", () => {
  $("video-preview").classList.add("loaded");
  $("preview-loading").hidden = true;
});
$("video-preview").addEventListener("error", () => {
  $("preview-loading").hidden = false;
  $("preview-loading").querySelector("p").textContent = "暂时无法显示预览，仍可正常生成笔记";
});
$("video").addEventListener("input", renderVideo);

const zone = $("dropzone");
["dragenter", "dragover"].forEach((type) => zone.addEventListener(type, (event) => {
  event.preventDefault();
  zone.classList.add("over");
}));
["dragleave", "drop"].forEach((type) => zone.addEventListener(type, (event) => {
  event.preventDefault();
  zone.classList.remove("over");
}));
zone.addEventListener("drop", () => {
  if (!desktop) $("form-message").textContent = "浏览器无法取得完整文件路径，请在下方粘贴路径。";
});
document.addEventListener("dragover", (event) => event.preventDefault());
document.addEventListener("drop", (event) => event.preventDefault());

// ---- Config and settings ----
async function loadConfig() {
  try {
    const config = await request("/api/config");
    loadKeys();
    if (!config.ffmpeg_available) {
      $("form-message").textContent = "这台电脑上没找到 FFmpeg，请先安装后再处理视频。";
    } else if (!config.url_video_available) {
      $("form-message").textContent = "网页文章可以使用；在线视频导入组件尚未安装。";
    }
  } catch {
    setTone($("api-status"), "api-status", "连接不上本机服务", "bad");
  }
}

$("close-settings").addEventListener("click", () => { $("advanced").open = false; });
$("reading-mode").value = readingMode;
$("reading-mode").addEventListener("change", () => {
  readingMode = $("reading-mode").value === "section" ? "section" : "stream";
  localStorage.setItem("keke-reading-mode", readingMode);
  if (currentLesson && view === "lesson") renderNotes(currentLesson);
});
// ---- API keys: the footer button shows the connection and opens the manager ----
let apiState = { active: null, keys: [] };
let apiChecked = null;  // null = not tested yet, true/false = last test result

function paintApiStatus() {
  const active = apiState.keys.find((k) => k.id === apiState.active);
  if (!active) { setTone($("api-status"), "api-status", "未连接 · 添加 API", "bad"); return; }
  if (apiChecked === false) { setTone($("api-status"), "api-status", active.name + " 连接失败", "bad"); return; }
  setTone($("api-status"), "api-status", active.name + (apiChecked ? " 已连接" : " · 检查中"), apiChecked ? "good" : "");
}

function renderApiList() {
  const list = $("api-list");
  list.replaceChildren();
  $("api-empty").hidden = apiState.keys.length > 0;
  apiState.keys.forEach((k) => {
    const li = document.createElement("li");
    li.className = k.id === apiState.active ? "active" : "";
    const pick = document.createElement("button");
    pick.type = "button";
    pick.className = "api-pick";
    const name = document.createElement("strong");
    name.textContent = k.name;
    const meta = document.createElement("small");
    meta.textContent = k.masked + (k.base_url.includes("api.deepseek.com") ? "" : " · " + k.base_url.replace("https://", ""));
    pick.append(name, meta);
    pick.addEventListener("click", () => apiCall("/api/keys/activate", { id: k.id }));
    const del = document.createElement("button");
    del.type = "button";
    del.className = "api-delete";
    del.textContent = "删除";
    del.addEventListener("click", () => {
      if (confirm("删除「" + k.name + "」这个 Key？")) apiCall("/api/keys/delete", { id: k.id });
    });
    li.append(pick, del);
    list.append(li);
  });
}

async function apiCall(url, body) {
  $("api-message").textContent = "";
  try {
    apiState = await request(url, { method: "POST", body: JSON.stringify(body) });
    apiChecked = null;
    renderApiList();
    paintApiStatus();
    testApi();
    return true;
  } catch (error) {
    $("api-message").textContent = error.message;
    return false;
  }
}

async function testApi() {
  $("api-test-result").className = "api-test-result";
  $("api-test-result").textContent = apiState.active ? "正在测试…" : "";
  if (!apiState.active) { apiChecked = null; paintApiStatus(); return; }
  try {
    const result = await request("/api/keys/test", { method: "POST", body: "{}" });
    apiChecked = !!result.ok;
    $("api-test-result").textContent = result.ok ? "连接正常" : result.error;
    $("api-test-result").classList.add(result.ok ? "good" : "bad");
  } catch (error) {
    apiChecked = false;
    $("api-test-result").textContent = error.message;
    $("api-test-result").classList.add("bad");
  }
  paintApiStatus();
}

async function loadKeys() {
  try {
    apiState = await request("/api/keys");
    renderApiList();
    paintApiStatus();
    testApi();
  } catch {
    setTone($("api-status"), "api-status", "连接不上本机服务", "bad");
  }
}

$("api-status").addEventListener("click", () => { $("api-dialog").showModal(); renderApiList(); });
$("api-close").addEventListener("click", () => $("api-dialog").close());
$("api-dialog").addEventListener("click", (event) => { if (event.target === $("api-dialog")) $("api-dialog").close(); });
$("api-test").addEventListener("click", testApi);
$("api-add").addEventListener("submit", async (event) => {
  event.preventDefault();
  const ok = await apiCall("/api/keys", {
    name: $("api-name").value, key: $("api-key").value, base_url: $("api-base").value,
  });
  if (ok) { $("api-key").value = ""; $("api-name").value = ""; $("api-base").value = ""; }
});

// ---- Collapsible sidebar ----
function setSidebar(hidden) {
  document.body.classList.toggle("sidebar-hidden", hidden);
  localStorage.setItem("keke-sidebar-hidden", hidden ? "1" : "0");
}
setSidebar(localStorage.getItem("keke-sidebar-hidden") === "1");
$("hide-sidebar").addEventListener("click", () => setSidebar(true));
$("show-sidebar").addEventListener("click", () => setSidebar(false));
document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && (event.metaKey || (!isMac && event.shiftKey)) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    setSidebar(!document.body.classList.contains("sidebar-hidden"));
  }
});

// The chapter outline can independently get out of the way for focused reading.
function setOutline(hidden) {
  $("notes-layout").classList.toggle("outline-hidden", hidden);
  const toggle = $("toggle-outline");
  toggle.setAttribute("aria-expanded", String(!hidden));
  toggle.setAttribute("aria-label", hidden ? "展开课程概览" : "收起课程概览");
  toggle.title = hidden ? "展开课程概览" : "收起课程概览";
  localStorage.setItem("keke-outline-hidden", hidden ? "1" : "0");
}
setOutline(localStorage.getItem("keke-outline-hidden") === "1");
$("toggle-outline").addEventListener("click", () => {
  setOutline(!$("notes-layout").classList.contains("outline-hidden"));
});

function payloadFromForm() {
  return {
    source_url: $("source-url").value.trim(),
    video: $("video").value.trim(),
    out: $("out").value,
    format: document.querySelector('input[name="format"]:checked').value,
    model: $("model").value,
    backend: $("backend").value,
    lang: $("lang").value,
    note_lang: $("note-lang").value,
    prefer_subtitles: $("prefer-subtitles").checked,
    no_vision: !$("vision").checked,
    no_scenes: !$("scenes").checked,
    no_review: !$("review").checked,
    strict_review: $("review").checked && $("strict-review").checked,
    no_proofread: !$("proofread").checked,
    mindmap: $("mindmap").checked,
    quiz: $("quiz-on").checked ? Number($("quiz-count").value) : 0,
    reanalyze: $("reanalyze").checked,
    revisualize: $("revisualize").checked,
    force: $("force").checked,
    no_llm: $("no-llm").checked,
    cue_library: $("cue-library").value,
  };
}

$("run-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("form-message").textContent = "";
  const url = $("source-url").value.trim();
  const video = $("video").value.trim();
  if (!url && !video) {
    $("form-message").textContent = "请粘贴课程网址或选择一个本地视频。";
    return;
  }
  try {
    if (url && !sourceInfo) await inspectSource();
    if (url && !sourceInfo) return;
    await request("/api/run", { method: "POST", body: JSON.stringify(payloadFromForm()) });
    $("run-filename").textContent = sourceInfo?.title || fileName(video);
    show("run");
    await refreshStatus();
  } catch (error) {
    $("form-message").textContent = error.message;
  }
});

$("stop-button").addEventListener("click", async () => {
  try { await request("/api/stop", { method: "POST", body: "{}" }); }
  catch (error) { $("logs").textContent += "\n" + error.message; }
});
$("background-button").addEventListener("click", () => show("new"));

// ---- Four-stage progress ----
// Pipeline steps (v2n.py): 1 transcribe · 2 proofread · 3 scenes · 4 extract · 5 vision ·
// 6 organize · 7 review · 8 evidence · 9 render.
function phaseIndex(step) {
  if (step <= 1) return 0;   // 转写
  if (step <= 3) return 1;   // 校对与切分
  if (step <= 5) return 2;   // 提炼与选图
  return 3;                  // 整理与审核
}

// Phase labels: a lesson video (9 steps) and a web article (4 steps) go through different stages.
const PHASES = {
  video: [["转写", "听懂老师的话"], ["校对与切分", "改错字、找镜头切换"],
          ["提炼与选图", "要点和关键画面"], ["整理与审核", "分章、核对原话"]],
  article: [["读取网页", "打开公开网址"], ["提取正文", "去掉导航和广告"],
            ["整理笔记", "分节、提炼重点"], ["生成文件", "写入笔记"]],
};

function renderPhases(state) {
  const article = state.steps === 4;
  const step = state.step ?? 1;
  const active = state.status === "completed" ? 4 : article ? Math.max(0, step - 1) : phaseIndex(Math.max(step, 1));
  const labels = PHASES[article ? "article" : "video"];
  [...$("phases").children].forEach((item, index) => {
    item.querySelector("strong").textContent = labels[index][0];
    // Before step 1 of a URL job (reading the page, downloading the video) say so under phase 1.
    item.querySelector("small").textContent = index === 0 && step === 0 && state.stage
      ? state.stage : labels[index][1];
    const done = state.status === "completed" || index < active;
    const current = state.status !== "completed" && index === active;
    item.classList.toggle("done", done);
    item.classList.toggle("current", current);
    item.classList.toggle("failed", current && state.status === "failed");
    item.querySelector("i").textContent = done ? "✓" : String(index + 1);
  });
}

function activityFromLogs(logs) {
  const useful = (logs || [])
    .map((line) => line.replace(/^\s*[·▶]\s*/, "").trim())
    .filter((line) => line && !/^\d+%/.test(line) && !line.startsWith("视频：") && !line.startsWith("输出："));
  return [...new Set(useful)].slice(-4);
}

function cueCount(logs) {
  for (const line of [...(logs || [])].reverse()) {
    const match = line.match(/命中\s*(\d+)\s*条视觉提示语/);
    if (match) return Number(match[1]);
  }
  return 0;
}

function renderActivity(state) {
  const lines = activityFromLogs(state.logs);
  const list = $("activity-list");
  list.replaceChildren(...(lines.length ? lines : ["正在准备课程文件…"]).map((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    return item;
  }));
  const cues = cueCount(state.logs);
  $("cue-summary").hidden = !cues;
  $("cue-count").textContent = cues + " 处";
}

async function refreshStatus() {
  let state;
  try {
    state = await request("/api/status");
  } catch {
    setTone($("job-status"), "state", "连接中断", "bad");
    return;
  }
  const previous = lastState.status;
  lastState = state;
  const running = ["running", "stopping"].includes(state.status);
  const progress = Math.max(0, Math.min(100, Math.round(state.progress || 0)));

  $("nav-running").hidden = !running;
  $("run-button").disabled = running;
  $("stop-button").disabled = !running;
  $("stop-button").hidden = !running;
  $("stage").textContent = state.stage || "正在启动";
  $("progress-text").textContent = progress + "%";
  $("phase-percent").textContent = progress + "%";
  $("timeline-progress").style.width = progress + "%";
  $("progress-summary").textContent = running ? "已完成 " + progress + "%"
    : (statusLabels[state.status] || state.status);
  $("output-path").textContent = state.out || "";
  $("output-path").title = state.out || "";
  const tone = state.status === "completed" ? "good"
    : state.status === "failed" ? "bad" : running ? "running" : "neutral";
  setTone($("job-status"), "state", statusLabels[state.status] || state.status, tone);
  renderPhases(state);
  renderActivity(state);

  const logs = $("logs");
  const atBottom = logs.scrollHeight - logs.scrollTop - logs.clientHeight < 40;
  logs.textContent = state.logs?.length ? state.logs.join("\n") : "还没有日志。";
  if (atBottom) logs.scrollTop = logs.scrollHeight;
  if (state.status === "failed") logs.parentElement.open = true;

  const totals = state.usage?.latest?.totals || {};
  const cost = totals.estimated_cost_cny || {};
  $("cost-range").textContent = "¥" + (cost.off_peak || 0).toFixed(2);
  $("cost-detail").textContent = totals.api_calls ? "–¥" + (cost.peak || 0).toFixed(2) : "";
  $("token-detail").textContent = totals.total_tokens
    ? number(totals.total_tokens) + " tokens · " + number(totals.api_calls) + " 次调用"
    : "正在统计用量";

  const done = state.status === "completed" && state.result_url;
  if (done && previous !== "completed") {
    await loadLessons();
    const index = lessons.findIndex((lesson) => lesson.out === state.out);
    if (index >= 0) await openLessonView(index);
  }
}

// ---- Lesson library and reading view ----
async function loadLessons() {
  try {
    lessons = (await request("/api/lessons")).lessons;
  } catch {
    lessons = [];
  }
  $("lessons").replaceChildren(...lessons.map((lesson, index) => {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    if (lesson.thumbnail) {
      const img = document.createElement("img");
      img.src = assetUrl(index, lesson.thumbnail);
      img.alt = "";
      button.append(img);
    } else {
      const placeholder = document.createElement("span");
      placeholder.className = "lesson-thumb";
      button.append(placeholder);
    }
    const copy = document.createElement("span");
    copy.className = "lesson-copy";
    const title = document.createElement("strong");
    title.textContent = lesson.title;
    const meta = document.createElement("small");
    meta.textContent = lesson.duration || lesson.updated.slice(5);
    copy.append(title, meta);
    button.append(copy);
    button.title = lesson.out;
    button.addEventListener("click", () => openLessonView(index));
    li.append(button);
    return li;
  }));
  $("lessons-empty").hidden = lessons.length > 0;
  if (view === "lesson") show("lesson");
  window.refreshStudyBadge?.();
}

function lessonMeta(lesson) {
  const parts = [];
  if (lesson.source_type === "article") parts.push("网页文章 · 未核对原文");
  else if (lesson.source_type === "video_url") parts.push("在线视频");
  if (lesson.duration) parts.push(lesson.duration);
  if (lesson.sections) parts.push(lesson.sections + " 节");
  parts.push("已生成笔记");
  return parts.join(" · ");
}

async function openLessonView(index) {
  selectedLesson = index;
  const summary = lessons[index];
  if (!summary) return;
  show("lesson");
  $("lesson-title").textContent = summary.title;
  $("lesson-meta").textContent = lessonMeta(summary);
  const loading = document.createElement("p");
  loading.textContent = "正在读取笔记…";
  $("lesson-article").replaceChildren(loading);
  try {
    currentLesson = (await request("/api/lesson/" + index)).lesson;
    renderLesson(currentLesson);
  } catch (error) {
    const message = document.createElement("p");
    message.textContent = error.message;
    $("lesson-article").replaceChildren(message);
  }
}

function renderLesson(lesson) {
  $("lesson-title").textContent = lesson.title;
  $("lesson-meta").textContent = lessonMeta(lesson);
  $("lesson-audit").hidden = !lesson.audit_ok;
  $("lesson-path").textContent = lesson.out;
  $("mode-mindmap").hidden = !lesson.has_mindmap && !(lesson.chapters_detail || []).length;
  $("mode-video").hidden = !lesson.video_available;
  $("lesson-video-name").textContent = lesson.video_name || "课程视频";
  $("lesson-video-message").textContent = lesson.video_available ? "" : "没有找到这节课的原视频。";
  const video = $("lesson-video");
  if (lesson.video_available) {
    video.pause();
    video.src = "/api/lesson/" + selectedLesson + "/video";
    if (lesson.thumbnail) video.poster = assetUrl(selectedLesson, lesson.thumbnail);
    else video.removeAttribute("poster");
    video.load();
  } else {
    video.removeAttribute("src");
    video.removeAttribute("poster");
    video.load();
  }
  const usage = lesson.usage || {};
  $("lesson-usage").textContent = [
    usage.tokens ? number(usage.tokens) + " tokens" : "",
    usage.cost_off_peak ? "累计约 ¥" + usage.cost_off_peak.toFixed(2) + (usage.runs > 1 ? "（" + usage.runs + " 次运行）" : "") : "",
    lesson.visuals ? lesson.visuals + " 张关键画面" : "",
  ].filter(Boolean).join(" · ");

  const outline = $("lesson-outline");
  outline.replaceChildren();
  const overview = document.createElement("button");
  overview.type = "button";
  overview.className = "selected";
  overview.textContent = "课程概览";
  overview.addEventListener("click", () => activateOutline(-1, overview));
  outline.append(overview);
  (lesson.chapters_detail || []).forEach((chapter) => {
    const heading = document.createElement("h2");
    heading.textContent = chapter.title;
    outline.append(heading);
    chapter.sections.forEach((sectionIndex) => {
      const section = lesson.sections_detail[sectionIndex];
      if (!section) return;
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = section.title;
      button.dataset.target = "lesson-section-" + sectionIndex;
      button.addEventListener("click", () => activateOutline(sectionIndex, button));
      outline.append(button);
    });
  });
  if ((lesson.homework || []).length || (lesson.practice || []).length || (lesson.quiz || []).length) {
    const heading = document.createElement("h2");
    heading.textContent = "复习";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "课后复习";
    button.dataset.target = "lesson-review";
    button.addEventListener("click", () => {
      markOutline(button);
      if (readingMode === "stream") $("lesson-review")?.scrollIntoView({ behavior: "smooth", block: "start" });
      else selectLessonSection(-1, button);
    });
    outline.append(heading, button);
  }
  renderMindmap(lesson);
  renderNotes(lesson);
  setLessonMode("notes");
}

function markOutline(selectedButton) {
  document.querySelectorAll("#lesson-outline button").forEach((button) => {
    button.classList.toggle("selected", button === selectedButton);
  });
}

function activateOutline(index, selectedButton) {
  markOutline(selectedButton);
  if (readingMode === "stream") {
    const target = index < 0 ? $("lesson-article") : $("lesson-section-" + index);
    target?.scrollIntoView({ behavior: "smooth", block: index < 0 ? "start" : "start" });
    if (index < 0) $("lesson-article").scrollTop = 0;
    requestAnimationFrame(updateReadingProgress);
    setTimeout(updateReadingProgress, 420);
  } else {
    selectLessonSection(index, selectedButton);
  }
}

function noteSummary(text, points = []) {
  const summary = document.createElement("div");
  summary.className = "note-summary";
  const label = document.createElement("strong");
  label.textContent = points.length ? "本课摘要" : "一句话";
  const body = document.createElement("div");
  if (text) {
    const copy = document.createElement("p");
    copy.textContent = text;
    body.append(copy);
  }
  if (points.length) {
    const list = document.createElement("ol");
    points.forEach((p) => {
      const li = document.createElement("li");
      li.textContent = p;
      list.append(li);
    });
    body.append(list);
  }
  summary.append(label, body);
  return summary;
}

// One note item: its text, a timestamp that jumps the video, and any review/evidence warnings.
// Emphasis that comes from the text itself, not from guessing importance:
// a short lead-in before "：" is bold, and the first mention of a course term in a section is marked.
let termPattern = null;
let termsSeen = new Set();
function richText(text) {
  const span = document.createElement("span");
  let rest = text;
  const colon = text.indexOf("：");
  if (colon > 0 && colon <= 14) {
    const lead = document.createElement("strong");
    lead.className = "lead";
    lead.textContent = text.slice(0, colon + 1);
    span.append(lead);
    rest = text.slice(colon + 1);
  }
  if (!termPattern) { span.append(rest); return span; }
  let last = 0;
  for (const match of rest.matchAll(termPattern)) {
    if (termsSeen.has(match[0])) continue;
    termsSeen.add(match[0]);
    span.append(rest.slice(last, match.index));
    const term = document.createElement("b");
    term.className = "term";
    term.textContent = match[0];
    span.append(term);
    last = match.index + match[0].length;
  }
  span.append(rest.slice(last));
  return span;
}

// Review and evidence warnings are collected here and listed once, at the end of the note.
let reviewNotes = [];
let currentSectionTitle = "";

function noteItem(it) {
  const li = document.createElement("li");
  li.append(richText(it.text));
  if (it.at != null) {
    const t = document.createElement("button");
    t.type = "button";
    t.className = "ts";
    t.textContent = formatTime(it.at);
    t.title = "在视频中跳到这里，听老师原话";
    t.disabled = !currentLesson.video_available;
    t.addEventListener("click", () => seekLessonVideo(it.at));
    li.append(t);
  }
  (it.flags || []).forEach((f) => reviewNotes.push({ where: currentSectionTitle, text: it.text, flag: f, at: it.at }));
  return li;
}

function reviewLog() {
  if (!reviewNotes.length) return null;
  const details = document.createElement("details");
  details.className = "review-log";
  details.id = "lesson-checks";
  const summary = document.createElement("summary");
  summary.textContent = "审核记录 · " + reviewNotes.length + " 条需要留意";
  const hint = document.createElement("p");
  hint.className = "review-hint";
  hint.textContent = "AI 复核时觉得这些地方和老师原话对不上，或者是复核时补进来的。拿不准就点时间听一下原话。";
  const list = document.createElement("ol");
  reviewNotes.forEach((r) => {
    const li = document.createElement("li");
    const where = document.createElement("small");
    where.textContent = r.where;
    const text = document.createElement("p");
    text.textContent = r.text;
    const flag = document.createElement("p");
    flag.className = "review-flag";
    flag.textContent = r.flag;
    li.append(where, text, flag);
    if (r.at != null) {
      const t = document.createElement("button");
      t.type = "button";
      t.className = "ts";
      t.textContent = "听原话 " + formatTime(r.at);
      t.disabled = !currentLesson.video_available;
      t.addEventListener("click", () => seekLessonVideo(r.at));
      li.append(t);
    }
    list.append(li);
  });
  details.append(summary, hint, list);
  return details;
}

function startNotes(lesson) {
  reviewNotes = [];
  const terms = lesson.terms || [];
  termPattern = terms.length ? new RegExp(terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "g") : null;
}

function itemBlock(title, items, kind) {
  if (!items || !items.length) return null;
  const block = document.createElement("div");
  block.className = "item-block " + kind;
  if (title) {
    const h = document.createElement("h4");
    h.textContent = title;
    block.append(h);
  }
  const list = document.createElement("ul");
  items.forEach((it) => list.append(noteItem(it)));
  block.append(list);
  return block;
}

function demoBlock(section) {
  const demos = (section.demos || []).filter((d) => d.audio);
  if (!demos.length) return null;
  const block = document.createElement("div");
  block.className = "item-block demos";
  const h = document.createElement("h4");
  h.textContent = "老师示范";
  block.append(h);
  demos.forEach((d) => {
    const row = document.createElement("div");
    row.className = "demo";
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = assetUrl(selectedLesson, d.audio);
    const desc = document.createElement("p");
    desc.textContent = formatTime(d.start) + "  " + d.desc;
    row.append(desc, audio);
    block.append(row);
  });
  return block;
}

function sectionBody(section) {
  termsSeen = new Set();
  currentSectionTitle = section.title;
  const article = currentLesson?.source_type === "article";
  return [
    itemBlock("", section.points, "points"),
    itemBlock(article ? "注意与限制" : "容易出错", section.mistakes, "mistakes"),
    itemBlock(article ? "可以采取的行动" : "练一练", section.exercises, "exercises"),
    demoBlock(section),
  ].filter(Boolean);
}

function reviewBlock(lesson) {
  currentSectionTitle = "课后复习";
  termsSeen = new Set();
  const parts = [
    itemBlock("老师布置的作业", lesson.homework, "homework"),
    itemBlock("课堂练习（可回家重复）", lesson.practice, "exercises"),
  ].filter(Boolean);
  if ((lesson.quiz || []).length) {
    const block = document.createElement("div");
    block.className = "item-block quiz";
    const h = document.createElement("h4");
    h.textContent = "自测";
    block.append(h);
    lesson.quiz.forEach((q) => {
      const d = document.createElement("details");
      const sum = document.createElement("summary");
      sum.textContent = q.q;
      const a = document.createElement("p");
      a.textContent = q.a;
      d.append(sum, a);
      (q.flags || []).forEach((f) => reviewNotes.push({ where: "自测", text: q.q, flag: f, at: null }));
      block.append(d);
    });
    const start = document.createElement("button");
    start.type = "button";
    start.className = "button quiz-start";
    start.textContent = "开始自测，并记录掌握情况";
    start.addEventListener("click", () => window.openStudy(selectedLesson));
    block.append(start);
    parts.push(block);
  }
  if (!parts.length) return null;
  const group = document.createElement("section");
  group.className = "stream-chapter review";
  group.id = "lesson-review";
  const title = document.createElement("h2");
  title.textContent = "课后复习";
  group.append(title, ...parts);
  return group;
}


function lessonFigure(section) {
  if (!section.frame) return null;
  const figure = document.createElement("figure");
  const img = document.createElement("img");
  img.src = assetUrl(selectedLesson, section.frame);
  img.alt = section.figure.caption || section.title;
  const caption = document.createElement("figcaption");
  const captionText = document.createElement("span");
  captionText.textContent = section.figure.caption || "课程关键画面";
  const time = document.createElement("button");
  time.type = "button";
  time.textContent = "在视频中跳到 " + formatTime(section.figure.time);
  time.disabled = !currentLesson.video_available;
  time.addEventListener("click", () => seekLessonVideo(section.figure.time));
  caption.append(captionText, time);
  figure.append(img, caption);
  return figure;
}

function renderNotes(lesson) {
  const article = $("lesson-article");
  article.classList.toggle("stream-reading", readingMode === "stream");
  $("reading-progress").hidden = readingMode !== "stream";
  if (readingMode !== "stream") {
    const overview = $("lesson-outline").querySelector("button");
    selectLessonSection(-1, overview);
    return;
  }
  article.replaceChildren();
  startNotes(lesson);
  const title = document.createElement("h2");
  title.textContent = lesson.title;
  article.append(title);
  if (lesson.source_type === "article") article.append(uncheckedNote());
  article.append(noteSummary(lesson.one_liner, lesson.summary_points || []));
  let number = 0;
  (lesson.chapters_detail || []).forEach((chapter, chapterIndex) => {
    const group = document.createElement("section");
    group.className = "stream-chapter";
    const chapterTitle = document.createElement("h2");
    const eyebrow = document.createElement("small");
    eyebrow.textContent = "第 " + (chapterIndex + 1) + " 部分";
    chapterTitle.append(eyebrow, chapter.title);
    group.append(chapterTitle);
    chapter.sections.forEach((sectionIndex) => {
      const section = lesson.sections_detail[sectionIndex];
      if (!section) return;
      number += 1;
      const block = document.createElement("section");
      block.className = "stream-section";
      block.id = "lesson-section-" + sectionIndex;
      block.append(sectionHeading(section, number), ...sectionBody(section));
      const figure = lessonFigure(section);
      if (figure) block.append(figure);
      group.append(block);
    });
    if (chapterIndex === 0) group.classList.add("first");
    article.append(group);
  });
  const review = reviewBlock(lesson);
  if (review) article.append(review);
  const log = reviewLog();
  if (log) article.append(log);
  markOutline($("lesson-outline").querySelector("button"));
  article.scrollTop = 0;
  requestAnimationFrame(updateReadingProgress);
}

// Article notes come straight from the page text: no quotes, evidence check or review.
function uncheckedNote() {
  const note = document.createElement("p");
  note.className = "unchecked-note";
  note.textContent = "未核对：这份笔记由网页正文直接整理，没有逐条对照原文核对，重要内容请回原网页确认。";
  if (currentLesson?.source_url) {
    const link = document.createElement("a");
    link.href = currentLesson.source_url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "打开原网页";
    note.append(" ", link);
  }
  return note;
}

function sectionHeading(section, number) {
  const head = document.createElement("header");
  head.className = "section-head";
  const badge = document.createElement("span");
  badge.className = "section-no";
  badge.textContent = String(number).padStart(2, "0");
  const title = document.createElement("h3");
  title.textContent = section.title;
  const range = document.createElement("button");
  range.type = "button";
  range.className = "section-range";
  range.textContent = formatTime(section.start) + " – " + formatTime(section.end);
  range.title = "从这一节开头看视频";
  range.disabled = !currentLesson.video_available;
  range.addEventListener("click", () => seekLessonVideo(section.start));
  head.append(badge, title);
  if (currentLesson?.source_type !== "article") head.append(range);
  return head;
}

function selectLessonSection(index, selectedButton) {
  markOutline(selectedButton);
  const article = $("lesson-article");
  article.replaceChildren();
  startNotes(currentLesson);
  const section = index < 0 ? currentLesson.sections_detail[0] : currentLesson.sections_detail[index];
  if (!section) return;

  const title = document.createElement("h2");
  title.textContent = index < 0 ? currentLesson.title : section.title;
  if (index < 0) {
    article.append(title);
    if (currentLesson.source_type === "article") article.append(uncheckedNote());
    article.append(noteSummary(currentLesson.one_liner, currentLesson.summary_points || []));
    const review = reviewBlock(currentLesson);
    if (review) article.append(review);
    const log = reviewLog();
    if (log) article.append(log);
    return;
  }
  article.append(sectionHeading(section, index + 1), ...sectionBody(section));
  const figure = lessonFigure(section);
  if (figure) article.append(figure);
  const log = reviewLog();
  if (log) article.append(log);
}

function renderMindmap(lesson) {
  const root = $("mindmap-view");
  root.replaceChildren();
  const center = document.createElement("h2");
  center.textContent = lesson.title;
  root.append(center);
  const branches = document.createElement("div");
  branches.className = "mindmap-branches";
  (lesson.chapters_detail || []).forEach((chapter) => {
    const branch = document.createElement("section");
    const title = document.createElement("h3");
    title.textContent = chapter.title;
    const list = document.createElement("ul");
    chapter.sections.forEach((index) => {
      const section = lesson.sections_detail[index];
      if (!section) return;
      const item = document.createElement("li");
      item.textContent = section.title;
      list.append(item);
    });
    branch.append(title, list);
    branches.append(branch);
  });
  root.append(branches);
}

function setLessonMode(mode) {
  const notes = mode === "notes";
  const mindmap = mode === "mindmap";
  const video = mode === "video";
  $("notes-layout").hidden = !notes;
  $("mindmap-view").hidden = !mindmap;
  $("video-view").hidden = !video;
  $("mode-notes").classList.toggle("selected", notes);
  $("mode-notes").setAttribute("aria-selected", String(notes));
  $("mode-mindmap").classList.toggle("selected", mindmap);
  $("mode-mindmap").setAttribute("aria-selected", String(mindmap));
  $("mode-video").classList.toggle("selected", video);
  $("mode-video").setAttribute("aria-selected", String(video));
}
$("mode-notes").addEventListener("click", () => setLessonMode("notes"));
$("mode-mindmap").addEventListener("click", () => setLessonMode("mindmap"));
$("mode-video").addEventListener("click", () => setLessonMode("video"));

function seekLessonVideo(seconds) {
  const video = $("lesson-video");
  setLessonMode("video");
  const seek = () => {
    video.currentTime = Math.max(0, Number(seconds) || 0);
    video.play().catch(() => {});
  };
  if (video.readyState >= 1) seek();
  else video.addEventListener("loadedmetadata", seek, { once: true });
}

async function openPictureInPicture() {
  const video = $("lesson-video");
  $("lesson-video-message").textContent = "";
  try {
    if (desktop?.open_video) {
      const opened = await desktop.open_video(selectedLesson, video.currentTime || 0);
      if (!opened) throw new Error("没有找到原视频");
      return;
    }
    if (document.pictureInPictureEnabled && video.requestPictureInPicture) {
      video.play().catch(() => {});
      await video.requestPictureInPicture();
      return;
    }
    window.open("/player.html?lesson=" + selectedLesson + "&t=" + (video.currentTime || 0),
      "keke-video", "width=560,height=360");
  } catch (error) {
    $("lesson-video-message").textContent = "暂时无法打开小窗：" + error.message;
  }
}

$("lesson-pip").addEventListener("click", openPictureInPicture);
$("lesson-reveal").addEventListener("click", () => desktop?.reveal_lesson(selectedLesson));

document.addEventListener("keydown", (event) => {
  if (!(isMac ? event.metaKey : event.ctrlKey)) return;
  if (event.key.toLowerCase() === "n") {
    event.preventDefault();
    show("new");
  } else if (event.key === ",") {
    event.preventDefault();
    show("new");
    $("advanced").open = true;
  }
});

loadConfig();
loadLessons();
renderVideo();
refreshStatus().then(() => {
  if (["running", "stopping"].includes(lastState.status)) show("run");
});
setInterval(refreshStatus, 1000);

function enableDesktop() {
  if (desktop || !window.pywebview?.api) return;
  desktop = window.pywebview.api;
  document.body.classList.add("desktop");
  const pick = (button, field, fn, after) => $(button).addEventListener("click", async () => {
    const path = await desktop[fn]();
    if (path) {
      $(field).value = path;
      after?.();
    }
  });
  pick("pick-video", "video", "pick_video", renderVideo);
  pick("change-video", "video", "pick_video", renderVideo);
  pick("pick-out", "out", "pick_folder");
  pick("pick-cues", "cue-library", "pick_json");
  $("add-lesson").addEventListener("click", async () => {
    const added = await desktop.add_lesson();
    if (added?.error) {
      $("form-message").textContent = added.error;
      return;
    }
    if (added) {
      await loadLessons();
      await openLessonView(0);
    }
  });
}
window.addEventListener("pywebviewready", enableDesktop);
enableDesktop();

// 严格审核 only means something when 审核笔记 is on; remember the choice between launches.
(() => {
  const review = $("review"), strict = $("strict-review");
  strict.checked = localStorage.getItem("keke-strict-review") === "1";
  const sync = () => { strict.disabled = !review.checked; strict.parentElement.classList.toggle("disabled", !review.checked); };
  strict.addEventListener("change", () => localStorage.setItem("keke-strict-review", strict.checked ? "1" : "0"));
  review.addEventListener("change", sync);
  sync();
})();

// 复习题: on/off and how many, remembered between launches.
(() => {
  const on = $("quiz-on"), count = $("quiz-count");
  const saved = localStorage.getItem("keke-quiz");
  if (saved !== null) {
    on.checked = saved !== "0";
    if (saved !== "0" && [...count.options].some((o) => o.value === saved)) count.value = saved;
  }
  const save = () => localStorage.setItem("keke-quiz", on.checked ? count.value : "0");
  on.addEventListener("change", save);
  count.addEventListener("change", () => { on.checked = true; save(); });
})();

// ---- Outline follows the reading position (continuous reading mode) ----
let spyLock = 0;  // after a click, let the smooth scroll finish before following again
function updateReadingProgress() {
  const article = $("lesson-article");
  const remaining = article.scrollHeight - article.clientHeight;
  const value = remaining > 0 ? Math.min(100, Math.max(0, article.scrollTop / remaining * 100)) : 0;
  $("reading-progress-bar").style.width = value.toFixed(2) + "%";
  $("reading-progress").setAttribute("aria-valuenow", String(Math.round(value)));
}

function followOutline() {
  if (readingMode !== "stream" || Date.now() < spyLock) return;
  const article = $("lesson-article");
  const buttons = [...document.querySelectorAll("#lesson-outline button[data-target]")];
  const line = article.getBoundingClientRect().top + article.clientHeight * 0.25;
  let current = document.querySelector("#lesson-outline button");  // 课程概览
  for (const button of buttons) {
    const target = document.getElementById(button.dataset.target);
    if (target && target.getBoundingClientRect().top <= line) current = button;
  }
  if (article.scrollTop + article.clientHeight >= article.scrollHeight - 4 && buttons.length) {
    current = buttons[buttons.length - 1];
  }
  if (current && !current.classList.contains("selected")) {
    markOutline(current);
    const outline = $("lesson-outline");
    const top = current.getBoundingClientRect().top - outline.getBoundingClientRect().top + outline.scrollTop;
    if (top < outline.scrollTop + 60 || top > outline.scrollTop + outline.clientHeight * 0.7) {
      outline.scrollTo({ top: top - outline.clientHeight / 3, behavior: "smooth" });
    }
  }
}
let spyFrame = 0;
$("lesson-article").addEventListener("scroll", () => {
  cancelAnimationFrame(spyFrame);
  spyFrame = requestAnimationFrame(() => {
    updateReadingProgress();
    followOutline();
  });
}, { passive: true });
// WKWebView can route scrollIntoView through a nested scroller without dispatching the
// non-bubbling event on the element listener above. Capture scroll events as a fallback.
document.addEventListener("scroll", (event) => {
  if (event.target !== $("lesson-article")) return;
  cancelAnimationFrame(spyFrame);
  spyFrame = requestAnimationFrame(() => {
    updateReadingProgress();
    followOutline();
  });
}, { passive: true, capture: true });
$("lesson-outline").addEventListener("click", () => { spyLock = Date.now() + 900; });

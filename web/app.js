const $ = (id) => document.getElementById(id);

const statusLabels = {
  idle: "空闲", running: "运行中", stopping: "正在停止",
  stopped: "已停止", completed: "已完成", failed: "失败",
};
const headings = { idle: "还没开始", completed: "全部完成", failed: "没能完成", stopped: "已停止" };

let view = "new";          // new | run | lesson
let lessons = [];
let selectedLesson = -1;
let lastState = { status: "idle" };
let desktop = null;

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `请求失败：${response.status}`);
  return data;
}

const number = (v) => new Intl.NumberFormat("zh-CN").format(v || 0);
const fileName = (p) => p.split("/").filter(Boolean).pop() || p;
const dirName = (p) => p.split("/").slice(0, -1).join("/") || "/";

function setTone(element, base, label, tone) {
  element.textContent = label;
  element.className = `${base} ${tone}`.trim();
}

// ---- Views ----
function setTitle(text) {
  $("view-title").textContent = text;
  document.title = text ? `${text} · 课程笔记` : "课程笔记";
  desktop?.set_title(text === "新笔记" ? "课程笔记" : text);
}

function show(next) {
  view = next;
  for (const name of ["new", "run", "lesson"]) $(`view-${name}`).hidden = name !== next;
  $("nav-new").classList.toggle("selected", next !== "lesson");
  document.querySelectorAll("#lessons button").forEach((b, i) =>
    b.classList.toggle("selected", next === "lesson" && i === selectedLesson));
  setTitle(next === "lesson" ? (lessons[selectedLesson]?.title || "")
    : next === "run" ? (lastState.status === "completed" ? "笔记已生成" : "正在生成笔记")
    : "新笔记");
}

$("nav-new").addEventListener("click", () => {
  const busy = ["running", "stopping"].includes(lastState.status);
  show(busy ? "run" : "new");
});

// ---- Video choice ----
window.setVideo = (path) => {
  $("video").value = path || "";
  renderVideo();
  if (path) show("new");
};

function renderVideo() {
  const path = $("video").value.trim();
  $("dropzone").classList.toggle("chosen", Boolean(path));
  $("drop-empty").hidden = Boolean(path);
  $("drop-chosen").hidden = !path;
  $("video-name").textContent = path ? fileName(path) : "";
  $("video-dir").textContent = path ? dirName(path) : "";
}
$("video").addEventListener("input", renderVideo);

const zone = $("dropzone");
["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, (e) => {
  e.preventDefault();
  zone.classList.add("over");
}));
["dragleave", "drop"].forEach((t) => zone.addEventListener(t, (e) => {
  e.preventDefault();
  zone.classList.remove("over");
}));
// The full path of a dropped file is only visible to the desktop app (app.py fills it in);
// in a plain browser, say so instead of failing silently.
zone.addEventListener("drop", () => {
  if (!desktop) $("form-message").textContent = "浏览器里拿不到文件的完整路径，请把路径粘贴到下面。";
});
document.addEventListener("dragover", (e) => e.preventDefault());
document.addEventListener("drop", (e) => e.preventDefault());

// ---- Config / API key ----
async function loadConfig() {
  try {
    const config = await request("/api/config");
    setTone($("api-status"), "api-status",
      config.api_key_configured ? "DeepSeek 已连接" : "还没填 API Key", config.api_key_configured ? "good" : "bad");
    if (!config.api_key_configured) document.querySelector(".advanced").open = true;
    if (!config.ffmpeg_available) {
      $("form-message").textContent = "这台 Mac 上没找到 FFmpeg，先在终端运行 brew install ffmpeg。";
    }
  } catch (error) {
    setTone($("api-status"), "api-status", "连接不上本机服务", "bad");
  }
}

$("save-key").addEventListener("click", async () => {
  const key = $("api-key").value.trim();
  $("form-message").textContent = "";
  try {
    await request("/api/key", { method: "POST", body: JSON.stringify({ key }) });
    $("api-key").value = "";
    setTone($("api-status"), "api-status", "DeepSeek 已连接", "good");
  } catch (error) {
    $("form-message").textContent = error.message;
  }
});

// ---- Run ----
function payloadFromForm() {
  return {
    video: $("video").value.trim(),
    out: $("out").value,
    format: document.querySelector('input[name="format"]:checked').value,
    model: $("model").value,
    backend: $("backend").value,
    lang: $("lang").value,
    no_vision: !$("vision").checked,
    no_scenes: !$("scenes").checked,
    no_review: !$("review").checked,
    no_proofread: !$("proofread").checked,
    mindmap: $("mindmap").checked,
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
  if (!$("video").value.trim()) {
    $("form-message").textContent = "先选一个课程视频。";
    return;
  }
  try {
    await request("/api/run", { method: "POST", body: JSON.stringify(payloadFromForm()) });
    show("run");
    await refreshStatus();
  } catch (error) {
    $("form-message").textContent = error.message;
  }
});

$("stop-button").addEventListener("click", async () => {
  try { await request("/api/stop", { method: "POST", body: "{}" }); }
  catch (error) { $("logs").textContent += `\n${error.message}`; }
});

// ---- Progress ----
const stepItems = [...document.querySelectorAll("#steps li")];

function renderSteps(state) {
  const share = 100 / (state.steps || stepItems.length);
  const finished = state.status === "completed";
  stepItems.forEach((li, i) => {
    const n = i + 1;
    const current = !finished && n === state.step;
    li.classList.toggle("done", finished || n < state.step);
    li.classList.toggle("current", current);
    li.classList.toggle("failed", current && state.status === "failed");
    let bar = li.querySelector(".step-bar");
    if (current && state.status === "running") {
      if (!bar) {
        bar = document.createElement("span");
        bar.className = "step-bar";
        bar.innerHTML = "<i></i>";
        li.append(bar);
      }
      const within = ((state.progress || 0) - (n - 1) * share) / share * 100;
      bar.firstChild.style.width = `${Math.max(4, Math.min(within, 100))}%`;
    } else if (bar) {
      bar.remove();
    }
  });
}

function lessonMeta(l) {
  const parts = [];
  if (l.chapters) parts.push(`${l.chapters} 章`);
  if (l.sections) parts.push(`${l.sections} 节`);
  parts.push(l.updated);
  return parts.join("，");
}

async function refreshStatus() {
  let state;
  try {
    state = await request("/api/status");
  } catch (error) {
    setTone($("job-status"), "state", "连接中断", "bad");
    return;
  }
  const was = lastState.status;
  lastState = state;
  const running = ["running", "stopping"].includes(state.status);
  $("nav-running").hidden = !running;
  $("run-button").disabled = running;
  $("stop-button").disabled = !running;
  $("stop-button").hidden = !running;

  $("stage").textContent = running ? (state.stage || "正在启动") : (headings[state.status] || state.stage);
  $("progress-text").textContent = state.status === "idle" ? "" : `${Math.round(state.progress || 0)}%`;
  $("output-path").textContent = state.out || "";
  $("output-path").title = state.out || "";
  const tone = state.status === "completed" ? "good" : state.status === "failed" ? "bad" : running ? "running" : "neutral";
  setTone($("job-status"), "state", statusLabels[state.status] || state.status, tone);
  renderSteps(state);

  const logs = $("logs");
  const atBottom = logs.scrollHeight - logs.scrollTop - logs.clientHeight < 40;
  logs.textContent = state.logs.length ? state.logs.join("\n") : "还没有日志。";
  if (atBottom) logs.scrollTop = logs.scrollHeight;
  if (state.status === "failed") logs.parentElement.open = true;

  const totals = state.usage?.latest?.totals || {};
  const cost = totals.estimated_cost_cny || {};
  $("cost-range").textContent = `¥${(cost.off_peak || 0).toFixed(2)}`;
  $("cost-detail").textContent = totals.api_calls
    ? `（闲时价，白天高峰约 ¥${(cost.peak || 0).toFixed(2)}；调用 ${number(totals.api_calls)} 次）` : "";

  // Finished: show the lesson card on top and add it to the sidebar.
  const done = state.status === "completed" && state.result_url;
  $("result").hidden = !done;
  $("result-link").classList.toggle("disabled", !done);
  $("result-link").href = state.result_url || "#";
  $("reveal-link").classList.toggle("disabled", !state.out);
  if (done && was !== "completed") await loadLessons();
  if (done) {
    const l = lessons.find((x) => x.out === state.out);
    $("result-title").textContent = l?.title || "笔记";
    $("result-line").textContent = l?.one_liner || "";
    $("result-meta").textContent = l ? lessonMeta(l) : "";
  }
  if (view === "run") {
    const t = done ? "笔记已生成" : running ? "正在生成笔记" : "上一次任务";
    if ($("view-title").textContent !== t) setTitle(t);
  }
}

// ---- Lessons (sidebar) ----
async function loadLessons() {
  try {
    lessons = (await request("/api/lessons")).lessons;
  } catch (error) {
    lessons = [];
  }
  const list = $("lessons");
  list.replaceChildren(...lessons.map((l, i) => {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button";
    b.innerHTML = `<span class="t"></span><span class="d"></span>`;
    b.querySelector(".t").textContent = l.title;
    b.querySelector(".d").textContent = l.updated.slice(5);
    b.title = l.out;
    b.addEventListener("click", () => openLessonView(i));
    li.append(b);
    return li;
  }));
  $("lessons-empty").hidden = lessons.length > 0;
  if (view === "lesson") show("lesson");
}

function openLessonView(i) {
  selectedLesson = i;
  const l = lessons[i];
  if (!l) return;
  $("lesson-title").textContent = l.title;
  $("lesson-line").textContent = l.one_liner || "";
  $("lesson-meta").textContent = lessonMeta(l);
  $("lesson-path").textContent = l.out;
  const html = l.formats.includes("html");
  $("lesson-html").hidden = !html;
  $("lesson-html").href = `/lesson/${i}/notes.html`;
  $("lesson-md").hidden = !l.formats.includes("md") || !desktop;
  $("lesson-md").classList.toggle("default", !html);
  $("lesson-md").classList.toggle("large", !html);
  show("lesson");
}

$("lesson-md").addEventListener("click", () => desktop?.open_lesson(selectedLesson, "md"));
$("lesson-reveal").addEventListener("click", () => desktop?.reveal_lesson(selectedLesson));
$("lesson-html").addEventListener("click", (event) => {
  if (!desktop) return;           // browser: the link opens a new tab
  event.preventDefault();
  desktop.open_lesson(selectedLesson, "html");
});

// ---- Start ----
loadConfig();
loadLessons();
renderVideo();
refreshStatus().then(() => {
  if (["running", "stopping"].includes(lastState.status)) show("run");
});
setInterval(refreshStatus, 1000);

// ---- Native desktop window (app.py, pywebview) ----
function enableDesktop() {
  if (desktop || !window.pywebview?.api) return;
  desktop = window.pywebview.api;
  document.body.classList.add("desktop");
  const pick = (button, field, fn, after) => $(button).addEventListener("click", async () => {
    const path = await desktop[fn]();
    if (path) { $(field).value = path; after?.(); }
  });
  pick("pick-video", "video", "pick_video", renderVideo);
  pick("change-video", "video", "pick_video", renderVideo);
  pick("pick-out", "out", "pick_folder");
  pick("pick-cues", "cue-library", "pick_json");
  $("result-link").addEventListener("click", (event) => {
    event.preventDefault();
    desktop.open_result();
  });
  $("reveal-link").addEventListener("click", (event) => {
    event.preventDefault();
    desktop.reveal_output();
  });
  $("add-lesson").addEventListener("click", async () => {
    const added = await desktop.add_lesson();
    if (added?.error) { $("lesson-path").textContent = added.error; return; }
    if (added) { await loadLessons(); openLessonView(0); }
  });
  if (selectedLesson >= 0) openLessonView(selectedLesson);
}
window.addEventListener("pywebviewready", enableDesktop);
enableDesktop();

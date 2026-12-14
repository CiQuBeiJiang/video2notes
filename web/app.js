const $ = (id) => document.getElementById(id);
const APP_NAME = "课刻";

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
const fileName = (path) => path.split("/").filter(Boolean).pop() || path;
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
  for (const name of ["new", "run", "lesson"]) $("view-" + name).hidden = name !== next;
  $("nav-new").classList.toggle("selected", next !== "lesson");
  document.querySelectorAll("#lessons button").forEach((button, index) => {
    button.classList.toggle("selected", next === "lesson" && index === selectedLesson);
  });
  setTitle(next === "lesson" ? (lessons[selectedLesson]?.title || "课程笔记")
    : next === "run" ? "正在生成笔记" : "新笔记");
}

$("nav-new").addEventListener("click", () => {
  show(["running", "stopping"].includes(lastState.status) ? "run" : "new");
});

// ---- Video choice and real local preview ----
window.setVideo = (path) => {
  $("video").value = path || "";
  renderVideo();
  if (path) show("new");
};

async function renderVideo() {
  const path = $("video").value.trim();
  const chosen = Boolean(path);
  const version = ++previewVersion;
  $("dropzone").classList.toggle("chosen", chosen);
  $("drop-empty").hidden = chosen;
  $("drop-chosen").hidden = !chosen;
  $("selected-meta").hidden = !chosen;
  $("video").classList.toggle("has-value", chosen);
  if (!chosen) {
    $("video-preview").removeAttribute("src");
    $("run-preview").removeAttribute("src");
    $("video-duration").textContent = "";
    $("video-duration-player").textContent = "--:--";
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
    setTone($("api-status"), "api-status",
      config.api_key_configured ? "DeepSeek 已连接" : "还没填 API Key",
      config.api_key_configured ? "good" : "bad");
    if (!config.api_key_configured) $("advanced").open = true;
    if (!config.ffmpeg_available) {
      $("form-message").textContent = "这台 Mac 上没找到 FFmpeg，请先安装后再处理视频。";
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
    strict_review: $("review").checked && $("strict-review").checked,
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
    $("run-filename").textContent = fileName($("video").value);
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

function renderPhases(state) {
  const active = state.status === "completed" ? 4 : phaseIndex(state.step || 1);
  [...$("phases").children].forEach((item, index) => {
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
}

function lessonMeta(lesson) {
  const parts = [];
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
    video.src = "/api/lesson/" + selectedLesson + "/video";
    if (lesson.thumbnail) video.poster = assetUrl(selectedLesson, lesson.thumbnail);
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
    const list = document.createElement("ul");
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
function noteItem(it) {
  const li = document.createElement("li");
  const text = document.createElement("span");
  text.textContent = it.text;
  li.append(text);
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
  (it.flags || []).forEach((f) => {
    const flag = document.createElement("p");
    flag.className = "flag";
    flag.textContent = f;
    li.append(flag);
  });
  if ((it.flags || []).length) li.classList.add("flagged");
  return li;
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
  return [
    itemBlock("", section.points, "points"),
    itemBlock("容易出错", section.mistakes, "mistakes"),
    itemBlock("练习", section.exercises, "exercises"),
    demoBlock(section),
  ].filter(Boolean);
}

function reviewBlock(lesson) {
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
      (q.flags || []).forEach((f) => {
        const flag = document.createElement("p");
        flag.className = "flag";
        flag.textContent = f;
        d.append(flag);
      });
      block.append(d);
    });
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
  if (readingMode !== "stream") {
    const overview = $("lesson-outline").querySelector("button");
    selectLessonSection(-1, overview);
    return;
  }
  article.replaceChildren();
  const title = document.createElement("h2");
  title.textContent = lesson.title;
  article.append(title, noteSummary(lesson.one_liner, lesson.summary_points || []));
  (lesson.chapters_detail || []).forEach((chapter, chapterIndex) => {
    const group = document.createElement("section");
    group.className = "stream-chapter";
    const chapterTitle = document.createElement("h2");
    chapterTitle.textContent = chapter.title;
    group.append(chapterTitle);
    chapter.sections.forEach((sectionIndex) => {
      const section = lesson.sections_detail[sectionIndex];
      if (!section) return;
      const block = document.createElement("section");
      block.className = "stream-section";
      block.id = "lesson-section-" + sectionIndex;
      const sectionTitle = document.createElement("h3");
      sectionTitle.textContent = section.title;
      const range = document.createElement("p");
      range.className = "section-range";
      range.textContent = formatTime(section.start) + " – " + formatTime(section.end);
      block.append(sectionTitle, range, ...sectionBody(section));
      const figure = lessonFigure(section);
      if (figure) block.append(figure);
      group.append(block);
    });
    if (chapterIndex === 0) group.classList.add("first");
    article.append(group);
  });
  const review = reviewBlock(lesson);
  if (review) article.append(review);
  markOutline($("lesson-outline").querySelector("button"));
  article.scrollTop = 0;
}

function selectLessonSection(index, selectedButton) {
  markOutline(selectedButton);
  const article = $("lesson-article");
  article.replaceChildren();
  const section = index < 0 ? currentLesson.sections_detail[0] : currentLesson.sections_detail[index];
  if (!section) return;

  const title = document.createElement("h2");
  title.textContent = index < 0 ? currentLesson.title : section.title;
  if (index < 0) {
    article.append(title, noteSummary(currentLesson.one_liner, currentLesson.summary_points || []));
    const review = reviewBlock(currentLesson);
    if (review) article.append(review);
    return;
  }
  article.append(title, ...sectionBody(section));
  const figure = lessonFigure(section);
  if (figure) article.append(figure);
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
  if (!event.metaKey) return;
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

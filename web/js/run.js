// Starting and stopping a job, and the four-stage progress view.

function payloadFromForm() {
  return {
    source_url: $("source-url").value.trim(),
    title: sourceInfo?.title || "",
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

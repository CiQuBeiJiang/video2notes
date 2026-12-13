const $ = (id) => document.getElementById(id);

const statusLabels = {
  idle: "空闲",
  running: "运行中",
  stopping: "正在停止",
  stopped: "已停止",
  completed: "已完成",
  failed: "失败",
};

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `请求失败：${response.status}`);
  return data;
}

function number(value) {
  return new Intl.NumberFormat("zh-CN").format(value || 0);
}

function setChip(element, label, tone) {
  element.textContent = label;
  element.className = `${element.dataset.base || ""} ${tone}`.trim();
}
$("api-status").dataset.base = "api-status";
$("job-status").dataset.base = "state";

async function loadConfig() {
  try {
    const config = await request("/api/config");
    setChip($("api-status"), config.api_key_configured ? "DeepSeek 已连接" : "还没填 API Key，在「更多设置」里填",
      config.api_key_configured ? "good" : "bad");
    if (!config.api_key_configured) $("run-form").querySelector(".advanced").open = true;
    $("cue-library").placeholder = config.default_cue_library;
    if (!config.ffmpeg_available) {
      $("form-message").textContent = "这台电脑上没找到 FFmpeg，先在终端运行 brew install ffmpeg。";
    }
  } catch (error) {
    setChip($("api-status"), "配置检查失败", "bad");
  }
}

function payloadFromForm() {
  return {
    video: $("video").value,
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
  try {
    await request("/api/run", { method: "POST", body: JSON.stringify(payloadFromForm()) });
    await refreshStatus();
  } catch (error) {
    $("form-message").textContent = error.message;
  }
});

$("stop-button").addEventListener("click", async () => {
  try { await request("/api/stop", { method: "POST", body: "{}" }); }
  catch (error) { $("form-message").textContent = error.message; }
});

$("save-key").addEventListener("click", async () => {
  const key = $("api-key").value.trim();
  $("form-message").textContent = "";
  try {
    await request("/api/key", { method: "POST", body: JSON.stringify({ key }) });
    $("api-key").value = "";
    setChip($("api-status"), "DeepSeek 已连接", "good");
  } catch (error) {
    $("form-message").textContent = error.message;
  }
});

const stepItems = [...document.querySelectorAll("#steps li")];

function renderSteps(state) {
  const share = 100 / (state.steps || stepItems.length);
  const finished = state.status === "completed";
  stepItems.forEach((li, i) => {
    const n = i + 1;
    const done = finished || n < state.step;
    const current = !finished && n === state.step;
    li.classList.toggle("done", done);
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

const headings = {
  idle: "还没开始",
  completed: "笔记已生成",
  failed: "没能完成",
  stopped: "已停止",
};

async function refreshStatus() {
  try {
    const state = await request("/api/status");
    const running = ["running", "stopping"].includes(state.status);
    $("run-button").disabled = running;
    $("stop-button").disabled = !running;
    $("stage").textContent = running ? (state.stage || "正在启动") : (headings[state.status] || state.stage);
    $("progress-text").textContent = state.status === "idle" ? "" : `${Math.round(state.progress || 0)}%`;
    $("output-path").textContent = state.out || "";
    $("output-path").title = state.out || "";
    const tone = state.status === "completed" ? "good"
      : state.status === "failed" ? "bad"
      : running ? "running" : "neutral";
    setChip($("job-status"), statusLabels[state.status] || state.status, tone);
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
      ? `闲时价；白天高峰约 ¥${(cost.peak || 0).toFixed(2)}。调用 ${number(totals.api_calls)} 次，`
        + `${number((totals.prompt_tokens || 0) + (totals.completion_tokens || 0))} token`
      : "";

    const link = $("result-link");
    $("result").hidden = !state.result_url;
    link.classList.toggle("disabled", !state.result_url);
    link.href = state.result_url || "#";
    $("reveal-link").classList.toggle("disabled", !state.out);
  } catch (error) {
    setChip($("job-status"), "连接中断", "bad");
  }
}

loadConfig();
refreshStatus();
setInterval(refreshStatus, 1000);

// ---- Native desktop window (app.py, pywebview) ----
let desktop = null;
function enableDesktop() {
  if (desktop || !window.pywebview?.api) return;
  desktop = window.pywebview.api;
  document.body.classList.add("desktop");
  const pick = (button, field, fn) => $(button).addEventListener("click", async () => {
    const path = await desktop[fn]();
    if (path) $(field).value = path;
  });
  pick("pick-video", "video", "pick_video");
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
}
window.addEventListener("pywebviewready", enableDesktop);
enableDesktop();

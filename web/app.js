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
  element.className = `status-chip ${tone}`;
}

async function loadConfig() {
  try {
    const config = await request("/api/config");
    setChip($("api-status"), config.api_key_configured ? "API 已配置" : "需要 API Key",
      config.api_key_configured ? "good" : "bad");
    $("cue-library").placeholder = config.default_cue_library;
    if (!config.ffmpeg_available) {
      $("form-message").textContent = "未检测到 FFmpeg，请先安装。";
    }
  } catch (error) {
    setChip($("api-status"), "配置检查失败", "bad");
  }
}

function payloadFromForm() {
  return {
    video: $("video").value,
    out: $("out").value,
    format: $("format").value,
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
    setChip($("api-status"), "API 已配置", "good");
  } catch (error) {
    $("form-message").textContent = error.message;
  }
});

async function refreshStatus() {
  try {
    const state = await request("/api/status");
    const running = ["running", "stopping"].includes(state.status);
    $("run-button").disabled = running;
    $("stop-button").disabled = !running;
    $("stage").textContent = state.stage || "等待开始";
    $("progress-bar").style.width = `${state.progress || 0}%`;
    $("progress-text").textContent = `${Math.round(state.progress || 0)}%`;
    $("output-path").textContent = state.out || "尚未选择输出目录";
    const tone = state.status === "completed" ? "good"
      : state.status === "failed" ? "bad"
      : running ? "running" : "neutral";
    setChip($("job-status"), statusLabels[state.status] || state.status, tone);
    $("logs").textContent = state.logs.length ? state.logs.join("\n") : "等待任务开始…";
    $("logs").scrollTop = $("logs").scrollHeight;

    const totals = state.usage?.latest?.totals || {};
    $("input-tokens").textContent = number(totals.prompt_tokens);
    $("output-tokens").textContent = number(totals.completion_tokens);
    $("api-calls").textContent = number(totals.api_calls);
    $("image-inputs").textContent = number(totals.image_inputs);
    const cost = totals.estimated_cost_cny || {};
    $("cost-range").textContent = `¥${(cost.off_peak || 0).toFixed(4)}–¥${(cost.peak || 0).toFixed(4)}`;

    const link = $("result-link");
    if (state.result_url) {
      link.href = state.result_url;
      link.classList.remove("disabled");
    } else {
      link.href = "#";
      link.classList.add("disabled");
    }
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

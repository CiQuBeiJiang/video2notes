// Config check, settings sheet and the API key manager behind the footer button.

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

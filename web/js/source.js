// Choosing what to make notes from: a local video (drag, pick, path) or a public URL.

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
    updateEstimate(info.kind === "video" ? info.duration_seconds : 0);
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
    updateEstimate(0);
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
    updateEstimate(meta.duration_seconds);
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

// Lesson list and opening a lesson.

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

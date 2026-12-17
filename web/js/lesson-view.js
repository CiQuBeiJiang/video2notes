// Mind map, notes/video modes, picture-in-picture and keyboard shortcuts.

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

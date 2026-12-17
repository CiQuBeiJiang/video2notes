// Managing lessons (rename, remove), output settings, cost estimate, closing during a job, first-run guide.

// ---- Right-click a lesson: rename, show in Finder, remove ----
let menuLesson = -1;

function closeLessonMenu() {
  $("lesson-menu").hidden = true;
  menuLesson = -1;
}

function openLessonMenu(index, x, y) {
  menuLesson = index;
  const menu = $("lesson-menu");
  menu.hidden = false;
  const box = menu.getBoundingClientRect();
  menu.style.left = Math.min(x, window.innerWidth - box.width - 8) + "px";
  menu.style.top = Math.min(y, window.innerHeight - box.height - 8) + "px";
}

$("lessons").addEventListener("contextmenu", (event) => {
  const item = event.target.closest("li");
  if (!item) return;
  event.preventDefault();
  openLessonMenu([...$("lessons").children].indexOf(item), event.clientX, event.clientY);
});
document.addEventListener("click", (event) => {
  if (!event.target.closest("#lesson-menu")) closeLessonMenu();
});
document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeLessonMenu(); });
window.addEventListener("blur", closeLessonMenu);

$("lesson-menu").addEventListener("click", async (event) => {
  const action = event.target.closest("button")?.dataset.action;
  const index = menuLesson;
  closeLessonMenu();
  if (!action || !lessons[index]) return;
  if (action === "rename") startRename(index);
  else if (action === "reveal") desktop?.reveal_lesson(index);
  else if (action === "forget" || action === "trash") removeLesson(index, action === "trash");
});

// Rename in place, like a folder in Finder: Enter saves, Escape cancels.
function startRename(index) {
  const item = $("lessons").children[index];
  const title = item?.querySelector("strong");
  if (!title) return;
  const input = document.createElement("input");
  input.className = "rename-field";
  input.value = lessons[index].title;
  input.setAttribute("aria-label", "新的课程名");
  title.replaceWith(input);
  input.focus();
  input.select();
  let done = false;
  const finish = async (save) => {
    if (done) return;
    done = true;
    const value = input.value.trim();
    if (save && value && value !== lessons[index].title) {
      try {
        await request("/api/lessons/rename", { method: "POST", body: JSON.stringify({ index, title: value }) });
      } catch (error) {
        alert(error.message);
      }
    }
    const wasOpen = view === "lesson" && selectedLesson === index;
    await loadLessons();
    if (wasOpen) openLessonView(index);
  };
  input.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Enter") finish(true);
    else if (event.key === "Escape") finish(false);
  });
  input.addEventListener("click", (event) => event.stopPropagation());
  input.addEventListener("blur", () => finish(true));
}

async function removeLesson(index, toTrash) {
  const name = lessons[index].title;
  const question = toTrash
    ? `把「${name}」的笔记文件夹移到${binName()}？\n复习记录会一起删掉，需要的话可以从${binName()}里放回来。`
    : `从列表中移除「${name}」？\n笔记文件夹还在原地，之后可以用「添加已有笔记」加回来。`;
  if (!confirm(question)) return;
  try {
    await request("/api/lessons/remove", { method: "POST", body: JSON.stringify({ index, trash: toTrash }) });
  } catch (error) {
    alert(error.message);
    return;
  }
  if (selectedLesson === index) goHome();
  await loadLessons();
}

// The lesson title in the reading view can be renamed with a double click too.
$("lesson-title").addEventListener("dblclick", () => {
  if (selectedLesson < 0) return;
  if (document.body.classList.contains("sidebar-hidden")) setSidebar(false);
  startRename(selectedLesson);
});
$("lesson-title").title = "双击改名";

const binName = () => (isMac ? "废纸篓" : "回收站");
if (!isMac) {
  document.querySelector('#lesson-menu [data-action="reveal"]').textContent =
    /Win/.test(navigator.platform) ? "在资源管理器中显示" : "打开所在文件夹";
  document.querySelector('#lesson-menu [data-action="trash"]').textContent = "移到回收站";
}

// ---- Output settings: library folder, file format, mind map; remembered between launches ----
document.querySelectorAll(".close-sheet").forEach((button) => button.addEventListener("click", () => {
  button.closest("details").open = false;
}));
// Only one settings sheet open at a time.
document.querySelectorAll(".command-bar details").forEach((sheet) => sheet.addEventListener("toggle", () => {
  if (!sheet.open) return;
  document.querySelectorAll(".command-bar details").forEach((other) => { if (other !== sheet) other.open = false; });
}));

(() => {
  const format = localStorage.getItem("keke-format");
  const radio = format && document.querySelector(`input[name="format"][value="${format}"]`);
  if (radio) radio.checked = true;
  document.querySelectorAll('input[name="format"]').forEach((r) => r.addEventListener("change", () => {
    localStorage.setItem("keke-format", r.value);
  }));
  $("mindmap").checked = localStorage.getItem("keke-mindmap") === "1";
  $("mindmap").addEventListener("change", () => localStorage.setItem("keke-mindmap", $("mindmap").checked ? "1" : "0"));
})();

async function loadLibrary() {
  try {
    const settings = await request("/api/settings");
    $("library-path").value = settings.library;
    $("onboard-library").textContent = settings.library;
  } catch { /* the field just stays empty */ }
}

async function saveLibrary(path) {
  try {
    const result = await request("/api/settings", { method: "POST", body: JSON.stringify({ library: path }) });
    $("library-path").value = result.library;
    $("onboard-library").textContent = result.library;
  } catch (error) {
    $("form-message").textContent = error.message;
    loadLibrary();
  }
}

$("library-path").addEventListener("change", () => saveLibrary($("library-path").value.trim()));
$("pick-library").addEventListener("click", async () => {
  const path = await desktop?.pick_library();
  if (path) saveLibrary(path);
});
loadLibrary();

// ---- Cost estimate before starting ----
let estimateSeconds = 0;

async function updateEstimate(seconds = estimateSeconds) {
  estimateSeconds = seconds || 0;
  const label = $("cost-estimate");
  const article = sourceInfo && sourceInfo.kind !== "video";
  if (!estimateSeconds || article) {
    label.textContent = "";
    return;
  }
  const query = new URLSearchParams({
    seconds: String(estimateSeconds),
    strict: $("review").checked && $("strict-review").checked ? "1" : "0",
    no_llm: $("no-llm").checked ? "1" : "0",
  });
  try {
    const cost = await request("/api/estimate?" + query);
    label.textContent = cost.high ? `预计 ¥${cost.low.toFixed(2)}–${cost.high.toFixed(2)}` : "不调用 AI，不花钱";
  } catch {
    label.textContent = "";
  }
}
["review", "strict-review", "no-llm"].forEach((id) => $(id).addEventListener("change", () => updateEstimate()));

// ---- Closing the window while a job runs (app.py asks the page) ----
window.askBeforeClose = () => {
  if (!$("close-dialog").open) $("close-dialog").showModal();
};
$("close-cancel").addEventListener("click", () => $("close-dialog").close());
$("close-minimize").addEventListener("click", () => {
  $("close-dialog").close();
  desktop?.minimize_app();
});
$("close-quit").addEventListener("click", () => desktop?.quit_app());

// ---- First-run guide ----
function syncOnboardingKey() {
  const connected = apiState.active != null;
  $("onboard-key-done").hidden = !connected;
  $("onboard-key-button").hidden = connected;
  $("onboard-key").classList.toggle("done", connected);
}

async function showOnboarding() {
  await loadLibrary();
  syncOnboardingKey();
  $("onboarding").showModal();
}

$("onboard-key-button").addEventListener("click", () => {
  $("api-dialog").showModal();
  renderApiList();
});
$("api-dialog").addEventListener("close", () => { if ($("onboarding").open) syncOnboardingKey(); });
$("onboard-done").addEventListener("click", () => {
  localStorage.setItem("keke-onboarded", "1");
  $("onboarding").close();
});
setTimeout(() => {
  if (localStorage.getItem("keke-onboarded") !== "1") showOnboarding();
}, 600);

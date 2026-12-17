// Startup, desktop-window features and remembered options.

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

// 复习题: on/off and how many, remembered between launches.
(() => {
  const on = $("quiz-on"), count = $("quiz-count");
  const saved = localStorage.getItem("keke-quiz");
  if (saved !== null) {
    on.checked = saved !== "0";
    if (saved !== "0" && [...count.options].some((o) => o.value === saved)) count.value = saved;
  }
  const save = () => localStorage.setItem("keke-quiz", on.checked ? count.value : "0");
  on.addEventListener("change", save);
  count.addEventListener("change", () => { on.checked = true; save(); });
})();

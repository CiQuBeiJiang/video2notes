// The outline follows the reading position (continuous reading mode).

// ---- Outline follows the reading position (continuous reading mode) ----
let spyLock = 0;  // after a click, let the smooth scroll finish before following again
function updateReadingProgress() {
  const article = $("lesson-article");
  const remaining = article.scrollHeight - article.clientHeight;
  const value = remaining > 0 ? Math.min(100, Math.max(0, article.scrollTop / remaining * 100)) : 0;
  $("reading-progress-bar").style.width = value.toFixed(2) + "%";
  $("reading-progress").setAttribute("aria-valuenow", String(Math.round(value)));
}

function followOutline() {
  if (readingMode !== "stream" || Date.now() < spyLock) return;
  const article = $("lesson-article");
  const buttons = [...document.querySelectorAll("#lesson-outline button[data-target]")];
  const line = article.getBoundingClientRect().top + article.clientHeight * 0.25;
  let current = document.querySelector("#lesson-outline button");  // 课程概览
  for (const button of buttons) {
    const target = document.getElementById(button.dataset.target);
    if (target && target.getBoundingClientRect().top <= line) current = button;
  }
  if (article.scrollTop + article.clientHeight >= article.scrollHeight - 4 && buttons.length) {
    current = buttons[buttons.length - 1];
  }
  if (current && !current.classList.contains("selected")) {
    markOutline(current);
    const outline = $("lesson-outline");
    const top = current.getBoundingClientRect().top - outline.getBoundingClientRect().top + outline.scrollTop;
    if (top < outline.scrollTop + 60 || top > outline.scrollTop + outline.clientHeight * 0.7) {
      outline.scrollTo({ top: top - outline.clientHeight / 3, behavior: "smooth" });
    }
  }
}
let spyFrame = 0;
$("lesson-article").addEventListener("scroll", () => {
  cancelAnimationFrame(spyFrame);
  spyFrame = requestAnimationFrame(() => {
    updateReadingProgress();
    followOutline();
  });
}, { passive: true });
// WKWebView can route scrollIntoView through a nested scroller without dispatching the
// non-bubbling event on the element listener above. Capture scroll events as a fallback.
document.addEventListener("scroll", (event) => {
  if (event.target !== $("lesson-article")) return;
  cancelAnimationFrame(spyFrame);
  spyFrame = requestAnimationFrame(() => {
    updateReadingProgress();
    followOutline();
  });
}, { passive: true, capture: true });
$("lesson-outline").addEventListener("click", () => { spyLock = Date.now() + 900; });

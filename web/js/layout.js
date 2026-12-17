// Collapsible sidebar and lesson outline.

// ---- Collapsible sidebar ----
function setSidebar(hidden) {
  document.body.classList.toggle("sidebar-hidden", hidden);
  localStorage.setItem("keke-sidebar-hidden", hidden ? "1" : "0");
}
setSidebar(localStorage.getItem("keke-sidebar-hidden") === "1");
$("hide-sidebar").addEventListener("click", () => setSidebar(true));
$("show-sidebar").addEventListener("click", () => setSidebar(false));
document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && (event.metaKey || (!isMac && event.shiftKey)) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    setSidebar(!document.body.classList.contains("sidebar-hidden"));
  }
});

// The chapter outline can independently get out of the way for focused reading.
function setOutline(hidden) {
  $("notes-layout").classList.toggle("outline-hidden", hidden);
  const toggle = $("toggle-outline");
  toggle.setAttribute("aria-expanded", String(!hidden));
  toggle.setAttribute("aria-label", hidden ? "展开课程概览" : "收起课程概览");
  toggle.title = hidden ? "展开课程概览" : "收起课程概览";
  localStorage.setItem("keke-outline-hidden", hidden ? "1" : "0");
}
setOutline(localStorage.getItem("keke-outline-hidden") === "1");
$("toggle-outline").addEventListener("click", () => {
  setOutline(!$("notes-layout").classList.contains("outline-hidden"));
});

const params = new URLSearchParams(location.search);
const lesson = Number(params.get("lesson"));
const start = Math.max(0, Number(params.get("t")) || 0);
const player = document.getElementById("player");
const message = document.getElementById("message");

if (!Number.isInteger(lesson) || lesson < 0) {
  message.hidden = false;
  message.textContent = "找不到课程视频";
} else {
  player.src = "/api/lesson/" + lesson + "/video";
  player.addEventListener("loadedmetadata", () => {
    player.currentTime = Math.min(start, Math.max(0, player.duration - .25));
    player.play().catch(() => {});
  }, { once: true });
  fetch("/api/lesson/" + lesson).then((response) => response.json()).then((data) => {
    if (data.lesson?.title) document.title = data.lesson.title + " · 课刻";
  }).catch(() => {});
}

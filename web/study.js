// Review (spaced quiz cards) and search across lessons. Loaded after app.js and uses its helpers.

const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
};

let studyLesson = null;   // null = every lesson
let studyQueue = [];
let studyTotals = { cards: [], due: 0, new: 0, wrong: 0 };
let studyDone = 0;
let studyForgot = 0;
let answerShown = false;
let studyBusy = false;

window.refreshStudyBadge = async () => {
  try {
    const all = await request("/api/study");
    const badge = $("study-badge");
    badge.textContent = all.due;
    badge.hidden = !all.due;
    $("nav-study").title = all.due ? all.due + " 道题今天要复习" : "复习";
  } catch { /* the badge is only a hint */ }
};

const studyFilter = () => document.querySelector("[name=study-filter]:checked").value;

window.openStudy = async (lesson = null) => {
  studyLesson = lesson;
  // From a lesson: go through all of its questions. From the sidebar: only what is due today.
  document.querySelector(`[name=study-filter][value=${lesson == null ? "today" : "all"}]`).checked = true;
  show("study");
  await startStudy();
};

async function startStudy() {
  $("study-message").textContent = "";
  try {
    studyTotals = await request("/api/study" + (studyLesson == null ? "" : "?lesson=" + studyLesson));
  } catch (error) {
    $("study-message").textContent = error.message;
    return;
  }
  const filter = studyFilter();
  studyQueue = studyTotals.cards.filter((c) =>
    filter === "all" || (filter === "wrong" ? c.state === "wrong" : c.state !== "later"));
  studyDone = 0;
  studyForgot = 0;
  $("study-title").textContent = studyLesson == null ? "复习" : "自测 · " + (lessons[studyLesson]?.title || "");
  paintTotals();
  $("study-export").disabled = !studyTotals.cards.length;
  paintCard();
}

function paintTotals() {
  $("study-summary").textContent = studyTotals.cards.length
    ? [studyTotals.due + " 道到期", studyTotals.new + " 道没做过", studyTotals.wrong + " 道错题",
       "共 " + studyTotals.cards.length + " 道"].join(" · ")
    : "生成笔记后，自测题会自动出现在这里";
}

function paintCard() {
  const box = $("study-card");
  answerShown = false;
  const card = studyQueue[0];
  if (!card) {
    const empty = el("div", "study-empty");
    if (studyDone) {
      empty.append(el("h2", "", "这一轮做完了"),
        el("p", "", "答了 " + studyDone + " 次，" + (studyForgot ? "其中 " + studyForgot + " 次没记住，已经重做过。" : "全部记住了。")
          + "记住的题会隔几天再出现，间隔越来越长。"));
    } else if (studyFilter() === "wrong") empty.append(el("h2", "", "没有错题"));
    else {
      const next = studyTotals.cards.map((c) => c.due).filter(Boolean).sort()[0];
      empty.append(el("h2", "", studyTotals.cards.length ? "今天没有要复习的" : "还没有自测题"));
      if (next) empty.append(el("p", "", "下一次复习：" + next));
    }
    box.replaceChildren(empty);
    return;
  }
  const meta = el("div", "study-meta");
  const from = el("button", "study-from", card.lesson_title);
  from.type = "button";
  from.title = "打开这节课的笔记";
  from.addEventListener("click", () => openLessonView(card.lesson));
  meta.append(from, el("span", "", "剩 " + studyQueue.length + " 道"));
  const answer = el("p", "study-answer", card.a);
  answer.hidden = true;
  const warn = el("p", "study-warn", "复核时对这道题有疑问，答案请对照笔记确认。");
  warn.hidden = true;
  const actions = el("div", "study-actions");
  const reveal = el("button", "button primary", "看答案");
  reveal.type = "button";
  reveal.title = "空格键";
  const forgot = el("button", "button", "没记住");
  const right = el("button", "button primary", "记住了");
  forgot.type = right.type = "button";
  forgot.title = "按 1";
  right.title = "按 2";
  forgot.hidden = right.hidden = true;
  reveal.addEventListener("click", () => {
    answerShown = true;
    answer.hidden = forgot.hidden = right.hidden = false;
    warn.hidden = !card.doubtful;
    reveal.hidden = true;
  });
  forgot.addEventListener("click", () => gradeCard(false));
  right.addEventListener("click", () => gradeCard(true));
  actions.append(reveal, forgot, right);
  box.replaceChildren(meta, el("h2", "study-question", card.q), answer, warn, actions);
}

async function gradeCard(remembered) {
  const card = studyQueue[0];
  if (!card || !answerShown || studyBusy) return;
  studyBusy = true;
  try {
    await request("/api/study/grade", { method: "POST", body: JSON.stringify({ id: card.id, remembered }) });
    studyQueue.shift();
    studyDone += 1;
    if (!remembered) {
      studyForgot += 1;
      studyQueue.push(card);  // comes back at the end of this round
    }
    $("study-message").textContent = "";
    paintCard();
    window.refreshStudyBadge();
    studyTotals = await request("/api/study" + (studyLesson == null ? "" : "?lesson=" + studyLesson));
    paintTotals();
    if (!studyQueue.length) paintCard();
  } catch (error) {
    $("study-message").textContent = error.message;
  } finally {
    studyBusy = false;
  }
}

$("nav-study").addEventListener("click", () => window.openStudy());
document.querySelectorAll("[name=study-filter]").forEach((input) => input.addEventListener("change", startStudy));
document.addEventListener("keydown", (event) => {
  if (view !== "study" || event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.target.closest?.("input[type=search], input[type=text], textarea, dialog")) return;
  if (event.key === " " && !answerShown) {
    event.preventDefault();
    $("study-card").querySelector(".primary:not([hidden])")?.click();
  } else if (event.key === "1") gradeCard(false);
  else if (event.key === "2") gradeCard(true);
});
$("study-export").addEventListener("click", async () => {
  const message = $("study-message");
  if (!desktop) {
    window.open("/api/study/anki.txt" + (studyLesson == null ? "" : "?lesson=" + studyLesson));
    return;
  }
  const result = await desktop.save_anki(studyLesson);
  if (result?.error) message.textContent = result.error;
  else if (result?.path) message.textContent = "已保存。在 Anki 里选「文件 → 导入」，打开 " + fileName(result.path) + " 就行。";
});

// ---- Search ----
let searchTimer = 0;
let searchVersion = 0;

function marked(text, words) {
  const span = el("span");
  const low = text.toLowerCase();
  let pos = 0;
  while (pos < text.length) {
    let at = -1, length = 0;
    for (const w of words) {
      const i = low.indexOf(w, pos);
      if (i >= 0 && (at < 0 || i < at)) { at = i; length = w.length; }
    }
    if (at < 0) break;
    span.append(text.slice(pos, at), el("mark", "", text.slice(at, at + length)));
    pos = at + length;
  }
  span.append(text.slice(pos));
  return span;
}

async function openHit(lesson, hit, inVideo) {
  await openLessonView(lesson);
  if (!currentLesson) return;
  if (inVideo) { seekLessonVideo(hit.at); return; }
  const button = document.querySelector(`#lesson-outline [data-target="lesson-section-${hit.section}"]`);
  if (button) activateOutline(hit.section, button);
}

function hitRow(result, hit, words) {
  const li = el("li");
  const body = el(hit.section == null ? "div" : "button", "search-hit");
  if (hit.section != null) {
    body.type = "button";
    body.title = "打开笔记里的这一节";
    body.addEventListener("click", () => openHit(result.lesson, hit, false));
  }
  body.append(el("small", "", hit.kind + (hit.where && hit.where !== hit.text ? " · " + hit.where : "")),
    marked(hit.text, words));
  li.append(body);
  if (!result.article && lessons[result.lesson]?.video_available) {
    const time = el("button", "ts", formatTime(hit.at));
    time.type = "button";
    time.title = "在视频中跳到这里";
    time.addEventListener("click", () => openHit(result.lesson, hit, true));
    li.append(time);
  }
  return li;
}

async function runSearch() {
  const query = $("search-input").value.trim();
  const version = ++searchVersion;
  if (!query) {
    if (view === "search") goHome();
    return;
  }
  let results;
  try {
    results = (await request("/api/search?q=" + encodeURIComponent(query))).results;
  } catch (error) {
    $("search-summary").textContent = error.message;
    return;
  }
  if (version !== searchVersion) return;  // a newer query is on its way
  show("search");
  const words = query.toLowerCase().split(/\s+/);
  $("search-title").textContent = "搜索「" + query + "」";
  $("search-summary").textContent = results.length ? "在 " + results.length + " 节课里找到" : "没有找到，换个词试试";
  $("search-results").replaceChildren(...results.map((r) => {
    const section = el("section", "search-lesson");
    const head = el("h2", "", r.title);
    const list = el("ul");
    r.hits.forEach((h) => list.append(hitRow(r, h, words)));
    section.append(head, list);
    if (r.spoken.length) {
      const more = el("details");
      more.open = !r.hits.length;
      more.append(el("summary", "", "老师原话里提到 " + r.spoken_total + " 次"
        + (r.spoken_total > r.spoken.length ? "，显示前 " + r.spoken.length + " 处" : "")));
      const spoken = el("ul");
      r.spoken.forEach((h) => spoken.append(hitRow(r, h, words)));
      more.append(spoken);
      section.append(more);
    }
    return section;
  }));
}
$("search-input").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(runSearch, 220);
});
$("search-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.isComposing) { clearTimeout(searchTimer); runSearch(); }
});

window.refreshStudyBadge();

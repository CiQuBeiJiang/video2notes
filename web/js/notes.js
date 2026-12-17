// Rendering a lesson's notes: items, demos, figures, review results.

// One note item: its text, a timestamp that jumps the video, and any review/evidence warnings.
// Emphasis that comes from the text itself, not from guessing importance:
// a short lead-in before "：" is bold, and the first mention of a course term in a section is marked.
let termPattern = null;
let termsSeen = new Set();
function richText(text) {
  const span = document.createElement("span");
  let rest = text;
  const colon = text.indexOf("：");
  if (colon > 0 && colon <= 14) {
    const lead = document.createElement("strong");
    lead.className = "lead";
    lead.textContent = text.slice(0, colon + 1);
    span.append(lead);
    rest = text.slice(colon + 1);
  }
  if (!termPattern) { span.append(rest); return span; }
  let last = 0;
  for (const match of rest.matchAll(termPattern)) {
    if (termsSeen.has(match[0])) continue;
    termsSeen.add(match[0]);
    span.append(rest.slice(last, match.index));
    const term = document.createElement("b");
    term.className = "term";
    term.textContent = match[0];
    span.append(term);
    last = match.index + match[0].length;
  }
  span.append(rest.slice(last));
  return span;
}

// Review and evidence warnings are collected here and listed once, at the end of the note.
let reviewNotes = [];
let currentSectionTitle = "";

function noteItem(it) {
  const li = document.createElement("li");
  li.append(richText(it.text));
  if (it.at != null) {
    const t = document.createElement("button");
    t.type = "button";
    t.className = "ts";
    t.textContent = formatTime(it.at);
    t.title = "在视频中跳到这里，听老师原话";
    t.disabled = !currentLesson.video_available;
    t.addEventListener("click", () => seekLessonVideo(it.at));
    li.append(t);
  }
  (it.flags || []).forEach((f) => reviewNotes.push({ where: currentSectionTitle, text: it.text, flag: f, at: it.at }));
  return li;
}

function reviewLog() {
  if (!reviewNotes.length) return null;
  const details = document.createElement("details");
  details.className = "review-log";
  details.id = "lesson-checks";
  const summary = document.createElement("summary");
  summary.textContent = "审核记录 · " + reviewNotes.length + " 条需要留意";
  const hint = document.createElement("p");
  hint.className = "review-hint";
  hint.textContent = "AI 复核时觉得这些地方和老师原话对不上，能改的已经直接改正，原来的写法也列在这里；还有复核时补进来的内容。拿不准就点时间听一下原话。";
  const list = document.createElement("ol");
  reviewNotes.forEach((r) => {
    const li = document.createElement("li");
    const where = document.createElement("small");
    where.textContent = r.where;
    const text = document.createElement("p");
    text.textContent = r.text;
    const flag = document.createElement("p");
    flag.className = "review-flag";
    flag.textContent = r.flag;
    li.append(where, text, flag);
    if (r.at != null) {
      const t = document.createElement("button");
      t.type = "button";
      t.className = "ts";
      t.textContent = "听原话 " + formatTime(r.at);
      t.disabled = !currentLesson.video_available;
      t.addEventListener("click", () => seekLessonVideo(r.at));
      li.append(t);
    }
    list.append(li);
  });
  details.append(summary, hint, list);
  return details;
}

function startNotes(lesson) {
  reviewNotes = [];
  const terms = lesson.terms || [];
  termPattern = terms.length ? new RegExp(terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "g") : null;
}

function itemBlock(title, items, kind) {
  if (!items || !items.length) return null;
  const block = document.createElement("div");
  block.className = "item-block " + kind;
  if (title) {
    const h = document.createElement("h4");
    h.textContent = title;
    block.append(h);
  }
  const list = document.createElement("ul");
  items.forEach((it) => list.append(noteItem(it)));
  block.append(list);
  return block;
}

function demoBlock(section) {
  const demos = (section.demos || []).filter((d) => d.audio);
  if (!demos.length) return null;
  const block = document.createElement("div");
  block.className = "item-block demos";
  const h = document.createElement("h4");
  h.textContent = "老师示范";
  block.append(h);
  demos.forEach((d) => {
    const row = document.createElement("div");
    row.className = "demo";
    const audio = document.createElement("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = assetUrl(selectedLesson, d.audio);
    const desc = document.createElement("p");
    desc.textContent = formatTime(d.start) + "  " + d.desc;
    row.append(desc, audio);
    block.append(row);
  });
  return block;
}

function sectionBody(section) {
  termsSeen = new Set();
  currentSectionTitle = section.title;
  const article = currentLesson?.source_type === "article";
  return [
    itemBlock("", section.points, "points"),
    itemBlock(article ? "注意与限制" : "容易出错", section.mistakes, "mistakes"),
    itemBlock(article ? "可以采取的行动" : "练一练", section.exercises, "exercises"),
    demoBlock(section),
  ].filter(Boolean);
}

function reviewBlock(lesson) {
  currentSectionTitle = "课后复习";
  termsSeen = new Set();
  const parts = [
    itemBlock("老师布置的作业", lesson.homework, "homework"),
    itemBlock("课堂练习（可回家重复）", lesson.practice, "exercises"),
  ].filter(Boolean);
  if ((lesson.quiz || []).length) {
    const block = document.createElement("div");
    block.className = "item-block quiz";
    const h = document.createElement("h4");
    h.textContent = "自测";
    block.append(h);
    lesson.quiz.forEach((q) => {
      const d = document.createElement("details");
      const sum = document.createElement("summary");
      sum.textContent = q.q;
      const a = document.createElement("p");
      a.textContent = q.a;
      d.append(sum, a);
      (q.flags || []).forEach((f) => reviewNotes.push({ where: "自测", text: q.q, flag: f, at: null }));
      block.append(d);
    });
    const start = document.createElement("button");
    start.type = "button";
    start.className = "button quiz-start";
    start.textContent = "开始自测，并记录掌握情况";
    start.addEventListener("click", () => window.openStudy(selectedLesson));
    block.append(start);
    parts.push(block);
  }
  if (!parts.length) return null;
  const group = document.createElement("section");
  group.className = "stream-chapter review";
  group.id = "lesson-review";
  const title = document.createElement("h2");
  title.textContent = "课后复习";
  group.append(title, ...parts);
  return group;
}


function lessonFigure(section) {
  if (!section.frame) return null;
  const figure = document.createElement("figure");
  const img = document.createElement("img");
  img.src = assetUrl(selectedLesson, section.frame);
  img.alt = section.figure.caption || section.title;
  const caption = document.createElement("figcaption");
  const captionText = document.createElement("span");
  captionText.textContent = section.figure.caption || "课程关键画面";
  const time = document.createElement("button");
  time.type = "button";
  time.textContent = "在视频中跳到 " + formatTime(section.figure.time);
  time.disabled = !currentLesson.video_available;
  time.addEventListener("click", () => seekLessonVideo(section.figure.time));
  caption.append(captionText, time);
  figure.append(img, caption);
  return figure;
}

function renderNotes(lesson) {
  const article = $("lesson-article");
  article.classList.toggle("stream-reading", readingMode === "stream");
  $("reading-progress").hidden = readingMode !== "stream";
  if (readingMode !== "stream") {
    const overview = $("lesson-outline").querySelector("button");
    selectLessonSection(-1, overview);
    return;
  }
  article.replaceChildren();
  startNotes(lesson);
  const title = document.createElement("h2");
  title.textContent = lesson.title;
  article.append(title);
  if (lesson.source_type === "article") article.append(uncheckedNote());
  article.append(noteSummary(lesson.one_liner, lesson.summary_points || []));
  let number = 0;
  (lesson.chapters_detail || []).forEach((chapter, chapterIndex) => {
    const group = document.createElement("section");
    group.className = "stream-chapter";
    const chapterTitle = document.createElement("h2");
    const eyebrow = document.createElement("small");
    eyebrow.textContent = "第 " + (chapterIndex + 1) + " 部分";
    chapterTitle.append(eyebrow, chapter.title);
    group.append(chapterTitle);
    chapter.sections.forEach((sectionIndex) => {
      const section = lesson.sections_detail[sectionIndex];
      if (!section) return;
      number += 1;
      const block = document.createElement("section");
      block.className = "stream-section";
      block.id = "lesson-section-" + sectionIndex;
      block.append(sectionHeading(section, number), ...sectionBody(section));
      const figure = lessonFigure(section);
      if (figure) block.append(figure);
      group.append(block);
    });
    if (chapterIndex === 0) group.classList.add("first");
    article.append(group);
  });
  const review = reviewBlock(lesson);
  if (review) article.append(review);
  const log = reviewLog();
  if (log) article.append(log);
  markOutline($("lesson-outline").querySelector("button"));
  article.scrollTop = 0;
  requestAnimationFrame(updateReadingProgress);
}

// Article notes come straight from the page text: no quotes, evidence check or review.
function uncheckedNote() {
  const note = document.createElement("p");
  note.className = "unchecked-note";
  note.textContent = "未核对：这份笔记由网页正文直接整理，没有逐条对照原文核对，重要内容请回原网页确认。";
  if (currentLesson?.source_url) {
    const link = document.createElement("a");
    link.href = currentLesson.source_url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "打开原网页";
    note.append(" ", link);
  }
  return note;
}

function sectionHeading(section, number) {
  const head = document.createElement("header");
  head.className = "section-head";
  const badge = document.createElement("span");
  badge.className = "section-no";
  badge.textContent = String(number).padStart(2, "0");
  const title = document.createElement("h3");
  title.textContent = section.title;
  const range = document.createElement("button");
  range.type = "button";
  range.className = "section-range";
  range.textContent = formatTime(section.start) + " – " + formatTime(section.end);
  range.title = "从这一节开头看视频";
  range.disabled = !currentLesson.video_available;
  range.addEventListener("click", () => seekLessonVideo(section.start));
  head.append(badge, title);
  if (currentLesson?.source_type !== "article") head.append(range);
  return head;
}

function selectLessonSection(index, selectedButton) {
  markOutline(selectedButton);
  const article = $("lesson-article");
  article.replaceChildren();
  startNotes(currentLesson);
  const section = index < 0 ? currentLesson.sections_detail[0] : currentLesson.sections_detail[index];
  if (!section) return;

  const title = document.createElement("h2");
  title.textContent = index < 0 ? currentLesson.title : section.title;
  if (index < 0) {
    article.append(title);
    if (currentLesson.source_type === "article") article.append(uncheckedNote());
    article.append(noteSummary(currentLesson.one_liner, currentLesson.summary_points || []));
    const review = reviewBlock(currentLesson);
    if (review) article.append(review);
    const log = reviewLog();
    if (log) article.append(log);
    return;
  }
  article.append(sectionHeading(section, index + 1), ...sectionBody(section));
  const figure = lessonFigure(section);
  if (figure) article.append(figure);
  const log = reviewLog();
  if (log) article.append(log);
}

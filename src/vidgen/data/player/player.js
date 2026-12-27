/* vidgen player: stops the video at each question until the viewer has answered, marks the line being
   said and searches the transcript. Texts are only ever set as text, never as HTML. */
(function () {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const data = JSON.parse(byId("player-data").textContent);
  const video = byId("video");
  const panel = byId("quiz");
  const script = byId("script");
  const rows = Array.from(script.querySelectorAll(".beat"));
  const chapters = Array.from(document.querySelectorAll(".chapter"));
  const chapterStarts = chapters.map((chapter) => Number(chapter.dataset.start));
  const LETTERS = "ABCD";
  /* A video may stop a little before the time it was sent to. */
  const SEEK_SLACK = 0.02;
  /* Further than this from the place of a question, the video has left it. */
  const STOP_SLACK = 0.1;

  const answers = new Map();   /* question -> the option the viewer chose */
  let previous = null;         /* where the video was at the last look; null after a seek */
  let asked = null;            /* the question the video waits at */
  let skipped = null;          /* the question the viewer pressed play at: the video goes on from its stop */

  function element(tag, className, text) {
    const made = document.createElement(tag);
    made.className = className;
    made.textContent = text;
    return made;
  }
  function content(tag, className, text) {   /* a text of the video, in its language */
    const made = element(tag, className, text);
    made.dir = "auto";
    if (data.lang) { made.lang = data.lang; }
    return made;
  }

  /* ----- the place in the video ----- */
  function goTo(seconds) {
    video.currentTime = seconds;
    video.play().catch(() => {});   /* the browser may want a press on the video itself */
  }
  function lastStarted(starts, seconds) { return starts.reduce((found, start, i) => (start <= seconds + SEEK_SLACK ? i : found), -1); }
  function mark(entries, current) {   /* whether another entry is the current one now */
    if (current >= 0 && entries[current].hasAttribute("aria-current")) { return false; }
    entries.forEach((entry, i) => {
      entry.classList.toggle("current", i === current);
      if (i === current) { entry.setAttribute("aria-current", "true"); } else { entry.removeAttribute("aria-current"); }
    });
    return current >= 0;
  }
  function follow() {
    mark(chapters, lastStarted(chapterStarts, video.currentTime));
    const line = lastStarted(data.lines, video.currentTime);
    if (mark(rows, line) && !byId("search").value) { script.scrollTop = rows[line].offsetTop - (script.clientHeight - rows[line].offsetHeight) / 2; }   /* only beside the video: a phone scrolls the page */
  }

  /* ----- the questions ----- */
  /* Stops when the video played across the place of a question: not when a seek jumped over it. */
  function look() {
    if (video.seeking) { previous = null; return; }
    const now = video.currentTime;
    const crossed = previous === null || asked ? undefined
      : data.quizzes.find((quiz) => previous < quiz.stop && quiz.stop <= now && quiz !== skipped && !answers.has(quiz));
    previous = now;
    if (crossed) { ask(crossed, now); }
  }
  function lookWhilePlaying() {
    look();
    if (!video.paused && !video.ended) { window.requestAnimationFrame(lookWhilePlaying); }
  }
  function showPanel() {
    panel.scrollIntoView({ block: panel.offsetHeight > window.innerHeight ? "start" : "nearest" });
  }
  function closePanel() {
    asked = null;
    document.body.classList.remove("asking");
    byId("ask").hidden = byId("continue").hidden = byId("start-over").hidden = true;
    byId("result").replaceChildren();
    if (byId("hint")) { byId("hint").hidden = false; }
  }
  function leaveFullscreen() {   /* the buttons are below the video */
    if (video.webkitDisplayingFullscreen) { video.webkitExitFullscreen(); }   /* iPhone */
    return document.fullscreenElement ? document.exitFullscreen().catch(() => {}) : Promise.resolve();
  }
  function ask(quiz, now) {
    video.pause();
    closePanel();
    asked = quiz;
    if (now >= quiz.resume || now > quiz.stop + STOP_SLACK) { video.currentTime = quiz.stop; }   /* a hidden page looks less often */
    document.body.classList.add("asking");
    byId("hint").hidden = true;
    byId("count").textContent = "Question " + (data.quizzes.indexOf(quiz) + 1) + " of " + data.quizzes.length;
    byId("question").textContent = quiz.question;
    byId("options").replaceChildren(...quiz.options.map((text, i) => {
      const option = element("button", "option", "");
      option.type = "button";
      option.append(element("span", "letter", LETTERS[i]), content("span", "words", text));
      option.addEventListener("click", () => answer(quiz, i));
      return option;
    }));
    byId("ask").hidden = false;
    leaveFullscreen().then(() => {
      showPanel();
      byId("question").focus({ preventScroll: true });
    });
  }
  function answer(quiz, chosen) {
    const isRight = chosen === quiz.answer;
    answers.set(quiz, chosen);
    byId("continue").hidden = false;
    byId("continue").focus({ preventScroll: true });
    Array.from(byId("options").children).forEach((option, i) => {
      option.disabled = true;
      if (i === quiz.answer) {
        option.classList.add("right");
        option.append(element("span", "mark", "\u2713 " + (isRight ? "Your answer" : "Right answer")));
      } else if (i === chosen) {
        option.classList.add("wrong");
        option.append(element("span", "mark", "\u2717 Your answer"));
      }
    });
    const verdict = element("p", "verdict", isRight ? "Right." : "Not right. The answer is " + LETTERS[quiz.answer] + ": ");
    if (!isRight) { verdict.append(content("bdi", "", quiz.options[quiz.answer])); }
    byId("result").replaceChildren(verdict);
    if (quiz.explanation) { byId("result").append(content("p", "", quiz.explanation)); }
    showPanel();
  }
  function goOn(seconds) {   /* the pressed button goes away: the keyboard is at the video again */
    closePanel();
    video.focus({ preventScroll: true });
    goTo(seconds);
  }
  function showScore() {
    closePanel();
    const right = data.quizzes.filter((quiz) => answers.get(quiz) === quiz.answer).length;
    const open = data.quizzes.length - answers.size;
    byId("hint").hidden = true;
    byId("result").replaceChildren(element("p", "verdict", right + " of " + data.quizzes.length + " right" + (open ? ", " + open + " not answered" : "")));
    byId("start-over").hidden = false;
  }

  /* ----- searching the transcript ----- */
  /* Without case and accents, so "cafe" finds "Café". */
  function searchable(text) { return text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().split(/\s+/).join(" ").trim(); }
  const lineTexts = rows.map((row) => searchable(row.querySelector(".words").textContent));
  function search() {
    const wanted = searchable(byId("search").value);
    rows.forEach((row, i) => { row.hidden = !lineTexts[i].includes(wanted); });
    script.querySelectorAll(".scene").forEach((scene) => { scene.hidden = !scene.querySelector(".beat:not([hidden])"); });
    const found = rows.filter((row) => !row.hidden).length;
    byId("found").textContent = !wanted ? "" : found === 1 ? "1 line" : found ? found + " lines" : "No line has these words.";
  }

  function showVideoProblem() { byId("video-problem").hidden = false; }

  rows.forEach((row, i) => row.addEventListener("click", () => goTo(data.lines[i])));
  chapters.forEach((chapter, i) => chapter.addEventListener("click", () => goTo(chapterStarts[i])));
  byId("search").addEventListener("input", search);
  byId("continue").addEventListener("click", () => goOn(asked.resume));
  byId("start-over").addEventListener("click", () => { answers.clear(); goOn(0); });
  ["timeupdate", "seeking", "seeked"].forEach((name) => video.addEventListener(name, follow));
  video.addEventListener("timeupdate", look);   /* a hidden page gets no animation frames */
  video.addEventListener("seeking", () => {
    previous = null;
    const waiting = asked || skipped;
    if (waiting && Math.abs(video.currentTime - waiting.stop) <= STOP_SLACK) { return; }
    skipped = null;
    closePanel();
  });
  video.addEventListener("play", () => {
    if (asked) { skipped = asked; }
    closePanel();
    window.requestAnimationFrame(lookWhilePlaying);
  });
  video.addEventListener("ended", () => {
    look();
    if (video.ended && !asked && data.quizzes.length) { showScore(); }
  });
  video.addEventListener("error", showVideoProblem);
  if (video.error) { showVideoProblem(); }
  follow();
}());

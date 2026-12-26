/* vidgen review: pins notes to the beats of the video, keeps them in this browser, copies and
   saves them. Titles, narration and notes are only ever set as text, never as HTML. */
(function () {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const data = JSON.parse(byId("review-data").textContent);
  const storageKey = "vidgen-review:" + window.location.pathname;
  const video = byId("video");
  const editor = byId("editor");
  const editorText = byId("editor-text");
  const editorWords = byId("editor-words");   /* only on the page of an animatic */
  const script = byId("script");
  const sceneElements = Array.from(script.querySelectorAll(".scene"));
  const rows = Array.from(script.querySelectorAll(".beat"));
  /* A video may stop a little before the time it was sent to. */
  const SEEK_SLACK = 0.02;

  let notes = storedNotes();
  let editing = null;   /* the note in the editor: one of `notes`, or a new one that is not there yet */
  let isKept = true;    /* whether this browser stores the notes */
  let currentRow = null;

  /* ----- times and places ----- */
  function formatTime(seconds) {
    const tenths = Math.round(seconds * 10);
    const rest = tenths % 600;
    return Math.floor(tenths / 600) + ":" + String(Math.floor(rest / 10)).padStart(2, "0") + "." + (rest % 10);
  }
  function lastStarted(entries, seconds) {
    return entries.reduce((found, entry, i) => (entry.start <= seconds + SEEK_SLACK ? i : found), -1);
  }
  /* The scene and beat playing at `seconds`; beat -1 before the first beat of the scene. */
  function placeAt(seconds) {
    const scene = Math.max(0, lastStarted(data.scenes, seconds));
    return { scene: scene, beat: lastStarted(data.scenes[scene].beats, seconds) };
  }
  function sceneOf(note) { return data.scenes.find((scene) => scene.id === note.scene); }
  function beatOf(note) {
    const scene = sceneOf(note);
    return (scene && scene.beats.find((beat) => beat.id === note.beat)) || null;
  }
  /* Where the note is in this video: a new render may have moved its beat. */
  function timeOf(note) {
    const start = note.beat === null ? sceneOf(note) : beatOf(note);
    return start ? start.start + note.offset : note.time;
  }
  function round(seconds) { return Math.round(Math.max(0, seconds) * 100) / 100; }
  function newNote() {
    const seconds = video.currentTime;
    const place = placeAt(seconds);
    const scene = data.scenes[place.scene];
    const beat = scene.beats[place.beat];
    return {
      scene: scene.id,
      beat: beat ? beat.id : null,
      offset: round(seconds - (beat || scene).start),
      time: round(seconds),
      text: "",
      beat_text: beat ? beat.text : ""
    };
  }

  /* ----- keeping the notes ----- */
  function isNote(note) {
    return Boolean(note) && typeof note.scene === "string" && (note.beat === null || typeof note.beat === "string") &&
      typeof note.text === "string" && typeof note.beat_text === "string" && Number.isFinite(note.offset) && Number.isFinite(note.time) &&
      (note.new_text === undefined || (typeof note.new_text === "string" && note.beat !== null));
  }
  function storedNotes() {
    try {
      const stored = JSON.parse(window.localStorage.getItem(storageKey));
      return Array.isArray(stored) ? stored.filter(isNote) : [];
    } catch (error) { return []; }
  }
  function keepNotes() {
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(notes));
      isKept = true;
    } catch (error) { isKept = false; }
    byId("not-kept").hidden = isKept;
  }
  /* The page is open twice and the other one changed the notes: go on from those, or saving here would drop them. */
  function takeOverNotes(event) {
    if (event.key !== storageKey) { return; }
    const open = JSON.stringify(editing);
    notes = storedNotes();
    editing = notes.find((note) => JSON.stringify(note) === open) || editing;
    draw();
  }
  function sortedNotes() { return notes.slice().sort((a, b) => timeOf(a) - timeOf(b)); }

  /* ----- drawing the list ----- */
  function element(tag, className, text) {
    const made = document.createElement(tag);
    made.className = className;
    if (text) { made.textContent = text; made.dir = "auto"; }
    return made;
  }
  function button(className, text, label, onClick) {
    const made = element("button", className, text);
    made.type = "button";
    made.setAttribute("aria-label", label);
    made.addEventListener("click", onClick);
    return made;
  }
  function placeName(note) {
    const scene = sceneOf(note);
    return scene ? scene.name : note.scene;
  }
  function noteElement(note) {
    const item = element("li", "note");
    if (note === editing) { item.className = ""; item.append(editor); return item; }
    const time = formatTime(timeOf(note));
    const head = element("div", "note-head");
    head.append(
      button("time", time, "Go to " + time, () => { video.pause(); seek(timeOf(note)); }),
      element("span", "place", placeName(note)),
      button("", "Edit", "Edit the note at " + time, () => openEditor(note)),
      button("", "Delete", "Delete the note at " + time, () => deleteNotes([note]))
    );
    item.append(head);
    if (note.text) { item.append(element("p", "note-text", note.text)); }
    if (note.beat_text) { item.append(element("p", "note-beat", "\u201c" + note.beat_text + "\u201d")); }
    if (note.new_text) { item.append(element("p", "note-words", "New words: \u201c" + note.new_text + "\u201d")); }
    return item;
  }
  function draw() {
    const hasEditor = editing !== null;
    byId("new-note").append(editor);
    editor.hidden = !hasEditor;
    document.body.classList.toggle("writing", hasEditor);
    byId("notes").replaceChildren(...sortedNotes().map(noteElement));
    byId("hint").hidden = hasEditor || notes.length > 0;
    byId("delete-all").hidden = notes.length < 2;
    byId("copy-box").hidden = true;
    updateButtons();
  }
  function changed() { keepNotes(); draw(); }
  function say(text) { byId("status").replaceChildren(text); }

  /* ----- writing a note ----- */
  function openEditor(note) {
    saveEditor();
    video.pause();
    editing = note;
    editorText.value = note.text;
    byId("editor-place").textContent = "At " + formatTime(timeOf(note)) + " in " + placeName(note) + (note.beat_text ? ": \u201c" + note.beat_text + "\u201d" : "");
    if (editorWords) { openWords(note); }
    say("");
    draw();
    editorText.focus();
  }
  /* The words of the note's beat to change; locked when another note changes them already (words that the
     beat has by now, from an earlier review, change nothing). */
  function openWords(note) {
    const beat = beatOf(note);
    const other = beat && notes.find((one) => one !== note && one.new_text && one.new_text !== beat.text && one.scene === note.scene && one.beat === note.beat);
    byId("words").hidden = !beat;
    editorWords.disabled = !beat || Boolean(other && !note.new_text);
    editorWords.value = note.new_text || (editorWords.disabled && other ? other.new_text : beat ? beat.text : "");
    byId("words-label").textContent = editorWords.disabled && other ? "The note at " + formatTime(timeOf(other)) + " changes the words:" : "Change the words";
  }
  /* The new words in the editor, null when they are the beat's own. */
  function newWords() {
    if (editing === null || !editorWords || editorWords.disabled) { return null; }
    const words = editorWords.value.split(/\s+/).filter(Boolean).join(" ");
    return words && words !== beatOf(editing).text ? words : null;
  }
  function hasDraft() { return Boolean(editorText.value.trim()) || newWords() !== null; }
  function closeEditor() {
    editing = null;
    editorText.value = "";
    if (editorWords) { editorWords.value = ""; }
  }
  /* Take over what is in the editor, also when the viewer goes on without pressing Save. */
  function saveEditor() {
    if (editing !== null && hasDraft()) {
      const words = newWords();
      editing.text = editorText.value.trim();
      if (words !== null && words !== editing.new_text) {
        editing.new_text = words;
        editing.beat_text = beatOf(editing).text;   /* what they replace: an older page may have had another text */
      } else if (words === null && editorWords && !editorWords.disabled) {
        delete editing.new_text;
      }
      if (!notes.includes(editing)) { notes.push(editing); }
    } else if (editing !== null && editing.new_text && editorWords && !editorWords.disabled) {
      delete editing.new_text;   /* taken back: a note that only had new words says nothing now */
      if (!editing.text) { notes = notes.filter((note) => note !== editing); }
    }
    closeEditor();
    changed();
  }
  function deleteNotes(deleted) {
    saveEditor();
    notes = notes.filter((note) => !deleted.includes(note));
    changed();
    say(deleted.length === 1 ? "Note deleted." : deleted.length + " notes deleted.");
    byId("status").append(button("", "Undo", "Undo: bring back what was deleted", () => {
      notes = notes.concat(deleted);
      changed();
      say("");
    }));
  }
  /* An open editor with words in it can be saved with the rest: Copy and Download take it along. */
  function updateButtons() {
    byId("copy").disabled = byId("download").disabled = notes.length === 0 && !hasDraft();
    editorText.required = newWords() === null;
  }

  /* ----- handing the notes over ----- */
  function countText() { return notes.length === 1 ? "1 note" : notes.length + " notes"; }
  function notesText() {
    const about = [data.variant, data.preview ? "preview" : null, data.animatic ? "animatic" : null].filter(Boolean).join(", ");
    const entries = sortedNotes().map((note, i) => {
      const place = "scene " + note.scene + (note.beat === null ? "" : ", beat " + note.beat);
      const spoken = note.beat_text ? "\n   Narration: \u201c" + note.beat_text + "\u201d" : "";
      const words = note.new_text ? "\n   New words: \u201c" + note.new_text + "\u201d" : "";
      const text = note.text ? "\n   Note: " + note.text.replace(/\n/g, "\n   ") : "";
      return (i + 1) + ". " + formatTime(timeOf(note)) + " (" + place + ")" + spoken + words + text;
    });
    return "Notes on \u201c" + data.title + "\u201d" + (about ? " (" + about + ")" : "") + "\n\n" + entries.join("\n\n") + "\n";
  }
  function copyNotes() {
    saveEditor();
    const text = notesText();
    const copied = navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject(new Error("no clipboard"));
    copied.then(() => say("Copied " + countText() + "."), () => {
      byId("copy-box").hidden = false;
      byId("copy-text").value = text;
      byId("copy-text").focus();
      byId("copy-text").select();
      say("This browser does not let the page copy. The notes are selected below: copy them yourself.");
    });
  }
  function downloadNotes() {
    saveEditor();
    const file = {
      format: data.format, version: data.version, title: data.title, variant: data.variant, preview: data.preview, animatic: data.animatic,
      notes: sortedNotes().map((note) => ({
        scene: note.scene, beat: note.beat, offset: note.offset, time: round(timeOf(note)), text: note.text, beat_text: note.beat_text,
        new_text: note.new_text   /* left out when undefined */
      }))
    };
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2) + "\n"], { type: "application/json" }));
    link.download = data.file;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    say("Saved " + countText() + " as " + data.file + ".");
  }

  /* ----- following the video ----- */
  function seek(seconds) { video.currentTime = seconds; follow(); }
  function follow() {
    byId("now").textContent = formatTime(video.currentTime);
    const place = placeAt(video.currentTime);
    sceneElements.forEach((scene, i) => scene.classList.toggle("current", i === place.scene));
    const row = rows.find((one) => Number(one.dataset.scene) === place.scene && Number(one.dataset.beat) === place.beat) || null;
    if (row === currentRow) { return; }
    if (currentRow) { currentRow.classList.remove("current"); currentRow.removeAttribute("aria-current"); }
    if (row) {
      row.classList.add("current");
      row.setAttribute("aria-current", "true");
      script.scrollTop = row.offsetTop - (script.clientHeight - row.offsetHeight) / 2;   /* only beside the notes: a phone scrolls the page */
    }
    currentRow = row;
  }

  function showVideoProblem() { byId("video-problem").hidden = false; }

  rows.forEach((row) => row.addEventListener("click", () => {
    const scene = data.scenes[Number(row.dataset.scene)];
    seek((scene.beats[Number(row.dataset.beat)] || scene).start);
  }));
  ["timeupdate", "seeking", "seeked"].forEach((name) => video.addEventListener(name, follow));
  video.addEventListener("error", showVideoProblem);
  if (video.error) { showVideoProblem(); }
  byId("add").addEventListener("click", () => openEditor(newNote()));
  editor.addEventListener("submit", (event) => {
    event.preventDefault();
    saveEditor();
    byId("add").focus({ preventScroll: true });
  });
  editor.addEventListener("input", updateButtons);
  editor.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); editor.requestSubmit(); }
  });
  byId("cancel").addEventListener("click", () => { closeEditor(); draw(); });
  byId("delete-all").addEventListener("click", () => deleteNotes(notes));
  byId("copy").addEventListener("click", copyNotes);
  byId("download").addEventListener("click", downloadNotes);
  window.addEventListener("storage", takeOverNotes);
  window.addEventListener("beforeunload", (event) => {
    if (hasDraft() || (!isKept && notes.length)) { event.preventDefault(); }
  });

  changed();
  follow();
}());

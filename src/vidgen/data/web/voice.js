// vidgen's voice helper for a `web` scene with `voice_data: true`. Run by Chromium after vidgen's own
// page script, only on pages of such scenes: it turns the levels Python measured (`info.voice`) into
// `ctx.voice`. Every value is the one of the video frame the time falls on; without `t`, of the frame
// being drawn (vidgen's clock).
(() => {
  if (window.top !== window) return;
  const run = window.__vidgen;
  if (!run || typeof run.start !== 'function') return;

  function build(raw) {
    const lines = raw.beats;
    const frame = (t) => Math.round((t === undefined ? performance.now() / 1000 : t) * raw.fps);
    const sounds = (line, n) => n >= line.first && n < line.first + line.levels.length;
    const named = (name) => {
      if (raw.voices.includes(name)) return lines.filter((line) => line.voice === name);
      const line = lines.find((l) => l.id === name);
      if (line) return [line];
      throw new Error(`ctx.voice.level: no voice or beat '${name}' (voices: ${raw.voices.join(', ')}; beats: ${lines.map((l) => l.id).join(', ') || 'none'})`);
    };
    return Object.freeze({
      // 0 to 1: the loudest line sounding at scene time t, or the loudest of one voice, or of one beat.
      level(t, name) {
        const n = frame(t);
        return (name === undefined ? lines : named(name)).reduce((top, line) => (sounds(line, n) ? Math.max(top, line.levels[n - line.first]) : top), 0);
      },
      // The ids of the beats sounding at scene time t, in the scene's order.
      talking(t) { const n = frame(t); return lines.filter((line) => sounds(line, n)).map((line) => line.id); },
    });
  }

  const start = run.start;
  run.start = function (info) {
    if (info && info.voice) info = { ...info, voice: build(info.voice) };
    return start.call(this, info);
  };
})();

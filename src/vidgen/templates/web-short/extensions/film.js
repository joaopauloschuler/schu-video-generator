// Draws the film at t, in seconds. Several browsers draw parts of it at once: keep nothing from frame to frame.
import cues from "./cues.json" with {type: "json"};
import {track} from "vidgen/motion";

const top = track([[cues.jump, 45], [(cues.jump + cues.land) / 2, 30, "out"], [cues.land, 45, "in"]]);  // [time, % of the height, ease]

export function frame(t, ctx) {
  const g = ctx.canvas.getContext("2d"), w = ctx.width / 100, h = ctx.height / 100;  // 1 % of the page: right at every size
  const open = ctx.voice.level(t);          // 0 to 1, how loud the voices are (one of them: level(t, "teller")); the times of the lines are in ctx.beats
  g.clearRect(0, 0, ctx.width, ctx.height);
  g.fillStyle = "#888";
  g.fillRect(35 * w, top(t) * h, 30 * w, 8 * h);
  g.clearRect(42 * w, (top(t) + 5 - 1.5 * open) * h, 16 * w, 3 * open * h);  // the mouth: a hole in the box
}

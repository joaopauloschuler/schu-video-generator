// vidgen/journey · A game supplies poses in metres (+Y up, forward −Z), radians
// and simulation seconds. A web scene calls journey(data).at(seconds) in any order.
const VERSION = 1, MAX_SECONDS = 120, MAX_FRAMES = 2048;
const LAKE_LIMIT = 1000;
const motion = ["x", "y", "z", "vx", "vy", "vz", "pitch"];
const lakeMotion = [...motion, "speed", "steer", "travel"];
const identifier = value => typeof value === "string" && /^[a-z][a-z0-9-]{0,47}$/.test(value);
const land = mode => mode === "rover" || mode === "racer";
const within = (x, min, max) => Number.isFinite(x) && min <= x && x <= max;
const pulses = x => Number.isInteger(x) && within(x, 0, 5);

function check(ok, field) {
  if (!ok) throw new Error("vidgen/journey: invalid " + field);
}

function fields(value, keys, name) {
  check(value && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key)), name);
}

function location(p, name, limit = LAKE_LIMIT) {
  check(["x", "y", "z"].every(key => within(p[key], -limit, limit)) &&
    within(p.yaw, -1e9, 1e9), name);
}

function lakePose(p, name) {
  check(within(p.steer, -1, 1) && within(p.travel, -1e12, 1e12) && within(p.speed, -1000, 1000), name + " motion");
  check(Number.isInteger(p.month) && within(p.month, 0, 1e12) && typeof p.frozen === "boolean" &&
    pulses(p.greeting), name + " environment");
  const {mode, parked, dive} = p;
  if (land(mode)) check(parked === null, name + " parked vehicle");
  else {
    check(mode === "hike" || mode === "sub", name + " mode");
    fields(parked, ["mode", "x", "y", "z", "yaw", "travel"], name + " parked vehicle");
    check(land(parked.mode) && within(parked.travel, -1e12, 1e12), name + " parked vehicle");
    location(parked, name + " parked vehicle");
  }
  if (mode === "sub") {
    fields(dive, ["seconds", "response", "districtCount", "sent", "sentAt", "litAt", "matched"], name + " dive");
    const {seconds, response, districtCount, sent, sentAt, litAt, matched} = dive;
    check(within(seconds, 0, 1e9) && pulses(response) && response > 0 && pulses(matched) &&
      Number.isInteger(districtCount) && within(districtCount, 1, 32) &&
      pulses(sent) && (sent ? within(sentAt, 0, seconds) : sentAt === null) &&
      (litAt === null || within(litAt, 0, seconds)), name + " lamps");
  } else check(dive === null, name + " dive");
  return Object.freeze({...p, parked: parked && Object.freeze({...parked}), dive: dive && Object.freeze({...dive})});
}

/** Validate and copy a v1 recording. Other scenes use mode, x/y/z, vx/vy/vz, yaw and pitch.
 * Equal times preserve both sides of a cut, with the last pose visible. */
export function journey(data, scene = "glass-lake") {
  fields(data, ["version", "scene", "frames"], "recording");
  check(data.version === VERSION, "version");
  check(identifier(scene) && data.scene === scene, "scene");
  const lake = scene === "glass-lake";
  const limit = lake ? LAKE_LIMIT : Number.MAX_SAFE_INTEGER;
  const continuous = lake ? lakeMotion : motion;
  const keys = ["time", "cut", "mode", "yaw", ...continuous];
  if (lake) keys.push("parked", "month", "frozen", "greeting", "dive");
  check(Array.isArray(data.frames) && within(data.frames.length, 1, MAX_FRAMES), "frame count");
  const frames = Object.freeze(Array.from(data.frames, (p, i) => {
    const name = "frame " + i, prev = data.frames[i - 1];
    fields(p, keys, name);
    location(p, name, limit);
    check(identifier(p.mode) && typeof p.cut === "boolean" && within(p.pitch, -Math.PI, Math.PI) &&
      ["vx", "vy", "vz"].every(key => within(p[key], -limit, limit)), name + " motion");
    check(within(p.time, 0, MAX_SECONDS) && (i ? p.time >= prev.time : p.time === 0), name + " time");
    check(!i || p.cut || (p.time > prev.time && p.mode === prev.mode), name + " cut");
    return lake ? lakePose(p, name) : Object.freeze({...p});
  }));
  const duration = frames.at(-1).time;
  function at(seconds) {
    check(Number.isFinite(seconds), "seek time");
    const time = Math.max(0, Math.min(duration, seconds));
    let lo = 0, hi = frames.length;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (frames[mid].time <= time) lo = mid;
      else hi = mid;
    }
    const a = frames[lo], b = frames[hi];
    if (a.time === time) return a;
    const pose = {...a, time, cut: false};
    if (!b.cut) {
      const u = (time - a.time) / (b.time - a.time);
      for (const key of continuous) pose[key] += (b[key] - a[key]) * u;
      const turn = b.yaw - a.yaw;
      pose.yaw += Math.atan2(Math.sin(turn), Math.cos(turn)) * u;
      if (a.dive) pose.dive = {...a.dive, seconds: a.dive.seconds + (b.dive.seconds - a.dive.seconds) * u};
    }
    return pose;
  }
  return {scene, duration, frames, at};
}

/** Sample at 10 Hz. readPose(previous, dt) supplies a fresh data-only pose. Call cut(change) for a jump. */
export function journeyRecorder(scene, readPose) {
  const frames = [];
  let elapsed = 0, next = 0;
  const seconds = t => Math.round(t * 1e6) / 1e6;
  function sample(cut = false) {
    const time = seconds(elapsed);
    if (!cut && frames.at(-1)?.time === time) cut = frames.pop().cut;
    const prev = cut ? null : frames.at(-1);
    const pose = readPose(prev, prev ? time - prev.time : 0);
    frames.push({...pose, time, cut});
    while (frames.length > MAX_FRAMES || seconds(time - frames[0].time) > MAX_SECONDS) frames.shift();
    next = time + .1;
  }
  function reset() {
    elapsed = frames.length = 0;
    sample(true);
  }
  reset();
  return {
    reset, sample,
    step(dt) {
      check(within(dt, 0, MAX_SECONDS), "step");
      elapsed += dt;
      if (seconds(elapsed) >= next - 1e-8) sample();
    },
    cut(change) {
      sample();
      change();
      sample(true);
    },
    get duration() { return Math.min(MAX_SECONDS, seconds(elapsed - frames[0].time)); },
    snapshot() {
      sample();
      const start = frames[0].time;
      const data = {version: VERSION, scene, frames: frames.map((p, i) =>
        ({...p, time: seconds(p.time - start), cut: !i || p.cut}))};
      return {...data, frames: journey(data, scene).frames};
    },
  };
}

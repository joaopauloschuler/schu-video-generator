import { clamp } from './departure.mjs';
import { PROXIMA_SITES, PROXIMA_STRIP, proximaHeight } from './proxima-world.mjs';

const DEG = Math.PI / 180;
const CRUISE = 42, ROTATE = 27, TURN = 12;
export const PROXIMA_CEILING = 360;
const approach = (value, target, step) => value + clamp(target - value, -step, step);
const angle = degrees => (degrees + 540) % 360 - 180;
const runwayError = heading => (heading + 90) % 180 - 90;

export function parkProximaPlane(f) {
  Object.assign(f, { stage: 'proximaStrip', x: 0, y: 110, heading: 180, speed: 0,
    vx: 0, vy: 0, climb: 0, altitude: 0, pitch: 0, bank: 0, throttle: 0, final: false });
}

/** The beam can be captured from either end, even on an unfinished survey. */
export function proximaApproach(f) {
  const y = Math.abs(f.y), turn = angle((f.y > 0 ? 180 : 0) - f.heading);
  const capture = y >= 650 && Math.abs(f.x) <= Math.min(450, y * 0.4) &&
    Math.abs(turn) <= 42 && f.altitude >= 48 && f.altitude <= Math.min(200, y * 0.18);
  return { capture, turn };
}

export function proximaFlightTarget(f) {
  const site = PROXIMA_SITES.find(s => s.bit < 4 && !(f.samples & s.bit));
  if (!f.final && site) return site;
  if (f.final || proximaApproach(f).capture) return { ...PROXIMA_STRIP, name: 'Runway', radius: 18 };
  return { name: 'Approach', x: 0, y: f.y < 0 ? -1250 : 1250, radius: 210 };
}

export function proximaScan(f) {
  const clearance = f.altitude - proximaHeight(f.x, f.y);
  if (f.shutters || f.final || clearance < 35 || clearance > 130) return;
  return PROXIMA_SITES.find(s => s.bit < 4 && !(f.samples & s.bit) &&
    Math.hypot(f.x - s.x, f.y - s.y) <= s.radius);
}

export function proximaTakeoff(f, up, dt) {
  f.throttle = up > 0 ? 1 : 0;
  f.speed = approach(f.speed, up > 0 ? ROTATE : 0, 9 * dt);
  f.y -= f.speed * dt;
  f.vy = -f.speed;
  if (f.y < -PROXIMA_STRIP.halfLength) f.result = 'Runway overrun';
  else if (f.speed >= ROTATE) Object.assign(f, { stage: 'proximaFlight', altitude: 1, climb: 6, pitch: 12 });
}

function touch(f) {
  f.altitude = proximaHeight(f.x, f.y);
  if (Math.abs(f.x) > PROXIMA_STRIP.halfWidth || Math.abs(f.y) > PROXIMA_STRIP.halfLength) {
    f.result = 'Proxima terrain strike';
  } else if (f.speed > 31 || f.climb < -3 || Math.abs(f.bank) > 15 || Math.abs(runwayError(f.heading)) > 15) {
    f.result = 'Hard landing';
  } else {
    // Ground crew return the aircraft to the north stand after rollout.
    f.landings++;
    parkProximaPlane(f);
    return 'landed';
  }
}

/** Pilot the unassisted circuit. Holding E inside the approach cone tracks the localizer and glideslope. */
export function flyProximaPlane(f, { right = 0, up = 0, forward }, dt) {
  if (!(dt > 0)) return;
  f.final = forward > 0 && (f.final || proximaApproach(f).capture);
  let turn = right * TURN;
  let climb = up * 14;
  if (f.final) {
    const intercept = Math.atan2(-f.x, -0.45 * f.y) / DEG;
    const correction = Math.abs(f.y) > 30 ? angle(intercept - f.heading) : -runwayError(f.heading);
    turn = clamp(correction / dt, -TURN, TURN);
    const slope = 0.12 * Math.max(0, Math.abs(f.y) - 50);
    climb = f.altitude < 10 ? -2 : clamp((slope - f.altitude) * 0.85 - 2, -12, 0);
  } else if (!up && f.altitude < 65) climb = Math.min(10, 65 - f.altitude);
  f.throttle = f.final ? 0.25 : 0.8;
  f.speed = approach(f.speed, f.final ? 26 : CRUISE, 5 * dt);
  f.heading = (f.heading + turn * dt + 360) % 360;
  f.bank = approach(f.bank, Math.atan(turn * DEG * f.speed / 11) / DEG, 60 * dt);
  f.vx = Math.sin(f.heading * DEG) * f.speed;
  f.vy = Math.cos(f.heading * DEG) * f.speed;
  f.x += f.vx * dt;
  f.y += f.vy * dt;
  f.climb = approach(f.climb, climb, 8 * dt);
  f.altitude = Math.min(PROXIMA_CEILING, f.altitude + f.climb * dt);
  if (f.altitude === PROXIMA_CEILING) f.climb = 0;
  f.pitch = Math.atan2(f.climb, f.speed) / DEG;
  if (f.altitude <= proximaHeight(f.x, f.y)) return touch(f);
  if (Math.hypot(f.x, f.y) > 5000) f.result = 'Beyond radio range';
}

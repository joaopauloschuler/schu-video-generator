// The ascent uses flight-path hold. Pilot controls run in real time even when
// the air gets thin and the simulation speeds up.
import { RUNWAY, RUNWAY_WIDTH, RUNWAY_Z } from '../../src/vidgen/data/web/modules/planet-shipyard.js';
export { RUNWAY, RUNWAY_WIDTH };
export const ROTATE = 80;
export const ORBIT_ALTITUDE = 150000;
export const ORBIT_SPEED = 7700;
const DEG = Math.PI / 180;
export const clamp = (x, min, max) => Math.max(min, Math.min(max, x));

export function departure() {
  return {
    stage: 'runway', speed: 0, altitude: 0, pitch: 0, bank: 0, throttle: 0,
    distance: 0, crossTrack: 0, orbitTime: 0,
  };
}

export const atStation = ({ stage }) => ['orbit', 'service', 'undock'].includes(stage);

// Distance starts at the threshold and increases northward. At Kestrel the
// camera travels with the station while the docking gates stay local.
export function runwayPosition(flight) {
  const { crossTrack, altitude, distance, speed, elapsed, orbitTime } = flight;
  // Follow Kestrel's orbit through the short burn until guidance sets the entry distance.
  const coastSpeed = flight.stage === 'burn' ? ORBIT_SPEED : atStation(flight) ? speed : 0;
  const coast = coastSpeed ? (elapsed - orbitTime) * coastSpeed * timeScale(flight) : 0;
  return [crossTrack, altitude, RUNWAY_Z - distance - coast];
}

export function departing(flight) {
  return ['runway', 'climb', 'insertion'].includes(flight.stage);
}

export function timeScale({ altitude }) {
  return 1 + 11 * clamp(altitude / 2000, 0, 1);
}

export function level(angle, rate) {
  return angle - clamp(angle, -rate, rate);
}

/** Advance a simplified assisted spaceplane in metres, seconds and degrees. */
export function flyDeparture(flight, controls, dt) {
  const { right = 0, up = 0, forward = 0, brake = false, level: leveling = brake,
    assist = true, rudder, jets } = controls;
  const ground = flight.stage === 'runway';
  const seconds = dt * timeScale(flight);
  flight.elapsed += dt;
  flight.throttle = controls.throttle ?? (brake && ground ? 0 : clamp(flight.throttle + forward * dt, 0, 1));
  const rotate = !ground || flight.speed >= ROTATE;
  flight.pitch = !rotate ? 0 : leveling ? level(flight.pitch, 30 * dt) :
    clamp(flight.pitch + up * 30 * dt, ground ? 0 : -20, ground ? 10 : 35);
  flight.bank = ground ? 0 : leveling || (assist && !right) ? level(flight.bank, 40 * dt) :
    clamp(flight.bank + right * 35 * dt, -45, 45);

  const density = Math.exp(-flight.altitude / 8000);
  const gravity = 9.81 * (6371000 / (6371000 + flight.altitude)) ** 2;
  const pitch = flight.pitch * DEG;
  const bank = flight.bank * DEG;
  const drag = 0.00007 * density * flight.speed ** 2;
  const resistance = ground ? (brake ? 16 : 0.8) : gravity * Math.sin(pitch);
  const thrust = flight.throttle * 27;
  if (flight.odyssey) {
    flight.missionTime += seconds;
    flight.propellant -= (thrust + (jets?.cost ?? 0)) * seconds;
  }
  const airbrake = !ground && controls.airbrake ? 2 : 0;
  const acceleration = thrust + (jets?.forward ?? 0) - drag - resistance - airbrake;
  flight.speed = clamp(flight.speed + acceleration * seconds, 0, 7900);

  const travel = flight.speed * seconds;
  flight.distance += travel * Math.cos(pitch);
  if (ground) {
    flight.crossTrack += (rudder ?? right * 0.18) * travel;
    if (Math.abs(flight.crossTrack) > RUNWAY_WIDTH/2) flight.result = 'Left runway';
    else if (flight.distance >= RUNWAY) flight.result = 'Runway overrun';
    else if (flight.speed >= ROTATE && flight.pitch >= 7) flight.stage = 'climb';
    return;
  }

  // At low speed the wings lose lift. Banking redirects some lift sideways.
  const lift = clamp((flight.speed / ROTATE) ** 2, 0, 1);
  flight.altitude += travel * (Math.sin(pitch) * Math.cos(bank) - (1 - lift) * 0.6)
    - (1 - lift) * 10 * seconds + (jets?.rise ?? 0) * seconds;
  flight.crossTrack += travel * (Math.sin(bank) * 0.25 + (rudder ?? 0)) + (jets?.drift ?? 0) * seconds;
  if (flight.altitude <= 0) {
    flight.altitude = 0;
    flight.result = 'Ground impact';
  } else if (flight.altitude > 300000) {
    flight.result = 'Overshot orbit';
  } else if (flight.altitude >= ORBIT_ALTITUDE) {
    flight.stage = 'insertion';
    if (Math.abs(flight.pitch) <= 5 && Math.abs(flight.bank) <= 5 && flight.speed >= ORBIT_SPEED) {
      // Navigation takes out the remaining radial velocity. From here the pilot
      // controls motion relative to the station in the docking camera.
      flight.stage = 'orbit';
      flight.orbitTime = flight.elapsed;
      flight.throttle = 0;
    }
  } else flight.stage = 'climb';
}

/** One actionable cue for each part of the launch, including recoverable errors. */
export function departureCue(flight) {
  const { stage, speed, pitch, throttle, bank } = flight;
  if (stage === 'runway') {
    if (Math.abs(flight.crossTrack) > 15) {
      const turn = flight.crossTrack > 0 ? 'Q · Steer left' : 'E · Steer right';
      return { message: turn + ' toward the centerline', warning: true };
    }
    if (speed >= ROTATE) return { message: 'Rotate now · Hold S to pitch up to 30°', warning: true };
    return { message: throttle < 0.99 ? 'Hold + for power · At 80 m/s hold S to lift off' : 'Runway 36 · At 80 m/s hold S to lift off' };
  }
  if (stage === 'insertion' && (Math.abs(pitch) > 5 || Math.abs(bank) > 5)) {
    return { message: 'Hold Level (Space) for orbit', warning: true };
  }
  if (throttle < 0.99) return { message: 'Hold + for full power', warning: speed < ROTATE };
  if (stage === 'insertion') return { message: 'Hold level · Accelerate to 7,700 m/s for orbit' };
  if (pitch < 20) return { message: 'Hold S to pitch up to 30°', warning: pitch < 0 };
  return { message: 'Climb to 150 km · Then hold Level (Space)' };
}

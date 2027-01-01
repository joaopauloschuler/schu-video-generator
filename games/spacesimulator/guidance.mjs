import { CAPTURE_ANGLE, LIMITS, activeGate, practiceLimits, brakeForecast, coastProjection, nextGateOutOfReach,
  overLimit, stopPoint, targetFrame, telemetry } from './flight.mjs';
import { departing, ROTATE } from './departure.mjs';
import { LANDING, inEntryCorridor, returning } from './return.mjs';
import { committed } from './mountain.mjs';
import { PAD, cargoMetrics, lunar } from './lunar.mjs';
import { SITE as MARS_SITE, marsLanding } from './mars-flight.mjs';
import { ICE_SITE, iceLanding } from './europa-ice.mjs';
import { TITAN_LANDING } from './titan-flight.mjs';
import { PROXIMA_PAD } from './proxima-world.mjs';
import { missionTime } from './missions.mjs';

const WARNING_SECONDS = 0.5;
const ALIGNMENT_ADVICE_SECONDS = 3;
const PRACTICE_WARNING = { message: 'Brake now · Stay in the practice area', warning: true };

export function rewindCue(flight, cue, orbit) {
  const { stage, elapsed, armed } = flight;
  if (stage === 'proximaBrake' && flight.brakeRange) return { message: 'Rewound · Press Space to resume the fusion brake' };
  if (stage === 'proximaBrake' && flight.brakeArmed) return { message: 'Rewound · Space resumes the timer and fires inside the green band' };
  if (stage === 'titanClimb') return { message: 'Rewound · Tap E to resume the guided climb' };
  if (['moonClimb', 'marsClimb', 'europaClimb'].includes(stage)) {
    return { message: 'Rewound · Press Space to resume the guided climb' };
  }
  if (stage === 'marsChute') return { message: 'Rewound · Press Space to resume descent' };
  if (orbit) {
    const needsAction = !armed && (orbit.windowOpen || stage === 'match');
    const resume = !elapsed || needsAction ? '' : stage === 'match' ? 'Space to resume · ' : 'Q to resume · ';
    return { ...cue, message: 'Rewound · ' + resume + cue.message };
  }
  if (stage === 'burn') {
    const action = inEntryCorridor(flight.burn) ? 'Press Space to coast into reentry' : cue.message;
    return { ...cue, message: 'Rewound · ' + action };
  }
  return { message: committed(flight) ? 'Rewound · Press Space to coast' : 'Rewound · Press a flight control to resume' };
}

/** Show small violations even when rounding would hide them. */
export function reading(value, limit) {
  const exceeded = overLimit(value, limit);
  const rounded = value.toFixed(2);
  const text = exceeded && rounded === limit.toFixed(2) ? '>' + rounded : rounded;
  return { text, exceeded };
}

/** Freeze the landing checks at wheel contact, even after a long rollout. */
export function debrief(flight, pose) {
  if (flight.stage === 'proximaDescent') {
    const { x, y, radius } = PROXIMA_PAD;
    const contact = cargoMetrics({ x: flight.x - x, y: flight.y - y, vx: flight.vx, vy: flight.vy, sink: -flight.climb });
    return report(flight, 'Dusk pad', contact, { offset: radius, drift: 1, sink: 2.2 });
  }
  if (flight.result === 'Hard splashdown') {
    const { speed, sink, bank } = TITAN_LANDING;
    return report(flight, 'Kraken Mare', { speed: flight.speed, sink: -flight.climb, bank: Math.abs(flight.bank) },
      { speed, sink, bank });
  }
  if (lunar(flight)) return report(flight, 'Cargo pad', cargoMetrics(flight), PAD);
  if (flight.stage === 'marsDescent') return report(flight, 'Mars lakebed', marsLanding(flight), MARS_SITE);
  if (flight.stage === 'europaDescent') return report(flight, 'Europa ice', iceLanding(flight), ICE_SITE);
  if (returning(flight)) {
    const { touchdownSpeed: speed, touchdownBank: bank, touchdownOffset: offset, sink } = flight;
    return report(flight, 'Touchdown', { speed, bank, offset, sink }, LANDING);
  }
  const practice = flight.result === 'Out of range';
  const gate = flight.result === 'Missed gate' && activeGate(flight);
  const data = { ...telemetry(gate ? targetFrame(flight) : flight), range: flight.range };
  const limits = gate ? { offset: gate.radius } : practice ? practiceLimits(flight) : LIMITS;
  const event = gate ? gateLabel(flight) : practice ? 'Practice limits' : `Range ${flight.range.toFixed(2)} m`;
  if (pose && !gate && !practice) {
    return report(flight, event, { ...data, angle: pose.angle }, { ...limits, angle: CAPTURE_ANGLE });
  }
  return report(flight, event, data, limits);
}

function report(flight, event, data, limits) {
  const checks = {};
  for (const [name, limit] of Object.entries(limits)) {
    checks[name] = { ...reading(data[name], limit), limit: limit.toFixed(2) };
  }
  const time = (flight.odyssey ? 'Pilot time ' : 'Flight time ') + missionTime(flight).toFixed(2) + ' s';
  return { caption: `${time} · ${event}`, checks };
}

export function gateLabel(flight) {
  return `Gate ${flight.gateIndex + 1}/${flight.gates.length}`;
}

// While coasting, the predicted stop moves at the current velocity.
// Only count down on axes still approaching the centerline.
function secondsToBrake(position, velocity, stop) {
  if (position * velocity >= 0) return Infinity;
  return -stop / velocity;
}

// Coasting before braking shifts the stop point by velocity times the delay.
function leavingPracticeArea(flight, stop) {
  const { vx, vy, closing } = flight;
  const limits = practiceLimits(flight);
  if (closing < 0 && overLimit(stop.range - closing * WARNING_SECONDS, limits.range)) return true;
  // Even tangential motion can carry the craft outside the circular boundary.
  const offset = Math.hypot(stop.x + vx * WARNING_SECONDS, stop.y + vy * WARNING_SECONDS);
  return overLimit(offset, limits.offset);
}

// From inside the alignment circle, the later root of |position + velocity*t| = radius is the exit.
function secondsToExit({ x, y, vx, vy }, offset, drift) {
  if (drift === 0) return Infinity;
  const dot = x * vx + y * vy;
  const gap = Math.max(0, LIMITS.offset ** 2 - offset ** 2);
  const root = Math.sqrt(dot ** 2 + drift ** 2 * gap);
  // Avoid subtracting nearly equal numbers when moving outward near the edge.
  return dot > 0 ? gap / (root + dot) : (root - dot) / drift ** 2;
}

export function formatTime(seconds) {
  if (overLimit(0.1, seconds)) return '<0.1 s';
  if (seconds >= 3600) return '≥1 h';
  return seconds.toFixed(seconds < 100 ? 1 : 0) + ' s';
}

function centerCue({ x, y }) {
  const direction = [
    Math.abs(x) > 0.24 && (x < 0 ? 'right' : 'left'),
    Math.abs(y) > 0.24 && (y < 0 ? 'up' : 'down'),
  ].filter(Boolean).join(' and ');
  return { message: `Move ${direction} to center the diamond` };
}

function gateCue(flight, gate, stop) {
  const target = targetFrame(flight);
  const { offset, closing, drift } = telemetry(target);
  const coast = coastProjection(target);
  if (leavingPracticeArea(flight, stop)) return PRACTICE_WARNING;
  if (closing > 0) {
    const contactTime = 'ETA ' + formatTime(coast.seconds);
    if (overLimit(coast.offset, gate.radius)) {
      if (stop.range < gate.range + closing * WARNING_SECONDS) {
        return { message: 'Brake now · On course to miss gate', warning: true, contactTime };
      }
    } else {
      if (stop.range < closing * WARNING_SECONDS) {
        return { message: 'Brake now · Too fast for final approach', warning: true, contactTime };
      }
      if (nextGateOutOfReach(flight, coast.seconds)) {
        return { message: `Brake now · Too fast for gate ${flight.gateIndex + 2}`, warning: true, contactTime };
      }
      return { message: 'On course · Coast through the gate', contactTime };
    }
  }
  if (overLimit(offset, gate.radius)) return centerCue(target);
  if (drift) return { message: 'Brake to hold gate alignment' };
  return { message: 'Aligned · Pulse forward through the gate' };
}

// Keep urgent braking warnings visible while teaching the current stick mode.
export function pilotCue(flight, pose, cue) {
  if (flight.result) return cue;
  if (departing(flight)) {
    const raisingNose = flight.stage === 'runway' ? flight.speed >= ROTATE : flight.pitch < 20;
    if (pose.translate && raisingNose && flight.stage !== 'insertion') {
      return { ...cue, message: 'Z to steer · ' + cue.message };
    }
    return cue;
  }
  const undocking = flight.stage === 'undock';
  if (undocking) {
    if (leavingPracticeArea(flight, stopPoint(flight))) return { ...cue, ...PRACTICE_WARNING };
    if (pose.throttle > 0) return { ...cue, message: 'Cut throttle (X) before backing away' };
  } else if (returning(flight) || cue.warning) return cue;
  if (overLimit(pose.angle, CAPTURE_ANGLE)) {
    return { ...cue, message: 'Hold Align (Space) · Face the port within ' + CAPTURE_ANGLE + '°', warning: true };
  }
  if (undocking) return pose.translate ? cue : { ...cue, message: 'Press Z for Translate · ' + cue.message };
  if (pose.throttle > 0) return { ...cue, message: 'X cuts power to coast · Hold B to brake' };
  if (!pose.translate && !flight.vx && !flight.vy && flight.closing <= 0) {
    return { ...cue, message: 'Z for Translate · ' + cue.message };
  }
  return cue;
}

export function flightCue(flight, { offset, drift, closing }, braking) {
  if (flight.result) return { message: '' };
  const gate = activeGate(flight);
  if (braking) {
    const forecast = brakeForecast(flight);
    if (!forecast) return { message: drift || closing ? 'Braking on all axes' : 'Holding position' };
    if (forecast.result === 'Out of range') {
      return {
        message: 'Braking · Leaving practice area',
        warning: true,
        contactTime: 'Exit ' + formatTime(forecast.seconds),
      };
    }
    if (forecast.result === 'Missed gate') {
      return { message: `Braking · Will miss gate ${forecast.gateIndex + 1}`,
        warning: true, contactTime: 'ETA ' + formatTime(forecast.seconds) };
    }
    const safe = forecast.result === (flight.odyssey ? 'Docked' : flight.goal ?? 'Docked');
    if (gate) return safe ? { message: 'Braking · On course through the gate' } :
      { message: 'Braking · Unsafe approach beyond gates', warning: true };
    return {
      message: `Braking · ${safe ? 'Docking' : forecast.result} predicted`,
      warning: !safe,
      contactTime: 'ETA ' + formatTime(forecast.seconds),
    };
  }

  const stop = stopPoint(flight);
  if (gate) return gateCue(flight, gate, stop);
  const tooFast = overLimit(closing, LIMITS.closing);
  if (tooFast && stop.range < Math.max(1, closing * 0.75)) {
    return { message: 'Brake now · Hold B to slow down', warning: true };
  }

  const excessDrift = overLimit(drift, LIMITS.drift);
  const coast = coastProjection(flight);
  const willMiss = overLimit(coast.offset, LIMITS.offset);
  if (closing > 0 && !tooFast && !excessDrift && !willMiss) {
    if (flight.oxygen !== undefined && coast.seconds >= flight.oxygen) {
      return { message: 'Oxygen will run out before contact · Shorten the approach', warning: true };
    }
    return { message: 'Ready for capture · Coast to the port', contactTime: 'ETA ' + formatTime(coast.seconds) };
  }
  if (coast.seconds <= WARNING_SECONDS) {
    if (willMiss) return { message: 'Brake now · On course to miss the port', warning: true };
    if (excessDrift) return { message: 'Brake now · Excess drift at contact', warning: true };
  }
  if (leavingPracticeArea(flight, stop)) return PRACTICE_WARNING;
  if (excessDrift) {
    if (!overLimit(Math.hypot(stop.x, stop.y), LIMITS.offset)) {
      return { message: 'Brake now to stop over the port', warning: true };
    }
    const remaining = Math.min(
      secondsToBrake(flight.x, flight.vx, stop.x),
      secondsToBrake(flight.y, flight.vy, stop.y),
    );
    if (remaining <= 0) return { message: 'Brake now to limit overshoot', warning: true };
    if (remaining <= WARNING_SECONDS) return { message: 'Prepare to brake · Approaching center' };
  }
  if (overLimit(offset, LIMITS.offset)) return centerCue(flight);
  if (excessDrift) return { message: 'Hold Brake to cancel sideways drift' };
  if (tooFast) return { message: 'Slow to the closing limit before contact' };
  const exit = secondsToExit(flight, offset, drift);
  if (!overLimit(exit, WARNING_SECONDS)) {
    return { message: 'Brake now · Losing alignment', warning: true, contactTime: 'Exit ' + formatTime(exit) };
  }
  const exitSoon = !overLimit(exit, ALIGNMENT_ADVICE_SECONDS);
  if (closing <= 0) {
    const approachTime = flight.range / LIMITS.closing;
    if (exitSoon && overLimit(approachTime, exit)) {
      return { message: 'Brake to cancel drift before approach', contactTime: 'Exit ' + formatTime(exit) };
    }
    return { message: 'Aligned · Use short forward pulses to approach' };
  }
  const message = 'Drifting off target · Brake to cancel drift';
  return exitSoon ? { message, contactTime: 'Exit ' + formatTime(exit) } : { message };
}

export function guidance(flight, data, braking) {
  return flightCue(flight, data, braking).message;
}

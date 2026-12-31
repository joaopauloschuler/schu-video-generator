import {
  CORE_DEPTH, HANDOFF_TIME, SCAN_TIME, drillLayer, droneClearance, droneTarget, droneWind,
} from './mars-drone.mjs';

export function marsDroneLabels({ stage }) {
  if (stage === 'droneLand') return { Space: 'Land' };
  if (stage === 'droneDrill') return { Space: 'Drill' };
  return { KeyW: 'North', KeyA: 'West', KeyS: 'South', KeyD: 'East',
    KeyQ: 'Slow', KeyE: 'Boost', Space: stage === 'droneOut' ? 'Scan' : 'Dock' };
}

export function marsDroneHelp({ stage }) {
  if (stage === 'droneLand') return 'The scan found an ancient clay reservoir under a salt crust. Press Space to center the drone and land on the mineral seam.';
  if (stage === 'droneDrill') return 'Pulse Space for about a second at a time to drill through dust and salt into clay. Release to cool. If the bit overheats, let it cool to 25% before drilling again. The tube seals at 60 cm.';
  const goal = stage === 'droneOut' ? 'Hold Space in the gold ring for two seconds to hover and scan the seam.' :
    'Lift off with WASD. Hold Space inside the ring above the lander to transfer the sealed tube.';
  return 'WASD flies north, west, south and east. Hold + to boost or − to slow down. Release to hover. The drone follows the terrain and corrects for wind at rest. ' + goal;
}

export function marsDroneReport(flight) {
  if (flight.sampleDelivered) return 'The lander has the sealed 60 cm core of ancient clay.';
  if (flight.drillLocked) return 'The bit stopped before it could burn out. Release Space until the heat drops to 25%. The hole stays open.';
  return marsDroneHelp(flight);
}

function drillInstruments(flight) {
  const { drillLocked, drillHeat, coreDepth } = flight;
  const layer = drillLayer(coreDepth);
  const warning = drillLocked || drillHeat >= 76;
  const message = drillLocked ? 'Bit locked · Release Space to cool to 25%' :
    warning ? 'Release Space now · Cool the bit' : 'Pulse Space to drill · Release to cool';
  return { message, warning, metrics: [
    ['Depth', Math.floor(coreDepth), 'cm', 'Goal ' + CORE_DEPTH + ' cm'],
    ['Layer', layer.name, '', 'To ' + layer.bottom + ' cm'],
    ['Bit heat', Math.ceil(drillHeat), '%', drillLocked ? 'Cool to 25%' : 'Below 100%', warning],
    ['Core', Math.floor(coreDepth / CORE_DEPTH * 100), '%', 'Unsealed'],
  ] };
}

function directions(flight, target) {
  const { east, north, radius, inside } = target;
  if (Math.hypot(east, north) < radius - 0.6 || (inside && !target.speed)) {
    return flight.sampleSealed ? 'Hold Space to dock · Transfer tube' : 'Hold Space to hover and scan';
  }
  const key = Math.abs(north) > 2.4 ? (north > 0 ? 'W' : 'S') : (east > 0 ? 'D' : 'A');
  if (flight.sampleSealed && !flight.droneThrottle) return 'Core sealed · Hold ' + key + ' to lift off';
  return 'Hold ' + key + ' toward ' + (flight.sampleSealed ? 'lander' : 'seam') + ' · Release to hover';
}

export function marsDroneInstruments(flight) {
  const { stage, droneScan, droneLanding, sampleSealed, handoff } = flight;
  if (stage === 'droneDrill') return drillInstruments(flight);
  const target = droneTarget(flight);
  const wind = droneWind(flight);
  const altitude = ['Radar', droneClearance(flight).toFixed(1), 'm', 'Clearance'];
  if (stage === 'droneLand') {
    const message = droneLanding ? 'Centering · Landing on the seam' : 'Ancient clay reservoir · Space to land';
    return { message, warning: false, metrics: [
      ['Scan', 100, '%', 'Complete'], altitude, ['Mineral', 'Clay', '', 'Under salt'], ['Core', CORE_DEPTH, 'cm', 'Drill goal'],
    ] };
  }
  const progress = sampleSealed ? handoff / HANDOFF_TIME : droneScan / SCAN_TIME;
  const windSpeed = Math.hypot(wind.east, wind.north);
  return { message: directions(flight, target), warning: false, metrics: [
    [sampleSealed ? 'Lander' : 'Seam', target.distance.toFixed(1), 'm', '≤ ' + target.radius + ' m'],
    altitude, ['Speed', target.speed.toFixed(1), 'm/s', '− / +'],
    target.inside || progress ? [sampleSealed ? 'Dock' : 'Scan', Math.floor(100 * progress), '%', 'Hold Space'] :
      ['Wind', windSpeed.toFixed(1), 'm/s', sampleSealed ? 'Tube aboard' : 'Crosswind'],
  ] };
}

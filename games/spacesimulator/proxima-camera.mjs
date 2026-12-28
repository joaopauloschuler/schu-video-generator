import { clamp } from './departure.mjs';
import { PROXIMA_BUILD, PROXIMA_PAD, proximaHeight } from './proxima-world.mjs';

const rad = Math.PI / 180;

function landingFrame(f, focal, width, room) {
  const pad = PROXIMA_PAD;
  const x = (pad.x + f.x) / 2, y = (pad.y + f.y) / 2, altitude = (f.altitude + 4) / 2;
  const tilt = Math.atan((.13 + .23 * Math.exp(-f.altitude / 11)) * room / focal);
  const c = Math.cos(tilt), s = Math.sin(tilt);
  let range = 0;
  // Fit the ground circle and the lander independently. Look north even
  // during a sideways burn, so A and D always match screen directions.
  function fit(east, north, height, radius) {
    const z = (north-y)*c - (height-altitude)*s;
    const h = (north-y)*s + (height-altitude)*c;
    range = Math.max(range, radius-z + focal*Math.max((Math.abs(east-x)+radius)/(.45*width),
      (Math.abs(h)+radius)/(.435*room)));
  }
  fit(f.x, f.y, f.altitude+4, 5.2);
  for (const side of [-1,1]) fit(pad.x + side*8, pad.y + side*8, 0, 0);
  return { x, y, altitude, tilt, range, yaw: 0, center: .5 };
}

function follow(f, p, focal, width, room) {
  const pilot = f.stage === 'proximaStrip' || f.stage === 'proximaFlight';
  const radio = f.stage === 'proximaRadio';
  const yaw = pilot ? (f.heading - .22*f.bank) * rad : 0;
  const bank = Math.abs(Math.sin(f.bank*rad));
  const span = pilot ? Math.min(width*.58, room*(1.05-.46*bank)) : Math.min(width*.42,room*.39);
  const range = pilot ? 8 + 17*focal/span : 2.5 + (radio ? 7.4 : 3.5)*focal/span;
  const x = f.x + (pilot || radio ? 0 : clamp(.26*p.dx, -range*.16, range*.16));
  const y = f.y;
  const altitude = f.altitude + (radio ? 3.2 : pilot ? 1.9 : 1.3);
  let tilt = Math.atan((radio ? .15 : pilot ? .35 : .28)*room/focal);
  if (pilot) tilt -= .33*f.pitch*rad;
  // Crane the boom above the terrain when the rover traverses a steep ridge.
  for (let i = 1; i <= 8; i++) {
    const d = range*i/8;
    const h = proximaHeight(x - d*Math.sin(yaw), y - d*Math.cos(yaw));
    tilt = Math.max(tilt, Math.atan2(h+.85-altitude, d));
  }
  return { x, y, altitude, tilt, range, yaw, center: radio ? .61 : .66 };
}

/** Camera and HUD layout in CSS pixels. Coordinates are east, north and metres above datum. */
export function proximaCamera(f, p, view, width, height) {
  const room = Math.max(1, view.up + view.down);
  const across = Math.max(1, Math.min(width, 2*view.left, 2*view.right));
  const focal = Math.max(height*.42, width*.32, Math.min(.94*height, room*.98));
  const shot = f.stage === 'proximaDescent' ? landingFrame(f, focal, across, room) : follow(f,p,focal,across,room);
  const { x, y, altitude, tilt, range, yaw, center } = shot;
  const d = range * Math.cos(tilt);
  const eye = { x: x-d*Math.sin(yaw), y: y-d*Math.cos(yaw), altitude: altitude + range*Math.sin(tilt) };
  const centerY = view.centerY - view.up + center*room;
  return { eye, tilt, yaw, centerY, focal, room, across, center };
}

/** Hide parked equipment when it crosses the rover camera's line of sight. */
export function obscuresRover(f, { eye }, x, y, radius) {
  if (f.stage !== 'proximaRover' && f.stage !== 'proximaRadio') return false;
  const nearY = clamp(y, eye.y, f.y);
  const nearX = f.x + (eye.x - f.x)*(nearY - f.y)/(eye.y - f.y);
  return Math.hypot(nearX - x, nearY - y) < radius;
}

/** Leave a clear lane at all construction markers, including the entrance to the lab. */
export function outpostSite(index) {
  const { x, y } = PROXIMA_BUILD[index];
  return { x, y: y + 16 };
}

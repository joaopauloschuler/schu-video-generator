import { chartContext } from './orbit-map.mjs';
import { ALERT, GOLD, ICE, MINT, label, ring, stroke, transferScale } from './transfer-chart.mjs';

const TAU = 2 * Math.PI;
const center = { x: 0, y: 0 };

function arc(ctx, radius, fraction, color) {
  ctx.beginPath();
  ctx.arc(0, 0, radius, -TAU / 4, TAU * (fraction - .25));
  stroke(ctx, color, 3);
}

function collar(ctx, f, p, { x, y, r }, font) {
  ctx.translate(x, y);
  ring(ctx, center, r, ICE + 'ac', 1.5);
  ctx.fillStyle = '#021126cb';
  ctx.fill();
  arc(ctx, r, 1 - f.collarGap, MINT);
  const unit = r / 5.45;
  ctx.beginPath();
  for (let i = 0; i < 24; i++) {
    const a = i * TAU / 24, inner = i % 6 ? .92 : .12;
    ctx.moveTo(r * inner * Math.sin(a), r * inner * Math.cos(a));
    ctx.lineTo(r * Math.sin(a), r * Math.cos(a));
  }
  stroke(ctx, ICE + '94');
  ring(ctx, center, unit * .4, MINT, 2);
  ctx.save();
  ctx.translate(f.trimX * unit, -f.trimY * unit);
  ctx.rotate(f.collarRoll * TAU / 24);
  const color = p.ready ? MINT : GOLD;
  ring(ctx, center, unit * .81, color, 2);
  ctx.beginPath();
  ctx.moveTo(0, -unit * 1.45);
  ctx.lineTo(0, -unit * .75);
  ctx.moveTo(-unit * 1.32, 0);
  ctx.lineTo(unit * 1.32, 0);
  stroke(ctx, color, 2);
  ctx.restore();
  if (r > 53) label(ctx, 0, r * .76, f.collarRoll * 15 + '°', color, font);
}

function sectors(ctx, p, { step: s, shield, dust }, font) {
  const color = p.ready ? MINT : GOLD;
  ctx.beginPath();
  for (let i = -2.5; i <= 2.5; i++) {
    ctx.moveTo(i * s, -1.5 * s);
    ctx.lineTo(i * s, 1.5 * s);
  }
  for (let i = -1.5; i <= 1.5; i++) {
    ctx.moveTo(-2.5 * s, i * s);
    ctx.lineTo(2.5 * s, i * s);
  }
  stroke(ctx, ICE + '88', 1.2);
  ctx.fillStyle = color + '2d';
  ctx.fillRect(dust.x - s / 2, dust.y - s / 2, s, s);
  ctx.strokeStyle = color;
  ctx.lineWidth = 2.5;
  ctx.strokeRect(dust.x - s / 2, dust.y - s / 2, s, s);
  ctx.save();
  ctx.translate(shield.x, shield.y);
  ctx.beginPath();
  for (const [x, y] of [[0,-.28],[.22,-.19],[.18,.12],[0,.28],[-.18,.12],[-.22,-.19]]) {
    ctx.lineTo(x * s, y * s);
  }
  ctx.closePath();
  ctx.fillStyle = '#4dfddc68';
  ctx.fill();
  stroke(ctx, MINT, 2.5);
  ctx.restore();
  ctx.translate(dust.x, dust.y);
  arc(ctx, .38 * s, p.secondsLeft / 5, color);
  if (!p.ready) label(ctx, 0, 0, '!', GOLD, font * 1.6);
  if (s > 43) label(ctx, 0, -dust.y - 1.75 * s, p.ready ? 'COVERED' : 'DUST', color, font);
}

/** Widen each encounter around the orbit crossing. On narrow displays pan the ship
 * away from the planet so both silhouettes clear the steering scale. */
export function departureFrame({ sunAU }, { size, span, width }) {
  const narrow = Math.min(1, Math.max(0, (1.7 - width / size) / .7));
  const pass = (orbit, side, radius) => {
    const delta = Math.sqrt(sunAU - 1) - Math.sqrt(orbit - 1);
    const near = Math.exp(-delta * delta), sweep = Math.tanh(delta);
    return { x: span * (side * (.44 - .14 * narrow) - .08 * sweep),
      y: size * (.045 + .2 * sweep), radius: span * radius * near, near };
  };
  const saturn = pass(9.6, -1, .122), neptune = pass(30.1, 1, .157);
  const sun = { x: -.39 * span, y: -.37 * size, radius: Math.max(.7, .065 * size / Math.sqrt(sunAU)) };
  return { saturn, neptune, sun, pan: narrow * size * (.15 * saturn.near - .12 * neptune.near),
    scale: 1 - .28 * narrow * (saturn.near + neptune.near) };
}

function beamScale(ctx, f, p, width, font) {
  const unit = width / 6.4;
  const x = unit * p.targetX, color = p.ready ? MINT : ALERT;
  ctx.fillStyle = '#03142cce';
  ctx.fillRect(-width / 2, -8, width, 16);
  ctx.fillStyle = ICE + '72';
  ctx.fillRect(x - 1.2 * unit, -8, 2.4 * unit, 16);
  ctx.fillStyle = ICE;
  ctx.fillRect(x - 1, -8, 2, 16);
  label(ctx, x, -font * 1.45, 'LASER', ICE, font);
  ctx.translate(f.trimX * unit, 0);
  ctx.beginPath();
  ctx.moveTo(0, -10);
  ctx.lineTo(8, 10);
  ctx.lineTo(0, 7);
  ctx.lineTo(-8, 10);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
  stroke(ctx, '#03142c', 1.5);
}

/** Same centre and scale as the ship camera, including during recorder seeks. */
export function crossingMap(canvas, view, f, p, frame) {
  const { ctx } = chartContext(canvas, view);
  const { walk, font, grid, height, span } = frame;
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  if (p.module) collar(ctx, f, p, frame.collar, font);
  else if (grid) sectors(ctx, p, grid, font);
  else if (walk) {
    const r = walk.ppm * .65;
    ctx.translate(walk.x, walk.y);
    const color = p.ready ? MINT : GOLD;
    ring(ctx, center, r, '#061324b8', 4);
    ring(ctx, center, r, color, 2, [6, 3]);
    if (!f.patched) arc(ctx, r + 3, p.progress, MINT);
    label(ctx, 0, -r - font - (p.ready ? .54 * walk.ppm : 0), f.patched ? 'AIRLOCK' : 'LEAK', color, font);
  } else {
    const width = Math.min(368, span * .76);
    ctx.translate(0, height / 2 - font * 1.38);
    if (f.stage === 'proximaBeam') beamScale(ctx, f, p, width, font);
    else if (f.stage === 'proximaBrake' && !f.brakeRange) {
      const t = Math.min(1, f.crossingTime / 8);
      ctx.fillStyle = '#021126c9';
      ctx.fillRect(-width / 2, -6, width, 12);
      ctx.fillStyle = MINT + '80';
      ctx.fillRect(-width / 8, -6, width * 5 / 8, 12);
      ctx.fillStyle = p.ready ? MINT : GOLD;
      ctx.fillRect(width * (t - .5) - 2, -10, 4, 20);
      label(ctx, 0, -font * 1.65, p.ready ? 'BRAKE NOW' : 'BRAKING WINDOW', p.ready ? MINT : ICE, font);
    } else if (f.stage === 'proximaSail') transferScale(ctx, 'LIGHT SAIL', width, font, p);
  }
  ctx.restore();
}

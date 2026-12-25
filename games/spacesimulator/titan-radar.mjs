import { chartContext } from './orbit-map.mjs';
import { GOLD, MINT, ICE, label, ring, shipMarker, stroke } from './transfer-chart.mjs';
import { titanNavigation } from './titan-flight.mjs';
import { TITAN_GRID, titanDiscovered, titanMapped } from './titan-survey.mjs';
import { carrierAt, TITAN_SITES, titanHeight, titanWeather } from './titan-world.mjs';

const { size, step } = TITAN_GRID;
const radius = size * step / 2;

function buffer(pixels) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = pixels;
  return canvas.getContext('2d');
}

// Reveal the stored survey one cell at a time. Seeking back in a recording
// can also remove whole cells from the chart.
function chart() {
  const cell = 12;
  const ctx = buffer(cell * size);
  const tile = ctx.createImageData(cell, cell);
  let previous;
  return f => {
    if (previous?.titanRadar === f.titanRadar && previous.titanSeed === f.titanSeed) return ctx.canvas;
    for (let j = 0; j < size; j++) for (let i = 0; i < size; i++) {
      const x = step*i-radius, y = radius-step*j;
      const seen = titanMapped(f, x, y-1);
      if (previous?.titanSeed === f.titanSeed && titanMapped(previous,x,y-1) === seen) continue;
      if (!seen) {
        ctx.clearRect(cell*i, cell*j, cell, cell);
        continue;
      }
      for (let k = 0; k < cell*cell; k++) {
        const east = x + step * (k % cell + .5) / cell;
        const north = y - step * (Math.floor(k/cell) + .5) / cell;
        const h = titanHeight(east, north, f.titanSeed);
        const rock = h > 0;
        const shade = rock ? Math.min(1,h/1730) : Math.max(0,1+h/190);
        tile.data.set(rock ? [128+120*shade, 78+156*shade, 51+141*shade, 237] :
          [11+12*shade, 52+76*shade, 85+58*shade, 222], k*4);
      }
      ctx.putImageData(tile, cell*i, cell*j);
    }
    previous = { titanRadar: f.titanRadar, titanSeed: f.titanSeed };
    return ctx.canvas;
  };
}

function storms() {
  const side = 26;
  const ctx = buffer(side), pixels = ctx.createImageData(side, side);
  let last;
  return (f, range) => {
    const cell = range*2/side;
    const x = Math.round(f.x/cell), y = Math.round(f.y/cell), time = Math.floor(f.titanTime/3)*3;
    const key = [x, y, range, time, f.titanSeed].join(',');
    if (key !== last) {
      for (let i = 0; i < side*side; i++) {
        const air = titanWeather({ x: (x+i%side+.5)*cell-range, y: (y-Math.floor(i/side)-.5)*cell+range,
          altitude: 0, titanTime: time, titanSeed: f.titanSeed });
        pixels.data.set([242, 64, 87, 109*air.storm*air.storm], i*4);
      }
      ctx.putImageData(pixels, 0, 0);
      last = key;
    }
    return ctx.canvas;
  };
}

/** North-up radar. Cyan squares mark traffic, gold diamonds mark the active fix. */
export function createTitanRadar(canvas) {
  const survey = chart(), weather = storms();
  return (f, view) => {
    const { ctx } = chartContext(canvas, view);
    const h = view.up + view.down;
    const r = Math.min(112, Math.min(view.left, view.right)*.35, h*.305);
    if (r < 25) return;
    const range = f.altitude < 220 ? 1500 : f.altitude < 2200 ? 3000 : 6000;
    const scale = r/range;
    const center = { x: 0, y: 0 };
    const plot = p => ({ x: (p.x-f.x)*scale, y: (f.y-p.y)*scale });
    const target = titanNavigation(f), fix = plot(target);
    const heading = f.heading * Math.PI / 180;
    ctx.save();
    ctx.translate(-view.left + r + 2, -h/2 + r + 2);
    ring(ctx, center, r, '#9de6f0', 1.6);
    ctx.fillStyle = '#041528e6';
    ctx.fill();
    ctx.clip();
    ctx.drawImage(survey(f), (-radius-f.x)*scale, (f.y-radius)*scale, 2*radius*scale, 2*radius*scale);
    ctx.drawImage(weather(f,range), -r,-r,2*r,2*r);
    for (const fraction of [.33, .67]) ring(ctx, center, fraction*r, '#98deef91', 1, [1,3]);
    ctx.beginPath();
    for (let i = 0; i < 24; i++) {
      const x = r*Math.sin(i*Math.PI/12), y = r*Math.cos(i*Math.PI/12);
      const inset = i%6 === 0 ? 0 : .95;
      ctx.moveTo(x,y);
      ctx.lineTo(x*inset,y*inset);
    }
    stroke(ctx,'#b5e3ef60');
    const sector = ctx.createConicGradient(f.titanTime*.2, 0, 0);
    sector.addColorStop(.81, '#57ffbf00');
    sector.addColorStop(1, '#57ffbf41');
    ctx.fillStyle = sector;
    ctx.fillRect(-r,-r,2*r,2*r);
    for (const site of TITAN_SITES) {
      if (site.id === target.id) continue;
      const color = titanDiscovered(f, site.id) ? MINT : ICE;
      ring(ctx,plot(site),Math.max(3,Math.min(7,site.radius*scale)), color, 1.5);
      ctx.fillStyle = color + '53';
      ctx.fill();
    }
    const traffic = plot(carrierAt(f.titanTime));
    ctx.strokeStyle = '#70ffff';
    ctx.lineWidth = 2;
    ctx.strokeRect(traffic.x-4, traffic.y-4, 8, 8);
    const arrow = { x: Math.sin(heading)*r, y: -Math.cos(heading)*r };
    ctx.beginPath();
    ctx.moveTo(0,0);
    ctx.lineTo(arrow.x,arrow.y);
    stroke(ctx, MINT, 1.5);
    ctx.beginPath();
    ctx.moveTo(0,0);
    ctx.lineTo(fix.x,fix.y);
    stroke(ctx,GOLD,1.6,[3,3]);
    if (target.distance < range+target.radius) ring(ctx,fix,Math.max(6,target.radius*scale),GOLD,1.5);
    const ratio = Math.min(1,(r-8)/Math.max(1,target.distance*scale));
    ctx.save();
    ctx.translate(fix.x*ratio,fix.y*ratio);
    ctx.rotate(Math.PI/4);
    ctx.fillStyle = GOLD;
    ctx.fillRect(-4,-4,8,8);
    ctx.restore();
    shipMarker(ctx,center,arrow,Math.min(.86,r/72));
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    label(ctx,-.24*r,11-r,'N',MINT,11);
    if (r > 48) label(ctx,0,r-11,(range/1000)+' km',ICE,10);
    ctx.restore();
  };
}

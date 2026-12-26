import { chartContext } from './orbit-map.mjs';
import { GOLD, MINT, ICE, ALERT, label, ring, shipMarker, stroke } from './transfer-chart.mjs';
import { PROXIMA_BUILD, PROXIMA_SITES, PROXIMA_STRIP, proximaFlare } from './proxima-world.mjs';
import { PROXIMA_LY } from './proxima-motion.mjs';
import { proximaScan } from './proxima-aircraft.mjs';

const origin = { x: 0, y: 0 };

function diamond(ctx, point, size, color) {
  ctx.beginPath();
  for (const [x,y] of [[0,-1],[1,0],[0,1],[-1,0]]) ctx.lineTo(point.x+x*size,point.y+y*size);
  ctx.closePath();
  stroke(ctx, '#061124', 4);
  ctx.fillStyle = color;
  ctx.fill();
}

function radar(ctx, f, p, r, descent, flying) {
  const range = descent ? Math.max(24, p.distance*1.4) : flying ? 1750 : 170;
  const scale = r/range;
  const plot = point => ({ x: (point.x-f.x)*scale, y: (f.y-point.y)*scale });
  const fix = plot(p);
  ring(ctx, origin, r, ICE, 1.5);
  ctx.fillStyle = '#05122be1';
  ctx.fill();
  ctx.clip();
  ring(ctx,origin,r*.56,ICE+'88',1,[2,4]);
  ctx.beginPath();
  ctx.moveTo(0,-r);
  ctx.lineTo(0,r);
  ctx.moveTo(-r,0);
  ctx.lineTo(r,0);
  stroke(ctx, ICE+'59');
  if (descent) {
    ring(ctx,fix,p.radius*scale,MINT,2);
    ctx.fillStyle = MINT+'33';
    ctx.fill();
    const stop = { x: fix.x-p.dx*scale, y: fix.y+p.dy*scale };
    ring(ctx, origin, 4, '#fff', 2);
    diamond(ctx,stop,3.5,GOLD);
  } else {
    const { x, y } = plot(PROXIMA_STRIP);
    const w = PROXIMA_STRIP.halfWidth*scale, l = PROXIMA_STRIP.halfLength*scale;
    ctx.strokeStyle = f.base === 5 ? MINT : ICE+'66';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(x-w,y-l,2*w,2*l);
    for (const site of PROXIMA_SITES) ring(ctx,plot(site),Math.max(3,scale*site.radius),
      f.samples & site.bit ? MINT : ICE+'aa',1.3);
    if (!flying) for (const [i,site] of PROXIMA_BUILD.entries()) {
      const spot = plot(site);
      ctx.fillStyle = i < f.base ? MINT : ICE+'66';
      ctx.fillRect(spot.x-2.5,spot.y-2.5,5,5);
    }
    const heading = f.heading*Math.PI/180;
    const nose = { x: r*Math.sin(heading), y: -r*Math.cos(heading) };
    ctx.beginPath();
    ctx.moveTo(nose.x,nose.y);
    ctx.lineTo(0,0);
    stroke(ctx,MINT,1.4);
    const ratio = Math.min(1,(r-7)/Math.max(1,p.distance*scale));
    ctx.beginPath();
    ctx.moveTo(0,0);
    ctx.lineTo(fix.x,fix.y);
    stroke(ctx,GOLD,1.2,[3,4]);
    diamond(ctx,{ x: fix.x*ratio, y: fix.y*ratio },5,GOLD);
    shipMarker(ctx,origin,nose,Math.min(.85,r/74));
  }
  label(ctx,0,11-r,'N',ICE,11);
}

function marker(ctx, f, p, shot, target, flying, font) {
  const { room, across } = shot;
  const scan = flying && proximaScan(f);
  const ready = scan || p.ready || f.final;
  const color = ready ? MINT : GOLD;
  const size = Math.max(6, font*.68);
  const text = scan ? 'SCAN' : (p.name + '  ' + Math.round(p.distance) + ' m').toUpperCase();
  const edge = across/2 - font*text.length*.33 - 10;
  const limit = room/2 - font*1.8;
  let { x, y } = target;
  if (ready || p.inside) {
    x = 0;
    y = -.16*room;
  } else if (target.behind || Math.abs(x)>edge || Math.abs(y)>limit) {
    const dx = flying ? p.turn : p.dx;
    const side = Math.sign(dx);
    x = flying || Math.abs(dx)>Math.abs(p.dy) ? side*edge : 0;
    y = flying || x ? -.007*room : -Math.sign(p.dy)*limit;
    ctx.save();
    ctx.translate(x,y);
    ctx.rotate(x ? side*Math.PI/2 : y>0 ? Math.PI : 0);
    shipMarker(ctx,origin,{ x:0,y:-1 },.81);
    ctx.restore();
  } else {
    ctx.beginPath();
    ctx.moveTo(x,y);
    ctx.lineTo(x,y+size*2.5);
    stroke(ctx,color,1.6);
  }
  if (ready || p.inside || (!target.behind && x===target.x && y===target.y)) {
    diamond(ctx,{x,y},size,color);
    if (f.work) {
      ctx.beginPath();
      ctx.arc(x,y,size+4,-Math.PI/2,(2*f.work-.5)*Math.PI);
      stroke(ctx,MINT,3);
    }
  }
  label(ctx,x,y-size-font,text,color,font);
}

/** Paint a north-up chart with a projected stop diamond during descent. */
export function proximaRadar(canvas, view, f, p, shot, target, vehicle) {
  const { ctx, width, height, centerY } = chartContext(canvas,view);
  const descent = f.stage === 'proximaDescent';
  const flying = f.stage === 'proximaFlight' || f.stage === 'proximaStrip';
  const r = Math.min(88, shot.room*.208, shot.across*.14);
  const font = Math.min(15,Math.max(11,shot.room/32));
  const flare = proximaFlare(f);
  const protectedNow = f.shutters || flare.sheltered;
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'center';
  if (flare.warning || flare.active) {
    const color = protectedNow ? MINT : ALERT;
    if (flare.active || f.shutters) {
      ctx.fillStyle = protectedNow ? '#10548628' : '#ff412519';
      ctx.fillRect(-width/2,-centerY,width,height);
      ctx.strokeStyle = color;
      ctx.lineWidth = 5;
      ctx.strokeRect(-width/2,-centerY,width,height);
    }
    const status = f.shutters ? 'SHUTTERS' : flare.sheltered ? 'SHELTER' : 'Q · SHIELD';
    label(ctx, -shot.across/2+font*5, font-shot.room/2, status+'  '+Math.ceil(flare.seconds)+' s',color,font);
  }
  if (f.stage === 'proximaRadio') {
    label(ctx,0,-shot.room*.38,'EARTH  ·  '+PROXIMA_LY+' LY',MINT,font);
  } else if (descent) {
    ctx.beginPath();
    ctx.moveTo(vehicle.x,vehicle.y);
    ctx.lineTo(target.x,target.y);
    stroke(ctx,'#101723a0',3,[3,5]);
    stroke(ctx,'#fffad1',1,[3,5]);
    diamond(ctx,target,font*.56,GOLD);
    ring(ctx,target,font*.82,Math.hypot(p.dx,p.dy)<=p.radius ? MINT : GOLD,2);
  } else if (f.stage !== 'proximaStrip') marker(ctx,f,p,shot,target,flying,font);
  if (r>24 && f.stage !== 'proximaRadio') {
    ctx.translate(shot.across/2-r-3,r-shot.room/2+3);
    radar(ctx,f,p,r,descent,flying);
  }
  ctx.restore();
}

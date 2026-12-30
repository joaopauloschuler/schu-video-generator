import { ATMOSPHERE, EARTH_RADIUS } from './yard-earth.mjs';

const mint = '#73f3df', gold = '#ffc577', blue = '#7bc4ff';
const earthPoint = p => [p.radius*Math.sin(p.angle), -p.radius*Math.cos(p.angle)];

/** Fit a coast to a canvas in its orbital plane. Zoom in on short drops
 * so a vertical fall and the atmosphere remain visible at panel scale. */
export function drawFlightPath(canvas,path,{output=false}={}) {
  const w = output ? canvas.width : canvas.clientWidth;
  const h = output ? canvas.height : canvas.clientHeight;
  if (w<=32 || h<=32) return;
  const ratio = output ? 1 : Math.min(2,globalThis.devicePixelRatio || 1);
  const width = Math.round(w*ratio), height = Math.round(h*ratio);
  if (canvas.width!==width || canvas.height!==height) {
    canvas.width=width;
    canvas.height=height;
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.fillStyle = '#03101f';
  ctx.fillRect(0,0,w,h);
  const points = path.points.map(earthPoint);
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const air = EARTH_RADIUS + ATMOSPHERE;
  const near = points.length>1 && Math.hypot(Math.max(...xs)-Math.min(...xs),
    Math.max(...ys)-Math.min(...ys))<.65*EARTH_RADIUS;
  if (!near) {
    xs.push(-air,air);
    ys.push(-air,air);
  }
  const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
  const scale = Math.min((w-32)/Math.max(500,right-left),(h-32)/Math.max(500,bottom-top));
  const cx = w/2-(left+right)*scale/2, cy = h/2-(top+bottom)*scale/2;
  const project = ([x,y]) => [cx+x*scale,cy+y*scale];
  const line = points.map(project);
  function circle(x,y,r,fill,stroke,weight=1) {
    ctx.beginPath();
    ctx.arc(x,y,r,0,2*Math.PI);
    ctx.fillStyle=fill;
    ctx.fill();
    ctx.lineWidth=weight;
    ctx.strokeStyle=stroke;
    ctx.stroke();
  }
  const r = EARTH_RADIUS*scale;
  const sea = ctx.createRadialGradient(cx-.45*r,cy-.5*r,0,cx,cy,r);
  sea.addColorStop(0,'#235580');
  sea.addColorStop(.85,'#102d4b');
  sea.addColorStop(1,'#184366');
  circle(cx,cy,air*scale,'#428ac733',blue,1.5);
  circle(cx,cy,r,sea,'#518dbf');
  ctx.font='bold 11px Arial';
  ctx.textAlign='center';
  ctx.fillStyle='#d5e8fd';
  if (r>26 && !near) ctx.fillText('EARTH',cx,cy+4);
  ctx.beginPath();
  for (const [x,y] of line) ctx.lineTo(x,y);
  ctx.strokeStyle=mint;
  ctx.lineWidth=2;
  ctx.stroke();
  const [x,y] = line[0];
  const markers = [[x,y]];
  function mark(p,label,color) {
    if (!p) return;
    const [u,v] = project(earthPoint(p));
    if (markers.some(([a,b]) => Math.hypot(a-u,b-v)<11)) return;
    markers.push([u,v]);
    circle(u,v,3.5,color,'#061422',1.5);
    ctx.fillStyle=color;
    ctx.strokeStyle='#03101f';
    ctx.lineWidth=3;
    ctx.font='bold 12px Arial';
    const tx=Math.min(w-20,Math.max(20,u)), ty=v<30 ? v+19 : v-9;
    ctx.strokeText(label,tx,ty);
    ctx.fillText(label,tx,ty);
  }
  mark(path.entry,'100 km',gold);
  mark(path.apoapsis,'Ap',blue);
  mark(path.periapsis,'Pe',blue);
  const ahead = line.find(([u,v]) => Math.hypot(u-x,v-y)>=14);
  if (ahead) {
    ctx.save();
    ctx.translate(x,y);
    ctx.rotate(Math.atan2(ahead[1]-y,ahead[0]-x));
    ctx.beginPath();
    ctx.moveTo(16,0);
    ctx.lineTo(8,-4);
    ctx.lineTo(8,4);
    ctx.closePath();
    ctx.fillStyle=mint;
    ctx.fill();
    ctx.restore();
  }
  circle(x,y,5,'#fff','#05242b',2);
}

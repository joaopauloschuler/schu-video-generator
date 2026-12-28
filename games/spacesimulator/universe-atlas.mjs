import { rng, mix, clamp } from 'vidgen/music-time';
import { node } from './yard-ui.mjs';

const images=new Map();
const tau=Math.PI*2;

// Scanner relief. Bake a multiscale height field, carve raised impact rims
// into it and illuminate the local slopes from the upper left.
function relief(w,h,random) {
  const z=new Float32Array(w*h);
  for (let size=128;size>=2;size/=2) {
    const nx=Math.ceil(w/size)+1,ny=Math.ceil(h/size)+1;
    const grid=Float32Array.from({length:nx*ny},()=>size**.74*(random()-.5));
    for (let y=0;y<h;y++) {
      const t=y/size,j=Math.floor(t),v=t-j;
      for (let x=0;x<w;x++) {
        const s=x/size,i=Math.floor(s),u=s-i,k=i+j*nx;
        z[x+w*y]+=mix(mix(grid[k],grid[k+1],u),mix(grid[k+nx],grid[k+nx+1],u),v);
      }
    }
  }
  for (let i=0;i<w/3;i++) {
    const cx=random()*w,cy=random()*h,r=2+(1-i/(w/3))**6*w*.074;
    for (let y=Math.max(0,Math.floor(cy-r*1.6));y<Math.min(h,cy+r*1.6);y++) {
      for (let x=Math.max(0,Math.floor(cx-r*1.6));x<Math.min(w,cx+r*1.6);x++) {
        const d=Math.sqrt((x-cx)**2+(y-cy)**2)/r;
        z[x+y*w]+=r*(.14*Math.exp(-48*(d-.97)**2)-.26*clamp(1-d*d));
      }
    }
  }
  return z;
}

const colors={
  cinder:[236,179,128],rime:[144,205,249],flint:[250,154,105],pearl:[154,192,240],
  mars:[237,131,79],proxima:[77,182,199],
};
function paint(key) {
  const terrain=key==='mars'||key==='proxima';
  const w=terrain?720:360,h=terrain?448:360;
  const canvas=Object.assign(node('canvas'),{width:w,height:h});
  const c=canvas.getContext('2d'),image=c.createImageData(w,h);
  const random=rng(103+Object.keys(colors).indexOf(key));
  const z=relief(w,h,random),[r,g,b]=colors[key];
  for (let y=1;y<h-1;y++) for (let x=1;x<w-1;x++) {
    const i=x+y*w,d=image.data;
    const a=(x-w*.5)/(.42*w),e=(y-h*.5)/(.38*h);
    const angle=Math.atan2(e,a);
    const edge=1+.08*Math.cos(3*angle)+.06*Math.sin(5*angle)+.04*Math.sin(angle*9)+z[i]*.004;
    const radius=(a*a+e*e)/(edge*edge);
    if (!terrain && radius>1) continue;
    const depth=terrain?1:Math.sqrt(1-radius);
    const dx=z[i+1]-z[i-1],dy=z[i+w]-z[i-w];
    const lambert=terrain ? .5 : Math.max(.035,.52*depth-.66*a-.5*e);
    const light=(lambert+.18*(dx+dy))/Math.sqrt(1+.3*(dx*dx+dy*dy));
    const shade=(.78+z[i]*.011+random()*.15)*(.14+clamp(light)*1.08);
    const contour=terrain&&Math.abs(z[i]%4)<.22 ? 23 : 0;
    const rim=terrain?0:90*(1-depth)**3;
    d[4*i]=r*shade+contour+rim*.46;
    d[4*i+1]=g*shade+10+contour+rim*.78;
    d[4*i+2]=b*shade+22+contour+rim;
    d[4*i+3]=255;
  }
  c.putImageData(image,0,0);
  return canvas;
}

// Return independent elements; only the finite set of source charts is cached.
export function atlas(key) {
  if (!images.has(key)) images.set(key,paint(key));
  const source=images.get(key);
  const canvas=Object.assign(node('canvas'),{width:source.width,height:source.height});
  canvas.setAttribute('aria-hidden','true');
  canvas.getContext('2d').drawImage(source,0,0);
  return canvas;
}

export function starfield() {
  const sky=Object.assign(node('canvas','','g-stars'),{width:800,height:500});
  sky.setAttribute('aria-hidden','true');
  const c=sky.getContext('2d'),random=rng(78);
  for (let i=0;i<420;i++) {
    const r=.3+1.6*random()**4;
    c.fillStyle='rgba(203,234,255,'+(.16+random()*.8)+')';
    c.fillRect(random()*800,random()*500,r,r);
  }
  c.strokeStyle='#86d6fb50';
  c.lineWidth=1.2;
  for (let r=460;r<910;r+=90) {
    c.beginPath();
    c.ellipse(0,600,r,r*.7,-.38,0,tau);
    c.stroke();
  }
  return sky;
}

// Small illustrated structures share the same axonometric base and light.
export function miniature(type) {
  const canvas=Object.assign(node('canvas'),{width:144,height:108});
  canvas.setAttribute('aria-hidden','true');
  const c=canvas.getContext('2d');
  c.scale(2,2);
  const ink='#162942',bright='#e9fbff',panel='#659ac7',light='#75f6f5',gold='#ffbc52';
  function path(color,...points) {
    c.beginPath();
    for (const [x,y] of points) c.lineTo(x,y);
    c.closePath();
    c.fillStyle=color;
    c.fill();
    c.lineWidth=.8;c.strokeStyle=ink;c.stroke();
  }
  function oval(x,y,w,h,color) {
    c.beginPath();c.ellipse(x,y,w,h,0,0,tau);
    c.fillStyle=color;c.fill();
    c.strokeStyle=ink;c.stroke();
  }
  function silo(x,y,r,h,color) {
    const fill=c.createLinearGradient(x-r,y,x+r,y);
    for (const [offset,tint] of [[0,panel],[.18,bright],[.46,color],[1,'#254b70']]) fill.addColorStop(offset,tint);
    c.fillStyle=fill;
    c.fillRect(x-r,y-h,r*2,h);
    oval(x,y-h,r,.4*r,bright);
    c.fillStyle=ink;c.fillRect(x-r,y-h*.56,r*2,3);
    c.fillStyle=light;c.fillRect(x-r*.8,y-h*.56,r,1.7);
  }
  function module(x,y,r,h,color) {
    const t=y-h;
    path(panel,[x-r,y-r*.4],[x,y],[x,t],[x-r,t-r*.4]);
    path('#2e577b',[x+r,y-r*.4],[x,y],[x,t],[x+r,t-r*.4]);
    path(color,[x-r,t-r*.4],[x,t],[x+r,t-r*.4],[x,t-r*.8]);
    for (let i=0;i<4;i++) {
      c.fillStyle=i===2?gold:light;
      c.fillRect(x+2+i*r*.21,t+3-i*r*.085,r*.13,2);
    }
  }
  module(36,52,30,5,'#345375');
  if (type==='observatory') {
    silo(36,41,7,20,panel);
    c.translate(35,17);c.rotate(.5);
    oval(0,2,20,8,panel);oval(0,-1,20,7,bright);
    path(ink,[-8,0],[0,-16],[8,0],[0,-12]);oval(0,-15,2,2,gold);
  } else if (type==='farm'||type==='habitat') {
    for (const [x,y] of [[36,26],[23,38],[48,39]]) {
      module(x,y,13,type==='farm'?7:15,type==='farm'?'#4cfa9e':bright);
      if (type==='farm') oval(x,y-13,10,5,'#9dfc71');
    }
  } else if (type==='factory'||type==='mine') {
    module(30,43,18,16,gold);silo(47,37,8,26,panel);
    path(gold,[17,36],[17,8],[49,5],[49,9],[21,12],[21,36]);
    path(ink,[38,8],[39,22],[40,8]);
    if (type==='factory') module(32,28,11,7,bright);
  } else if (type==='climate') {
    for (const x of [19,36,53]) {
      silo(x,39,4,24,light);
      oval(x,16,10,8,light);oval(x,16,6,4,ink);
    }
  } else if (type==='hub') {
    module(36,45,24,11,bright);silo(36,29,12,15,gold);
    c.fillStyle=bright;c.fillRect(36,2,1,12);oval(36,3,2,2,gold);
  } else {
    const color=type==='reactor'?gold:type==='life'?light:'#98acff';
    for (const [x,y,h] of [[24,34,21],[47,34,27],[35,44,18]]) silo(x,y,10,h,color);
    oval(35,26,7,3,color);
  }
  return canvas;
}

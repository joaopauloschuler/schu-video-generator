import { CurvePath, LineCurve, QuadraticBezierCurve, Vector2 } from '../../src/vidgen/data/three/three.core.js';

// The public concourse occupies the south frontage of the permanent landing hub.
export const CONCOURSE=[
  {id:'lab',title:'Field lab',x:-11.6,width:7.6},
  {id:'cafe',title:'Orbit café',x:-3.9,width:7.6},
  {id:'hangar',title:'Hangar',x:7.7,width:15.4},
];
export const FRONT=15.7;
export const CROSSINGS=[-6,4];

export function doorway(c) {
  if (c.view!=='street'||c.lift||c.room||c.z<FRONT||c.z>23.1) return;
  return CONCOURSE.find(d=>Math.abs(d.x-c.x)<2.8);
}

export function walkInside(c,dx,dz) {
  const room=CONCOURSE.find(d=>d.id===c.room);
  const hall=c.room==='hangar', aisle=hall?5.3:1.55;
  const x=Math.max(room.x-aisle,Math.min(room.x+aisle,c.x+dx));
  if (c.z<=FRONT-.62||Math.abs(x-room.x)<.73) c.x=x;
  const limit=Math.abs(c.x-room.x)<.73?17:FRONT-.62;
  c.z=Math.min(limit,Math.max(hall?12.15:9.8,c.z+dz));
  if (c.z>=17) delete c.room;
}

function circuit(w,e,n,s,r) {
  const path=new CurvePath();
  const v=(x,z)=>new Vector2(x,z);
  const points=[v(w+r,s),v(e-r,s),v(e,s-r),v(e,n+r),
    v(e-r,n),v(w+r,n),v(w,n+r),v(w,s-r)];
  for (let i=0;i<8;i+=2) {
    const a=points[i],b=points[i+1],c=points[(i+2)%8];
    path.add(new LineCurve(a,b));
    path.add(new QuadraticBezierCurve(b,i%4?v(b.x,c.y):v(c.x,b.y),c));
  }
  return path;
}

function traveler(path,offset,speed) {
  const length=path.getLength();
  let distance=offset;
  const actor={stride:0,move(m) {
    distance=(distance+m*speed+length)%length;
    const at=path.getPoint(distance/length);
    const ahead=path.getPoint((distance+.04+length)%length/length);
    const angle=Math.atan2(ahead.x-at.x,ahead.y-at.y)+(speed<0?Math.PI:0);
    Object.assign(actor,{x:at.x,z:at.y,angle,dx:Math.sin(angle),dz:Math.cos(angle)});
    actor.stride+=m;
  }};
  actor.move(0);
  return actor;
}

function distanceAhead(a,b,width) {
  const x=b.x-a.x,z=b.z-a.z;
  if (Math.abs(a.dx*z-a.dz*x)>width) return Infinity;
  const d=x*a.dx+z*a.dz;
  return d>0?d:Infinity;
}

// Separate lanes for freight round the outskirts and a local hub shuttle.
// Pedestrians have priority unless a vehicle is already over their crossing.
export function streetLife({west,east,north,south,report:{population}}) {
  const cars=[],people=[];
  function fleet(route,count,direction) {
    for (let i=0;i<count;i++) {
      const car=traveler(route,(i+.08)*route.getLength()/count,direction);
      car.speed=4;
      cars.push(car);
    }
  }
  fleet(circuit(west-1.3,east+1.3,north-1.3,south+1.3,3),Math.min(6,Math.ceil(population/36)),1);
  fleet(circuit(-18.7,18.7,-18.7,18.7,2),population?2:0,-1);
  const market=circuit(CROSSINGS[0],CROSSINGS[1],16.98,23.02,.19);
  const block=circuit(-16.97,16.97,-16.97,16.97,.4);
  const outskirts=circuit(west-3,east+3,north-3,south+3,.6);
  function walkers(path,count,direction) {
    for (let i=0;i<count;i++) {
      const p=traveler(path,(i+.32)*path.getLength()/count,direction);
      p.crosses=path===market;
      people.push(p);
    }
  }
  const count=Math.min(24,Math.max(0,population-5));
  walkers(market,Math.min(count,5),1);
  walkers(block,Math.min(count-5,11),-1);
  walkers(outskirts,count-16,1);

  function step(dt,player) {
    for (const p of people) {
      const curb=p.crosses && Math.abs(p.dz)>.98 && Math.abs(p.z-20)>2.79;
      p.waiting=curb && cars.some(car=>Math.abs(car.x-p.x)<2.68 && Math.abs(car.z-20)<2.5);
      if (!p.waiting) p.move(dt*1.48);
    }
    for (const c of cars) {
      let gap=player?.view==='street'&&!player.lift&&!player.room?distanceAhead(c,player,1.46)-2.6:Infinity;
      for (const p of people) {
        if (p.waiting) continue;
        const crossing=p.crosses && Math.abs(p.dz)>.5;
        gap=Math.min(gap,distanceAhead(c,p,crossing?4.6:1.32)-2.65);
      }
      for (const other of cars) {
        if (c!==other) gap=Math.min(gap,distanceAhead(c,other,2.15)-4.7);
      }
      const speed=Math.min(5.8,c.speed+dt*2.8,Math.sqrt(9*Math.max(0,gap)));
      c.braking=speed<3;
      c.move(Math.min(speed*dt,Math.max(0,gap)));
      c.speed=speed;
    }
  }
  return {cars,people,step};
}

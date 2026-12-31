import { throttleStep } from './flight-keys.mjs';
import { starter, stats } from './yard-blueprint.mjs';
import { createFlight, inspectFlight } from './yard-flight.mjs';
import { contraPerformance, G } from './yard-contra.mjs';

const { sin, cos, atan2, hypot } = Math;
const gravity = 10.44;
const clamp = (x,limit) => Math.max(-limit,Math.min(limit,x));
const angle = a => atan2(sin(a),cos(a));
const distance = (a,b) => hypot(a.x-b.x,a.y-b.y,a.z-b.z);

export const LINEAGE = 'saturn-grazer';
export const OBSERVE_SECONDS = 4;
export const BASIN = {x:132,z:-42,radius:352};
export const PLUMES = [.34,1.34,2.53,3.44,4.62,5.64].map(a => ({
  x:BASIN.x-132*cos(a), z:BASIN.z-142*sin(a),
}));

/** A fictional deep weather band. The bright spore columns mark the hot cores. */
export function cloudAir({x,y,z},time) {
  let heat=0;
  for (const p of PLUMES) heat=Math.max(heat,Math.exp(-((x-p.x)**2+(z-p.z)**2)/1800));
  const hollow=Math.max(0,cos(.021*x-.013*z)*sin(.026*z+.035*time))*(1-heat);
  return {
    heat, wind:3*sin(.019*z+.23*time)+1.6*cos(y*.064),
    rise:7*heat-1.2*hollow,
    temperatureK:282+60*heat-32*Math.sqrt(hollow)-.48*y,
    densityKgM3:1.24-.0026*y-.11*heat,
  };
}

function swim(s,g,dt) {
  const t=s.elapsed, phase=.044*t+g.phase;
  const a=.04*sin(t*.57+g.id)+phase;
  const lane=g.lane+3*sin(.28*t+g.id);
  const x=BASIN.x-(132-lane)*cos(a), z=BASIN.z-(142-lane)*sin(a);
  const heat=cloudAir({x,y:0,z},t).heat;
  const y=g.level+heat*8+2.8*sin(phase*4)+1.2*sin(t*.86+g.id);
  const range=distance(g,s);
  if (s.jets && range<62) {
    g.fear=4;
    const kick=dt*18/Math.max(range,1);
    g.dx+=kick*(g.x-s.x);
    g.dz+=kick*(g.z-s.z);
    g.dy+=dt*(g.young?-7:7);
  } else g.fear=Math.max(0,g.fear-dt);
  const calm=Math.exp(-dt*(g.fear ? .04 : .45));
  g.dx*=calm;
  g.dz*=calm;
  g.dy*=calm;
  const nextX=x+g.dx, nextZ=z+g.dz, nextY=y+g.dy;
  if (dt) {
    g.vx=(nextX-g.x)/dt;
    g.vz=(nextZ-g.z)/dt;
    g.vy=(nextY-g.y)/dt;
    const turn=angle(atan2(g.vx,-g.vz)-g.yaw);
    g.yaw+=turn*dt*1.8;
    g.roll=clamp(-turn*.6,.6)+.13*sin(t*.97+g.id);
  }
  Object.assign(g,{x:nextX,y:nextY,z:nextZ});
  const feeding=!g.fear && cloudAir(g,t).heat>.48;
  g.behavior=g.fear?'Scattering':feeding?'Feeding':'Gliding';
  g.gape+=(Number(feeding)-g.gape)*dt*2.2;
  g.stroke+=dt*(g.fear?3.5:feeding?1:1.55)*(g.young?1.27:1);
}

function drive(s,climb,dt) {
  const {flight:f,tank,engine}=s;
  const massKg=s.emptyKg+f.fuelKg[tank];
  const air=s.air=cloudAir(s,s.elapsed);
  const target=climb+(s.follow?0:air.rise);
  const contra=contraPerformance({
    ...air,massKg,gravity,intakeKW:s.intakeKW,
    field:s.jets?0:'hover',climbMS:s.vy-target,
  });
  let thrustN=0;
  if (s.jets) {
    const nozzle=engine.ispS*G;
    const request=massKg*Math.max(0,gravity+1.65*(target-s.vy));
    thrustN=Math.min(engine.thrustN,request,f.fuelKg[tank]*nozzle/dt);
    f.fuelKg[tank]=Math.max(0,f.fuelKg[tank]-thrustN*dt/nozzle);
    if (f.fuelKg[tank]<.001) s.jets=false;
  }
  f.readings={contra,thrustN};
  s.vy+=dt*((contra.liftN+thrustN)/massKg-gravity);
  // The electric cruise fans draw from the collectors. Idle descent coasts.
  return s.jets?46:Math.min(30,2.45*Math.sqrt(contra.outputKW));
}

/** The Cirrus tender is loaned locally. Its tanks and wear never touch the ship in orbit. */
export function cloudFlight() {
  const flight=createFlight(starter('cirrus')), report=inspectFlight(flight);
  const part=type => flight.blueprint.parts.find(p => p.type===type);
  const tank=part('tank').id;
  const s={
    flight,tank,engine:stats(part('chemical')),emptyKg:report.massKg-flight.fuelKg[tank],
    intakeKW:report.contra.intakeKW,elapsed:0,x:0,y:0,z:0,vx:0,vy:0,vz:-4,
    yaw:0,pitch:0,orbit:0,bank:0,throttle:0,target:0,jets:false,follow:false,close:false,
    observed:{adult:0,calf:0},
    herd:[[0,0,4,1],[.035,-21,9,.54],[.41,26,13,.86],[.58,2,2,.48]].map(
      ([phase,lane,level,size],id) => ({
        id,phase,lane,level,size,young:size<.6,stroke:id*1.42,roll:0,gape:0,
        x:0,y:0,z:0,dx:0,dy:0,dz:0,vx:0,vy:0,vz:0,fear:0,yaw:phase,
      })),
  };
  for (const g of s.herd) swim(s,g,0);
  drive(s,0,0);
  return s;
}

export function grazerRange(s) {
  const g=s.herd[s.target], dx=g.x-s.x, dz=g.z-s.z;
  const turn=angle(atan2(dx,-dz)-s.yaw);
  return {
    range:distance(g,s), turn, lookTurn:angle(turn-s.orbit),
    elevation:atan2(g.y-s.y,hypot(dx,dz)),
  };
}

export function followGrazer(s,target=s.target) {
  s.target=target;
  s.orbit=0;
  s.follow=true;
}

/** Turn and horizontal distance to the nearest feeding current. */
export function plumeBearing(s) {
  let range=Infinity,turn;
  for (const p of PLUMES) {
    const x=p.x-s.x,z=p.z-s.z,r=hypot(x,z);
    if (r>=range) continue;
    range=r;
    turn=angle(atan2(x,-z)-s.yaw);
  }
  return {range,turn};
}

export function steerClouds(s,dx,dy) {
  s.follow=false;
  s.yaw=angle(s.yaw+dx);
  s.pitch=clamp(s.pitch+dy,.68);
}

function observe(s,dt) {
  const g=s.herd[s.target], {range,lookTurn,elevation}=grazerRange(s);
  if (s.jets || range>43 || Math.abs(lookTurn)>.27 || Math.abs(elevation-s.pitch)>.59 || g.behavior!=='Feeding') return;
  const key=g.young?'calf':'adult';
  s.observed[key]=Math.min(OBSERVE_SECONDS,s.observed[key]+dt);
}

// Match the herd's velocity, then arc around the selected animal to see it broadside.
function shadow(s,g) {
  const x=s.x-g.x,z=s.z-g.z;
  const gap=hypot(x,z), bearing=atan2(z,x);
  const side=g.young?Math.PI:0;
  const orbit=clamp(angle(g.yaw+side-.18-bearing)*18,16);
  const inward=clamp((gap-(g.young?17:25))*1.5,27);
  return {
    vx:g.vx-inward*cos(bearing)-orbit*sin(bearing),
    vz:g.vz-inward*sin(bearing)+orbit*cos(bearing),
    climb:clamp((g.y-s.y-5)*.86+g.vy,11),
  };
}

function contain(s) {
  const dx=s.x-BASIN.x,dz=s.z-BASIN.z,r=hypot(dx,dz);
  s.edge=r>BASIN.radius;
  if (s.edge) {
    s.x=BASIN.x+dx*BASIN.radius/r;
    s.z=BASIN.z+dz*BASIN.radius/r;
    const out=Math.max(0,(dx*s.vx+dz*s.vz)/r);
    s.vx-=out*dx/r;
    s.vz-=out*dz/r;
  }
  if (Math.abs(s.y)>78) {
    s.y=clamp(s.y,78);
    s.vy=0;
  }
  for (const g of s.herd) {
    const range=distance(s,g), guard=13*g.size+5;
    if (range>=guard) continue;
    const push=guard/Math.max(.01,range)-1;
    s.x+=(s.x-g.x)*push;
    s.z+=(s.z-g.z)*push;
    s.y+=(s.y-g.y)*push;
  }
}

/** Fixed-step controls from the same clock as the ship in orbit. */
export function stepClouds(s,input,dt) {
  const {up=0,yaw=0,pitch=0,roll=0,thrust=0,brake,lookRight=0,lookUp=0}=input;
  s.orbit=angle(s.orbit+lookRight*dt*1.5);
  s.pitch=clamp(s.pitch+lookUp*dt,.68);
  if (brake || thrust) {
    s.follow=false;
    s.throttle=throttleStep(s.throttle,input,dt);
  }
  if (s.follow) s.throttle=0;
  const forward=brake?0:input.forward||s.throttle;
  const right=brake?0:input.right||0;
  s.flight.elapsed=s.elapsed+=dt;
  for (const g of s.herd) swim(s,g,dt);
  const g=s.herd[s.target];
  if (right || forward || up || yaw || pitch || roll) steerClouds(s,clamp(yaw+roll,1)*dt*1.5,0);
  const guide=s.follow?shadow(s,g):null;
  let turn=roll;
  if (guide) {
    const aim=grazerRange(s);
    turn=clamp(aim.turn*3,1.45);
    s.yaw=angle(s.yaw+turn*dt);
    s.pitch+=(clamp((aim.elevation-.17)*.54,.49)-s.pitch)*dt*3;
  }
  const speed=drive(s,guide?.climb??clamp(up+pitch,1)*12,dt);
  const vx=guide?.vx??speed*(right*cos(s.yaw)+forward*sin(s.yaw));
  const vz=guide?.vz??speed*(right*sin(s.yaw)-forward*cos(s.yaw));
  const fraction=Math.min(1,speed/Math.max(.01,hypot(vx,vz)));
  s.vx+=(vx*fraction+(guide?0:s.air.wind*.38)-s.vx)*dt*2.15;
  s.vz+=(vz*fraction-s.vz)*dt*2.15;
  s.bank+=(-.29*right-.19*turn-s.bank)*dt*3;
  s.x+=s.vx*dt;
  s.z+=s.vz*dt;
  s.y+=s.vy*dt;
  contain(s);
  observe(s,dt);
}

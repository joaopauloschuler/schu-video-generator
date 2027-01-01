import { clamp } from 'vidgen/music-time';
import { advance } from 'vidgen/planet-surface';
import { TOWN_RUNWAY } from 'vidgen/planet-settlements';
import { RUNWAY_LEAD_IN } from 'vidgen/planet-shipyard';
import { headingDegrees, navigation, turn } from './mars-explorer-rover.mjs';

const MAX_SPEED = 165, CEILING = 2500, TOWN_START = 35;
const approach = (value,target,delta) => value+clamp(target-value,-delta,delta);

/** Ground boarding zone and the narrower area in which the wheels can touch down. */
function zone(town,up,boarding) {
  const p = town.local(up);
  if (!p) return;
  const {spaceport:pad,runway:strip,shipyard} = town;
  if (pad && Math.hypot(p.x-pad.x,p.z-pad.z) <= pad.radius-(boarding ? 0 : 12)) return 'spaceport';
  if (!strip) return;
  if (boarding && shipyard) {
    const {x,z,radius} = shipyard.apron;
    if (Math.hypot(p.x-x,p.z-z) <= radius+8) return 'airport';
  }
  const {across,along} = shipyard ? shipyard.runwayOffset(up) : {across:p.x-strip.x,along:p.z-strip.z};
  const lead = shipyard ? RUNWAY_LEAD_IN : 110;
  if (Math.abs(across) <= (boarding ? 36 : strip.width/2-7) &&
      along >= (boarding ? -lead : 12) && along <= strip.length-12) return 'airport';
}

export function terminal(rover,ship = false) {
  if (!rover || rover.airtime || rover.returning || rover.rate !== 1 || !ship && !rover.world.climate.pressureKPa) return;
  for (const town of rover.world.settlements ?? []) {
    const dock = zone(town,rover.up,true);
    if (dock && (!ship || dock === 'spaceport')) return {town,dock};
  }
}

/** Park a powered-lift plane on the runway centreline or in the middle of the pad. */
export function aircraft(world,town,dock) {
  const {spaceport,runway} = town;
  const airport = town.shipyard?.runwayPose() ?? town.pose(runway.x,runway.z+TOWN_START);
  const pad = spaceport && town.pose(spaceport.x,spaceport.z,180);
  const targets = {airport,spaceport:pad};
  return {world,town,...targets[dock],targets,dock,assist:null,takeoff:null,
    speed:0,lift:0,pitch:0,bank:0};
}

export function restorePlane(world,save,pose) {
  if (!pose || !world.climate.pressureKPa) return;
  const town = world.settlements?.find(t => t.site.id === save.id);
  const {dock,takeoff,lift,speed} = save;
  const valid = id => id === 'airport' || (id === 'spaceport' && town.spaceport);
  if (!town?.runway || dock !== null && !valid(dock) || ![null,'runway','vertical'].includes(takeoff)) return;
  if (!Number.isFinite(lift) || !Number.isFinite(speed) || lift < 0 || lift > CEILING ||
    speed < 0 || speed > MAX_SPEED || (dock && (lift || speed || takeoff))) return;
  const plane = aircraft(world,town,dock);
  if (town.shipyard && (dock === 'airport' || takeoff === 'runway')) {
    // Transfer parked aircraft and takeoff rolls saved on the town strip.
    const p = town.local(pose.up), strip = TOWN_RUNWAY;
    if (p && Math.abs(p.x-strip.x) <= strip.width/2 && p.z >= strip.z && p.z <= strip.z+strip.length)
      pose = dock ? plane.targets.airport : town.shipyard.runwayPose(p.z-strip.z-TOWN_START);
  }
  if (dock && zone(town,pose.up,true) !== dock) return;
  Object.assign(plane,pose,{takeoff,speed,lift,assist:valid(save.assist) ? save.assist : null});
  return plane;
}

function depart(plane,dt) {
  const rolling = plane.takeoff === 'runway';
  if (rolling) plane.speed = Math.min(84,plane.speed+14*dt);
  if (!rolling || plane.speed >= 52) plane.lift += dt*23;
  if (plane.lift >= 120) plane.takeoff = null;
}

function land(plane,dock) {
  Object.assign(plane,{dock,lift:0,speed:0,assist:null,pitch:0,bank:0});
}

/** Fly an approach to a hover, then descend vertically between the towers. */
function approachDock(plane,dt) {
  const target = plane.targets[plane.assist];
  const {range,turn:angle} = navigation(plane,target);
  if (range < .5) {
    plane.speed = 0;
    const yaw = (headingDegrees(target)-headingDegrees(plane))*Math.PI/180;
    turn(plane,clamp(Math.atan2(Math.sin(yaw),Math.cos(yaw)),-.8*dt,.8*dt));
    plane.lift = Math.max(0,plane.lift-dt*Math.max(22,plane.lift*.25));
    if (!plane.lift) {
      Object.assign(plane,target);
      land(plane,plane.assist);
    }
    return {right:0,metres:0};
  }
  const rotation = clamp(angle,-dt*.65,dt*.65);
  turn(plane,rotation);
  const desired = Math.min(148,Math.sqrt(32*range)) * clamp(1-Math.abs(angle));
  plane.speed = approach(plane.speed,desired,22*dt);
  plane.lift = approach(plane.lift,180,32*dt);
  return {right:rotation/(dt*.65),metres:Math.min(plane.speed*dt,range)};
}

function fly(plane,dt,{forward = 0,right = 0,sink = 0,yaw = 0}) {
  if (forward || right || sink || yaw) plane.assist = null;
  const altitude = plane.lift;
  let metres;
  if (plane.dock) {
    if (!plane.assist && forward <= 0 && sink >= 0) return;
    const start = plane.targets.airport;
    const aligned = navigation(plane,start).range < 1 && Math.abs(headingDegrees(start)-headingDegrees(plane)) < 1;
    plane.takeoff = aligned ? 'runway' : 'vertical';
    plane.dock = null;
  }
  if (plane.takeoff) {
    depart(plane,dt);
    right = 0;
  } else if (plane.assist) {
    ({right,metres} = approachDock(plane,dt));
  } else {
    plane.speed = clamp(plane.speed+forward*32*dt,0,MAX_SPEED);
    turn(plane,clamp(right+yaw,-1,1)*dt*45/(75+plane.speed));
    plane.lift = clamp(plane.lift-sink*32*dt,0,CEILING);
  }
  if (plane.dock) return;
  Object.assign(plane,advance(plane.up,plane.forward,metres ?? plane.speed*dt,plane.world.radius));
  if (!plane.takeoff && !plane.assist) {
    const dock = zone(plane.town,plane.up,false);
    if (dock && plane.speed <= 65 && sink > 0 && !plane.lift) return land(plane,dock);
    if (!dock || plane.speed > 65) plane.lift = Math.max(plane.lift,clearance(plane));
  }
  const pitch = clamp(Math.atan2(plane.lift-altitude,dt*Math.max(60,plane.speed)),-.32,.32);
  plane.pitch = approach(plane.pitch,pitch,dt);
  plane.bank = approach(plane.bank,right*.68,dt*1.8);
}

// Height above terrain. Keep low passes clear of streets, tower roofs and approach lights.
function clearance(plane) {
  let floor = 18;
  for (const town of plane.world.settlements) {
    const p = town.local(plane.up);
    if (!p) continue;
    for (const [left,right,back,front] of town.zones) {
      const edge = Math.max(left-p.x,p.x-right,back-p.z,p.z-front);
      floor = Math.max(floor,115-.32*Math.max(0,edge));
    }
  }
  return floor;
}

export function flyPlane(plane,seconds,stick = {}) {
  while (seconds > 1e-10) {
    const dt = Math.min(seconds,1/30);
    fly(plane,dt,stick);
    seconds -= dt;
    if (plane.dock) break;
  }
}

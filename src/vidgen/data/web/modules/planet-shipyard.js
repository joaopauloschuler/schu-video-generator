// Flight coordinates in metres. Local −Z points north from the threshold.
// Keep these dimensions independent of Three.js for the flight solver.
export const SHIPYARD_CITY = "london";
export const RUNWAY = 6000;
export const RUNWAY_WIDTH = 48;
export const RUNWAY_LEAD_IN = 80;
export const RUNWAY_Z = -2100;
export const PAD = Object.freeze({x:190,z:RUNWAY_Z,radius:16,height:1.6});

export function surfaceHeight(x,z) {
  return Math.hypot(x-PAD.x,z-PAD.z) <= PAD.radius ? PAD.height : 0;
}

/** Fit Runway 36 and the shared launch stand to the level plane of the town.
 * Parking, hangar and runway coordinates use town +Z. Flight positions use −Z. */
export function planShipyard(town) {
  const entry = 1700, apron = {x:260,z:1810,radius:12.4};
  const parking = {x:apron.x+apron.radius,z:apron.z};
  const hangar = {x:apron.x,z:1872,width:72,depth:60};
  const angle = town.site.heading*Math.PI/180;
  const runway = {x:420,z:1980,length:RUNWAY,width:RUNWAY_WIDTH,angle};
  const pavement = .036;
  const quaternion = town.quaternion.clone().setFromAxisAngle(town.normal,angle).multiply(town.quaternion);
  const inverse = quaternion.clone().invert();
  const origin = town.origin.clone().addScaledVector(town.right,runway.x)
    .addScaledVector(town.forward,runway.z).addScaledVector(town.normal,pavement)
    .add(town.origin.clone().set(0,0,-RUNWAY_Z).applyQuaternion(quaternion));
  const toEarth = (position,out = origin.clone()) => out.fromArray(position).applyQuaternion(quaternion).add(origin);
  const toLocal = (point,out = origin.clone()) => out.copy(point).sub(origin).applyQuaternion(inverse);
  // Explorer steers in the tangent plane at each vehicle's radial direction.
  const north = town.forward.clone().set(0,0,-1).applyQuaternion(quaternion);
  function runwayPose(along = 0,across = 0) {
    const up = toEarth([across,0,RUNWAY_Z-along]).normalize();
    return {up:up.toArray(),forward:north.clone().projectOnPlane(up).normalize().toArray()};
  }
  function runwayOffset(up) {
    const ray = origin.clone().fromArray(up);
    ray.multiplyScalar((town.origin.length()+pavement)/ray.dot(town.normal));
    const {x,z} = toLocal(ray,ray);
    return {across:x,along:RUNWAY_Z-z};
  }
  const local = (x,d) => town.local(toEarth([x,-pavement,RUNWAY_Z-d]).normalize().toArray());
  const pad = {...local(PAD.x,RUNWAY_Z-PAD.z),radius:PAD.radius};

  town.roads.push({points:[[town.spaceport.x,entry],[apron.x,entry],[apron.x,apron.z-50]],width:16});
  town.buildings.push(hangar,{...pad,width:2*pad.radius,depth:2*pad.radius});
  town.zones.push([125,465,1600,2100]);
  // Follow the diagonal runway in the town grid with room for tile transitions.
  const runwayZones = [];
  for (let d = -200; d <= RUNWAY+400; d += 200) {
    const {x,z} = local(0,d);
    runwayZones.push([x-210,x+210,z-180,z+180]);
  }
  town.zones.push(...runwayZones);
  return {entry,apron,parking,hangar,runway,pad,origin,quaternion,toEarth,toLocal,pavement,
    runwayPose,runwayOffset,runwayZones};
}

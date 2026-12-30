import * as THREE from '../../src/vidgen/data/three/three.core.js';
import { plans, sweepAngle } from './yard-wings.mjs';

const pearl = 0xf9f8ee, silver = 0xb8cdda, ink = 0x102139, steel = 0x44607c;
const vermilion = 0xfa3822, gold = 0xffb320, teal = 0x00c7bf, blue = 0x234caa;
const graphite = 0x202832, carbon = 0x10151e, copper = 0xe69556, champagne = 0xffda9a;
const sides = 48, quarterTurn = Math.PI / 2;
const circle = Array.from({length:sides},(_,i) => i);
const fixed = circle.filter(i => i<=16 || i>=32), trailing = circle.slice(16,33);

// Share normals across paint boundaries, then batch the colours in the parts kit.
// The end caps close every section even when the neighbouring part is removed.
function loft(b, stations, point, paint, angle = 0, profile = circle) {
  const count = profile.length;
  const vertices = [], faces = new Map();
  function face(color, ...indices) {
    if (!faces.has(color)) faces.set(color, []);
    faces.get(color).push(...indices);
  }
  for (const [i, station] of stations.entries()) {
    for (const [j, sample] of profile.entries()) {
      vertices.push(...point(station, sample * 2 * Math.PI / sides));
      if (i === stations.length - 1) continue;
      const a = i * count + j, d = i * count + (j + 1) % count;
      face(paint(station, sample), a, d, a + count, a + count, d, d + count);
    }
  }
  for (const end of [0, stations.length - 1]) {
    const base = vertices.length / 3, start = end * count * 3;
    vertices.push(...vertices.slice(start, start + count * 3));
    const color = paint(stations[end ? end-1 : 0], 0);
    for (let j = 1; j < count - 1; j++) {
      if (end) face(color, base, base + j, base + j + 1);
      else face(color, base, base + j + 1, base + j);
    }
  }
  const form = new THREE.BufferGeometry();
  form.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  form.setIndex([...faces.values()].flat());
  form.computeVertexNormals();
  if (angle) form.rotateZ(angle);
  for (const [color, indices] of faces) {
    form.setIndex(indices);
    b.add(color, form.toNonIndexed());
  }
}

// Stations are [span, rise, leading Z, trailing Z, paint, sweep of paint edge].
// Cosine spacing resolves the round nose of each cambered section.
function foil(b, stations, angle = 0, leadingEdge, surface) {
  function point([x,y,front,back,,skew = 0], a) {
    const u = (1 - Math.cos(a)) / 2, chord = back - front;
    const thickness = .16 * Math.sqrt(u) * (1 - u);
    const height = ((angle ? 0 : .065) * u * (1 - u) + (a < Math.PI ? thickness : -thickness)) * chord;
    return [x + skew * u, y + height, front + chord * u];
  }
  function paint([,,,,color = pearl], j) {
    if (leadingEdge && (j<3 || j>=46)) return leadingEdge;
    return j === 16 || j === 31 ? steel : color;
  }
  if (!surface) return loft(b,stations,point,paint,angle);
  // Split the existing skin at 75% chord. The hinge follows sweep and dihedral.
  loft(b,stations,point,paint,angle,fixed);
  const flap = b.section();
  loft(flap,stations,point,paint,angle,trailing);
  function hinge(station) {
    const top = new THREE.Vector3(...point(station,2*Math.PI/3));
    const bottom = new THREE.Vector3(...point(station,4*Math.PI/3));
    return top.lerp(bottom,.5).applyAxisAngle(new THREE.Vector3(0,0,1),angle);
  }
  const pivot = new THREE.Group(), skin = flap.finish('flap');
  pivot.name = surface;
  pivot.position.copy(hinge(stations[0]));
  pivot.userData.hinge = hinge(stations.at(-1)).sub(pivot.position).normalize().toArray();
  skin.position.copy(pivot.position).negate();
  pivot.add(skin);
  b.extras.add(pivot);
}

// Broad, single-piece atmospheric panels use the sailplane sections
// with a fixed hardpoint, an outboard elevon and a lit wingtip.
export function wideWing(b,type) {
  const paint = {navy:ink, mint:teal, carbon, copper, graphite, silver, orange:0xff651a};
  const stations = plans[type].map(([x,y,front,aft,color]) => [x,y,front,aft,paint[color]]);
  const swing = type==='swingWing', delta = type==='deltaWing';
  const panel = swing ? b.section() : b;
  const split = delta ? 4 : 3;
  const edge = delta ? carbon : steel;
  foil(panel,stations.slice(0,split+1),0,edge);
  foil(panel,stations.slice(split,-2),0,edge,'elevon');
  foil(panel,stations.slice(-3),0,edge);
  const [x,y,front,aft] = stations.at(-1);
  panel.rod(ink,[x,y,front-.13],[x,y,aft+.1],.068);
  panel.box(0x75fff9,[.142,.085,.24],[x,y,front-.11]);
  if (swing) {
    // Twin bearing caps bracket the moving skin, with a pointer on the upper race.
    b.box(steel,[.86,.44,1.27],[-.46,0,0]);
    for (const side of [-1,1]) {
      for (const [radius,height,offset,color] of [[.83,.19,.27,ink],[.72,.1,.39,silver],[.57,.07,.47,paint.orange],[.4,.08,.53,ink]]) {
        b.add(color,new THREE.CylinderGeometry(radius,radius,height,32),[0,side*offset,0]);
      }
      for (let i=0;i<8;i++) {
        const a = i*Math.PI/4;
        b.add(steel,new THREE.CylinderGeometry(.044,.055,.035,6),[.645*Math.cos(a),side*.45,.645*Math.sin(a)]);
      }
      panel.box(0x75fff9,[.35,.04,.09],[.19,side*.574,0]);
    }
    b.extras.add(panel.finish('sweepPivot'));
  } else {
    const r = delta ? .65 : .32;
    b.box(ink,[.46,r*2,1.62],[-.46,0,0]);
    for (const z of [-.58,.58]) b.box(delta ? copper : teal,[.5,r*2+.03,.1],[-.46,0,z]);
  }
}

/** Bind once per cloned panel. A mirrored fin needs opposite local rotation. */
export function surfaceMotion(shell) {
  const pivot = shell.getObjectByName('sweepPivot');
  const surfaces = (pivot ?? shell).children.filter(node => node.userData.hinge).map(node =>
    ({node, axis:new THREE.Vector3(...node.userData.hinge)}));
  if (!surfaces.length) return;
  return ({pitch=0,roll=0,yaw=0}, sweep=0) => {
    if (pivot) pivot.rotation.y = -sweepAngle(sweep);
    const mirror = Math.sign(shell.scale.x);
    for (const {node,axis} of surfaces) {
      // Positive pitch lifts both trailing edges. Right yaw moves both to starboard.
      const travel = node.name==='elevon' ? -pitch-mirror*roll :
        node.name==='aileron' ? -mirror*roll :
        node.name==='elevator' ? -pitch : node.name==='rudder' ? mirror*yaw :
        mirror*yaw - Math.sign(axis.x)*pitch;
      node.quaternion.setFromAxisAngle(axis,THREE.MathUtils.clamp(travel*1.45,-.55,.55));
    }
  };
}

const panels = {
  longRoot: [[-1,.07,-.68,.76],[1,.12,-.63,.69]],
  longPanel: [[-1,.12,-.63,.69],[1,.18,-.52,.56]],
  longOuter: [[-1,.18,-.52,.56],[.53,.23,-.40,.47,ink,.22],
    [.59,.232,-.395,.465,vermilion,.22],[.77,.238,-.38,.45,pearl,.22],[1,.25,-.35,.45]],
  longTip: [[-1,.25,-.35,.45],[-.14,.30,-.24,.415,vermilion,.23],
    [.04,.32,-.205,.41,pearl,.23],[.17,.34,-.18,.405,vermilion,.23],
    [.65,.41,-.055,.41,vermilion],[.85,.49,.04,.42,ink],[.95,.66,.14,.43,vermilion],[1,.97,.34,.46]],
  swiftRoot: [[-1,.07,-.68,.76,teal],[1,.10,-.73,.87,teal]],
  swiftPanel: [[-1,.10,-.73,.87,teal],[-.48,.11,-.61,.85,ink,.51],
    [-.20,.12,-.53,.84,pearl,.51],[1,.16,-.20,.85]],
  swiftTip: [[-1,.16,-.20,.85],[-.56,.18,-.04,.87,teal,.40],
    [-.41,.19,.02,.88,pearl,.40],[-.28,.20,.07,.89,ink,.40],
    [.66,.26,.5,.96,teal],[.9,.29,.69,.96,teal],[1,.3,.87,.94]],
  gullRoot: [[-1,.07,-.96,.96,blue],[.7,.59,-.92,.91,blue],[1,.63,-.91,.89]],
  gullPanel: [[-1,.63,-.91,.89,blue],[-.70,.63,-.89,.86,gold,.38],
    [-.47,.61,-.87,.84,pearl,.38],[-.34,.59,-.85,.83,blue,.38],[1,.39,-.74,.79]],
  gullOuter: [[-1,.39,-.74,.79,blue],[-.82,.37,-.70,.78,pearl,.49],
    [.34,.24,-.47,.78,gold,.42],[.46,.23,-.45,.78,pearl,.42],[1,.18,-.32,.78]],
  gullTip: [[-1,.18,-.32,.78],[-.87,.17,-.29,.78,blue,.45],
    [.39,.15,.02,.81,gold,.31],[.75,.17,.2,.81,gold],[.94,.19,.4,.76,gold],[1,.22,.63,.69]],
};

// Oval cross-sections [Z, width radius, height radius, vertical offset].
function body(b, sections, color = pearl) {
  const stripe = color===graphite ? copper : ink, trim = color===graphite ? champagne : silver;
  loft(b, sections, ([z,w,h,y], a) => [w*Math.cos(a), y + h*Math.sin(a), z],
    (_, j) => j < 24 || j >= 27 && j < 45 ? color : j === 26 || j === 45 ? trim : stripe);
}

function wheel(b, z, radius, depth) {
  const axle = -depth + radius, width = radius * .22;
  b.add(ink, new THREE.TorusGeometry(radius-width,width,12,32), [0,axle,z], [0,quarterTurn,0]);
  b.add(steel, new THREE.CylinderGeometry(radius*.64,radius*.64,width*2,20), [0,axle,z], [0,0,quarterTurn]);
  for (const sign of [-1,1]) {
    const x = sign * (width+.012);
    b.rod(ink,[x,-.28,z+.12],[x,axle,z],.023);
    b.add(silver,new THREE.CylinderGeometry(.035,.035,.033,12),[x,axle,z],[0,0,quarterTurn]);
  }
}

function cockpit(b, depth, swan = false) {
  body(b, [[-1,.02,.02,-.075],[-.97,.091,.09,-.07],[-.88,.17,.16,-.065],
    [-.67,.26,.243,-.055],[-.35,.34,.316,-.047],[.16,.394,.38,-.04],
    [.64,.415,.409,-.028],[1,.42,.42,-.02]], swan ? graphite : pearl);
  // Recessed sill, tinted bubble and the thin transverse arch over the seat.
  const canopy = [[-.7,.025,.03,.14],[-.57,.15,.16,.16],[-.29,.277,.303,.21],
    [.13,.346,.399,.249],[.48,.35,.43,.25],[.68,.315,.401,.234],[.94,.18,.23,.23],[1,.12,.16,.23]];
  const sill = swan ? copper : ink;
  for (const skin of [sill,'glass']) {
    loft(b, canopy, ([z,w,h,y], a) => [(w + (skin===sill ? .017 : 0))*Math.cos(a),
      y + h*Math.sin(a) + (skin===sill ? -.044 : 0), z], () => skin);
  }
  const arch = new THREE.TorusGeometry(1,.031,8,36,Math.PI).scale(.353,.432,.44);
  b.add(swan ? champagne : silver, arch, [0,.25,.48]);
  wheel(b, -.06, .127, depth);
}

function keel(b, broad, depth, swan = false) {
  body(b, [[-1,.42,.42,-.02],[-.68,.409,.416,-.02],[-.23,.369,.386,-.014],
    [.24,.31,.334,0],[.63,.25,.263,.015],[1,.20,.206,.026]], swan ? graphite : pearl);
  const width = broad ? .96 : .68, back = broad ? .96 : .76;
  foil(b, [[-1,.07,-width,back,swan ? graphite : broad ? blue : pearl],[1,.07,-width,back]],0,swan && copper);
  wheel(b, .07, .19, depth);
}

function tail(b, type) {
  body(b, [[-1,.10,.11,.076],[-.24,.093,.101,.09],[.46,.078,.078,.11],[.93,.011,.011,.13]],
    type==='swanTail' ? graphite : pearl);
  if (type === 'swanTail') {
    for (const side of [-1,1]) {
      const y = side*.085;
      foil(b, [[0,y,-.8,.44,graphite],[.74,y,-.25,.66,carbon],[1.2,y,.14,.81,copper,.25],
        [1.33,y,.25,.85,champagne,.25],[1.38,y,.29,.86,graphite,.25],
        [1.85,y,.76,1.02,copper],[2.06,y,1.03,1.09]],side>0 ? .57 : Math.PI-.57,copper,'ruddervator');
    }
  } else if (type === 'sailV') {
    for (const s of [-1,1]) {
      const y = .085 * s;
      foil(b, [[0,y,-.54,.58,blue],[.85,y,-.05,.66,pearl,.14],
        [1.1,y,.08,.69,blue,.14],[1.53,y,.31,.77,gold],[1.77,y,.48,.78]],s===1 ? .61 : Math.PI-.61,null,'ruddervator');
    }
  } else if (type === 'sailT') {
    foil(b, [[.06,0,-.51,.69],[.77,0,-.04,.75,vermilion,.21],
      [.89,0,.04,.76,pearl,.21],[1,0,.10,.76,ink,.21],[1.46,0,.34,.78]],quarterTurn,null,'rudder');
    foil(b, [[-1.53,1.42,.44,.75,vermilion],[-1.10,1.42,.33,.76],
      [0,1.42,.12,.79],[1.10,1.42,.33,.76,vermilion],[1.53,1.42,.44,.75]],0,null,'elevator');
  } else {
    foil(b, [[.05,0,-.44,.62,ink],[.64,0,-.023,.66,teal,.16],
      [.89,0,.14,.67,pearl,.16],[.96,0,.19,.67,teal,.16],[1.16,0,.36,.67]],quarterTurn,null,'rudder');
    foil(b, [[-1,.56,-.08,.47,teal],[-.52,.56,-.08,.47,ink],[.27,.56,.12,.44]],0,null,'elevator');
  }
}

// Dihedral, leading and trailing edges along the half-span.
const swanSections = [[.07,-.96,.96],[.13,-.79,1.08],[.18,-.59,1.21],[.22,-.32,1.38],
  [.27,.02,1.58],[.33,.48,1.88],[.44,1.04,2.23]];
const swanWings = ['swanRoot','swanInner','swanMid','swanOuter','swanSweep','swanWrist'];

function swanWing(b, index, area) {
  const inner = swanSections[index], outer = swanSections[index+1];
  foil(b,[[-1,...inner,index%2 ? carbon : graphite],[1,...outer]],0,copper,index>=4 ? 'aileron' : null);
  const height = (inner[0]+outer[0])/2, edge = (inner[2]+outer[2])/2;
  b.rod(copper,[-1,inner[0],inner[2]],[1,outer[0],outer[2]],.021);
  b.rod(steel,[0,height,edge-.1],[0,height,edge+.09],.055);
  // A roll-out blanket on a two-axis pivot. Size the absorber to its real aperture.
  const cloth = b.section(), width = 1.9, length = area/width;
  const skew = (outer[2]-inner[2])/2;
  const strip = (skin,w,h,d,x,z) => {
    const shape = new THREE.BoxGeometry(w,h,d).translate(x,0,z);
    shape.applyMatrix4(new THREE.Matrix4().makeShear(0,skew,0,0,0,0));
    cloth.add(skin,shape);
  };
  strip('absorber',width,.024,length,0,length/2);
  for (const sign of [-1,1]) strip(copper,.024,.048,length,sign*width/2,length/2);
  for (let i=1;i<8;i++) strip(graphite,.011,.03,length,width*(i/8-.5),length/2);
  for (let i=0;i<=4;i++) strip(i%4 ? graphite : champagne,width,.035,.018,0,length*i/4);
  const panel = cloth.finish('blanket');
  panel.position.set(0,height,edge+.07);
  b.extras.add(panel);
}

/** Each panel is built once in starboard coordinates. Assembly mirrors the port side. */
export function airframe(b, type, { gearDepthM:depth, solarM2 }) {
  if (panels[type]) {
    const outer = ['longOuter','swiftPanel','gullOuter'].includes(type);
    foil(b, panels[type],0,null,outer ? 'aileron' : null);
    if (type === 'swiftRoot') body(b, [[.22,.01,.01,.08],[.69,.113,.121,.07],[1,.109,.115,.07]], ink);
  } else if (swanWings.includes(type)) swanWing(b,swanWings.indexOf(type),solarM2);
  else if (type === 'swanTip') {
    foil(b,[[-1,...swanSections.at(-1),graphite],[-.56,.48,1.2,2.31,copper,.34],
      [-.41,.505,1.26,2.34,champagne,.34],[-.35,.52,1.28,2.35,carbon,.34],
      [.38,.72,1.72,2.52,graphite],[.68,.92,2,2.63,copper],[.88,1.23,2.29,2.74,carbon],
      [.97,1.56,2.58,2.83,champagne],[1,1.8,2.86,2.91]],0,copper);
    b.add(0x75fff9,new THREE.SphereGeometry(.045,12,8),[.98,1.66,2.78]);
  } else if (type === 'sailCockpit' || type === 'swanCanopy') cockpit(b, depth, type==='swanCanopy');
  else if (type === 'fieldKeel' || type === 'sailKeel' || type==='swanKeel') keel(b, type!=='fieldKeel', depth, type==='swanKeel');
  else if (type === 'sailBoom' || type==='swanBoom') body(b,
    [[-1,.20,.206,.026],[-.4,.143,.15,.055],[.3,.114,.12,.069],[1,.10,.11,.076]],
    type==='swanBoom' ? graphite : pearl);
  else if (type === 'sailCap') body(b, [[-1,.20,.206,.026],[-.6,.14,.153,.05],[-.12,.003,.003,.094]]);
  else if (type === 'twinBoom') body(b, [[-1,.109,.115,.07],[1,.10,.11,.076]], ink);
  else if (type === 'twinBridge') foil(b, [[-1,.56,-.08,.47,teal],[1,.56,-.08,.47]],0,null,'elevator');
  else tail(b, type);
}

import * as THREE from 'three';
import { surfaceMaterial } from 'vidgen/surface-maps';
import { craftKit } from 'vidgen/space-craft';
import { CATALOG } from './yard-blueprint.mjs';
import { airframe, wideWing } from './yard-sailplane.mjs';
import { rotor } from './yard-rotor.mjs';
import { cabin } from './yard-rooms.mjs';

const TURN = Math.PI * 2, QUARTER = Math.PI / 2;
const white = 0xe7e9e9, shell = 0xc1ced8, trim = 0x758ca2, ink = 0x1f2c3c;
const gold = 0xffa126, orange = 0xeb5b20, blue = 0x327798;
const ice = 0x75fff9, lamp = 0xffecb7, red = 0xff523c;
const lit = new Set([ice, lamp, red]);
const tint = color => new THREE.Color(color).toArray();
const both = [-1,1];

function around(count, build) {
  for (let i = 0; i < count; i++) {
    const a = TURN * i / count;
    build(a, Math.cos(a), Math.sin(a), i);
  }
}

// A block uses a few merged meshes, independently of its detail count.
// The kit supplies the shared plate maps, cells, engine bells and fittings.
function tools(kit, paint = 'skin') {
  const bins = kit.bins(), extras = new THREE.Group();
  function add(color, geometry, where = [0,0,0], angle = [0,0,0], uv = 'box') {
    const at = new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(...angle)).setPosition(...where);
    const skin = typeof color === 'string' ? color : lit.has(color) ? 'lights' : paint;
    bins.add(skin, geometry, { at, uv, tint: typeof color === 'string' ? null : tint(color) });
  }
  function box(color, size, where, angle) {
    add(color, new THREE.BoxGeometry(...size), where, angle);
  }
  function rod(color, start, end, radius = .025) {
    bins.rod('skin', new THREE.Vector3(...start), new THREE.Vector3(...end), radius, 8, { tint: tint(color) });
  }
  function disk(color, radius, start, end, aftRadius = radius, sides = 32) {
    const shape = new THREE.CylinderGeometry(aftRadius, radius, end-start, sides);
    add(color, shape, [0,0,(start+end)/2], [QUARTER,0,0], [TURN*radius,end-start]);
  }
  function ring(color, radius, z, thickness = .025) {
    add(color, new THREE.TorusGeometry(radius,thickness,6,40), [0,0,z], [0,0,0], 'keep');
  }
  function mount(group, z = 0) {
    group.rotation.x = -QUARTER;
    group.position.z = z;
    extras.add(group);
  }
  return { kit, add, box, rod, disk, ring, mount, extras, section:() => tools(kit,paint), finish(type) {
    const group = bins.group(type);
    if (extras.children.length) group.add(...extras.children.slice());
    return group;
  } };
}

function capsule({ add, box, disk, ring, rod, kit, mount }, bridge) {
  // Chamfered fuselage, split canted windscreen and a raised dorsal canopy.
  disk(white,.44,-.78,-.17,.75,12);
  disk(shell,.75,-.17,.68,.75,12);
  disk(ink,.75,.59,.79,.72,12);
  disk(orange,.765,.4,.565,.765,12);
  ring(white,.735,.6);
  if (bridge) {
    disk(ink,.78,-.42,.095,.78,12);
    disk(white,.73,-.58,-.41,.79,12);
    around(12, (a,x,y) => {
      box('glass',[.045,.34,.37],[x*.757,y*.757,-.16],[0,0,a]);
      box(ice,[.05,.28,.038],[x*.769,y*.769,-.32],[0,0,a]);
    });
    const cap = kit.cupola({ radius:.4, lit:false });
    cap.position.y = .48;
    mount(cap);
    cap.rotation.x = 0;
  } else {
    const dome = (color,x,y,z) => add(color, new THREE.SphereGeometry(1,28,14).scale(x,y,z),
      [0,.29,-.16],[-.19,0,0]);
    dome(ink,.672,.49,.63);
    dome('glass',.688,.507,.596);
    for (const s of both) {
      rod(white,[s*.55,.52,.19],[s*.22,.705,-.17],.036);
      rod(white,[s*.22,.705,-.17],[s*.18,.454,-.675],.028);
      box(ice,[.035,.05,.32],[s*.668,.377,-.127],[-.18,0,s*.3]);
    }
  }
  for (const s of both) {
    box(white,[.16,.25,.93],[s*.668,-.12,.075]);
    box(ink,[.17,.11,.63],[s*.674,-.115,.09]);
    box(s>0 ? ice : red,[.175,.055,.26],[s*.68,-.115,-.075]);
  }
}

// A compact fixed race or a tilting cradle on two opposed trunnions.
function flywheel({ add, box, rod, ring, extras, section }, gimballed) {
  const rotor = section(), radius = gimballed ? .414 : .56;
  const accent = gimballed ? gold : ice;
  rotor.ring(gimballed ? orange : blue,radius,0,.1);
  rotor.disk(trim,.158,-.146,.146,.158,12);
  for (const s of both) {
    rotor.ring(accent,radius,s*.086,.024);
    rotor.ring(ink,.122,s*.147,.038);
  }
  around(6,(a,x,y,i) => {
    rotor.rod(i%2 ? shell : ink,[x*.12,y*.12,0],[x*radius,y*radius,0],.062);
    rotor.box(i===0 ? accent : white,[.104,.135,.216],[x*radius,y*radius,0],[0,0,a]);
  });
  const wheel = rotor.finish('flywheel');
  if (gimballed) {
    ring(white,.737,0,.06);
    add(trim,new THREE.TorusGeometry(.737,.044,6,40),[0,0,0],[QUARTER,0,0],'keep');
    for (const s of both) {
      rod(ink,[s*.529,0,0],[s*.793,0,0],.121);
      rod(gold,[s*.656,0,0],[s*.72,0,0],.145);
      box(ink,[.34,.126,.23],[0,s*.73,0]);
      box(lamp,[.211,.135,.107],[0,s*.73,0]);
    }
    const cradle = section();
    cradle.ring(orange,.578,0,.049);
    for (const s of both) {
      cradle.rod(shell,[0,0,s*.213],[0,s*.545,s*.159],.044);
      cradle.rod(trim,[0,s*.545,s*.159],[0,s*.578,0],.059);
    }
    cradle.disk(ink,.073,-.248,.248);
    const pivot = cradle.finish('cradle');
    pivot.rotation.x = .69;
    pivot.add(wheel);
    extras.add(pivot);
  } else {
    for (const s of both) {
      ring(white,.696,s*.21,.074);
      ring(blue,.7,s*.272,.031);
      rod(trim,[-.682,0,s*.235],[.682,0,s*.235],.045);
      rod(ink,[0,0,s*.136],[0,0,s*.284],.078);
    }
    around(8,(a,x,y) => {
      box(ink,[.117,.18,.446],[x*.731,y*.731,0],[0,0,a]);
      box(ice,[.053,.08,.283],[x*.773,y*.773,0],[0,0,a]);
    });
    extras.add(wheel);
  }
}

function dock({ kit, mount, disk, ring, box }) {
  disk(ink,.5,-.39,.78);
  disk(white,.56,-.32,.5,.69);
  disk(orange,.66,.3,.44,.70);
  disk(trim,.7,.48,.7);
  disk(ink,.724,-.52,-.38);
  ring(ice,.7,-.514,.026);
  around(8,(a,x,y) => {
    box(white,[.14,.17,.19],[x*.689,y*.689,-.412],[0,0,a]);
    box(gold,[.06,.09,.22],[x*.721,y*.721,-.415],[0,0,a]);
    box(shell,[.09,.13,.56],[x*.606,y*.606,-.031],[0,-.15,a,'ZYX']);
  });
  mount(kit.dockingPort({radius:.56}),-.41);
}

const tankColors = { tank:orange, hydrogen:blue, xenon:0x886bd7, deuterium:0x28b7ae,
  kerosene:gold, monopropellant:0xbace59 };

function reservoir({ add, disk, ring, rod, box }, type) {
  const color = tankColors[type], r = type === 'xenon' ? .53 : .713;
  disk(color,r,-.52,.52);
  disk(ink,r*.72,-.79,.79);
  for (const s of both) {
    add(shell,new THREE.SphereGeometry(r,32,12).scale(1,1,.385),[0,0,s*.49]);
    for (const [z,shade,width] of [[.48,ink,.043],[.395,white,.046],[.29,white,.012]]) {
      ring(shade,r,s*z,width);
    }
  }
  around(4,(a,x,y) => {
    rod(white,[x*(r+.04),y*(r+.04),-.57],[x*(r+.04),y*(r+.04),.57],.033);
    box(ink,[.085,.14,.32],[x*r,y*r,0],[0,0,a]);
    box(ice,[.022,.068,.19],[x*(r+.048),y*(r+.048),-.034],[0,0,a]);
  });
}

function engine({ kit, mount, disk, ring, rod, box }, type) {
  const jet = type === 'turbine', ion = type === 'ion';
  const color = type === 'booster' ? orange : type === 'nuclear' ? gold : type === 'fusion' ? blue : white;
  const exit = { chemical:.535, booster:.735, ion:.47, nuclear:.61, fusion:.655, turbine:.5 }[type];
  const length = jet || ion ? .585 : 1.12;
  disk(ink,.625,-.785,.76-length,.48);
  disk(color,.715,-.68,-.41);
  ring(orange,.693,-.408,.038);
  if (jet) {
    disk(white,.73,-.58,.22,.65);
    disk(ink,.634,-.799,-.72);
    around(16,(a,x,y) => box(trim,[.32,.064,.047],[x*.43,y*.43,-.775],[0,.13,a,'ZYX']));
  } else {
    around(8,(a,x,y) => {
      rod(shell,[x*.66,y*.66,-.455],[x*.42,y*.42,.055],.04);
      box(trim,[.095,.14,.3],[x*.69,y*.69,-.556],[0,0,a]);
    });
    if (type === 'fusion' || ion) {
      for (let i = 0; i < 4; i++) ring(i%2 ? ice : trim, .53, -.34+i*.087,.035);
    }
  }
  const kind = ion ? 'ion' : jet ? 'air' : type === 'chemical' ? 'chemical' : 'vacuum';
  mount(kit.engine({exit, length, kind}), .773-length);
}

// Twin folding absorber banks with copper headers, return pipes and a central gimbal.
function thermalPanel({ kit, box, add, extras }) {
  box(ink,[.34,.15,.54],[0,-.1,0]);
  add(trim,new THREE.SphereGeometry(.18,16,10));
  const carrier = tools(kit);
  carrier.box(shell,[.34,.085,1.44],[0,.14,0]);
  carrier.box(ink,[.16,.1,1.53],[0,.15,0]);
  const pivot = carrier.finish('gimbal');
  extras.add(pivot);
  for (const side of both) {
    const bank = tools(kit), copper = 0xe48848;
    bank.box(ink,[.62,.065,1.5],[.31,0,0]);
    for (let i=0;i<6;i++) {
      const x = .055+.1*i;
      bank.box('absorber',[.095,.046,1.38],[x,.042,0]);
      bank.rod(copper,[x,-.032,-.7],[x,-.032,.7],.014);
    }
    for (const s of both) {
      bank.rod(copper,[0,.026,s*.72],[.62,.026,s*.72],.036);
      bank.box(gold,[.067,.1,.09],[0,.012,s*.72]);
      bank.box(trim,[.62,.03,.035],[.31,-.058,s*.48]);
    }
    bank.box(shell,[.035,.11,1.52],[.62,0,0]);
    const leaf = bank.finish('bank');
    leaf.position.set(side*.16,.14,0);
    leaf.scale.x = side;
    pivot.add(leaf);
  }
}

// A luminous drum behind bowed copper ribs, with matching hexagonal end shields.
function thermalReactor({ disk, ring, rod, box }) {
  const copper = 0xd67439, ceramic = 0xf8dfbf;
  disk(ink,.42,-.78,.78,.42,12);
  disk(red,.43,-.45,.45);
  for (const z of [-.32,-.16,0,.16,.32]) {
    ring(copper,.465,z,.054);
    ring(lamp,.515,z,.019);
  }
  for (const s of both) {
    const cap = s*.55;
    disk(ink,.76,cap-.11,cap+.11,.76,6);
    disk(orange,.775,cap-.062,cap+.062,.775,6);
    disk(ceramic,.63,s*.69-.04,s*.69+.04,.63,6);
    ring(copper,.47,s*.735,.04);
    ring(lamp,.35,s*.782,.016);
  }
  around(6,(a,x,y) => {
    const at = (r,z) => [x*r,y*r,z];
    for (const s of both) {
      rod(copper,at(.565,s*.55),at(.735,s*.2),.052);
      box(ceramic,[.16,.17,.185],at(.655,s*.55),[0,0,a]);
      box(ink,[.045,.095,.117],at(.721,s*.55),[0,0,a]);
    }
    rod(copper,at(.735,-.2),at(.735,.2),.052);
    box(ink,[.127,.143,.19],at(.735,0),[0,0,a]);
    box(lamp,[.023,.079,.1],at(.789,0),[0,0,a]);
  });
}

// Two insulated salt tanks, exposed copper coils and a luminous sight glass.
function thermalBattery({ add, rod, box }) {
  const copper = 0xde733f, enamel = 0x1e626c;
  box(ink,[.32,1.32,1.06]);
  for (const s of both) {
    const x = s*.4;
    add(enamel,new THREE.CylinderGeometry(.328,.328,1.28,20),[x,0,0]);
    for (let i=-3;i<=3;i++) {
      add(copper,new THREE.TorusGeometry(.346,.036,6,28),[x,i*.14,0],[QUARTER,0,0],'keep');
    }
    for (const end of both) {
      add(white,new THREE.CylinderGeometry(.378,.378,.18,10),[x,end*.595,0]);
      add(ink,new THREE.CylinderGeometry(.25,.25,.06,10),[x,end*.71,0]);
      rod(gold,[x,end*.743,0],[0,end*.743,0],.048);
    }
    box(shell,[.27,1.36,.09],[0,0,s*.54]);
    box(ink,[.19,1.18,.095],[0,0,s*.555]);
    box(lamp,[.105,1.04,.025],[0,0,s*.607]);
    for (let i=-2;i<=2;i++) box(trim,[.15,.025,.04],[0,i*.18,s*.609]);
  }
}

function power({ box, disk, ring, add }, type) {
  if (type === 'solar' || type === 'radiator') {
    box(trim,[1.6,.086,1.6]);
    box(ink,[1.52,.094,1.52]);
    for (const s of both) {
      box(gold,[.082,.13,1.595],[s*.73,0,0]);
      if (type === 'solar') {
        for (const z of both) box('cells',[.635,.11,.69],[s*.34,0,z*.36]);
      } else {
        for (let i=-5; i<=5; i++) box(shell,[.612,.133,.097],[s*.33,0,i*.131]);
      }
    }
    box(white,[1.595,.132,.067]);
    box(trim,[.08,.137,1.57]);
    return;
  }
  if (type === 'battery') {
    box(ink,[1.29,1.14,1.34]);
    for (let i=-2; i<=2; i++) {
      const z = i*.279;
      box(i%2 ? trim : white,[1.39,1.24,.22],[0,0,z]);
      box(ink,[.43,.07,.178],[0,.624,z]);
      for (const x of [-.125,0,.125]) box(ice,[.079,.033,.077],[x,.66,z]);
    }
    return;
  }
  const reactor = type === 'reactor';
  disk(ink,.525,-.775,.775);
  for (let i=-4; i<=4; i++) {
    const z = i*.121;
    disk(reactor ? trim : shell,.722,z-.032,z+.032);
    ring(reactor ? lamp : ice,.548,z+.049,.013);
  }
  for (const s of both) {
    add(reactor ? 'foil' : 'aluminium',new THREE.CylinderGeometry(.7,.7,.122,24),[0,0,s*.652],[QUARTER,0,0]);
    box(reactor ? gold : blue,[.09,.25,1.368],[s*.705,0,0]);
  }
}

function frame({ kit, mount, box, disk, rod, add, ring }, type) {
  if (type === 'truss') return mount(kit.truss({ length:1.5,width:.99,bays:2 }));
  if (type === 'hull' || type === 'adapter') {
    mount(kit.hull({shape:type==='hull'?'cylinder':'taper', radius:.68, radius2:.32,
      length:1.48, rails:4, greebles:.4, bands:1, stripe:.25 }));
  } else if (type === 'node') {
    add('aluminium',new THREE.SphereGeometry(.752,24,14));
    for (const axis of [[0,0,0],[QUARTER,0,0],[0,0,QUARTER]]) {
      add(ink,new THREE.CylinderGeometry(.402,.402,1.54,16),[0,0,0],axis);
      add(white,new THREE.CylinderGeometry(.47,.47,1.475,16),[0,0,0],axis);
    }
  } else if (type === 'arm') {
    disk(trim,.32,.21,.72);
    for (const [a,b] of [[[0,0,.43],[.56,.52,.18]], [[.56,.52,.18],[-.405,.42,-.45]]]) {
      rod(white,a,b,.135);
      add(ink,new THREE.SphereGeometry(.19,16,10),b);
    }
    for (const s of both) rod(gold,[-.41,.42,-.45],[-.41+s*.194,.42,-.74],.052);
  } else if (type === 'decoupler') {
    disk(ink,.59,-.43,.43);
    for (const s of both) ring(white,.663,s*.335,.094);
    around(20,(a,x,y,i) => box(i%2 ? gold : ink,[.18,.205,.4],[x*.65,y*.65,0],[.29,0,a,'ZYX']));
  }
}

function atmosphere({ add, box, disk, ring, rod }, type) {
  if (type === 'wing' || type === 'fin') {
    const span = type==='fin' ? 1.24 : 1.49;
    const outline = new THREE.Shape();
    outline.moveTo(-span/2,-.729);
    outline.lineTo(-span/2,.05);
    outline.lineTo(0,.71);
    outline.lineTo(span/2,.05);
    outline.lineTo(span/2,-.729);
    const wing = new THREE.ExtrudeGeometry(outline, {depth:.1, bevelThickness:.02, bevelSize:.022, bevelSegments:1});
    add(white,wing,[0,.05,0],[-QUARTER,0,0]);
    box(ink,[span,.147,.16],[0,0,.706]);
    box(type==='wing'?orange:blue,[span,.15,.15],[0,0,.483]);
    for (const s of both) rod(trim,[0,0,-.719],[s*span*.495,0,-.05],.058);
  } else if (type === 'gear' || type === 'gear-down') {
    // In air the tyre tread reaches the flight model's 1.45 m contact plane.
    const axle = type === 'gear-down' ? -1.45 + .227 + .115 : -.444;
    box(shell,[1.25,.405,1.5],[0,.179,0]);
    for (const s of both) {
      rod(ink,[s*.49,.159,-.42],[s*.37,axle,0],.09);
      rod(gold,[s*.49,.159,.46],[s*.37,axle,0],.064);
      add(ink,new THREE.TorusGeometry(.227,.115,10,24),[s*.37,axle,0],[0,QUARTER,0]);
      add(trim,new THREE.CylinderGeometry(.17,.17,.253,16),[s*.37,axle,0],[0,0,QUARTER]);
    }
  } else if (type === 'parachute') {
    box(ink,[1.41,.905,1.32]);
    for (const s of both) {
      box(orange,[.64,.88,1.28],[s*.35,.208,0]);
      box(shell,[1.445,1.13,.15],[0,.101,s*.37]);
    }
  } else {
    disk('tiles',.51,-.444,-.269,.789);
    disk(ink,.791,-.269,-.15);
    disk(trim,.744,-.15,.135,.345);
    ring(orange,.736,-.073);
  }
}

function living({ kit, mount, disk, ring, rod, box }, type) {
  if (type === 'ring') {
    ring(white,.61,0,.185);
    ring(orange,.623,-.168,.03);
    ring(ink,.623,.168,.03);
    disk(trim,.255,-.5,.5);
    around(12,(a,x,y,i) => {
      if (!(i%3)) rod(trim,[0,0,0],[x*.59,y*.59,0],.078);
      box(lamp,[.046,.089,.17],[x*.767,y*.767,0],[0,0,a]);
    });
  } else if (type === 'greenhouse') {
    disk(0x297c60,.677,-.6,.6);
    for (const z of [-.657,-.2,.2,.657]) ring(white,.658,z,.063);
    around(10,(a,x,y) => {
      rod(trim,[x*.677,y*.677,-.665],[x*.677,y*.677,.665],.032);
      rod(ice,[x*.62,y*.29,-.54],[x*.62,y*.29,.54],.014);
    });
  } else if (type === 'airlock') {
    mount(kit.airlock({radius:.59,length:1.09}),.055);
  } else {
    const lab = type === 'science';
    mount(kit.hull({radius:.664,length:1.44,shape:lab?'prism':'cylinder',
      windows:{count:8,rows:lab?1:2,size:[.26,.132],from:.27,to:.61,lit:1},
      stripe:.78,rails:3,greebles:.35}));
    if (lab) ring(blue,.7,.6,.07);
  }
}

function payload({ add, box, disk, ring, rod, kit, mount }, type) {
  if (type === 'antenna') {
    disk(trim,.332,.03,.517);
    mount(kit.dish({diameter:1.49, neck:.365, gimbal:false}),.311);
  } else if (type === 'cargo') {
    box(ink,[1.49,1.39,1.55]);
    for (let i=-2; i<=2; i++) {
      box(i%2 ? gold : orange,[1.523,1.42,.216],[0,0,i*.263]);
      box(trim,[1.559,1.475,.058],[0,0,i*.259]);
    }
    for (const s of both) box(shell,[.17,1.534,1.59],[s*.64,0,0]);
  } else if (type === 'submarine') {
    add(gold,new THREE.SphereGeometry(.535,24,14).scale(1,1,1.47));
    ring(trim,.51,.072,.051);
    disk('glass',.242,-.75,-.537,.389);
    for (const s of both) {
      rod(ink,[s*.609,0,-.51],[s*.609,0,.605],.13);
      box(white,[.351,.122,.6],[s*.51,0,0]);
      box(lamp,[.16,.16,.11],[s*.61,0,-.52]);
    }
  } else {
    const rover = type === 'rover';
    box(shell,[.923,.385,1.22]);
    box('foil',[.78,.215,.7],[0,.237,.182]);
    rod(trim,[0,0,-.38],[0,.579,-.382],.07);
    box(ink,[.53,.187,.216],[0,.568,-.382]);
    for (const s of both) {
      box(ice,[.09,.091,.05],[s*.15,.564,-.49]);
      for (const z of [-.493,.493]) {
        rod(orange,[0,0,0],[s*.535,rover?-.31:.1,z],.082);
        if (rover) {
          add(ink,new THREE.CylinderGeometry(.26,.26,.219,20),[s*.615,-.34,z],[0,0,QUARTER]);
          add(trim,new THREE.CylinderGeometry(.14,.14,.261,12),[s*.615,-.34,z],[0,0,QUARTER]);
        } else {
          add(ink,new THREE.TorusGeometry(.213,.04,6,22),[s*.545,.14,z],[QUARTER,0,0]);
          box(white,[.049,.05,.4],[s*.545,.14,z]);
        }
      }
    }
  }
}

function deepSpace({ disk, box, ring, rod, add }, type) {
  if (type === 'sail') {
    add('foil-silver',new THREE.CylinderGeometry(.05,.785,.224,4),[0,0,0],[-QUARTER,0,0]);
    for (const [x,y] of [[1,0],[-1,0],[0,1],[0,-1]]) rod(gold,[0,0,-.11],[x*.76,y*.76,.11]);
    disk(blue,.139,-.31,.31);
  } else if (type === 'dust') {
    for (const z of [-.238,0,.237]) disk(z ? shell : trim,.77,z,z+.058,.771,8);
    disk(ink,.34,-.367,.423);
    ring(blue,.708,-.229,.047);
  } else {
    disk(ink,.409,-.711,.671);
    disk('glass',.367,-.728,-.71);
    for (let i=-2; i<=2; i++) ring(i%2 ? ice : shell,.421,.239*i,.048);
    for (const s of both) box(shell,[.213,.389,1.36],[s*.538,0,0]);
    disk(ice,.131,-.757,-.71);
  }
}

function build(b, type) {
  const { box, disk, rod, ring, kit, mount } = b;
  if (type === 'brace') {
    disk(trim,.26,-.96,.96);
    disk(white,.282,-.267,.267);
    ring(gold,.278,0,.03);
    for (const s of both) {
      rod(shell,[s*.305,0,-.845],[s*.305,0,.845],.058);
      rod(trim,[s*.32,0,-.595],[-s*.32,0,.595],.038);
    }
    return;
  }
  if (type === 'cockpit' || type === 'bridge') return capsule(b,type==='bridge');
  if (type === 'reactionWheel' || type === 'cmg') return flywheel(b,type==='cmg');
  if (type === 'solarThermal') return thermalPanel(b);
  if (type === 'thermalReactor') return thermalReactor(b);
  if (type === 'thermalBattery') return thermalBattery(b);
  if (type === 'contra') return mount(rotor(tools(kit),tools(kit),tools(kit),around));
  if (type === 'gear-down') return atmosphere(b,type);
  if (type === 'computer') {
    disk(trim,.59,-.434,.434,.59,8);
    ring(ice,.55,-.447,.028);
    box(ink,[.556,.47,.541],[0,0,-.4]);
    for (const x of [-.145,0,.145]) box(ice,[.049,.213,.147],[x,0,-.637]);
  } else if (type === 'rcs') {
    box(white,[.868,.706,.868]);
    box(orange,[.91,.199,.91]);
    for (const s of both) {
      const jets = kit.thrusters({size:.435});
      mount(jets);
      jets.rotation.x = s < 0 ? Math.PI : 0;
      jets.position.y = .159*s;
    }
  } else if (type === 'dock') dock(b);
  else if (type === 'wreck') {
    for (const s of both) {
      rod(ink,[-.46,s*.315,-.431],[.23,-s*.31,.51],.116);
      box(0x341e20,[.424,.591,.45],[s*.133,0,s*.224],[s*.51,0,.136]);
      box(red,[.061,.385,.084],[s*.289,.162,s*.413],[.2,-.52,.26]);
    }
  } else if (type === 'spar' || type === 'joint') {
    const r = type === 'joint' ? .487 : .138;
    disk(ink,r,-.989,.989);
    disk(trim,r*1.09,-.166,.166);
    ring(type==='joint'?white:gold,r*1.11,0,.023);
    around(4,(a,x,y) => rod(shell,[r*x,r*y,-.898],[r*x,r*y,.898],.034));
  } else {
    const builders = { Structure:frame, Power:power, Propulsion:engine, Propellant:reservoir,
      Atmosphere:atmosphere, Payload:payload, 'Living space':living, Interstellar:deepSpace };
    builders[CATALOG[type].group](b,type);
  }
}

/** Geometry and maps are shared between ships. Animated materials belong to a single block. */
export function partsKit() {
  const kit = craftKit({seed:54, accent:orange, lit:1});
  const m = kit.materials;
  m.aluminium.metalness = .33;
  m.steel.metalness = .49;
  m.nozzle.metalness = .48;
  m.dark.metalness = .38;
  m.foil.metalness = .47;
  m['foil-silver'].metalness = .47;
  m.cells.metalness = .34;
  m.cells.roughness = 1.34;
  m.cells.emissive.setHex(0x112959);
  m.glass.color.setHex(0x164e68);
  m.glass.emissive.setHex(0x0a3145);
  m.glass.metalness = .25;
  m.glass.roughness = .34;
  m.lights = new THREE.MeshBasicMaterial({ vertexColors:true, toneMapped:false });
  m.absorber = new THREE.MeshStandardMaterial({ color:0x0d1014, roughness:1, metalness:0 });
  m.enamel = surfaceMaterial('lacquer',{ vertexColors:true, roughness:.31, metalness:.09 });
  m.skin = m.paint.clone();
  m.skin.color.setHex(0xffffff);
  m.skin.roughness = .64;
  m.skin.metalness = .22;
  const cache = new Map();
  return {
    get(type, inside = false) {
      const key = inside ? 'inside-' + type : type;
      if (!cache.has(key)) {
        const sail = CATALOG[type]?.group === 'Sailplane';
        const wide = CATALOG[type]?.pressure;
        const b = tools(kit, sail || wide ? 'enamel' : 'skin');
        if (wide) wideWing(b,type);
        else if (sail) airframe(b,type,CATALOG[type]);
        else if (inside) cabin(b,type);
        else build(b,type);
        const group = b.finish(key);
        group.traverse(node => {
          // Drop kit metadata pointing to siblings. Preserve animation data for clones.
          const {plume, hinge} = node.userData;
          node.userData = plume ? {plume} : hinge ? {hinge} : {};
          if (node.isMesh && !node.userData.plume) node.geometry.computeBoundingSphere();
        });
        cache.set(key,group);
      }
      return cache.get(key);
    },
    dispose() {
      for (const group of cache.values()) group.traverse(node => {
        node.geometry?.dispose();
        node.material?.dispose();
      });
    },
  };
}

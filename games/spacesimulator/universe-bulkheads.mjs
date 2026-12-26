import * as THREE from 'three';
import { ink,seam,steel,white,blue,gold,cyan,amber,lamp,red,both } from './universe-cabin-art.mjs';
import { bridge,rack } from './universe-fittings.mjs';

const axes=[[0,0,-1],[0,0,1],[-1,0,0],[1,0,0],[0,1,0],[0,-1,0]];
const forward=new THREE.Vector3(0,0,-1);

function panels({box},floor) {
  box(ink,[2,2,.055],[0,0,-.971]);
  for (let i=-2;i<=2;i++) {
    const x=i*.36;
    for (const s of both) {
      box(floor?blue:white,[.347,.849,.051],[x,.442*s,-.923]);
      if (floor) {
        for (let k=0;k<6;k++) box(ink,[.287,.022,.012],[x,(.1+.123*k)*s,-.896]);
      } else {
        box(steel,[.225,.042,.018],[x,.57*s,-.895]);
        box(ink,[.145,.027,.019],[x,.57*s,-.893]);
      }
    }
    box(steel,[.35,.044,.038],[x,0,-.925]);
  }
  for (const s of both) {
    box(ink,[.056,1.78,.079],[.554*s,0,-.87]);
    box(floor?cyan:lamp,[.026,1.61,.023],[.554*s,0,-.829]);
    if (!floor) {
      box(blue,[1.112,.267,.044],[0,.641*s,-.868]);
      for (let j=-3;j<=3;j++) box(ink,[.116,.103,.024],[.135*j,.639*s,-.842]);
    }
  }
}

// Frame the actual opening, with two bevels, a gasket and a recessed lamp.
function frame({box},w,h,light) {
  for (const s of both) {
    box(ink,[2,1-h,.075],[0,s*(1+h)/2,-.962]);
    box(ink,[1-w,2*h,.075],[s*(1+w)/2,0,-.962]);
    box(steel,[.09,2*h+.18,.088],[s*(w+.045),0,-.888]);
    box(steel,[2*w,.09,.088],[0,s*(h+.045),-.888]);
    box(seam,[.073,2*h+.1,.046],[s*(w+.038),0,-.832]);
    box(seam,[2*w,.064,.046],[0,s*(h+.033),-.832]);
    box(light,[.011,h*1.14,.015],[s*(w+.047),0,-.803]);
    box(light,[w*.88,.011,.015],[0,s*(h+.036),-.803]);
    for (const t of both) {
      box(blue,[.262,.11,.168],[s*(w-.036),t*(h-.036),-.891],[0,0,-s*t*Math.PI/4]);
      box(white,[.171,.03,.025],[s*(w-.036),t*(h-.036),-.795],[0,0,-s*t*Math.PI/4]);
      box(gold,[.058,.021,.014],[s*(w-.036),t*(h-.036),-.779],[0,0,-s*t*Math.PI/4]);
    }
  }
}

function portal(b,vertical) {
  const {box,rod}=b;
  frame(b,.453,.453,cyan);
  for (const s of both) {
    box(white,[.335,1.58,.057],[s*.735,0,-.889]);
    box(blue,[.117,1.57,.044],[s*.72,0,-.84]);
    box(ink,[.066,.378,.06],[s*.598,0,-.815]);
    rod(gold,[s*.6,-.213,-.73],[s*.6,.213,-.73],.018);
    for (const t of both) rod(steel,[s*.6,t*.201,-.73],[s*.6,t*.201,-.833],.024);
    box(steel,[1.12,.214,.078],[0,s*.666,-.886]);
    box(ink,[.881,.169,.07],[0,s*.665,-.822]);
    if (vertical) {
      for (let i=0;i<4;i++) rod(gold,[-.334,s*(.524+i*.08),-.734],[.334,s*(.524+i*.08),-.734],.015);
    } else {
      box(amber,[.657,.024,.02],[0,s*.728,-.782]);
    }
  }
}

function hatch(b) {
  const {box,hoop,sign,part}=b;
  const panel=new THREE.Shape();
  panel.moveTo(-1,-1).lineTo(1,-1).lineTo(1,1).lineTo(-1,1).closePath();
  const hole=new THREE.Path();
  hole.absarc(0,0,.424,0,Math.PI*2,true);
  panel.holes.push(hole);
  part(blue,new THREE.ShapeGeometry(panel),[0,0,-.94]);
  hoop(steel,.526,-.843,.043);
  hoop(amber,.457,-.843,.015);
  sign('Outer hatch',.724,.111,[0,.708,-.914]);
  for (let i=0;i<8;i++) {
    const a=i*Math.PI/4;
    box(white,[.107,.069,.064],[.522*Math.cos(a),.522*Math.sin(a),-.802],[0,0,a]);
  }
}

function cover({part,hoop,rod}) {
  part(ink,new THREE.CylinderGeometry(.445,.445,.095,32),[0,0,-.91],[Math.PI/2,0,0]);
  hoop(white,.359,-.843,.058);
  hoop(gold,.159,-.843,.019);
  for (let i=0;i<8;i++) {
    const a=i*Math.PI/4;
    rod(steel,[0,0,-.813],[.151*Math.cos(a),.151*Math.sin(a),-.813]);
  }
}

function shutter({box,sign}) {
  box(blue,[.931,.928,.026],[0,0,-.978]);
  for (const s of both) {
    box(ink,[.035,.9,.032],[s*.032,0,-.957]);
    box(red,[.015,.74,.01],[s*.296,0,-.954]);
  }
  sign('Sealed',.54,.092,[0,0,-.921]);
}

function turbine({hoop,box}) {
  hoop(steel,.656,-.718,.034);
  hoop(amber,.638,-.682,.012);
  for (let i=0;i<12;i++) {
    const a=i*Math.PI/6;
    box(i%3?blue:gold,[.118,.092,.118],[.659*Math.cos(a),.659*Math.sin(a),-.702],[0,0,a]);
  }
}

export function makeCabin(art,hull,room) {
  const object=new THREE.Group(), doors=new Map(), spin=[];
  let lock;
  object.position.fromArray(room.center);
  const {type,kind}=room;
  const command=type==='bridge'||type==='cockpit'||type==='computer';
  for (const axis of axes) {
    const plane=new THREE.Group();
    plane.quaternion.setFromUnitVectors(forward,new THREE.Vector3(...axis));
    object.add(plane);
    const matches=d => d.normal.every((n,i) => n===axis[i]);
    const door=room.doors.find(matches);
    if (door) {
      plane.add(art.build(axis[1]?'shaft':'door',b => portal(b,axis[1])));
      const name=hull.byId.get(door.to).name;
      const label=art.build('to '+name,b => b.sign(name,.786,.113,[0,.652,-.762]));
      if (axis[1]) label.position.set(0,-.014,.069);
      const closed=art.build('seal',shutter);
      // A distant passage fades into the unlit shaft until the adjacent
      // module enters the streaming radius. Never expose a false window.
      const shadow=art.build('shaft depth',b => b.box(seam,[.94,.94,.018],[0,0,-.991]));
      plane.add(label,closed,shadow);
      doors.set(door.id,{closed,shadow,to:door.to});
    } else if (room.windows.some(matches)) {
      const wide=room.windows[0].panoramic;
      plane.add(art.build(wide?'canopy':'porthole',b => frame(b,wide ? .89:.54,wide ? .688:.53,cyan)));
      if (command) plane.add(art.build('pilots',bridge));
    } else if (room.hatch && matches(room.hatch)) {
      lock=art.build('cover',cover);
      plane.add(art.build('hatch',hatch),lock);
    } else {
      plane.add(art.build(axis[1]<0?'deck':'wall',b => panels(b,axis[1]<0)));
      if (!axis[1]) plane.add(art.build('id '+type,b => b.sign(room.name,.782,.124,[0,.078,-.88])));
    }
    if (type==='ring' && axis[1]) {
      const rotor=art.build('turbine',turbine);
      plane.add(rotor);
      spin.push(rotor);
    }
  }
  if (kind!=='corridor' && !command && type!=='ring') {
    for (let i=0;i<4;i++) {
      const corner=art.build('rack '+type,b => rack(b,type));
      corner.rotation.y=i*Math.PI/2;
      object.add(corner);
    }
  }
  return {object,doors,spin,lock};
}

import * as THREE from 'three';
import { cabinArt,both,alloy,ink,steel,white,gold,blue,cyan,seam,red,lamp,amber } from 'vidgen/space-cabin';
import { lampTexture,span } from 'vidgen/space-fittings';
import { bakeOcclusion,boxSpheres,vertexOcclusion,sheet,lathe } from 'vidgen/space-craft';

function cabin({headlamp,box,rod,part,sign},serial) {
  box(ink,[2.03,.48,4.08],[0,0,0]);
  box(white,[2.12,.24,4.25],[0,.23,0]);
  box(gold,[1.94,.76,2.14],[0,.63,-.81]);
  box(blue,[1.83,.66,1.9],[0,1.21,-.72],[],'glazing');
  box(ink,[1.75,.74,.13],[0,1.21,-1.78],[-.38,0,0],'glazing');
  box(white,[2.04,.13,2.04],[0,1.59,-.77]);
  box(ink,[1.62,.19,1.44],[0,1.73,-.73]);
  for (let i=0;i<7;i++) box(0x345da1,[1.55,.04,.18],[0,1.84,-1.32+.197*i]);
  box(steel,[1.69,.69,1.54],[0,.63,1.12]);
  box(gold,[1.75,.16,1.58],[0,1.02,1.12]);
  box(ink,[1.67,.49,.17],[0,.66,1.92]);
  sign(serial,1.13,.21,[0,.7,2.013]);
  box(ink,[2.31,.18,.26],[0,-.06,2.16]);
  for (const s of both) {
    const x=s*1.01;
    box(white,[.11,.86,2.01],[x,.73,-.8]);
    box(blue,[.07,.57,1.4],[1.08*x,1.08,-.78],[],'glazing');
    box(gold,[.16,.32,1.93],[x,.53,-.74]);
    box(steel,[.06,.04,.27],[1.1*x,.77,-.19]);
    rod(ink,[x,1.65,.19],[x,.61,.65],.083);
    rod(ink,[x,.61,.65],[x,.61,2.02],.083);
    box(red,[.31,.15,.095],[x*.84,.23,2.15]);
    headlamp([.46,.19,.074],[x*.72,.24,-2.15]);
    box(lamp,[.24,.14,.15],[x*.79,1.65,-1.8]);
    for (const z of [-1.47,0,1.47]) box(gold,[.81,.095,1.22],[x*1.24,.15,z]);
    for (let i=0;i<3;i++) box(white,[.84,.12,.26],[x,.12,.43+i*.34]);
    box(cyan,[.1,.09,1.2],[x,.9,1.29]);
  }
  rod(steel,[-.77,.92,1.65],[-.77,2.41,1.65],.046);
  part(amber,new THREE.CylinderGeometry(.09,.09,.2,12),[-.77,2.43,1.65]);
  box(white,[.69,.17,.15],[.12,1.85,.32]);
  box(cyan,[.36,.074,.09],[.12,1.87,.419]);
}
function wheelLayers(part,layers,segments=32) {
  for (const [color,r,d] of layers) {
    part(color,new THREE.CylinderGeometry(r,r,d,segments),[0,0,0],[0,0,Math.PI/2]);
  }
}
function tire({part,box}) {
  wheelLayers(part,[[seam,.568,.52],[steel,.395,.57],[ink,.303,.59],[gold,.207,.637]],22);
  for (let k=0;k<18;k++) {
    const a=k*Math.PI/9;
    const at=r=>[0,r*Math.cos(a),r*Math.sin(a)];
    box(0x233041,[.59,.08,.114],at(.57),[a,.2,0]);
    if (k%3===0) box(white,[.615,.06,.069],at(.257),[a,0,0]);
  }
}

/**
 * Six-wheel rover facing -Z, Y up. height(x,z) gives the ground elevation in metres.
 * Add object to the scene. update(seconds,{x,z,yaw,steer,speed,travel,lift}) sets an absolute
 * pose. Yaw in radians, steering -1..1, signed travel in metres (default speed in m/s × time).
 */
export function createRover({height=()=>0,glow,serial='NORTH • 06',offworld=false}={}) {
  const build=offworld?surveyCabin:cabin;
  return chassis({height,glow,bodyName:offworld?'Survey cabin':'Trail cabin',bodyParts:parts=>build(parts,serial),
    wheelName:'Cleated wheel',tire,axles:[-1.47,0,1.47],halfTrack:1.36,radius:.61,ride:1.25,
    turn:z=>z*.266,lean:.00145});
}

/** Use the same wheel centres and cabin bounds for player and instanced bodywork. */
export function bodyOcclusion(geometry,glass,axles,halfTrack,radius,ride=0) {
  const spheres=boxSpheres(glass);
  // A wide, shallow windscreen must not project through the roof.
  for (const sphere of spheres) sphere.r=Math.min(sphere.r,(glass.max.y-glass.min.y)/2);
  for (const z of axles) for (const side of both)
    spheres.push({c:new THREE.Vector3(side*halfTrack,radius-ride,z),r:radius});
  bakeOcclusion(geometry,spheres,.72);
}

function chassis({height,glow,bodyName,bodyParts,wheelName,tire,axles,halfTrack,radius,ride,turn,lean,
  shadowSize=[5.6,8],plating=true}) {
  const kit=cabinArt({plating}),root=new THREE.Group(),lens=new THREE.Vector3();
  const body=kit.build(bodyName,parts=>bodyParts({...parts,lens,headlamp(size,at) {
    parts.box(lamp,size,at);
    lens.fromArray(at);
    lens.z-=size[2]/2;
  }}));
  root.add(body);
  const axle=new THREE.Mesh(new THREE.CylinderGeometry(.125,.125,1,8),new THREE.MeshPhongMaterial({color:steel}));
  const shade=new THREE.Mesh(new THREE.PlaneGeometry(...shadowSize).rotateX(-Math.PI/2),
    new THREE.MeshBasicMaterial({map:glow??lampTexture(),color:0x000000,depthWrite:false,transparent:true}));
  root.add(shade);
  const wheels=[];
  for (const s of both) for (const z of axles) {
    const wheel=kit.build(wheelName,tire),arm=axle.clone();
    root.add(wheel,arm);
    wheels.push({wheel,arm,x:halfTrack*s,z});
  }
  const glass=body.children.find(mesh=>mesh.material.name==='glazing').geometry;
  glass.computeBoundingBox();
  // Wheels share one geometry. Keep their hub shading symmetric about the spin axis.
  for (const group of [body,wheels[0].wheel]) for (const {material,geometry} of group.children) {
    if (!material.isMeshStandardMaterial || geometry===glass) continue;
    if (group===body) bodyOcclusion(geometry,glass.boundingBox,axles,halfTrack,radius,ride);
    else {
      geometry.computeBoundingBox();
      const hub=geometry.boundingBox.max.x;
      bakeOcclusion(geometry,both.map(s=>({c:new THREE.Vector3(s*hub,0,0),r:.27*radius})),.5);
    }
    material.defines.VERTEX_OCCLUSION=1;
    material.onBeforeCompile=vertexOcclusion;
  }
  const link=new THREE.Vector3();
  function update(t=0,{x=0,z=0,yaw=0,steer=0,speed=0,travel=speed*t,lift=0,floating=false}={}) {
    const sin=Math.sin(yaw),cos=Math.cos(yaw);
    root.position.set(x,0,z);
    root.rotation.y=yaw;
    // Fit a plane to the tyre contacts, keeping each wheel on the actual terrain.
    let y=0,pitch=0,roll=0;
    shade.visible=!floating;
    for (const w of wheels) {
      w.arm.visible=w.wheel.visible=!floating;
      const h=height(x+w.x*cos+w.z*sin,z+w.z*cos-w.x*sin);
      y+=h/wheels.length;
      pitch-=Math.sign(w.z)*h/(4*axles.at(-1));
      roll+=Math.sign(w.x)*h/(wheels.length*halfTrack);
      w.wheel.position.set(w.x,h+radius+lift,w.z);
      w.wheel.rotation.set(-travel/radius,steer*turn(w.z),0,'YXZ');
    }
    body.position.y=y+ride+lift;
    body.rotation.set(Math.atan(pitch),0,Math.atan(roll)+steer*speed*lean);
    shade.position.y=y+.066;
    shade.material.opacity=1/(1+lift);
    shade.rotation.set(Math.atan(pitch),0,Math.atan(roll));
    for (const {x,z,arm,wheel} of wheels) {
      link.set(x*.49,-.14,z*.73).applyQuaternion(body.quaternion).add(body.position);
      span(arm,wheel.position,link);
    }
  }
  function dispose() {
    kit.dispose();
    axle.geometry.dispose();
    axle.material.dispose();
    shade.geometry.dispose();
    if (!glow) shade.material.map.dispose();
    shade.material.dispose();
  }
  update();
  return {object:root,lamps:{mount:body,lamp:lens},wheels,radius,update,dispose};
}

const vermilion=0xff3819,ivory=0xfff6e2;

/** Join bevelled cross sections from nose to tail. Each row gives z, half width, floor and roof. */
export function vehicleShell(sections,{roofWidth=.72,shoulder=.51}={}) {
  const points=[],faces=[];
  for (const [z,w,lo,hi] of sections) {
    const i=points.length/3,mid=lo+shoulder*(hi-lo);
    points.push(-w,lo,z,w,lo,z,w,mid,z,roofWidth*w,hi,z,-roofWidth*w,hi,z,-w,mid,z);
    if (!i) continue;
    for (let j=0;j<6;j++) {
      const a=i+j,b=i+(j+1)%6;
      faces.push(a-6,b-6,b,b,a,a-6);
    }
  }
  const end=points.length/3-6;
  for (let i=1;i<=4;i++) faces.push(0,i+1,i,end,end+i,end+i+1);
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(points,3));
  const skin=geometry.setIndex(faces).toNonIndexed();
  skin.computeVertexNormals();
  return skin;
}

/** Faceted pressure shell, wraparound visor and roof armour for a player or traffic body. */
export function pressureCabin(part,{nose,tail,base,roof,width,paint,glass=0x164464}) {
  function layer(tint,rows) {
    part(tint,vehicleShell(rows.map(([s,w,lo,hi])=>[
      nose+s*(tail-nose),w*width,base+lo*(roof-base),base+hi*(roof-base),
    ])),[0,0,0],[],tint===glass?'glazing':'enamel');
  }
  layer(paint,[[0,.76,0,.27],[.12,1,-.08,.38],[.79,1,-.08,.47],[1,.8,0,.41]]);
  layer(glass,[[.024,.74,.22,.33],[.24,.97,.29,.92],[.67,.95,.33,.94],[.96,.75,.36,.48]]);
  layer(paint,[[.21,.68,.88,.93],[.31,.8,.89,1],[.7,.84,.76,1],[.98,.81,.36,.64]]);
  layer(paint,[[.61,.97,.3,.39],[.7,1,.27,.92],[.94,.88,.26,.68],[1,.8,.28,.56]]);
}

/** Recessed rear coupling with a light ring. Only the outside needs a cylinder. */
export function servicePort(part,x,y,z,r,light=cyan,sides=24) {
  part(ink,new THREE.CylinderGeometry(r,r,.14,sides).rotateX(Math.PI/2),[x,y,z]);
  for (const [tint,inner,outer] of [[steel,.78,.94],[light,.65,.78],[seam,0,.65]]) {
    part(tint,new THREE.RingGeometry(r*inner,r*outer,sides),[x,y,z+.073]);
  }
}

function surveyCabin({headlamp,part,box,rod,sign},serial) {
  part(ink,vehicleShell([[-2.21,.86,-.18,.16],[-1.81,1.03,-.24,.39],
    [1.77,1.03,-.24,.39],[2.18,.94,-.19,.28]]),[0,0,0]);
  pressureCabin(part,{nose:-2.15,tail:1.03,base:.25,roof:1.61,width:1.12,paint:ivory});
  box(gold,[2.26,.21,3.93],[0,.24,-.07]);
  box(ink,[1.32,1.26,1.44],[0,.92,1.33]);
  servicePort(part,0,.98,2.06,.6);
  part(ivory,new THREE.CircleGeometry(.335,16),[0,.98,2.14]);
  box(ink,[.14,.38,.058],[0,.98,2.15]);
  box(gold,[.32,.078,.069],[0,.98,2.18],[0,0,.42]);
  sign(serial,1.18,.21,[0,.151,2.193]);
  // Solar rack above the pressure vessel, clear of the aft access hatch.
  box(steel,[1.91,.088,2.48],[0,1.647,-.19]);
  for (const s of both) {
    for (let i=0;i<6;i++) box(0x204d97,[.89,.044,.363],[.468*s,1.702,-1.2+.404*i]);
    const x=s*.933;
    part(ivory,new THREE.CapsuleGeometry(.278,.85,4,16),[x,.98,1.594]);
    for (const h of [.59,1.34]) part(gold,new THREE.CylinderGeometry(.29,.29,.15,16),[x,h,1.594]);
    rod(steel,[x,.43,1.92],[x,1.53,1.92],.037);
    box(red,[.28,.129,.075],[x,.206,2.14]);
    headlamp([.48,.154,.12],[s*.612,.062,-2.235]);
    box(cyan,[.56,.05,.08],[s*.57,.33,-2.16]);
    box(ink,[.54,.19,.26],[.63*s,1.55,-1.48]);
    box(lamp,[.43,.12,.09],[.63*s,1.55,-1.62]);
    for (const z of [-1.47,0,1.47]) {
      part(ivory,vehicleShell([[-.68,.25,-.046,.06],[-.38,.325,.05,.16],
        [.38,.325,.05,.16],[.68,.25,-.046,.06]]),[1.332*s,.042,z]);
      box(gold,[.08,.087,.58],[1.64*s,.136,z]);
    }
  }
  rod(steel,[-.85,1.08,1.36],[-.85,2.24,1.36],.054);
  box(gold,[.6,.247,.31],[-.85,2.24,1.36]);
  box(ink,[.51,.18,.33],[-.85,2.24,1.36]);
  for (const s of both) box(cyan,[.092,.09,.36],[-.85+s*.136,2.24,1.36]);
  rod(ink,[.94,1.2,1.38],[.94,2.09,1.38],.024);
  part(amber,new THREE.SphereGeometry(.068,12,8),[.94,2.09,1.38]);
}

const orange=0xff591d;
function sprintPod({headlamp,part,box,rod,sign},serial) {
  part(ink,vehicleShell([[-2.51,.56,-.17,.04],[-1.32,.91,-.29,.31],
    [.79,.96,-.29,.39],[2.32,.72,-.19,.29]]),[0,0,0]);
  pressureCabin(part,{nose:-2.42,tail:1.89,base:.147,roof:1.21,width:.87,paint:ivory});
  part(orange,vehicleShell([[-1.4,.146,1.08,1.18],[-1.09,.156,1.14,1.226],
    [.59,.156,1.14,1.226]]),[0,0,0]);
  // Stagger the radiator blades along the slope of the aft armour.
  part(ink,vehicleShell([[.46,.553,1.144,1.241],[.596,.557,1.137,1.232],
    [1.926,.531,.674,.851]]),[0,0,0]);
  for (let i=0;i<6;i++) {
    box(0x236292,[.81,.065,.164],[0,1.225-.061*i,.682+.211*i],[.283,0,0]);
  }
  box(cyan,[.774,.044,.07],[0,.842,1.925]);
  box(ink,[1.07,.72,.56],[0,.41,1.978]);
  for (let i=0;i<4;i++) box(white,[.829,.06,.16],[0,.309+i*.119,2.245],[-.27,0,0]);
  sign(serial,1.015,.19,[0,.062,2.328]);
  box(ink,[1.44,.17,.32],[0,-.126,2.193]);
  for (const s of both) {
    rod(orange,[.541*s,1.128,-1.49],[.65*s,.438,-2.312],.047);
    rod(orange,[.6*s,1.12,.31],[.78*s,.407,.89],.069);
    rod(orange,[.528*s,1.213,.54],[.482*s,.783,2.052],.065);
    rod(orange,[.482*s,.783,2.052],[.42*s,.723,2.269],.065);
    part(orange,vehicleShell([[-2.54,.235,-.139,.149],[-2.19,.38,-.19,.277],
      [-1.82,.364,.291,.419],[-1.11,.349,.29,.419],[-.92,.29,-.069,.273],
      [.74,.35,-.152,.48],[1.31,.327,.34,.778],[2.16,.261,.32,.705]]),[1.103*s,0,0]);
    part(ivory,vehicleShell([[-1.02,.195,-.187,.204],[-.766,.278,-.243,.425],
      [.689,.287,-.22,.629],[1.044,.209,-.11,.45]]),[1.158*s,0,0]);
    box(ink,[.092,.415,1.455],[1.411*s,.011,-.036]);
    box(cyan,[.084,.063,1.555],[1.43*s,-.126,-.036]);
    for (let i=0;i<4;i++) box(steel,[.105,.231,.077],[1.427*s,.094,-.453+.245*i],[-.4,0,0]);
    headlamp([.429,.106,.082],[s*1.083,.015,-2.55]);
    box(cyan,[.39,.044,.066],[s*.476,.19,-2.433]);
    part(ivory,new THREE.CylinderGeometry(.404,.31,.99,12).rotateX(Math.PI/2),[s*.887,.416,1.807]);
    servicePort(part,.887*s,.416,2.306,.381);
    for (let i=0;i<8;i++) {
      const a=i*Math.PI/4;
      box(steel,[.047,.152,.028],[.887*s-.153*Math.sin(a),.416+.153*Math.cos(a),2.386],[0,0,a-.36]);
    }
    part(cyan,new THREE.CircleGeometry(.084,12),[.887*s,.416,2.401]);
    part(orange,vehicleShell([[.72,.042,.42,.52],[1.411,.075,.47,.991],
      [2.065,.056,.39,1.143],[2.327,.036,.218,.82]]),[s*1.298,0,0]);
    box(ink,[.134,.699,.108],[s*1.303,.411,2.31]);
    for (let i=0;i<3;i++) box(red,[.112,.164,.066],[s*1.303,.191+i*.208,2.381]);
    box(amber,[.112,.064,.509],[s*1.298,1.05,1.782],[-.22,0,0]);
  }
}

const roadRadius=.33, roadAxle=1.32, roadRide=.46;
const trim=0x17212b, glass=0x294158, paint=0x9ac9e5;
const mix=THREE.MathUtils.lerp;

/** Smooth rows of [x,y,z] points into a panel. Colour may vary per (row,column) cell. */
export function vehiclePanels(part,windowColor) {
  const bins={add(color,geometry) {
    part(color,geometry,[0,0,0],[],color===windowColor?'glazing':undefined);
  }};
  return (color,rows,flip=false,wrap=false)=>sheet(bins,rows.length,rows[0].length,
    (j,i)=>new THREE.Vector3(...rows[j][i]),typeof color==='function'?color:()=>color,{flip,wrap});
}

const belt=z=>.433+.031*z;
const corner=1.79;
const mirror=row=>row.slice(1).reverse().map(([x,y,z])=>[-x,y,z]).concat(row);
const halfIndex=(row,i)=>i<row.length-1?row.length-2-i:i-row.length+1;

// The sill rolls back into the wheel openings. Carry its section around each
// arch so the lips and the dark inner liners share their boundary vertices.
function carSides(body,steps) {
  const rows=[],colors=[];
  function station(z,y=-.271,dz=0,dy=0,flare=0,crease=false) {
    const x=.874+.035*flare, end=z+dz, bottom=y+dy+(flare===1?0:.024);
    const spread=dz*.47, h=belt(end+spread);
    const row=[[.51,y,z],[x-.026,y,z],[x-.009,mix(y,bottom,.14),z+dz*.14],[x,mix(y,bottom,.32),z+dz*.32],
      [x+.002,bottom,end]];
    for (const [t,w] of [[.056,-.009],[.147,-.023],[.22,-.023],[.52,.003],[.78,.01],
      [.842,.007],[.879,.013],[.914,.012],[.965,-.003],[.99,-.019],[1,-.04]]) {
      row.push([.874+w+flare*.036*(1-t),mix(bottom,h,t),end+spread*t]);
    }
    rows.push(row);
    colors.push((i)=>i<2 || (i<5 && flare<.5)?trim:crease?0x3a5368:body);
  }
  station(-corner,-.254,0,0,.8);
  for (const z of [-roadAxle,roadAxle]) {
    const r=roadRadius+.04, lip=.047;
    function arch(angle,line=false) {
      const c=Math.cos(angle),s=Math.sin(angle);
      station(z+r*s,roadRadius-roadRide+r*c,lip*s,lip*c,1,line);
    }
    station(z-r-.018,-.271,-lip,.027,1);
    for (let i=0;i<=steps;i++) {
      const a=Math.PI*(i/steps-.5);
      const seam=z>0 && i===Math.round(steps*.32);
      arch(a,seam);
      if (seam) arch(a+.026);
    }
    station(z+r+.018,-.271,lip,.027,1);
    if (z<0) {
      for (const [s,line] of [[-.824,true],[-.814],[-.724],
        [-.46],[.114,true],[.124],[.47],[.77],[.841]]) {
        station(s,-.271,0,0,.1,line);
      }
    }
  }
  station(corner,-.254,0,0,.8);
  return {rows,colors};
}

// The end panels curve continuously around to the wings. The last row
// becomes the matching edge of the bonnet or tailgate.
function carEnd(edge,side,{body,head,tail,reverse,metal}) {
  const rear=side>0, lens=rear?0x761326:trim;
  const arc=[[0,1],[.17,.998],[.32,.991],[.375,.985],[.405,.982],[.466,.974],[.5,.968],
    [.57,.958],[.68,.936],[.754,.912],[.815,.883],[.872,.84],[.916,.782],[.952,.69],
    [.976,.572],[.991,.422],[.998,.24],[1,0]];
  const sections=rear?
    [[-.247,corner],[-.247,2.04],[-.222,2.108],[-.175,2.143],[-.127,2.166],[-.1,2.181],
      [-.043,2.193],[.004,2.19],[.045,2.158],[.063,2.119],[.256,2.122],
      [.303,2.141],[.346,2.146],[.424,2.128],[.476,2.095],[.525,2.047]]:
    [[-.25,corner],[-.25,2.067],[-.231,2.126],[-.2,2.148],[-.17,2.16],[-.14,2.167],
      [.019,2.184],[.047,2.193],[.125,2.188],[.148,2.176],[.195,2.169],
      [.24,2.161],[.269,2.153],[.292,2.143],[.323,2.106],[.374,2.003]];
  const rows=sections.map(([h,length],j)=>arc.map(([u,v],i)=>{
    if (i===arc.length-1) return edge[j];
    const [width,height]=edge[j];
    const x=u*width;
    let z=mix(corner,length,v),y=h;
    if (rear) {
      if (j>=9 && j<=11 && i<=3) z-=j===9?.007:.026;
      if (j>=10) y+=(j<14?.054:j===14?.033:0)*u*u;
      if (j>=10 && j<=13 && i>=6) z+=.019*v;
    } else {
      if (j>=8 && j<=14) y+=(j<13?.084:j===13?.066:.035)*u*u;
      if ((j===5 || j===6) && i<=8) z-=.034;
      if (j>=9 && j<=12 && i<6) z-=.027;
    }
    return [x,mix(height,y,THREE.MathUtils.smoothstep(v,0,.84)),side*z];
  }));
  function finish(j,i) {
    if (rear) {
      if (j<4 || (j===4 && i<10) || (j===5 && i<7)) return trim;
      if (j===5 && i>=8 && i<=10) return 0xb02028;
      if (j===9 && i<3) return trim;
      if (j===10 && i<3) return metal;
      if (j>=10 && j<=13 && i>=5 && i<=15) {
        if (j===12 && i>=6 && i<=14) return tail;
        if (j===11 && i>=6 && i<=9) return reverse;
        return lens;
      }
    } else {
      if (j<3 || (j>=4 && j<=6 && i<=(j===6?7:8))) return trim;
      if (j>=4 && j<=6 && i>=10 && i<=12) return i===10 && j===5?metal:trim;
      if (j>=8 && j<=12 && i<15) {
        if (j===11 && i<6) return metal;
        if ((j===10 || j===11) && i>=7 && i<=13) return head;
        if (j===9 && i>=6 && i<=10) return 0x9caebd;
        return lens;
      }
    }
    return body;
  }
  return {rows,finish};
}

/** Lower body with moulded bumpers, wheel returns and lamp lenses, in chassis coordinates. */
export function passengerBody(panel,colors,steps=20) {
  const sides=carSides(colors.body,steps), rows=[],skins=[];
  const ends=both.map(side=>carEnd(sides.rows.at(side<0?0:-1),side,colors));
  for (const [k,s] of both.entries()) {
    const {rows:cap,finish}=ends[1-k];
    const count=cap[0].length-1;
    for (let j=0;j<sides.rows.length-1;j++) {
      const i=k?sides.rows.length-1-j:j;
      rows.push(sides.rows[i].map(([x,y,z])=>[s*x,y,z]));
      skins.push(sides.colors[i-k]);
    }
    for (let j=-count;j<count;j++) {
      rows.push(cap.map(row=>{
        const [x,y,z]=row[Math.abs(j)];
        return [-s*Math.sign(j)*x,y,z];
      }));
      skins.push(i=>finish(i,j<0?-j-1:j));
    }
  }
  rows.push(rows[0]);
  // Wrap normals around the car, leaving the sill and the shoulder independent.
  const bands=rows[0].map((_,i)=>rows.map(row=>row[i]));
  panel((i,j)=>skins[j](i),bands,true,true);
  return ends.map(end=>end.rows);
}

// One skin over the bonnet, glazing, roof and hatch. Each section gives the
// centre (z,y), window sill z, half-width, crown drop and bow at the pillar.
function carRoof(panel,ends,{body,windows,metal}) {
  const rows=[ends[0].at(-1)], skins=['hood'];
  function section(z,h,sill,w,drop,bow,skin) {
    const row=[0,.18,.35,.51,.64,.76,.85,.923,.965,.985,1].map(u=>
      [w*u,h-drop*(.72*u*u+.28*u**6),z+bow*u*u]);
    const shoulder=belt(sill), height=h-drop-shoulder;
    for (const [t,u] of [[.021,.16],[.068,.31],[.105,.37],[.48,.68],[.9,.95],[.967,.99],[1,1]]) {
      row.push([mix(w,.834,u),shoulder+height*(1-t),mix(z+bow,sill,t)]);
    }
    rows.push(row);
    skins.push(skin);
  }
  section(-1.925,.401,-1.72,.657,.012,.105,'hood');
  section(-1.694,.442,-1.52,.666,.023,.082,'hood');
  section(-1.394,.473,-1.27,.687,.025,.058,'hood');
  section(-1.327,.478,-1.203,.699,.026,.062,'seal');
  section(-1.289,.498,-1.165,.702,.027,.063,'wind');
  section(-1.072,.654,-.979,.683,.035,.061,'wind');
  section(-.805,.847,-.738,.657,.039,.054,'wind');
  section(-.581,.979,-.52,.629,.042,.039,'seal');
  section(-.547,.991,-.489,.625,.043,.038,'roof');
  section(-.377,1.041,-.345,.618,.049,.024,'roof');
  section(.039,1.082,.074,.614,.052,.004,'post');
  section(.161,1.084,.18,.614,.052,0,'roof');
  section(.637,1.083,.644,.616,.051,-.008,'roof');
  section(.968,1.066,.976,.621,.046,-.019,'roof');
  section(1.085,1.054,1.064,.626,.044,-.023,'post');
  section(1.12,1.049,1.105,.628,.043,-.025,'roof');
  section(1.257,1.029,1.418,.632,.042,-.032,'pillar');
  section(1.416,1.007,1.535,.634,.04,-.037,'pillar');
  section(1.525,.991,1.551,.635,.04,-.116,'brake');
  section(1.528,.963,1.565,.636,.04,-.106,'under');
  section(1.49,.939,1.581,.636,.04,-.045,'rearSeal');
  section(1.52,.927,1.601,.637,.04,-.046,'hatch');
  section(1.699,.823,1.657,.661,.034,-.063,'hatch');
  section(1.919,.637,1.727,.693,.031,-.098,'hatch');
  section(2.004,.556,1.775,.705,.025,-.126,'rearSeal');
  rows.push(ends[1].at(-1));
  function finish(j,i) {
    const k=skins[j];
    if (k==='hood') return body;
    if (k==='brake') return i<2?red:body;
    if (k==='under') return i<10?trim:body;
    if (k==='hatch' || k==='rearSeal') return i<10?k==='hatch' && i<9?windows:trim:body;
    if (i<10) {
      if (k==='wind') return i<9?windows:trim;
      if (k==='seal') return trim;
      return i===9?0x324858:body;
    }
    if (i<12 || k==='pillar' || j<=5) return body;
    if (i===16) return metal;
    if (i===12 || k==='post') return trim;
    return windows;
  }
  panel((j,i)=>finish(j,halfIndex(rows[0],i)),rows.map(mirror));
  return rows;
}

function mirrorHousing(panel,s) {
  const profile=[[-.087,.0001],[-.076,.55],[-.041,.89],[.013,1],[.036,.95],[.041,.82],[.038,.0001]];
  const rows=profile.map(([z,r])=>Array.from({length:17},(_,i)=>{
    const a=i*Math.PI/8,x=.132*r*Math.cos(a);
    return [s*(1.01+x),.563+.071*r*Math.sin(a)+x*.08,-.92+z-.19*x];
  }));
  panel((j,i)=>j===5?alloy:j>=3 || i>=9?trim:paint,rows,s>0,true);
}

function hatchback({lens,part,box,rod,sign},serial) {
  const panel=vehiclePanels(part,glass);
  const colors={body:paint,head:lamp,tail:red,reverse:lamp,windows:glass,metal:alloy};
  const ends=passengerBody(panel,colors);
  const roof=carRoof(panel,ends,colors), [front,rear]=ends;
  lens.fromArray(front[10][9]);
  box(trim,[1.021,.53,3.59],[0,-.006,0]);
  sign(serial,.568,.125,[0,.164,2.106]);
  part(trim,new THREE.CylinderGeometry(.051,.055,.018,24),[0,.382,2.146],[Math.PI/2,0,0]);
  part(alloy,new THREE.RingGeometry(.027,.044,24),[0,.382,2.156]);
  // Slats follow the curvature of the air intake.
  for (const t of [.17,.4,.63,.86]) {
    panel(0x445260,[[0,-.001],[.009,-.011],[.016,-.002]].map(([dy,dz])=>
      mirror(front[5].slice(0,9).map((p,i)=>{
        const [x,y,z]=p.map((v,k)=>mix(v,front[6][i][k],t));
        return [x,y+dy,z+dz];
      }))));
  }
  for (const s of both) {
    function join(points) {
      let a;
      for (const [x,y,z] of points) {
        const b=[x*s,y,z];
        if (a) rod(0x304353,a,b,.005);
        a=b;
      }
    }
    join(front.at(-1).slice(0,10));
    join(roof.slice(0,5).map(row=>row[9]));
    join(rear.slice(9).map(row=>row[9]));
    join(rear[9].slice(0,10));
    rod(trim,[s*.797,.492,-.953],[s*.958,.546,-.92],.029);
    mirrorHousing(panel,s);
    for (const z of [-.043,.798]) {
      part(trim,new THREE.SphereGeometry(1,12,6).scale(.02,.029,.108),[s*.875,.285+.031*z,z]);
      part(alloy,new THREE.SphereGeometry(1,12,6).scale(.029,.02,.1),[s*.895,.288+.031*z,z]);
    }
  }
  const blade=roof.at(-3).slice(1,6).map(([x,y,z])=>[x,y+.012,z+.015]);
  for (let i=1;i<blade.length;i++) rod(trim,blade[i-1],blade[i],.012);
  const pivot=[0,.554,2.033];
  rod(trim,roof.at(-2)[0],pivot,.027);
  rod(trim,pivot,blade[2],.015);
}

function roadTire({part}) {
  const panel=vehiclePanels(part);
  const tread=[[.211,-.1],[.254,-.112],[.295,-.103],[.317,-.092],[.328,-.07],[roadRadius,-.044]];
  part(0x20232a,lathe(tread.concat(tread.map(([r,d])=>[r,-d]).reverse()),40).rotateZ(-Math.PI/2),[0,0,0]);
  wheelLayers(part,[[trim,.196,.13],[alloy,.055,.219],[steel,.033,.226]],24);
  for (const s of both) {
    const rim=[[.218,.097],[.214,.107],[.202,.108],[.194,.101],[.19,.064]];
    part(alloy,lathe(rim,36).rotateZ(-s*Math.PI/2),[0,0,0]);
    for (let i=0;i<5;i++) for (const fork of both) {
      const a=i*.4*Math.PI,c=Math.cos(a),d=Math.sin(a);
      const rows=[[.045,.016,.016,.104],[.098,.018,.016,.116],[.197,.05,.013,.099]].map(
        ([r,offset,width,h])=>[-1,-.65,.65,1].map(t=>{
          const z=offset*fork+width*t;
          return [s*(h-(Math.abs(t)===1?.022:0)),r*c-z*d,r*d+z*c];
        }));
      panel(alloy,rows,s<0);
    }
  }
}

/** Five-door hatchback on the same terrain and steering controls as the sprint car. */
export function createRoadCar({height=()=>0,glow,serial='EARTH • 06'}={}) {
  return chassis({height,glow,bodyName:'Hatchback',bodyParts:parts=>hatchback(parts,serial),
    wheelName:'Road tyre',tire:roadTire,axles:[-roadAxle,roadAxle],halfTrack:.776,radius:roadRadius,
    ride:roadRide,turn:z=>z<0?-.41:0,lean:.00083,shadowSize:[3.63,6.81],plating:false});
}

function racerBody({headlamp,part,box,rod,sign},serial) {
  const spine=[[-2.49,.74,-.23,.03],[-1.35,.82,-.28,.33],[-.69,1,-.28,.36],
    [.6,1.01,-.28,.39],[1.42,.79,-.24,.39],[2.25,.95,-.14,.27]];
  part(vermilion,vehicleShell(spine),[0,0,0]);
  part(ivory,vehicleShell(spine.map(([z,,lo,hi])=>[z,.15,lo,hi+.009])),[0,0,-.006]);
  part(0x153348,vehicleShell([[-1.28,.63,.31,.35],[-.46,.68,.32,.87],[.28,.65,.34,.89],
    [1.45,.52,.34,.42]]),[0,0,0],[],'glazing');
  box(ink,[1.72,.14,3.96],[0,-.29,-.23]);
  box(seam,[2.72,.09,.43],[0,-.245,-2.37]);
  box(ink,[1.94,.45,.12],[0,.036,2.25]);
  sign(serial,1.03,.185,[0,.03,2.315]);
  box(seam,[2.17,.12,.71],[0,-.21,2.02],[-.18,0,0]);
  for (let n=-3;n<=3;n++) box(ink,[.05,.18,.5],[.29*n,-.245,2.22],[-.19,0,0]);
  for (let n=0;n<5;n++) box(ink,[.78,.062,.094],[0,.853-n*.071,.46+n*.17],[.38,0,0]);
  box(vermilion,[.91,.065,.81],[0,.893,-.1],[-.03,0,0]);
  box(ivory,[.24,.071,.83],[0,.898,-.1],[-.03,0,0]);
  box(seam,[2.98,.087,.45],[0,.795,2.085],[-.17,0,0]);
  box(cyan,[2.94,.045,.051],[0,.823,2.309]);
  for (const s of both) {
    rod(ivory,[.49*s,.888,-.49],[.614*s,.345,-1.27],.033);
    rod(vermilion,[.449*s,.88,.27],[.59*s,.37,1.51],.063);
    box(ink,[.077,.71,.14],[.65*s,.48,2.01],[.29,0,0]);
    box(vermilion,[.1,.36,.69],[1.48*s,.78,2.06],[-.14,0,0]);
    box(amber,[.111,.059,.54],[1.48*s,.856,2.06],[-.14,0,0]);
    part(vermilion,vehicleShell([[-.94,.17,-.26,.12],[-.68,.31,-.26,.21],
      [.56,.34,-.26,.35],[.92,.22,-.26,.19]]),[s*1.07,0,0]);
    box(seam,[.11,.25,1.09],[s*1.34,-.036,.12],[-.055,0,0]);
    box(cyan,[.21,.048,1.78],[s*1.33,-.23,0]);
    for (let i=0;i<3;i++) box(ivory,[.1,.25,.056],[s*1.37,-.044,.21+i*.141],[-.42,0,0]);
    box(vermilion,[.58,.17,.4],[s*1.04,-.115,-2.345]);
    headlamp([.51,.084,.088],[s*1.04,-.064,-2.545]);
    box(red,[.75,.082,.071],[s*.77,.177,2.319]);
    for (let i=0;i<3;i++) box(red,[.059,.16,.068],[s*(.784+i*.133),.059,2.32],[0,0,-.42*s]);
  }
}

function racingTire({part,box},offworld) {
  if (offworld) for (let k=0;k<22;k++) {
    const a=k*Math.PI/11;
    box(0x233041,[.565,.045,.077],[0,.406*Math.cos(a),.406*Math.sin(a)],[a,.079,0]);
  }
  const radius=offworld ? .397 : .43;
  wheelLayers(part,[[seam,radius,.54],[ink,.293,.557],[steel,.263,.564],[seam,.23,.57],[vermilion,.098,.609]]);
  for (const s of both) part(cyan,new THREE.TorusGeometry(.302,.014,5,32),[.269*s,0,0],[0,Math.PI/2,0]);
  for (let k=0;k<7;k++) {
    const a=2*Math.PI*k/7;
    box(ivory,[.59,.175,.034],[0,.168*Math.cos(a),.168*Math.sin(a)],[a+.24,0,0]);
  }
}

/** Four-wheel sprint car. Uses the same absolute pose, metres and axes as createRover. */
export function createRacer({height=()=>0,glow,serial='ARC • 04',offworld=false}={}) {
  const build=offworld?sprintPod:racerBody;
  return chassis({height,glow,bodyName:offworld?'Sprint pod':'Sprint car',bodyParts:parts=>build(parts,serial),
    wheelName:offworld?'Ribbed wheel':'Racing slick',tire:parts=>racingTire(parts,offworld),
    axles:[-1.55,1.55],halfTrack:1.197,radius:.43,
    ride:.59,turn:z=>z<0?-.41:0,lean:.00083});
}

/** Timing gate and parking box on the same height field as the wheels. */
export function finishMarkers(kit,height,bounds) {
  const {x,z,halfWidth,halfLength}=bounds;
  return kit.build('Glass Lake finish',({box,sign})=>{
    const far=z-halfLength,near=z+halfLength;
    const top=Math.max(...both.map(s=>height(x+s*halfWidth,far)))+4.4;
    for (const s of both) {
      const edge=x+s*halfWidth,y=height(edge,far);
      box(amber,[.23,top-y,.23],[edge,(top+y)/2,far]);
      box(ink,[.24,1,.24],[edge,y+.5,far]);
      for (let i=0;i<4;i++) for (let j=0;j<3;j++) {
        box((i+j)%2?ink:lamp,[.46,.46,.12],[edge-s*(i+.5)*.46,top+.46-.46*j,far+.13]);
      }
      for (let i=far;i<near;i++) box(i%2?cyan:ink,[.24,.16,.91],[edge,height(edge,i+.5)+.06,i+.5]);
    }
    sign('PARK TO FINISH',2*halfWidth-3.68,1.38,[x,top,far+.13]);
    for (let i=-halfWidth;i<halfWidth;i+=.5) for (const end of [near,far]) {
      box(amber,[.51,.12,.21],[x+i+.25,height(x+i+.25,end)+.055,end]);
    }
  });
}

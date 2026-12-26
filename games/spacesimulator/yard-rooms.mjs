import * as THREE from 'three';

const rooms = ['cockpit','bridge','habitat','ring','airlock','greenhouse','science','cargo'];
export const canInspect = type => rooms.includes(type);

/** Open service section with the forward bulkhead at −Z. */
export function cabin({ box, ring, disk, rod, add }, type) {
  const white = 0xe7e9e9, dark = 0x1f2c3c, trim = 0x758ca2, gold = 0xffa126;
  const mint = 0x75fff9, red = 0xff523c, lamp = 0xffecb7;
  const command = type==='cockpit' || type==='bridge';
  box(trim,[1.55,.13,1.53],[0,-.564,0]);
  for (let i=-3;i<=3;i++) box(dark,[.197,.037,1.46],[i*.212,-.49,0]);
  box(white,[1.55,1.23,.076],[0,.018,-.738]);
  for (const s of [-1,1]) {
    box(white,[.052,.635,1.52],[s*.745,-.247,0]);
    box(gold,[.065,.021,1.52],[s*.742,.078,0]);
    box(lamp,[.03,.035,1.356],[s*.715,-.337,0]);
    box(trim,[.082,1.1,.093],[s*.713,.025,-.642]);
  }
  const seat = (x,z,scale) => pilotSeat({ box,rod },x,z,scale);
  function panel(x,y,z) {
    box(dark,[.366,.256,.061],[x,y,z]);
    box(0x133b52,[.321,.21,.067],[x,y,z]);
    for (let row=0;row<5;row++) box(row===4 ? gold : mint,
      [.07+.015*(row%3),.011,.02],[x-.071,y+.067-row*.032,z+.031]);
    for (let i=0;i<4;i++) box(i===1?red:lamp,[.014,.04+.024*i,.02],[x+.046+.029*i,y-.018,z+.031]);
  }
  if (command) {
    box(dark,[1.334,.457,.072],[0,.33,-.665]);
    for (const s of [-1,1]) {
      box('glass',[.602,.377,.087],[s*.329,.33,-.664]);
      box(mint,[.597,.014,.099],[s*.329,.477,-.659]);
      if (type==='cockpit') seat(.344*s,.161);
    }
    if (type==='bridge') for (const z of [-.12,.355]) for (const x of [-.438,0,.438]) seat(x,z,.785);
    box(trim,[1.353,.48,.29],[0,-.22,-.519]);
    for (const x of [-.427,0,.427]) panel(x,.008,-.392);
    for (let i=-6;i<=6;i++) box(i%3?lamp:red,[.051,.015,.043],[.086*i,.031,-.349]);
  } else {
    ring(trim,.389,-.651,.04);
    disk(dark,.355,-.703,-.654);
    ring(mint,.305,-.643,.014);
    disk(trim,.244,-.694,-.643);
    box(gold,[.224,.038,.079],[0,0,-.618]);
    if (type==='habitat' || type==='ring') {
      for (const x of [-.494,.494]) for (const y of [-.32,.138]) {
        box(trim,[.418,.068,1.157],[x,y,.058]);
        box(0x3b7694,[.398,.101,1.068],[x,y+.077,.055]);
        box(white,[.334,.072,.186],[x,y+.153,-.343]);
        box(gold,[.41,.053,.031],[x,y+.084,.594]);
      }
    } else if (type==='airlock') {
      for (const s of [-1,1]) rod(gold,[s*.48,-.395,-.552],[s*.48,.427,-.552],.034);
      panel(.437,.024,.282);
      box(trim,[.418,.453,.276],[.437,-.25,.183]);
    } else {
      for (const x of [-.502,.502]) {
        box(trim,[.408,.39,1.119],[x,-.275,.069]);
        for (let i=-1;i<=1;i++) {
          const z = .066+i*.358;
          if (type==='greenhouse') {
            box(dark,[.364,.089,.302],[x,-.058,z]);
            for (const s of [-1,1]) add(0x76ce6f,new THREE.SphereGeometry(.074,8,6).scale(.8,2,.65),
              [x+s*.071,.106,z],[0,0,-s*.44]);
          } else if (type==='cargo') box(i?gold:dark,[.387,i?.355:.595,.316],[x,.079,z]);
          else add(i?'glass':'steel',new THREE.CylinderGeometry(.087,.097,.243,12),[x,.029,z]);
        }
        if (type==='science') panel(x,.279,-.251);
      }
    }
  }
}

export function pilotSeat({ box,rod },x,z,scale=1) {
  const trim = 0x758ca2, dark = 0x1f2c3c, gold = 0xffa126;
  const w = .385*scale;
  box(trim,[w*.71,.235,.24],[x,-.36,z]);
  box(dark,[w,.126,w],[x,-.197,z]);
  box(dark,[w,.58,.114],[x,.055,z+.15],[.19,0,0]);
  box(0x356477,[w*.91,.151,.155],[x,.344,z+.199]);
  for (const s of [-1,1]) {
    rod(gold,[x+s*w*.35,.26,z+.111],[x+s*w*.15,-.099,z+.034],.021);
    box(trim,[.044,.094,.281],[x+s*w*.495,-.057,z]);
  }
}

import * as THREE from 'three';
import { pilotSeat } from './yard-rooms.mjs';
import { ink,seam,steel,white,blue,gold,cyan,amber,lamp,both } from './universe-cabin-art.mjs';

export function consoleBay({box,sign},label,x,y,z) {
  const tilt=[-.57,0,0];
  box(seam,[.39,.216,.054],[x,y,z],tilt);
  box(steel,[.40,.226,.023],[x,y-.015,z-.027],tilt);
  sign(label,.35,.177,[x,y+.015,z+.024],tilt,true);
  for (let j=-4;j<=4;j++) {
    box(j===-3?amber:j%3?steel:cyan,[.027,.012,.04],[x+j*.04,y-.07,z+.116],[-.24,0,0]);
  }
}

export function bridge(b) {
  const {box,rod}=b;
  box(blue,[1.63,.48,.31],[0,-.63,-.785]);
  box(ink,[1.59,.11,.34],[0,-.427,-.728]);
  box(steel,[1.48,.018,.036],[0,-.372,-.563]);
  box(cyan,[1.27,.006,.018],[0,-.404,-.552]);
  for (const s of both) {
    box(white,[.134,.62,.3],[s*.766,-.562,-.759]);
    rod(gold,[s*.756,-.3,-.536],[s*.756,.125,-.69],.018);
    box(ink,[.24,.033,.28],[s*.634,-.32,-.728]);
    box(steel,[.18,.50,.22],[s*.675,-.633,.591]);
    pilotSeat(b,s*.675,.58,.72);
  }
  for (const i of [-1,0,1]) consoleBay(b,['Relative orbit','Navigation','Trajectory'][i+1],i*.432,-.3,-.736);
}

// A corner rack occupies the unused quadrant between every two exits.
// Keep all four racks clear of the central volume and both vertical shafts.
function garden({part,box,rod}) {
  for (const y of [-.64,.005]) {
    box(blue,[.42,.17,.416],[.691,y,-.695]);
    box(steel,[.427,.028,.427],[.691,y+.09,-.695]);
    box(ink,[.38,.02,.38],[.691,y+.109,-.695]);
    box(lamp,[.343,.026,.069],[.69,y+.53,-.664]);
    for (let n=0;n<4;n++) {
      const x=.61+.16*(n%2), z=-.61-.16*Math.floor(n/2);
      const h=.29+.035*Math.sin(n*12+y);
      rod(0x5da747,[x,y+.11,z],[x,y+h+.049,z],.009);
      for (let i=0;i<8;i++) {
        const t=2.4*i+n, size=.121-i*.007;
        const leaf=new THREE.SphereGeometry(1,7,5).scale(.041,size,.012);
        leaf.rotateX(1.18-i*.12);
        leaf.translate(0,.048,.053);
        leaf.rotateY(t);
        part([0xa2db41,0x38b875,0x70d740,0x209269][(n+i)%4],leaf,[x,y+h-.12+i*.021,z]);
      }
      if (n%2) part(0xff623c,new THREE.SphereGeometry(.033,10,7),[x-.06,y+h,z+.032]);
    }
  }
}

function lab(b) {
  const {part,box,rod}=b;
  box(white,[.40,.53,.422],[.69,-.5,-.704]);
  box(ink,[.436,.084,.448],[.69,-.21,-.704]);
  box(lamp,[.31,.023,.23],[.69,-.165,-.695]);
  for (let i=0;i<3;i++) {
    const x=.572+i*.116;
    const h=.19+.044*i;
    part([0x72dfea,0x2fbf96,0x448aeb][i],new THREE.CylinderGeometry(.043,.043,h,14),[x,-.152+h/2,-.601]);
    for (const y of [0,h]) part(steel,new THREE.CylinderGeometry(.05,.05,.026,14),[x,-.145+y,-.601]);
    rod(cyan,[x,-.116,-.558],[x,h-.18,-.558],.004);
  }
  rod(steel,[.69,-.165,-.84],[.69,.41,-.84],.031);
  consoleBay(b,'Spectrometer',.69,.309,-.771);
}

function cargo({box,sign}) {
  for (let i=-1;i<=1;i++) {
    const y=i*.475;
    box(i?gold:blue,[.415,.447,.408],[.699,y,-.703]);
    for (const s of both) {
      box(ink,[.033,.456,.42],[.699+s*.125,y,-.702]);
      box(steel,[.42,.028,.415],[.699,y+s*.204,-.703]);
      box(white,[.046,.062,.015],[.699+s*.125,y,-.49]);
    }
    sign('SCHU • '+(i+2),.2,.046,[.699,y,-.497]);
  }
}

function suit({part,box,rod}) {
  part(white,new THREE.SphereGeometry(.159,24,16),[.687,.221,-.697]);
  part(0x312527,new THREE.SphereGeometry(.126,20,12).scale(1,.79,.64),[.676,.224,-.6]);
  box(amber,[.091,.008,.011],[.671,.268,-.529]);
  part(white,new THREE.CylinderGeometry(.143,.117,.377,12),[.687,-.116,-.697]);
  part(gold,new THREE.CylinderGeometry(.15,.15,.052,16),[.687,.065,-.697]);
  for (const s of both) {
    const x=.687+s*.077;
    rod(white,[x,-.264,-.697],[x,-.622,-.706],.069);
    box(ink,[.136,.117,.189],[x,-.665,-.678]);
    rod(steel,[x,.015,-.716],[x+s*.068,-.017,-.72],.062);
    rod(white,[x+s*.068,-.017,-.72],[x+s*.075,-.252,-.616],.054);
    box(gold,[.103,.065,.116],[x+s*.075,-.239,-.616]);
  }
  box(blue,[.19,.145,.054],[.687,-.06,-.542]);
  box(cyan,[.087,.018,.016],[.667,-.042,-.512]);
}

function machinery({part,box,rod},type) {
  const hot=type==='reactor'||type==='fusion';
  for (let i=0;i<2;i++) {
    const x=.60+.19*i;
    part(i?blue:steel,new THREE.CylinderGeometry(.088,.088,1.36,16),[x,0,-.743]);
    for (let j=-4;j<=4;j++) {
      part(j%2?ink:hot?amber:cyan,new THREE.CylinderGeometry(.098,.098,j%2?.088:.018,16),[x,j*.124,-.743]);
    }
    rod(i?white:gold,[x,-.648,-.55],[x,.648,-.55],.027);
  }
  box(ink,[.373,.139,.118],[.695,0,-.563]);
  for (let i=-3;i<=3;i++) box(i%3?cyan:amber,[.016,.072,.022],[.695+.041*i,0,-.502]);
}

function beds({box,part}) {
  for (const y of [-.55,.088]) {
    box(ink,[.415,.144,.383],[.694,y,-.69]);
    box(0x61a7c5,[.39,.074,.365],[.694,y+.103,-.69]);
    part(white,new THREE.SphereGeometry(.125,14,8).scale(1.2,.4,.56),[.694,y+.157,-.794]);
    box(blue,[.396,.068,.224],[.694,y+.155,-.617]);
    box(gold,[.396,.071,.027],[.694,y+.155,-.663]);
    box(lamp,[.286,.023,.044],[.694,y+.492,-.626]);
  }
}

export function rack(b,type) {
  const {box,rod}=b;
  for (const x of [.5,.878]) rod(steel,[x,-.838,-.892],[x,.838,-.892],.021);
  for (const s of both) box(blue,[.42,.065,.414],[.691,s*.747,-.695]);
  const draw={greenhouse:garden,science:lab,airlock:suit,cargo,habitat:beds}[type] ?? machinery;
  draw(b,type);
}

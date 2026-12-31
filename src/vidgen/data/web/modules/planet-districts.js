// Neighbourhoods in settlement metres. Keep the circuit, guided stops and
// airport approach fixed. Grow the outer streets on the far side of the runway.
import {rng} from "vidgen/music-time";

const landmarks = {
  london:"clock", paris:"lattice", tokyo:"lattice", cairo:"pyramid", dubai:"spire",
  toronto:"needle", seattle:"needle", shanghai:"pearl", singapore:"terrace",
  "kuala-lumpur":"twins", "new-york":"spire", amsterdam:"clock", beijing:"pagoda",
  "hong-kong":"twins", osaka:"pagoda", bangkok:"pagoda",
};
const signature = {
  finance:"twins", port:"cranes", civic:"capitol", market:"bazaar",
  culture:"dome", industry:"works", resort:"terrace",
};

/** Extend an Earth motorway town. Districts are paved lots and parks. Blocks
 * are individual building footprints including the central landmark. */
export function cityDistricts(town,city) {
  const {seed,population,importance,district,architecture} = city;
  const random = rng(seed), blocks = [], districts = [];
  const size = Math.sqrt(population/37e6);
  const center = random() < .5 ? -1 : 1;
  const monument = landmarks[city.id] ?? signature[district];
  const street = (a,b) => town.roads.push({points:[a,b],width:13});

  function develop(use,left,right,back,front) {
    const x = (left+right)/2, z = (back+front)/2;
    const width = right-left, depth = front-back;
    districts.push({x,z,width,depth,use});
    if (use === "park") return;
    if (use === "square") {
      blocks.push({x,z,width:52,depth:52,use,landmark:monument});
      return;
    }
    const homes = use === "housing";
    const sheds = ["industry","port"].includes(use);
    const pitch = sheds ? 50 : homes ? 30 : 39;
    const nx = Math.max(1,Math.round(width/pitch)), nz = Math.max(1,Math.round(depth/pitch));
    const w = width/nx, d = depth/nz;
    for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) {
      const business = use === "office" || use === "finance";
      const high = homes ? 4+size*21 : business ? 25+size*56 : sheds ? 9 : 12+size*26;
      const height = 8+Math.round(high*random()**1.4/4)*4;
      const glass = !sheds && (architecture === "glass" && !homes || business && height >= 32);
      const pitched = !glass && !sheds && height < 36 &&
        ["tile","brick","stone","timber"].includes(architecture);
      blocks.push({x:left+(i+.5)*w,z:back+(j+.5)*d,width:w-7-4*random(),
        depth:d-7-4*random(),height,use,glass,pitched});
    }
  }
  const avenue = -10, west = [-106-random()*18,-201-random()*16];
  if (importance >= 3) west.push(-296-random()*19);
  const end = 338+random()*39;
  const rows = [-66,31,94,218,end];
  for (let i = 1; i < importance; i++) rows.push(rows.at(-1)+117+random()*37);
  const last = rows.at(-1);
  const outer = west.at(-1);
  for (const x of west) street([x,rows[0]],[x,last]);
  for (const z of rows) street([outer,z],[z > end ? west[0] : avenue,z]);
  for (const [i,left] of west.entries()) {
    const right = west[i-1] ?? avenue;
    for (let j = 1; j < rows.length; j++) {
      const z = rows[j];
      if (!i && z > end) break;
      let use = random() < .17 ? "park" : "housing";
      if (!i) use = [null,district,"park",center < 0 ? "square" : "office",district][j];
      else if (z === 218 || z > end && random() < .35) use = district;
      develop(use,left+7,right-(i ? 7 : 10),rows[j-1]+7,z-7);
    }
  }

  const east = 315+random()*27;
  street([east,-66],[east,218]);
  for (const z of [-66,94,218]) street([230,z],[east,z]);
  develop("housing",240,east-7,-59,87);
  develop(importance < 3 ? "park" : district,240,east-7,101,211);
  for (const side of [-1,1]) {
    const start = side < 0 ? 33 : 117;
    develop("park",start,start+70,-123,-79);
    const left = side < 0 ? 14 : 117, right = side < 0 ? 103 : 220;
    develop(side < 0 ? district : "office",left,right,-76,87);
    develop(side < 0 && center > 0 ? "square" : "office",left,right,101,211);
    develop(random() < .35 ? "park" : "housing",Math.max(20,left),Math.min(200,right),225,274);
  }

  town.city = city;
  town.districts = districts;
  town.buildings = blocks.concat(town.buildings.slice(town.blocks.length));
  town.blocks = blocks;
  town.zones[0] = [-100,265,-185,360];
  town.zones.push([outer-45,east+42,-115,end+45]);
  if (last > end) town.zones.push([outer-45,west[0]+42,end,last+45]);
  return town;
}

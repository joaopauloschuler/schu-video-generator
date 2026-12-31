// vidgen/planet-exoplanets · Offline systems. Addresses encode the seed and a planet/moon code.
import {rng} from "./music-time.js";
import {defineWorld, onGlobe, tangentFrame} from "./planet-surface.js";
import {chord, clamp, craterField, hash, mix, noise, ramp, seedKey} from "./planet-noise.js";

const landscapes = {
  violet: {label:"Purple forest", colour:[.158,.057,.286], water:true, trees:true},
  ocean: {label:"Ocean", colour:[.13,.39,.38], water:true},
  ochre: {label:"Dune sea", colour:[.73,.31,.085]},
  glacier: {label:"Glacier", colour:[.27,.48,.68]},
  basalt: {label:"Basalt", colour:[.22,.17,.21]},
};

function landscape(radius, kind, sites, seaLevel) {
  const {colour, water, trees} = landscapes[kind];
  const anchors = sites.map(s => onGlobe(s.lat,s.lon));
  const {north} = tangentFrame(anchors[0]);
  return function terrain(up,seed,out) {
    const x = up[0]*radius, y = up[1]*radius, z = up[2]*radius, key = seedKey(seed);
    const plate = noise(x,y,z,.43*radius,key);
    const basin = noise(x+.08*radius*plate,y,z,.105*radius,key+1);
    const hills = noise(x,y,z+9900*basin,43200,key+2);
    const ridge = noise(x+3700*hills,y,z,11800,key+3);
    const ridgeLine = 1-Math.sqrt(.002+ridge*ridge);
    const folds = noise(x,y,z+880*ridge,1930,key+4);
    const knoll = noise(x,y+41*folds,z,175,key+5);
    const sand = noise(x,y,z,27,key+6);
    const grit = noise(x,y,z,3,key+7);
    // Anchor a dry plateau and a deep landing basin on opposite sides of each wet world.
    const range = chord(up,anchors[0],1);
    const flat = ramp(.095,.014,range);
    const deep = water ? ramp(.22,.07,chord(up,anchors[1],1)) : 0;
    const belt = ramp(.04,.52,hills+.25*basin)*(1-flat);
    const ranges = 2650*ridgeLine**3 + 650*hills + 190*folds;
    const land = 3700*plate + 1600*basin + 480*hills + 160*ridge + 84*folds + belt*ranges;
    let h = mix(mix(land-seaLevel,470+42*hills+14*folds,flat),-3800+380*folds,deep);
    if (kind === "basalt" || kind === "glacier") {
      h += (1-flat)*(craterField(x,y,z,72500,key+8,radius)+craterField(y,z,x,2650,key+9,radius));
    }
    const wave = Math.sin(.041*x-.032*z+2.3*knoll);
    if (kind === "ochre") h += (1-flat)*3.2*wave;
    h += (1-.86*flat)*(10.4*knoll+1.08*sand+.13*grit);
    const depth = water ? Math.max(0,-h) : 0;
    if (out) {
      out.depth = depth;
      out.rock = out.forest = out.grass = out.ice = out.sand = 0;
      if (depth) {
        const coast = ramp(3200,0,depth);
        out.r = .004+.018*coast;
        out.g = .025+.27*coast;
        out.b = .125+.24*coast;
      } else {
        const ice = ramp(.82,.99,Math.abs(up[1])+.087*basin) + h/19000;
        out.ice = clamp(Math.max(ice,kind === "glacier" ? .51+.37*ridge : 0));
        out.rock = clamp(.26+.69*belt+.17*knoll);
        if (trees) {
          const meadow = ramp(6,82,h)*ramp(3600,1850,h)*(1-out.ice);
          // A meadow along the westward sight line keeps both setting stars in view.
          const across = Math.abs(x*north[0]+y*north[1]+z*north[2]);
          const clearing = ramp(310,240,range*radius)*ramp(42,29,across);
          out.forest = (1-clearing)*meadow*clamp(.29+.35*knoll+.33*folds+.16*flat);
          out.grass = meadow*(.88-.35*out.forest);
        }
        const light = .72+.19*basin+.125*folds+.06*grit+.064*wave;
        const beach = water ? ramp(74,0,h) : 0;
        out.r = clamp(mix(mix(colour[0]*light,.86,beach),.78,out.ice));
        out.g = clamp(mix(mix(colour[1]*light,.56,beach),.89,out.ice));
        out.b = clamp(mix(mix(colour[2]*light,.29,beach),.99,out.ice));
      }
    }
    return h+depth;
  };
}

function body(system, code, kind, parent, ringed) {
  const id = 'exo-'+system.seed+'-'+code;
  const seed = hash(seedKey(system.seed)+code.charCodeAt(0)*4+Number(code[1] ?? 0)) >>> 0;
  const random = rng(seed);
  const {label,water,trees} = landscapes[kind];
  const radius = 1000*Math.round(parent ? 340+random()*Math.min(1900,parent.radius/3200)
    : code === 'c' ? 9300+random()*4300 : 2820+random()*5200);
  const gravity = radius/6371000*(parent ? 3.6+3*random() : 7.2+random()*6);
  const lat = 17+Math.floor(15*random()), lon = Math.floor(360*random())-180;
  const sites = [{id:"mesa", name:trees ? "Violet grove" : "Sunset mesa",
    icon:trees ? "forest" : "rays", lat,lon,heading:244}];
  if (water) sites.push({id:"sea",name:"Mirror ocean",lat:-lat,lon:lon < 0 ? lon+180 : lon-180,heading:244});
  sites.push({id:"summit",name:"Polar traverse",icon:"ice",lat:79,lon:-lon,heading:200});
  const vacuum = kind === "basalt" || kind === "glacier";
  const day = Math.round(31400+random()*218000);
  const rings = ringed ? {seed,inner:1.22+.18*random(),outer:2.14+.52*random(),
    color:random()<.5 ? [.92,.64,.39] : [.69,.73,.97],gaps:12} : null;
  const climate = {
    air:vacuum ? null : {like:water ? "earth" : "mars",density:.56+random()*.65},
    light:1.38, sunSize:system.binary ? 1.79 : .81, solarDaySeconds:day, rotationSeconds:day*.997,
    minC:vacuum ? -181 : -12, maxC:vacuum ? 64 : water ? 33 : 76, polarCooling:53,
    pressureKPa:vacuum ? 0 : water ? 82 : 11, windMps:vacuum ? 0 : 3+random()*7,
    clouds:kind === "ocean", lapseRate:4, thermal:vacuum,
  };
  return defineWorld({id, name:system.name+' '+code, systemSeed:system.seed, code, parentId:parent?.id,
    binary:system.binary, kind, label, rings, radius, gravity, seed, relief:17000, sites, climate,
    liquid:Boolean(water),vegetation:trees ? "violet" : false},
  landscape(radius,kind,sites,kind === "ocean" ? 1100 : 0));
}

/** Generate the star system for an unsigned 32-bit seed. Worlds are in orbital order,
 * each planet immediately followed by its moons. All support defineWorld's surface API. */
export function generateSystem(seed) {
  if (!Number.isInteger(seed) || seed < 0 || seed > 0xffffffff)
    throw new RangeError("System seed must be an integer from 0 to 4294967295");
  const random = rng(seed);
  const pick = list => list[Math.floor(list.length*random())];
  const name = pick(["Ael","Cael","Cer","Ith","Lor","Or","Nym","Thal","Var","Zer"])+
    pick(["ara","ion","ea","is","os","une","ia","yx","an","io"]);
  const worlds = [], system = {seed,name,binary:Boolean(seed & 1),worlds};
  const count = 3+Math.floor(random()*3);
  const kinds = ["violet",pick(["ochre","glacier"]), "ocean", "basalt",pick(["violet","ochre"])];
  for (let i = 0; i < count; i++) {
    const code = "bcdef"[i];
    const planet = body(system,code,kinds[i],null,i === seed%3 || random()<.27);
    worlds.push(planet);
    const moons = i < 2 ? 1+Math.floor(random()*2) : Math.floor(random()*3);
    for (let m = 1; m <= moons; m++) {
      const kind = m === 1 ? pick(["glacier","basalt"]) : pick(["ocean","basalt","ochre"]);
      worlds.push(body(system,code+m,kind,planet,false));
    }
  }
  Object.freeze(worlds);
  return Object.freeze(system);
}

/** Resolve a canonical share address, rejecting invalid seeds and absent bodies. */
export function exoplanet(id) {
  const match = typeof id === "string" && /^exo-(0|[1-9]\d{0,9})-[b-f][12]?$/.exec(id);
  if (match && Number(match[1]) <= 0xffffffff)
    return generateSystem(Number(match[1])).worlds.find(world => world.id === id);
}

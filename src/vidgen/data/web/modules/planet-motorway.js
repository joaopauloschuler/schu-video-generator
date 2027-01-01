// Fictional routes. Distances are metres, limits are km/h.
import {mix, ramp} from "./planet-noise.js";
import {motorwayJunctions} from "./planet-motorway-junctions.js";
import {motorwayPath} from "./planet-motorway-path.js";

const {abs,min,max,floor,round} = Math;
export function routeStops(list) {
  let exitNumber = 0;
  return list.map(([s,name,kind],i) => ({
    s,name,kind,number:kind === "exit" ? ++exitNumber : null,
    side:i%2 ? -1 : 1,cafe:kind === "service",charge:kind === "service",
  }));
}

const stops = [
  [0,"Mont Brume","terminal"], [28500,"Les Arolles","exit"],
  [61000,"Croix Blanche","service"], [94000,"Valdor","exit"],
  [124000,"Torrent Bleu","service"], [158500,"Steinbach","exit"],
  [189000,"Bergsee","service"], [221000,"Pradella","exit"],
  [245000,"Valnera","exit"], [250000,"Cima Verde","service"],
  [254000,"Fontanella","exit"], [284000,"Rocca Alta","exit"],
  [318000,"Silberwald","service"], [352000,"Sankt Brunno","exit"],
  [380000,"Sonnenhang","service"], [407000,"Felsenau","exit"],
  [436000,"Rosengrat","service"], [472000,"Tannenfeld","exit"],
  [500000,"Osttal","terminal"],
];
export const ALPINE_ROUTE = Object.freeze({
  id:"alpine", name:"Alpine Motorway", number:"A7", length:500000,
  center:{lat:46.53,lon:9.17}, heading:76, showcase:246300,
  stops:routeStops(stops),
  features:[
    {start:246600,end:247200,kind:"viaduct",name:"Valnera Viaduct"},
    {start:247800,end:248500,kind:"tunnel",name:"Monte Ferro"},
  ],
});

// Survey the bridge at the geographic midpoint. Keep the quick drive between
// two towns with a paired charging stop just beyond the tunnel.
function regionalRoute({viaduct,tunnel,names,...spec}) {
  const mid = spec.length/2;
  const centre = [mid-3400,mid+3700,mid+7800];
  const stations = spec.length < 48000 ? [0,...centre,spec.length] :
    [0,mid/4,mid/2,...centre,1.5*mid,1.75*mid,spec.length];
  return {...spec,showcase:mid-700,showcaseName:viaduct,enclosedCafe:true,
    stops:routeStops(stations.map((s,i) => [s,names[i],
      i === 0 || i === stations.length-1 ? "terminal" : i%2 ? "exit" : "service"])),
    features:[
      {start:mid-400,end:mid+400,kind:"viaduct",name:viaduct},
      {start:mid+850,end:mid+1550,kind:"tunnel",name:tunnel},
    ],
  };
}

/** Return the established local road, or null outside surveyed worlds. */
export function motorwayFor(world) {
  if (world.id === "earth") return createMotorway(world);
  if (world.id === "mars") return createMotorway(world,regionalRoute({
    id:"marineris",name:"Marineris Motorway",number:"M4",length:180000,
    center:{lat:-10.52,lon:-69.3},heading:66,
    viaduct:"Chasma Viaduct",tunnel:"Ochre Ridge",
    names:["Noctis","Aureum","Red Mesa","Eos","Phobos","Coprates","Sol","Capri","Aurora"],
  }));
  if (world.id === "moon") return createMotorway(world,regionalRoute({
    id:"hadley",name:"Hadley Motorway",number:"L1",length:104000,
    center:{lat:27.82,lon:3.559},heading:45,
    viaduct:"Hadley Rille",tunnel:"Apennine Spur",
    names:["Imbrium","Archimedes","Halo","Palus","Earthrise","Hadley","Crescent","Dorsa","Serenity"],
  }));
  if (world.systemSeed == null || world.liquid || !["basalt","ochre"].includes(world.kind)) return null;
  return createTraverse(world);
}

/** Fit the frontier route to a dry region. Preserve the exact approach lengths
 * of established drives, whose parked saves record the arrival distance. */
export function createTraverse(world,region) {
  const {seed} = world;
  const rock = region ? world.name : world.kind === "basalt" ? "Basalt" : "Dune";
  const layout = region ?? {length:80000,center:{lat:-15,lon:seed%360-180},heading:55+seed%70};
  return createMotorway(world,regionalRoute({
    id:"frontier",name:world.name+" Traverse",number:"X"+(1+seed%9),...layout,tangentApproach:!!region,
    viaduct:rock+" Arch",tunnel:rock+" Ridge",
    names:[rock+" Gate","Argo","Comet","Meridian","Eclipse","Zenith","Glimmer","Kepler",rock+" End"],
  }));
}

// Offsets increase to the right facing increasing s. Multiply by direction (+1 or −1)
// for right-hand traffic. The median includes its barrier. Edge is the paved half-width.
export const lanes = Object.freeze({median:3,inner:1,count:2,laneWidth:3.75,shoulder:3,
  centers:[4.375,8.125],edge:13,barrier:13.5});

function crossings({ground,h,step},{length,stops,features = []}) {
  const spans = [...features], n = ground.length-1;
  const blocked = stops.map(({s}) => [s-1200,s+1200]);
  for (const {start,end} of features) blocked.push([start-1200,end+1200]);
  // Pick a prominent valley or spur in each district. The difference from both
  // flanks distinguishes a ridge from a long, steady climb.
  const flank = round(800/step);
  for (let block = 0; block < length; block += 4900) {
    let best = 0, site;
    for (let i = round((block+900)/step); i < n-flank && i*step < block+4000; i++) {
      const relief = ground[i]-(ground[i-flank]+ground[i+flank])/2;
      const score = .95*relief+.05*(ground[i]-h[i]);
      if (abs(score) > abs(best)) {
        best = score;
        site = i*step;
      }
    }
    if (abs(best) < 32) continue;
    const tunnel = best > 0;
    const half = min(tunnel ? 720 : 460,20*round(7+abs(best)/19));
    const start = site-half, end = site+half;
    if (blocked.some(([a,b]) => end > a && start < b)) continue;
    const kind = tunnel ? "tunnel" : "viaduct";
    spans.push({start,end,kind,name:(tunnel ? "Tunnel " : "Viaduct ")+round(site/1000)});
  }
  return spans.sort((a,b) => a.start-b.start);
}

function sections(path,spec) {
  const {step,ground,h} = path, result = [];
  let start = 0;
  function openRoad(to) {
    while (start < to) {
      const end = to-start < 2400 ? to : start+1500;
      const i = round((start+end)/(2*step)), relief = ground[i]-h[i];
      const access = spec.stops.some(({s}) => start < s+1200 && end > s-1200);
      const kind = access ? "pass" : relief > 450 ? "cut" : relief < -140 ? "embankment" : "pass";
      const last = result.at(-1);
      if (last?.kind === kind) last.end = end;
      else result.push({start,end,kind,name:""});
      start = end;
    }
  }
  for (const span of crossings(path,spec)) {
    openRoad(span.start);
    result.push(span);
    start = span.end;
  }
  openRoad(spec.length);
  return result;
}

function speedLimits(structures) {
  const result = [];
  for (const {start,end,kind} of structures) {
    const limit = kind === "tunnel" ? 110 : kind === "viaduct" || kind === "cut" ? 120 : 130;
    if (result.at(-1)?.limit === limit) result.at(-1).end = end;
    else result.push({start,end,limit});
  }
  return result;
}

// The last bin may include a boundary. Check the end with the unrounded station.
function indexSections(list,length) {
  let i = 0;
  const bins = Uint16Array.from({length:1+floor(length/100)},(_,j) => {
    while (i+1 < list.length && list[i].end <= j*100) i++;
    return i;
  });
  return s => {
    let i = bins[floor(s/100)];
    while (i+1 < list.length && list[i].end <= s) i++;
    return list[i];
  };
}

function regionalTerrain(kind,inside,height,rawHeight,distance) {
  const bank = ramp(17,58,distance)*ramp(0,120,inside);
  let bed = height-.4;
  if (kind === "tunnel") {
    bed += (14*ramp(0,20,inside)+94*ramp(0,320,inside))*ramp(380,38,distance);
  } else if (kind === "viaduct") {
    bed -= (8*ramp(0,40,inside)+57*ramp(0,320,inside))*ramp(550,70,distance);
  } else if (kind === "cut") bed += 15*bank;
  else if (kind === "embankment") bed -= 9*bank;
  return mix(bed,rawHeight,ramp(48,1750,distance));
}

/** Build a seeded route for a region of one world. The centre is the geographic midpoint.
 * Custom specs provide center {lat,lon}, heading in degrees and length in metres. */
export function createMotorway(world,spec = ALPINE_ROUTE) {
  const {radius} = world, {length,seed = world.seed,stops = []} = spec;
  if (!(length >= 1000 && length < radius)) throw new RangeError("Route length must be at least 1 km and below the world radius");
  const path = motorwayPath(world,{...spec,seed,stops});
  return surveyedMotorway(world,spec,path,sections(path,{...spec,stops}));
}

/** Bind a surveyed path and ordered construction spans to lanes, signs and junctions. */
export function surveyedMotorway(world,spec,path,structures) {
  const {radius} = world, {length,seed = world.seed,stops = []} = spec;
  const limits = speedLimits(structures);
  const section = indexSections(structures,length), speeds = indexSections(limits,length);

  /** Deck elevation, fractional grade, construction type and posted speed. */
  function profile(s,out = {}) {
    out.s = s = min(length,max(0,s));
    out.structure = section(s).kind;
    out.limit = speeds(s).limit;
    return path.elevation(s,out);
  }

  /** Unit sphere axes. Positive curve (1/m) and lateral offset (m) turn right. */
  function sample(s,offset = 0) {
    return path.frame(profile(s),offset);
  }

  const level = {}, earthworks = path.earthworks ?? regionalTerrain;
  /** Ground beneath or above the deck. Pass project().distance too at rounded ends. */
  function terrain(s,offset,rawHeight,distance = abs(offset),out) {
    if (distance >= 1750) return rawHeight;
    const {start,end,kind} = section(s);
    const inside = min(s-start,end-s);
    const height = path.elevation(s,level).height;
    const ground = earthworks(kind,inside,height,rawHeight,distance);
    const junction = nearby.get(round(s/1000));
    return junction ? junction.foundation(s,offset,height,ground,out) : ground;
  }

  /** Height of a pier footing in the graded valley or on the sea floor. */
  function footing(s) {
    const {up} = sample(s);
    const raw = world.surface(up);
    return terrain(s,0,raw.height)-(raw.depth ?? 0);
  }

  const road = {...spec,worldId:world.id,stops,radius,seed,lanes,structures,limits,sample,profile,section,footing,
    project:path.project,terrain};
  const nearby = new Map();
  road.junctions = motorwayJunctions(road,world);
  for (const junction of road.junctions) {
    for (let i = -1; i <= 1; i++) nearby.set(round(junction.stop.s/1000)+i,junction);
  }
  road.towns = road.junctions.flatMap(j => j.town ? [j.town] : []);
  return road;
}

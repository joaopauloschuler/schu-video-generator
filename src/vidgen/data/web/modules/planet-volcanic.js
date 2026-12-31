// Volcanic relief in body-fixed metres. Vents anchor terrain, heat and plumes.
import {defineWorld, onGlobe, shield, tangentFrame} from "./planet-surface.js";
import {chord, clamp, mix, noise, ramp, seedKey} from "./planet-noise.js";

const {abs, sin} = Math;
const venusRadius = 6051800, ioRadius = 1821600;
const dot = (a,b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
const maxwell = tangentFrame(onGlobe(65.2,3.3));
const maat = onGlobe(.5,-165.5), sapas = onGlobe(8.5,-171), idunn = onGlobe(-46.5,-145.5);

function mountainBelt(up, hills, folds) {
  if (dot(up,maxwell.up) < .97) return 0;
  const east = dot(up,maxwell.east)*venusRadius, north = dot(up,maxwell.north)*venusRadius;
  const x = east + .38*north + 41000*hills;
  const ridge = x/12100 + 1.4*folds + 2*sin(north/81000);
  const massif = ramp(360000,48000,abs(x))*ramp(490000,131000,abs(north));
  return massif*(8250 + 1870*(1-abs(sin(ridge))) + 940*folds);
}

function venusian(up, seed, out) {
  const x = up[0]*venusRadius, y = up[1]*venusRadius, z = up[2]*venusRadius, key = seedKey(seed);
  const crust = noise(x,y,z,1430000,key), hills = noise(x,y,z,137000,key+1);
  const folds = noise(x+22000*hills,y,z,27900,key+2), ridges = noise(x,y,z,4020,key+3);
  const mountains = mountainBelt(up,hills,folds);
  const cones = shield(up,maat,244000,7950,folds,venusRadius) + shield(up,sapas,196000,3820,folds,venusRadius)
    + shield(up,idunn,128000,3010,folds,venusRadius);
  const strata = noise(x+450*ridges,y,z,650,key+4), slabs = noise(x,y,z,92,key+5);
  const rubble = noise(x,y,z,17,key+6), grit = noise(x,y,z,3.7,key+7);
  // Dark overlapping flow lobes. Raised margins follow their winding edges.
  const channel = abs(folds+.13*ridges+.026*strata);
  const tongue = abs(strata+.22*slabs+.044*rubble);
  const lava = Math.max(.83*ramp(.19,.035,channel),ramp(.24,.1,tongue));
  const edge = ramp(.18,.02,abs(tongue-.2));
  const rock = clamp(.43 + .34*slabs + .24*rubble + .33*edge - .22*lava);
  const rough = .76 + .42*ramp(0,2800,mountains+cones) - .37*lava;
  let h = 1720*crust + 870*hills + 510*folds + mountains + cones;
  h += rough*(195*ridges + 46*strata + 5.8*slabs + .93*rubble) + 1.8*edge;
  h += (.5+rock)*(.24*grit + .058*noise(x,y,z,.96,key+8));
  if (out) {
    const value = .99 + .26*folds + .16*ridges + .15*slabs + .13*grit - .31*rock;
    out.rock = rock;
    out.dark = lava;
    out.r = clamp(value*mix(.53,.105,lava));
    out.g = clamp(value*mix(.229,.059,lava));
    out.b = clamp(value*mix(.083,.038,lava));
  }
  return h;
}

export const VENUS = defineWorld({
  id: "venus", name: "Venus", radius: venusRadius, gravity: 8.87, seed: 12, relief: 32000,
  climate: {air: {like: "venus", density: 3.6, haze: [.33,.28,.19], absorb: [.008,.105,.37]},
    light: 1.77, dust: .88, sunSize: .37, elevation: 41, solarDaySeconds: 116.75*86400,
    rotationSeconds: -243.025*86400, minC: 461, maxC: 466, pressureKPa: 9200, scaleHeight: 15900,
    lapseRate: 7.7, windMps: 1.8, thermal: true},
  sites: [
    {id: "maxwell", name: "Maxwell Montes", lat: 65.29, lon: 3.415, heading: 90, icon: "rift"},
    {id: "maat", name: "Maat Mons", lat: 0.4999, lon: -165.0989, heading: 270, icon: "olympus"},
    {id: "guinevere", name: "Guinevere Flows", lat: 21.8987, lon: -34.4985, heading: 75, icon: "dunes"},
    {id: "sapas", name: "Sapas Mons", lat: 8.4991, lon: -171.0005, heading: 130, icon: "olympus"},
    {id: "idunn", name: "Idunn Caldera", lat: -46.4992, lon: -145.7207, heading: 90, icon: "gale"},
    {id: "venera", name: "Venera 13 Plains", lat: -7.5001, lon: -56.9702, heading: 25, icon: "hellas"},
  ],
}, venusian);

const vents = [[-18.7,105,285000], [12.6,51.2,151000], [-1.5,-153.9,96000],
  [43.2,-188.1,225000], [-18.4,-111.5,165000], [-42.3,-102.5,122000]].map(([lat,lon,height]) =>
  Object.freeze({...tangentFrame(onGlobe(lat,lon)), height}));

function ionian(up, seed, out) {
  const x = up[0]*ioRadius, y = up[1]*ioRadius, z = up[2]*ioRadius, key = seedKey(seed);
  const crust = noise(x,y,z,458000,key), plains = noise(x,y,z,118000,key+1);
  const folds = noise(x,y+28000*plains,z,22600,key+2), ridges = noise(x,y,z,4270,key+3);
  const banks = noise(x,y,z,530,key+4), slabs = noise(x+110*banks,y,z,81,key+5);
  const rubble = noise(x,y,z,17,key+6), grit = noise(x,y,z,3.8,key+7);
  const scarps = ramp(.38,.68,folds + .29*plains + .052*ridges);
  let h = 720*crust + 430*plains + 320*folds + 180*ridges + 2960*scarps;
  let fallout = 0, basalt = 0, heat = 0;
  for (const vent of vents) {
    const d = chord(up,vent.up,ioRadius);
    if (d > 428000) continue;
    const ring = d*(1+.23*folds+.072*ridges)/vent.height;
    fallout = Math.max(fallout, ramp(.38,.04,abs(ring-.86)));
    const caldera = ramp(.34,.16,ring);
    h += 1220*ramp(.57,.19,ring) - 780*caldera;
    basalt = Math.max(basalt,caldera);
    if (d > 4100) continue;
    const east = dot(up,vent.east)*ioRadius, north = dot(up,vent.north)*ioRadius;
    const cone = d*(1+.063*slabs+.021*rubble);
    h += 39*ramp(188,18,cone) - 9*ramp(27,13,cone);
    const fissure = abs(east - 26*sin(north/103) - 7*sin(north/23) + 2*rubble + .7*grit);
    heat = Math.max(ramp(23,9,cone), ramp(7,1,fissure)*ramp(1300,190,d));
    basalt = Math.max(basalt,ramp(20,6,fissure)*ramp(3800,680,d));
  }
  const rock = clamp(.29 + .35*banks + .29*rubble + .32*basalt);
  h += 26*banks + 4.7*slabs + .7*rubble + .18*grit + .044*noise(x,y,z,.92,key+8);
  if (out) {
    const frost = ramp(-.28,.4,plains+.42*folds+.33*ridges+.16*slabs+.12*grit);
    const dark = Math.max(basalt,ramp(.17,.04,abs(banks+.15*slabs))*.61);
    const value = clamp(.89 + .22*crust + .16*slabs + .13*grit - .19*rock);
    out.rock = rock;
    out.dark = dark;
    out.heat = heat;
    out.r = value*mix(.86,.07,dark);
    out.g = value*mix(mix(.46+.36*frost,.084,fallout),.043,dark);
    out.b = value*mix(mix(.047+.51*frost,.018,fallout),.038,dark);
  }
  return h;
}

export const IO = defineWorld({
  id: "io", name: "Io", radius: ioRadius, gravity: 1.796, seed: 20, relief: 21800, vents: Object.freeze(vents),
  climate: {air: null, light: 1.07, sunSize: .051, elevation: 23, solarDaySeconds: 1.77*86400,
    rotationSeconds: 1.769*86400, minC: -193, maxC: -126, thermal: true},
  sites: [
    {id: "pele", name: "Pele Vent", lat: -18.7064, lon: 104.9986, heading: 348, icon: "olympus"},
    {id: "loki", name: "Loki Patera", lat: 12.6097, lon: 51.2016, heading: 190, icon: "gale"},
    {id: "prometheus", name: "Prometheus Flows", lat: -1.5045, lon: -153.8965, heading: 310, icon: "rift"},
    {id: "tvashtar", name: "Tvashtar Plume", lat: 43.1799, lon: 171.9098, heading: 340, icon: "rays"},
    {id: "sulphur", name: "Sulphur Fields", lat: -3, lon: -28.0003, heading: 45, icon: "dunes"},
    {id: "boosaule", name: "Boösaule Scarps", lat: -9.75, lon: 88.25, heading: 75, icon: "rift"},
  ],
}, ionian);

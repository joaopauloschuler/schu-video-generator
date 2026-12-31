// Synthetic lunar maria and Mercurian thrust scarps, with shared impact terrain.
import {defineWorld, onGlobe, tangentFrame} from "./planet-surface.js";
import {chord, clamp, craterField, impact, mix, noise, ramp, seedKey} from "./planet-noise.js";

const {abs, cos, sin} = Math;
const dot = (a, b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
const moonRadius = 1737400, mercuryRadius = 2439700;
const basins = list => list.map(([lat, lon, km]) => ({up: onGlobe(lat, lon), width: km*1000}));
const maria = basins([
  [32.8,-15.6,575], [28,17.5,330], [8.5,31.4,423], [17,59,282], [-7,48,355],
  [-15,35,175], [21,-56,678], [-21,-16,320], [-24,-39,205], [-19,-93,260], [28,147,170],
]);
const plains = basins([[30.5,162.7,750], [-33,88,355], [27,119,257], [69,25,470], [18,-147,120]]);
const hadley = tangentFrame(onGlobe(26.13, 3.6)), discovery = tangentFrame(onGlobe(-56.3, -38.3));
const west = onGlobe(.674, 23.478);
const tycho = tangentFrame(onGlobe(-43.31, -11.36)), copernicus = tangentFrame(onGlobe(9.62, -20.08));
const shackleton = onGlobe(-89.9, 129);
const hokusai = tangentFrame(onGlobe(57.8, 16.8)), debussy = tangentFrame(onGlobe(-33.9, -12.5));

// Ejecta streaks diverge from a bright rim. Integer harmonics meet across the angle seam.
function rays(point, frame, d, roughness) {
  if (d > 25 || d < .45) return 0;
  const a = Math.atan2(dot(point, frame.east), dot(point, frame.north));
  const streak = cos(17*a + 3*sin(7*a)) + .58*cos(49*a) + .24*roughness;
  return .64*ramp(.45,.96,d)*ramp(2.9,1,d) + ramp(.45,1.4,streak)*ramp(1,2,d)*ramp(25,2,d);
}

function lunar(up, hills, out) {
  const a = chord(up, tycho.up, moonRadius)/42500;
  const b = chord(up, copernicus.up, moonRadius)/46500;
  const c = chord(up, shackleton, moonRadius)/10500;
  if (out) out.rays = clamp(rays(up,tycho,a,hills) + .72*rays(up,copernicus,b,hills));
  let h = 3890*impact(.77*a) + 1760*ramp(.26,0,a) + 3190*impact(.77*b)
    + 1370*ramp(.24,.06,b) + 3410*impact(.77*c) + 19*impact(chord(up,west,moonRadius)/123);
  if (dot(up, hadley.up) > .99) {
    const y = dot(up,hadley.north)*moonRadius, x = dot(up,hadley.east)*moonRadius;
    const bank = x - 2600*sin(y/5100) - 410*sin(y/880);
    h += ramp(67000,37000,abs(y)) * (2910*ramp(5100,17400,bank)*ramp(92000,40000,bank) - 343*ramp(900,130,abs(bank)));
  }
  return h;
}

function mercurian(up, hills, out) {
  const a = chord(up,hokusai.up,mercuryRadius)/47500;
  const b = chord(up,debussy.up,mercuryRadius)/40750;
  if (out) out.rays = clamp(rays(up,hokusai,a,hills) + rays(up,debussy,b,hills));
  let h = 2780*impact(.77*a) + 1140*ramp(.13,.03,abs(a-.45)) + 3140*impact(.77*b);
  if (dot(up, discovery.up) > .99) {
    const y = dot(up,discovery.north)*mercuryRadius, x = dot(up,discovery.east)*mercuryRadius;
    const fault = x - 18000*sin(y/71000) - 3400*sin(y/19700);
    h += 2270*ramp(315000,190000,abs(y))*ramp(-2100,3100,fault)*ramp(102000,6000,fault);
  }
  return h;
}

function impactTerrain(radius, basins, landmarks, mercury = false) {
  return (up, seed, out) => {
    const x = up[0]*radius, y = up[1]*radius, z = up[2]*radius, key = seedKey(seed);
    const crust = noise(x,y,z,491000,key), hills = noise(x+39000*crust,y,z,81000,key+1);
    const folds = noise(x,y+13500*hills,z,19500,key+2), blocks = noise(x,y,z,3590,key+3);
    let basin = 2;
    for (const area of basins) basin = Math.min(basin, chord(up,area.up,radius)/area.width);
    const rim = basin + .16*hills + .065*folds + .022*blocks;
    const dark = ramp(1.03,.84,rim), edge = ramp(.18,.03,abs(rim-1.08));
    const rough = 1 - .72*dark;
    const large = craterField(x,y,z,273000,key+4,radius) + craterField(z,x,y,161000,key+5,radius)
      + craterField(y,z,x,81300,key+6,radius) + craterField(x,y,z,45700,key+7,radius);
    const small = craterField(x,y,z,21100,key+8,radius) + craterField(y,z,x,6600,key+9,radius)
      + craterField(z,x,y,2300,key+10,radius) + craterField(x,y,z,520,key+11,radius)
      + craterField(y,z,x,113,key+12,radius) + craterField(x,y,z,33,key+13,radius);
    let h = 740 + 1110*crust + 810*edge - 2760*dark + landmarks(up,hills,out);
    h += rough*(1060*hills + 412*folds + 175*blocks + (mercury ? 1.24 : 1)*large) + 1.52*small;
    if (mercury) {
      // Short steep faces, much longer back slopes, even far from Discovery Rupes.
      const fault = hills + .086*folds;
      h += 950*ramp(-.04,.036,fault)*ramp(.39,.06,fault) + 580*ramp(.16,.02,abs(rim-.61));
    }
    const ridges = noise(x,y,z,633,key+14), chips = noise(x,y+24*ridges,z,103,key+15);
    const soil = noise(x,y,z,17,key+16), grit = noise(x,y,z,3.1,key+17);
    const rock = clamp(.41 + .33*ridges + .26*chips - .18*dark + .21*grit);
    h += (.54+.6*rough)*(38*ridges + 7*chips + .94*soil) + .19*grit + .043*noise(x,y,z,.94,key+18);
    if (out) {
      const dust = .97 + .12*folds + .08*blocks + .09*chips + .1*soil - .21*rock;
      const albedo = (mercury ? mix(.284,.17,dark) : mix(.34,.082,dark)) + .08*edge;
      const value = clamp(dust*(albedo + .36*out.rays + clamp(large/800)*.1));
      out.rock = rock;
      out.dark = dark;
      out.r = value;
      out.g = value*(mercury ? .78 : .99);
      out.b = value*(mercury ? .58 : 1);
    }
    return h;
  };
}

export const MOON = defineWorld({
  id: "moon", name: "Moon", radius: moonRadius, gravity: 1.62, seed: 14, relief: 26000,
  climate: {air: null, light: 1.16, sunSize: .2665, elevation: 19,
    solarDaySeconds: 29.531*86400, rotationSeconds: 27.322*86400, minC: -173, maxC: 127},
  sites: [
    {id: "tranquility", name: "Tranquility Base", lat: 0.6738, lon: 23.4726, heading: 90, icon: "dunes"},
    {id: "tycho", name: "Tycho Rays", lat: -43.3095, lon: -9.251, heading: 270, icon: "rays"},
    {id: "copernicus", name: "Copernicus Peaks", lat: 9.6205, lon: -20.53, heading: 90, icon: "olympus"},
    {id: "hadley", name: "Hadley Rille", lat: 26.1304, lon: 3.5592, heading: 90, icon: "rift"},
    {id: "crisium", name: "Mare Crisium", lat: 16.9997, lon: 58.9994, heading: 130, icon: "hellas"},
    {id: "shackleton", name: "Shackleton Rim", lat: -89.5538, lon: 128.9999, heading: 180, icon: "gale"},
  ],
}, impactTerrain(moonRadius, maria, lunar));

export const MERCURY = defineWorld({
  id: "mercury", name: "Mercury", radius: mercuryRadius, gravity: 3.7, seed: 11, relief: 30000,
  climate: {air: null, light: 1.48, sunSize: .689, elevation: 27,
    solarDaySeconds: 175.94*86400, rotationSeconds: 58.646*86400, minC: -180, maxC: 430, thermal: true},
  sites: [
    {id: "caloris", name: "Caloris Basin", lat: 30.5006, lon: 162.7, heading: 75, icon: "hellas"},
    {id: "discovery", name: "Discovery Rupes", lat: -56.2999, lon: -38.481, heading: 90, icon: "rift"},
    {id: "hokusai", name: "Hokusai Rays", lat: 57.8015, lon: 19.4, heading: 270, icon: "rays"},
    {id: "rembrandt", name: "Rembrandt Ring", lat: -33, lon: 87.9999, heading: 215, icon: "gale"},
    {id: "debussy", name: "Debussy Crater", lat: -33.8996, lon: -12.5605, heading: 50, icon: "gale"},
    {id: "borealis", name: "Borealis Plains", lat: 69.0097, lon: 24.9994, heading: 20, icon: "dunes"},
  ],
}, impactTerrain(mercuryRadius, plains, mercurian, true));

// Earth's shorelines and major rivers follow Natural Earth. Elevations and weather are fictional.
import {defineWorld, latLon, onGlobe} from "./planet-surface.js";
import {chord, clamp, mix, noise, ramp, seedKey} from "./planet-noise.js";
import {earthMap, geography} from "./planet-earth-map.js";

const radius = 6371000;
const sites = [
  {id:"alps", name:"Swiss Alps", icon:"olympus", lat:46.58, lon:9.31, heading:314},
  {id:"amazon", name:"Amazon Bend", icon:"forest", lat:-2.72288, lon:-67.38, heading:353},
  {id:"sahara", name:"Sahara", icon:"dunes", lat:24.99743, lon:8, heading:30},
  {id:"prairie", name:"Great Plains", icon:"rays", lat:39, lon:-99, heading:75},
  {id:"antarctica", name:"Antarctica", icon:"ice", lat:-78, lon:20, heading:82},
  {id:"coral", name:"Coral Sea", icon:"sea", lat:-17, lon:155, heading:50},
];
const prairie = onGlobe(sites[3].lat,sites[3].lon);
const map = {};

function terrain(up,seed,out) {
  const [lat,lon] = latLon(up), pole = Math.abs(lat);
  const x = up[0]*radius, y = up[1]*radius, z = up[2]*radius, k = seedKey(seed);
  geography(lon,lat,map);
  const broad = noise(x,y,z,538000,k);
  const basin = noise(x,y,z,76000,k+1);
  const hills = noise(x,y,z,12400,k+2);
  const coast = map.coast + 7400*hills + 1560*noise(x,y,z,2360,k+3);
  const channel = map.river - 1090 - 510*hills - 240*noise(x,y,z,1150,k+4);
  const shore = Math.min(coast,channel);
  const polar = ramp(73,79,pole+2*broad+basin);
  if (out) {
    out.depth = out.grass = out.forest = out.rock = out.sand = out.ice = 0;
    out.river = channel < 0 && coast > 0;
  }
  if (shore < 0 && polar < 1) {
    if (out) {
      const ocean = ramp(0,-92000,coast);
      const seaDepth = 4600+890*broad+695*basin+147*hills;
      const depth = Math.max(ocean*seaDepth + 75*ramp(0,-1600,coast),
        (24+8*basin)*ramp(0,-450,channel))*(1-polar);
      out.depth = Math.max(.001,depth);
      const shelf = ramp(2700,0,depth);
      const river = ramp(-1800,0,coast);
      out.r = mix(mix(.003,.008,shelf),.018,river);
      out.g = mix(mix(.031,.203,shelf),.126,river);
      out.b = mix(mix(.117,.284,shelf),.139,river);
    }
    return 0;
  }

  const inland = ramp(0,52000,coast), bank = ramp(0,7800,channel);
  const flats = ramp(600000,115000,chord(up,prairie,radius));
  const mountains = clamp(map.belt*(.98+.3*basin+.19*broad))*(1-flats);
  const glacier = Math.max(ramp(-62,-69,lat),
    ramp(59,68,lat)*ramp(-70,-58,lon)*ramp(-18,-25,lon)*ramp(85,81,lat));
  const rock = noise(x,y,z,1960,k+5), ridge = noise(x,y+730*rock,z,4370,k+6);
  const ridgeLine = 1-Math.sqrt(ridge*ridge+.008);
  const cliffs = noise(x+96*ridge,y,z,315,k+7);
  const knoll = noise(x,y,z+41*cliffs,76,k+8), soil = noise(x,y,z,18,k+9);
  const tuft = noise(x,y,z,3.8,k+10), grain = noise(x,y,z,1,k+11);
  const arid = ramp(-20,-13,lon)*ramp(62,48,lon)*ramp(11,19,lat)*ramp(36,29,lat)
    + ramp(112,124,lon)*ramp(151,137,lon)*ramp(-15,-22,lat)*ramp(-34,-28,lat);
  const dry = clamp(.1+.89*arid + .19*broad + .12*basin - .08*hills
    + .26*ramp(13,25,pole)*ramp(38,27,pole));
  const bare = ramp(.65,.94,dry)*(1-mountains);
  const dune = Math.sin(.045*x + .023*z + .022*y + 3*cliffs + 1.6*knoll);
  const ranges = 2060 + 1030*basin + 2220*hills + 1920*ridgeLine + 370*rock + 62*cliffs;
  const waviness = (1-.93*flats)*(.24+.43*Math.abs(basin)+1.32*mountains);
  const rolling = waviness*(171*hills + 44*rock + 9.8*cliffs + 2*knoll + .38*soil);
  const interior = 381 + 181*broad + 162*basin + mountains*ranges + rolling
    + glacier*(1600+560*broad);
  const beach = ramp(0,220,shore);
  const ripples = bare*(4.6*dune + 1.3*dune*dune + .19*Math.sin(.38*y+.24*z+knoll));
  const detail = (1-.84*flats)*(.102*tuft + .025*grain + .13*soil) + ripples;
  const h = Math.max(0, Math.min(10500,inland*bank*Math.max(38,interior)
    + beach*(6+detail) + (1-bank)*inland*beach*(8+1.8*cliffs) + polar*1.8));
  if (!out) return h;

  const snowLine = 4680 - 43*pole - 540*mountains - 1800*ramp(52,72,pole) + 234*rock + 95*knoll;
  const patch = .63*knoll+.46*soil+.24*tuft+.1*grain;
  const snow = Math.max(polar,glacier,ramp(snowLine-165,snowLine+220,h-147*patch));
  const stone = ramp(.18,.65,mountains)*ramp(1370,2270,h + 320*cliffs + 690*patch);
  const sand = Math.max(bare,1-ramp(60,250,shore))*(1-snow);
  const green = (1-sand)*(1-snow)*(1-stone);
  const wet = clamp(.84-.95*dry + .3*basin + .18*cliffs + .24*knoll + .13*soil + .32*(1-bank));
  const stand = noise(x,y,z,42,k+12);
  const cover = ramp(.1,.5,Math.abs(stand)+.25*soil-.17*tuft);
  const forest = green*clamp(wet*(.6+.87*cover))*(1-.91*flats)*ramp(65,55,pole)*ramp(snowLine-300,snowLine-900,h);
  const grass = green*(1-.46*forest);
  const light = clamp(.64+.13*hills+.2*knoll+.23*soil+.14*tuft+.08*grain);
  const value = (.52+.7*light)*(1-.53*forest);
  const dryGrass = ramp(-.38,.5,patch+.27*stand-.42*forest);
  out.r = mix(value*(green*(.18-.119*wet+.062*dryGrass)+sand*(.58+.072*dune)+.22*stone),.73+.18*light,snow);
  out.g = mix(value*(green*(.173+.031*wet-.037*dryGrass)+sand*(.33+.05*dune)+.19*stone),.8+.14*light,snow);
  out.b = mix(value*(green*(.033+.033*forest)+sand*.135+.18*stone),.87+.12*light,snow);
  out.rock = stone;
  out.ice = snow;
  out.sand = sand;
  out.forest = forest;
  out.grass = grass;
  return h;
}

export const EARTH = defineWorld({
  id:"earth", name:"Earth", radius, gravity:9.81, seed:13, relief:11000, sites,
  liquid:true, vegetation:true, earthMap,
  climate:{air:{like:"earth"}, preset:"earth", light:1.27, sunSize:.27, elevation:37, dust:.055,
    clouds:true, solarDaySeconds:86400, rotationSeconds:86164, minC:-4, maxC:32, pressureKPa:101.325,
    polarCooling:42, scaleHeight:8500, lapseRate:6.5, windMps:5.4},
},terrain);

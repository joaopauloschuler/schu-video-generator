// Frozen worlds. Landforms use body-fixed metres, including at the poles.
import {defineWorld, headingVector, onGlobe, tangentFrame} from "./planet-surface.js";
import {chord, clamp, craterField, hash, impact, mix, noise, ramp, seedKey} from "./planet-noise.js";

const {abs, cos, sin, min, max} = Math;
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];

// Synchronous moons share the heliocentric year of their parent. The sky
// renderer resolves solar radii down to .01 degrees. Exposure is artistic.
function climate(days, years, sunSize, minC, maxC, extra) {
  return {air:null, light:1.05, sunSize:max(.01,sunSize), elevation:21, minC, maxC, thermal:true,
    solarDaySeconds:86400/abs(1/days-1/(years*365.25)), rotationSeconds:days*86400, ...extra};
}

function tint(out, base, accent, weight) {
  out.r = mix(base[0],accent[0],weight);
  out.g = mix(base[1],accent[1],weight);
  out.b = mix(base[2],accent[2],weight);
}

function frozenWorld(spec, relief) {
  const {radius} = spec;
  return defineWorld(spec, (up,seed,out) => {
    const x = up[0]*radius, y = up[1]*radius, z = up[2]*radius, k = seedKey(seed);
    const plate = noise(x,y,z,radius*.32,k), hills = noise(x+27000*plate,y,z,96000,k+1);
    const folds = noise(x,y,z+5200*hills,18700,k+2), blocks = noise(x,y,z,3100,k+3);
    const banks = noise(x,y+320*blocks,z,570,k+4), slabs = noise(x,y,z,98,k+5);
    const crust = {x,y,z,k,radius,plate,hills,folds,blocks,banks,slabs,rough:1};
    const h = relief(up,crust,out);
    if (!crust.rough) return h;
    const rubble = noise(x+6*slabs,y,z,17,k+6), grit = noise(x,y,z,3.6,k+7);
    const grain = noise(x,y,z,.97,k+8);
    if (out) {
      out.rock = clamp(crust.rough*(.42+.22*banks+.25*rubble+.18*grain));
      const light = .98 + .12*blocks + .12*slabs + .14*rubble + .09*grit - .24*out.rock;
      out.r = clamp(out.r*light);
      out.g = clamp(out.g*light);
      out.b = clamp(out.b*light);
    }
    return h + crust.rough*(138*blocks + 26*banks + 4.7*slabs + .78*rubble + .15*grit + .036*grain);
  });
}

function impacts({x,y,z,k,radius}) {
  return craterField(x,y,z,183000,k+10,radius) + craterField(y,z,x,91000,k+11,radius)
    + craterField(z,x,y,37100,k+12,radius) + craterField(x,y,z,10200,k+13,radius)
    + craterField(y,z,x,1800,k+14,radius) + craterField(z,x,y,315,k+15,radius);
}

// Distances to both crests and the intervening fissure come from the same trace.
function doubleRidge(distance, width) {
  return width*(.17*ramp(.93,0,abs(distance/width-1)) - .064*ramp(.33,0,distance/width));
}

const minos = onGlobe(12,137), conamara = onGlobe(9.7,86.3), pwyll = onGlobe(-25.2,88.4);
const fractures = Array.from({length:17}, (_,i) => ({
  normal:headingVector(onGlobe(i*7-56,i*79),i*133), offset:210000*sin(i*3.7), sign:i%2 ? 1 : -1,
}));
const minosNormal = headingVector(minos,90);

function europa(up, crust, out) {
  const {radius,plate,hills,folds,blocks,banks,slabs} = crust;
  const chaos = ramp(193000,46000,chord(up,conamara,radius)+28000*folds);
  const d = chord(up,pwyll,radius)/17300;
  const warp = 26000*plate + 6700*hills + 1250*folds + 240*blocks;
  const drift = 19*banks + 3*slabs;
  let trace = abs(dot(up,minosNormal)*radius + warp*ramp(0,137000,chord(up,minos,radius)) + drift);
  for (const {normal,offset,sign} of fractures) {
    trace = min(trace,abs(dot(up,normal)*radius + sign*warp + offset + drift));
  }
  const seam = abs(blocks+.17*banks+.033*slabs);
  const stain = ramp(37000,2600,trace), fissure = ramp(31,4,trace);
  crust.rough = .38 + .74*chaos + .36*stain;
  if (out) {
    out.fissure = fissure;
    out.ice = 1;
    const rust = clamp(.13-.31*plate + .23*folds + .6*stain + .42*chaos);
    const fresh = max(ramp(.38,.07,abs(d-.76)),ramp(440,25,abs(trace-640)));
    tint(out,[.69,.81,.87],[.38,.112,.045],rust*(1-fresh));
    out.g += .08*fresh;
    out.b += .09*fresh;
    const shadow = max(.93*fissure,.55*ramp(.071,.009,seam));
    out.r *= 1-.96*shadow;
    out.g *= 1-.83*shadow;
    out.b *= 1-.61*shadow;
  }
  return 170*plate + 118*hills + 81*folds + 640*impact(d) + doubleRidge(trace,640)
    - 4*fissure + chaos*(192*blocks - 48*ramp(.11,.01,seam));
}

// Reference shell base at radius - iceThickness. The water column extends
// from that level to a synthetic rocky seafloor, independently of surface relief.
function oceanDepth(up,seed) {
  const [x,y,z] = up, k = seedKey(seed);
  const shelf = noise(x,y,z,.36,k+18), ridge = abs(noise(x,y,z,.058,k+19));
  return 102000 + 19000*shelf - 4700*ramp(.21,0,ridge) + 1200*noise(x,y,z,.009,k+20);
}

export const EUROPA = frozenWorld({
  id:"europa", name:"Europa", radius:1560800, gravity:1.315, seed:21, relief:3000,
  climate:climate(3.55118,11.86,.051,-223,-143), iceThickness:15000, oceanDepth,
  sites:[
    {id:"minos", name:"Minos Linea", icon:"rift", lat:11.9761, lon:137.00098, heading:322},
    {id:"conamara", name:"Conamara Chaos", icon:"ice", lat:9.6995, lon:86.3001, heading:302},
    {id:"pwyll", name:"Pwyll Rim", icon:"gale", lat:-25.2, lon:88.9297, heading:270},
    {id:"agenor", name:"Agenor Linea", icon:"rift", lat:-42.9999, lon:145.9995, heading:35},
    {id:"tara", name:"Tara Regio", icon:"hellas", lat:-10.0007, lon:74.9996, heading:14},
    {id:"north", name:"Polar Frost", icon:"ice", lat:72.0001, lon:38.0004, heading:205},
  ],
},europa);

const galileo = onGlobe(35,154), uruk = onGlobe(-3,160), osiris = onGlobe(-38,193);
const urukCross = headingVector(uruk,112);
function ganymede(up, crust, out) {
  const {radius,plate,hills,folds,blocks} = crust;
  const age = ramp(870000,520000,chord(up,galileo,radius)+133000*hills);
  const fresh = ramp(550000,149000,chord(up,uruk,radius));
  const cracked = max(fresh,(1-age)*ramp(-.34,.35,hills+.38*plate+.32*folds));
  const phase = dot(up,urukCross)*radius + 11000*hills + 3200*folds + 470*blocks;
  const grooves = abs(sin(phase/1380));
  const basin = chord(up,osiris,radius)/69000;
  const frost = max(ramp(.76,.98,abs(up[1])),ramp(2.3,.81,basin+.34*folds));
  if (out) {
    out.ice = clamp(.18+.62*cracked+.84*frost);
    tint(out,[.099,.071,.062],[.65,.77,.81],out.ice*(1-.39*cracked*grooves));
  }
  return 720*plate + 520*hills + 296*folds + (1-.8*cracked)*impacts(crust) + 1430*impact(basin)
    + cracked*(295*(1-grooves) + 86*sin(phase/280));
}

export const GANYMEDE = frozenWorld({
  id:"ganymede", name:"Ganymede", radius:2634100, gravity:1.428, seed:22, relief:14000,
  climate:climate(7.15455,11.86,.051,-203,-121),
  sites:[
    {id:"uruk", name:"Uruk Sulcus", icon:"rift", lat:-3, lon:160.0006, heading:307},
    {id:"galileo", name:"Galileo Regio", icon:"hellas", lat:35.0007, lon:153.9998, heading:37},
    {id:"osiris", name:"Osiris Ejecta", icon:"rays", lat:-37.9998, lon:-165.5398, heading:270},
    {id:"polar", name:"Polar Cap", icon:"ice", lat:77.0006, lon:45.0003, heading:7},
  ],
},ganymede);

const valhalla = onGlobe(15,56), asgard = onGlobe(30,-140);
function callisto(up, crust, out) {
  const {radius,plate,hills,folds,blocks} = crust;
  const d = min(chord(up,valhalla,radius),1.9*chord(up,asgard,radius));
  const core = ramp(490000,160000,d+44000*folds);
  const rings = ramp(1780000,490000,d)*(1-core);
  const crest = ramp(.54,.99,cos(d/14500+1.6*hills+.27*folds));
  const scars = impacts(crust) + craterField(crust.y,crust.x,crust.z,261000,crust.k+16,radius);
  if (out) {
    out.ice = clamp(.08+.33*plate+.54*core+.32*crest*rings+.24*blocks + abs(scars)/590);
    tint(out,[.077,.047,.032],[.69,.65,.6],out.ice);
  }
  return 785*plate + 620*hills + 250*folds + 920*rings*crest - 1280*core + (1-.69*core)*scars;
}

export const CALLISTO = frozenWorld({
  id:"callisto", name:"Callisto", radius:2410300, gravity:1.236, seed:23, relief:19000,
  climate:climate(16.689,11.86,.051,-193,-108),
  sites:[
    {id:"valhalla", name:"Valhalla Rings", icon:"gale", lat:15.02278, lon:71.82653, heading:264},
    {id:"asgard", name:"Asgard Basin", icon:"hellas", lat:30, lon:-139.9993, heading:88},
    {id:"lofn", name:"Lofn Highlands", icon:"olympus", lat:-56.5006, lon:-22.9996, heading:320},
    {id:"plains", name:"Crater Plains", icon:"gale", lat:1.9999, lon:155.0003, heading:83},
  ],
},callisto);

const kraken = onGlobe(68,50), ligeia = onGlobe(79,112), ontario = onGlobe(-72,177);
const punga = onGlobe(85,21), sinlap = onGlobe(11,344);
function titan(up, crust, out) {
  const {x,y,z,radius,plate,hills,folds,blocks,banks,slabs} = crust;
  const coast = min(chord(up,kraken,radius)-279000, chord(up,ligeia,radius)-170000,
    chord(up,punga,radius)-103000, chord(up,ontario,radius)-75000);
  const inlets = 63000*hills + 31000*folds + 5100*blocks + 780*banks + 87*slabs;
  const shore = coast + inlets;
  if (out) {
    out.depth = out.sand = out.rock = 0;
  }
  if (shore < 0) {
    crust.rough = 0;
    if (out) {
      const depth = 42*ramp(0,-1350,shore) + (254+98*hills+27*folds)*ramp(0,-197000,shore);
      out.depth = depth;
      tint(out,[.005,.012,.021],[.026,.113,.122],ramp(160,0,depth));
    }
    return 0;
  }
  // Dark longitudinal dune fields encircle the equator.
  const sand = ramp(.58,.18,abs(up[1]))*ramp(.77,.15,hills+.21*folds);
  const phase = y/319 + .00027*x + .00013*z + 2.5*blocks + .48*banks;
  const wave = sin(phase), ripple = sin(.082*y+.018*x+1.5*slabs);
  const dune = sand*(52*wave + 16*wave*wave + 2.7*ripple);
  const shoreSlope = ramp(0,250,shore);
  crust.rough = (1-.79*sand)*(.014*shoreSlope+.986*ramp(0,48000,shore));
  if (out) {
    out.sand = max(sand,1-shoreSlope);
    tint(out,[.69,.332,.11],[.124,.048,.018],clamp(.24+.54*sand+.24*folds-.22*wave*sand+.21*plate));
  }
  const crater = impact(chord(up,sinlap,radius)/50800);
  const interior = 804 + 309*plate + 191*hills + 121*folds + dune + 560*crater;
  return 4*shoreSlope + ramp(0,48000,shore)*max(180,interior);
}

export const TITAN = frozenWorld({
  id:"titan", name:"Titan", radius:2574700, gravity:1.352, seed:24, relief:2600,
  climate:climate(15.9454,29.46,.028,-182,-178,{air:{like:"titan",density:1.52}, light:1.63,
    dust:.78, pressureKPa:146.7, windMps:.66, scaleHeight:20500, lapseRate:1.35}),
  liquid:true, liquidName:"Methane",
  sites:[
    {id:"kraken", name:"Kraken Shore", icon:"sea", lat:61.97553, lon:50, heading:0},
    {id:"shangri", name:"Shangri-La Dunes", icon:"dunes", lat:-6.9691, lon:-165.0005, heading:339},
    {id:"ligeia", name:"Ligeia Mare", icon:"sea", lat:79, lon:112, heading:180},
    {id:"huygens", name:"Huygens Plain", icon:"hellas", lat:-10.5699, lon:167.6, heading:310},
    {id:"sinlap", name:"Sinlap Crater", icon:"gale", lat:10.9998, lon:-15.9998, heading:12},
    {id:"ontario", name:"Ontario Lacus", icon:"sea", lat:-72, lon:177, heading:35},
  ],
},titan);

const herschel = onGlobe(5.7,-2.1);
function enceladus(up, crust, out) {
  const {x,z,radius,plate,hills,folds,blocks,banks} = crust;
  const pole = ramp(-.88,-.98,up[1]);
  const stripes = pole*ramp(86000,49000,abs(z));
  const cross = x + 2200*sin(z/19800) + 1250*folds + 190*blocks;
  const fracture = min(abs(abs(cross)-17500),abs(abs(cross)-52500));
  const rift = ramp(1850,170,fracture)*stripes;
  const d = chord(up,herschel,radius)/25300;
  const grooves = ramp(.12,.01,abs(folds+.13*blocks+.028*banks));
  crust.rough = .53 + .54*pole;
  if (out) {
    out.ice = 1;
    out.fissure = rift;
    const blue = .69*stripes*ramp(5300,920,fracture) + .19*grooves + .22*max(0,plate);
    tint(out,[.83,.9,.97],[.019,.16,.29],clamp(blue+.58*rift));
  }
  return 230*plate + 318*hills + 156*folds - 168*grooves + stripes*doubleRidge(fracture,1840)
    - 270*rift + .34*(1-pole)*impacts(crust) + 2180*impact(d) + 1220*ramp(.24,0,d);
}

export const ENCELADUS = frozenWorld({
  id:"enceladus", name:"Enceladus", radius:252100, gravity:.113, seed:25, relief:8500,
  climate:climate(1.37022,29.46,.028,-240,-198),
  sites:[
    {id:"baghdad", name:"Baghdad Sulcus", icon:"rift", lat:-79.06604, lon:70.21305, heading:280},
    {id:"damascus", name:"Damascus Sulcus", icon:"rift", lat:-77.14737, lon:-16.56874, heading:147},
    {id:"herschel", name:"Herschel Crater", icon:"gale", lat:5.39071, lon:2.28702, heading:270},
    {id:"sarandib", name:"Sarandib Plain", icon:"ice", lat:4.72787, lon:61.98588, heading:340},
  ],
},enceladus);

// Warped Voronoi boundaries. The difference between the two closest distances
// vanishes along the polygon margins, even where three ice cells meet.
function cellEdge({x,y,z,k,blocks,banks}, spacing) {
  x = x/spacing + .067*blocks;
  y = y/spacing + .022*banks;
  z /= spacing;
  const i = Math.floor(x), j = Math.floor(y), l = Math.floor(z);
  let first = Infinity, second = Infinity;
  for (let a=i-1; a<=i+1; a++) for (let b=j-1; b<=j+1; b++) for (let c=l-1; c<=l+1; c++) {
    const h = hash(a*73856093+b*19349663+c*83492791+k);
    const dx = x-a-.28-(h&255)*.0017, dy = y-b-.28-(h>>>8&255)*.0017, dz = z-c-.28-(h>>>16&255)*.0017;
    const d = dx*dx + dy*dy + dz*dz;
    if (d < first) { second = first; first = d; }
    else if (d < second) second = d;
  }
  return Math.sqrt(second)-Math.sqrt(first);
}

const hili = tangentFrame(onGlobe(-57,35)), tuonela = onGlobe(34,345);
function triton(up, crust, out) {
  const {radius,plate,hills,folds,blocks} = crust;
  const cap = ramp(-.27,-.61,up[1]+.13*hills+.062*folds);
  const web = cap < 1 ? ramp(.15,.018,cellEdge(crust,29900))*(1-cap) : 0;
  const d = chord(up,tuonela,radius)/89200;
  const east = dot(up,hili.east)*radius, north = dot(up,hili.north)*radius;
  const fan = cap*ramp(152000,21000,east)*ramp(-5500,0,east)
    *ramp(7200+max(0,east)*.16,0,abs(north-.28*east+4200*folds));
  crust.rough = .61 + .72*web;
  if (out) {
    out.ice = clamp(.48+.52*cap-.33*fan);
    tint(out,[.198,.24,.287],[.91,.598,.53],clamp(.29+cap+.33*plate-.19*web));
    out.r *= 1-.9*fan;
    out.g *= 1-.91*fan;
    out.b *= 1-.8*fan;
  }
  return 398*plate + 330*hills + 213*folds + 246*web + 662*impact(d) - 67*fan;
}

export const TRITON = frozenWorld({
  id:"triton", name:"Triton", radius:1353400, gravity:.779, seed:26, relief:3500,
  climate:climate(-5.87685,164.8,.009,-238,-232,{air:{like:"thin",density:.19,height:.012},
    pressureKPa:.0014, scaleHeight:14200, windMps:4.1}),
  sites:[
    {id:"hili", name:"Hili Streak", icon:"rays", lat:-57, lon:35, heading:70},
    {id:"tuonela", name:"Tuonela Planitia", icon:"hellas", lat:34.0001, lon:-15.0002, heading:28},
    {id:"cantaloupe", name:"Cantaloupe Terrain", icon:"gale", lat:13.05325, lon:43.04331, heading:185},
    {id:"cap", name:"Rose Ice Cap", icon:"ice", lat:-70.9995, lon:125.9994, heading:0},
  ],
},triton);

const sputnik = tangentFrame(onGlobe(23,176)), tombaugh = onGlobe(25,-153);
function pluto(up, crust, out) {
  const {radius,plate,hills,folds,blocks,banks} = crust;
  const x = dot(up,sputnik.east)*radius, y = dot(up,sputnik.north)*radius;
  const edge = dot(up,sputnik.up) > .25 ? Math.hypot(x-.29*y,.69*y) + 55000*hills + 32000*folds
    + 7800*blocks + 760*banks : 1e6;
  const glacier = ramp(418000,361000,edge);
  const dome = glacier ? ramp(.014,.23,cellEdge(crust,33500)) : 0;
  const range = ramp(133000,23000,abs(edge-470000));
  const massif = range*(1210+2020*(1-abs(folds)) + 760*blocks);
  const frost = max(glacier,.73*ramp(465000,280000,chord(up,tombaugh,radius)+64000*hills));
  crust.rough = mix(.81+1.83*range,.19,glacier);
  if (out) {
    out.glacier = glacier;
    out.ice = clamp(frost + .38*range);
    const red = ramp(.56,.11,abs(up[1])+.24*plate+.13*hills);
    const snow = clamp(frost + .22*folds + .28*range + .39*(1-red) - .23*glacier*(1-dome));
    tint(out,[.163,.047,.022],[.88,.791,.663],snow);
    out.b += glacier*.16;
  }
  return mix(580*plate + 430*hills + 264*folds + massif + .54*impacts(crust),
    -1480 + 78*dome + 31*folds,glacier);
}

export const PLUTO = frozenWorld({
  id:"pluto", name:"Pluto", radius:1188300, gravity:.62, seed:27, relief:13000,
  climate:climate(-6.38723,247.94,.007,-242,-221,{air:{like:"thin",density:.38,height:.02,
    haze:[.003,.009,.028]}, pressureKPa:.001, scaleHeight:20000, windMps:1.3}),
  sites:[
    {id:"sputnik", name:"Sputnik Planitia", icon:"ice", lat:23.0001, lon:176, heading:113},
    {id:"tombaugh", name:"Tombaugh Regio", icon:"ice", lat:24.99845, lon:-152.98886, heading:211},
    {id:"norgay", name:"Norgay Montes", icon:"olympus", lat:-8.25342, lon:166.9528, heading:267},
    {id:"cthulhu", name:"Cthulhu Macula", icon:"hellas", lat:-5.0001, lon:102.0006, heading:315},
  ],
},pluto);

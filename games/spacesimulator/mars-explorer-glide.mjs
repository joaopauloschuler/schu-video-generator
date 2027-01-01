import { clamp, smoothstep } from 'vidgen/music-time';
import { advance, headingVector, onGlobe } from 'vidgen/planet-surface';
import { validGlide } from './universe-operations.mjs';
import { contraPerformance } from './yard-contra.mjs';
import { CRUSH, pressure } from './storm.mjs';
import { navigation, RATES, turn } from './mars-explorer-rover.mjs';

export const ENTRY_SECONDS = 15, RETURN_SECONDS = 9;
export const SAMPLE_BAR = 1.6, SAMPLE_WH = 4;
const massKg = 700;
const {sin, cos} = Math;

// Depth counts scale heights below one bar. Vertical travel uses a faster
// clock, as in Storm Chaser, so all four weather columns are within reach.
function weather(s) {
  const {world,depth,elapsed,up} = s;
  const phase = elapsed*.85 + world.seed + 25*up[1];
  const wave = sin(phase) + .54*sin(phase*2.71) + .32*sin(phase*5.43);
  const temperatureK = world.temperatureK*Math.exp(.27*depth)*(1+.035*wave);
  const bar = pressure(depth);
  const altitude = -world.scaleHeight*depth;
  const gravity = world.gravity / (1+altitude/world.radius)**2;
  const jet = world.windMS*(1+.15*sin(26*up[1])+.08*wave);
  return {altitude,gravity,temperatureK,bar, densityKgM3:1e5*bar/(3600*temperatureK),
    jet,windMS:jet*Math.hypot(up[0],up[2]),gust:wave*(.5+.55*clamp(depth))};
}

function trim(s,goal,seconds) {
  const {gravity} = s.air;
  s.contra = contraPerformance({...s.air, massKg, intakeKW:700, field:'hover', climbMS:s.climbMS-goal});
  const dt = seconds*s.world.scaleHeight/3900;
  s.climbMS += dt*(s.contra.liftN/massKg-gravity);
  s.depth -= s.climbMS*dt/s.world.scaleHeight;
}

// The research platform drifts with the zonal current. Rotate both tangent
// frames about the pole, preserving their separation even at the date line.
function drift(body,angle) {
  for (const key of ['up','forward']) {
    const [x,y,z] = body[key];
    body[key] = [x*cos(angle)+z*sin(angle), y, z*cos(angle)-x*sin(angle)];
  }
}

function glide(s,dt,{right = 0,forward = 0,sink = 0,yaw = 0}) {
  if (right || forward || sink || yaw) s.assist = false;
  s.air = weather(s);
  const {gust,jet} = s.air;
  const nav = navigation(s,s.platform);
  if (s.recovering && s.depth < .65) s.recovering = false;
  const vertical = s.assist ? clamp(s.depth*1500,-85,85) : -85*sink+gust*5;
  trim(s,s.recovering ? 85 : vertical,dt);
  if (s.depth >= CRUSH) s.recovering = true;

  const steer = s.assist ? clamp(nav.turn*3,-1,1) : right;
  turn(s,s.assist ? clamp(nav.turn,-dt,dt) : dt*(clamp(steer+yaw,-1,1)*.63+gust*.036));
  s.bank += (steer*.74+.09*gust-s.bank)*dt*3.2;
  // Trim the wing for a glide speed relative to the air. Only the vertical
  // integrator above consumes field lift. There is no propulsor on the sailplane.
  const cruise = clamp(52/Math.sqrt(s.air.densityKgM3),68,178);
  const target = s.assist ? Math.min(cruise,nav.range*.88)*Math.max(0,cos(nav.turn))
    : cruise*(1+forward*.54);
  s.speed += (target-s.speed)*dt*(s.assist ? 3.5 : 1.3);
  const rate = s.assist ? clamp(nav.range/2400,1,5000) : s.rate;
  const travel = s.speed*dt*rate;
  const radius = s.world.radius+s.air.altitude;
  Object.assign(s,advance(s.up,s.forward,travel,radius));
  s.travel += travel;
  const angle = jet*dt*rate/s.world.radius;
  drift(s,angle);
  s.windAngle += angle;
  drift(s.platform,angle);
  s.air = weather(s);
  if (s.air.bar >= SAMPLE_BAR && !s.recovering) {
    s.sampleWh = Math.min(SAMPLE_WH,s.sampleWh+s.contra.outputKW*dt/3.6);
  }
  const near = navigation(s,s.platform).range < 2;
  if (near && Math.abs(s.air.altitude) < 2 && s.speed < 4 && Math.abs(s.climbMS) < 1) {
    Object.assign(s,s.platform,{mode:'docked',speed:0,bank:0,depth:0,climbMS:0,assist:false});
    s.air = weather(s);
    trim(s,0,0);
  }
}

/** One atmospheric sortie. Up and forward are body-fixed unit vectors. */
export function giantFlight(world,storage,{arrival = false} = {}) {
  const s = {mode:'orbit', world, site:world.sites[0], progress:0};
  const key = 'schu.'+world.id+'-explorer.glide.v1';
  const fields = ['mode','progress','up','forward','platform','rate','elapsed','speed','windAngle',
    'climbMS','bank','travel','sampleWh','depth','exitDepth','recovering','assist'];
  const state = data => Object.fromEntries(fields.map(name => [name,data[name]]));
  let lastSave = 0;
  if (storage) {
    const saved = JSON.parse(storage().getItem(key));
    if (validGlide(saved)) {
      const {lat,lon} = saved.site;
      const site = world.sites.find(site => site.id === saved.site.id) ?? {id:'pin',name:'Custom entry',lat,lon};
      if (arrival) s.previousSite = site;
      else {
        const {up,forward} = saved.platform;
        Object.assign(s,state(saved),{site,platform:{up,forward}});
        s.air = weather(s);
        trim(s,0,0);
        lastSave = s.elapsed;
      }
    }
  }
  function checkpoint(completed = false) {
    if (!storage) return true;
    try {
      if (completed) storage().removeItem(key);
      else if (s.mode !== 'orbit') {
        storage().setItem(key,JSON.stringify({...state(s),site:s.site}));
        lastSave = s.elapsed;
      }
      return true;
    } catch { return false; }
  }
  function descend() {
    if (s.mode !== 'orbit') return;
    s.previousSite = null;
    const {lat,lon} = s.site;
    const up = onGlobe(lat,lon), forward = headingVector(up,lat > 0 ? 156 : 24);
    const platform = {up,forward};
    turn(platform,-.16);
    Object.assign(platform,advance(platform.up,platform.forward,1250,world.radius));
    Object.assign(s,{mode:'descent',up,forward,platform,rate:1,elapsed:0,progress:0,
      speed:108,windAngle:0,climbMS:0,bank:0,travel:0,sampleWh:0,depth:-3,recovering:false,assist:false});
    s.air = weather(s);
    checkpoint();
  }
  function dock() {
    if (s.mode === 'docked') {
      turn(s,Math.PI);
      if (s.sampleWh === SAMPLE_WH) s.sampleWh = 0;
      Object.assign(s,{mode:'glide',speed:36});
    } else if (s.mode === 'glide') {
      s.assist = !s.assist;
      s.rate = 1;
    }
  }
  function warp() {
    if (s.mode === 'glide' && !s.assist) s.rate = RATES[(RATES.indexOf(s.rate)+1)%RATES.length];
  }
  function launch() {
    if (s.mode === 'glide' || s.mode === 'docked') {
      Object.assign(s,{mode:'ascent',exitDepth:s.depth,assist:false,rate:1});
    }
  }
  function step(seconds,input = {}) {
    const before = s.mode;
    while (seconds > 1e-9 && s.mode !== 'orbit') {
      const dt = Math.min(1/30,seconds);
      seconds -= dt;
      s.elapsed += dt;
      if (s.mode === 'glide') glide(s,dt,input);
      else if (s.mode === 'docked') {
        const angle = s.air.jet*dt/world.radius;
        drift(s.platform,angle);
        s.windAngle += angle;
        Object.assign(s,s.platform);
        s.air = weather(s);
        trim(s,0,0);
      } else {
        const returning = s.mode === 'ascent';
        s.progress = clamp(s.progress+(returning ? -dt/RETURN_SECONDS : dt/ENTRY_SECONDS));
        const release = smoothstep(.38,1,s.progress);
        s.depth = -3*(1-release)+(returning ? s.exitDepth*release : 0);
        s.air = weather(s);
        if (!returning && s.progress > 1-1e-9) {
          Object.assign(s,{mode:'glide',progress:1,depth:0});
          trim(s,0,0);
        } else if (returning && s.progress < 1e-9) {
          Object.assign(s,{mode:'orbit',progress:0});
        }
      }
    }
    if (s.mode === 'orbit' && before !== 'orbit') checkpoint(true);
    else if (s.mode !== before || s.elapsed-lastSave >= 2) checkpoint();
  }
  return Object.assign(s,{descend,launch,dock,warp,step,checkpoint});
}

import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { LIMITS, coastProjection } from './flight.mjs';
import { missionTime } from './missions.mjs';
import { CAPTURE } from './yard-docking.mjs';
import { closeHint } from './yard-approach.mjs';
import { button, node } from './yard-ui.mjs';

const advice = {
  'Out of range':'Keep within 15 m of the approach axis and 60 m of Kestrel.',
  'Port lost':'Keep the trial port attached and intact.',
  'Missed gate':'Brake earlier. Centre the port in the lit ring before crossing.',
  'Missed port':'Brake short of Kestrel, line up, then close slowly.',
  'Uncrewed contact':'Board before reaching Kestrel.',
  'Excess drift':'Brake to cancel lateral drift before the last forward pulse.',
  'Hard contact':'Brake earlier. Close at '+LIMITS.closing+' m/s or less.',
  'Misaligned port':'Keep the collar within '+CAPTURE.angleDeg+'° of the starting attitude.',
};

function correction({flight,info}) {
  const {x,y} = info.target;
  const delta = new Vector3(-x,-y,0).applyQuaternion(new Quaternion(...flight.quaternion).invert());
  const directions = delta.toArray().map((value,i) => {
    const direction = (value<0 ? ['Left','Down','Fwd'] : ['Right','Up','Back'])[i];
    return Math.abs(value)>.06 ? direction+' '+Math.abs(value).toFixed(1) : '';
  }).filter(Boolean);
  return directions.join(' · ')+' m';
}

function hint(course,auto,paused,translate) {
  const {flight,info,port} = course;
  if (flight.result) return advice[flight.result] ?? 'Kestrel capture complete in '+missionTime(flight).toFixed(2)+' s.';
  if (flight.eva) return 'Board to steer. The ship is coasting.';
  if (!info.accel) return 'RCS unavailable. Check fuel, controls and damage.';
  if (auto) return 'Auto-fly uses RCS fuel. Move or turn to take control.';
  if (paused) return translate ? 'Resume to use thrusters, or choose Auto-fly.' :
    'Resume and select Translate (Z) for thrusters, or choose Auto-fly.';
  if (info.angle>CAPTURE.angleDeg) return 'Restore the starting attitude or use Auto-fly to realign.';
  const {gate,offset,radius,drift,closing,target,stopping} = info;
  const miss = coastProjection(target).offset>radius;
  if (closing>0 && target.range<=stopping+.5*closing && (miss || !gate && closing>LIMITS.closing)) {
    return 'Brake now · Cut speed before contact.';
  }
  if (offset>radius*.8 && miss) return 'To centre · '+correction(course);
  if (!gate && drift>LIMITS.drift) return 'Brake to cancel sideways drift.';
  if (closing<.08) return closeHint(port,translate)+' Release to coast.';
  if (miss) return 'Brake to stop drifting past the target.';
  return !gate && closing>LIMITS.closing ? 'On axis · Brake below '+LIMITS.closing+' m/s.' : 'On course · Coast through.';
}

function gauge(label,unit) {
  const box = node('div'), value = node('b');
  box.append(node('small',label),value);
  return {
    box,
    set(n,limit) {
      value.textContent = Number.isFinite(n) ? n.toFixed(2)+' '+unit : '—';
      value.className = limit===undefined ? '' : n<=limit ? 'ready' : 'warn';
    },
  };
}

/** Keep the port instruments independent of the inertial speed and attitude readouts. */
export function coursePanel(s,course,back) {
  const {flight,route} = course;
  const heading = node('strong'), guide = node('p'), limits = node('p');
  heading.id = 'courseTarget';
  guide.id = 'courseHint';
  const grid = node('div','','course-meters');
  const offset = gauge('Offset','m'), drift = gauge('Drift','m/s'), angle = gauge('Angle','°');
  const stop = gauge('Stop distance','m'), fuel = gauge('RCS left','kg'), coast = gauge('Coast miss','m');
  grid.append(...[offset,drift,angle,stop,fuel,coast].map(field => field.box));
  let auto = false;
  const assist = button('Auto-fly',() => {
    auto = !auto;
    s.cut();
    s.pause(false);
    update();
  });
  assist.id = 'courseAuto';
  assist.className = 'primary';
  const menu = button('Missions',back);
  menu.id = 'courseBack';
  s.panel.classList.add('course-panel');
  s.panel.append(heading,grid,assist,menu,guide,limits);

  function update() {
    const {target,gate,closing,radius} = course.info;
    const label = gate ? 'Gate '+(route.gateIndex+1) : 'Port 03';
    s.approach = {label,range:target.range,closing};
    heading.textContent = flight.result || (gate ? label+' of '+route.gates.length : 'Kestrel · '+label);
    const info = course.info;
    offset.set(info.offset,radius);
    drift.set(info.drift,gate ? undefined : LIMITS.drift);
    angle.set(info.angle,CAPTURE.angleDeg);
    stop.set(info.stopping,target.range);
    fuel.set(info.mono);
    coast.set(coastProjection(target).offset,radius);
    assist.disabled = !!flight.eva || !info.accel;
    if (assist.disabled || flight.result) auto = false;
    assist.hidden = !!flight.result;
    const text = auto ? 'Manual' : 'Auto-fly';
    assist.title = assist.textContent = text;
    assist.setAttribute('aria-label',text);
    menu.classList.toggle('primary',!!flight.result);
    guide.textContent = hint(course,auto,s.paused,s.controls.translate);
    guide.className = flight.result && flight.result!=='Docked' ? 'error' : 'ready';
    limits.textContent = gate ? 'Pass the port centre through the lit ring · Radius '+radius+' m.' :
      'Offset ≤ '+LIMITS.offset+' m · Angle ≤ '+CAPTURE.angleDeg+'° · Closing ≤ '+LIMITS.closing+' m/s · Drift ≤ '+LIMITS.drift+' m/s';
  }

  function step(input) {
    if (auto && (input.throttle || input.brake || input.forward || input.up || input.right ||
        input.pitch || input.yaw || input.roll || flight.eva)) {
      auto = false;
      s.notice('Manual control');
    }
    s.input = course.step(input,auto);
  }
  update();
  return {update,step};
}

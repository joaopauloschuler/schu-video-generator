import { RINGS, ZONE } from './yard-soaring.mjs';
import { button, el, node } from './yard-ui.mjs';

const advice = {
  'Hover missed':'Let Hover settle before choosing Glide.',
  'Climbed too high':'Choose Hover as you reach 65 m.',
  'Power restored':'Keep the field off from Glide to touchdown.',
  'Wings required':'Use the wings alone, without a chute.',
  'Landed short':'Climb to 65 m before choosing Hover.',
  'Beyond landing zone':'Choose Hover a little earlier.',
  'Off the runway':'Keep the nose on the centre line.',
  'Crashed':'Leave Assist on and the controls centred.',
};

function guidance(run,assist) {
  const {flight:f,ready,released,gate,gateIndex,distance} = run;
  const height = f.position[1];
  if (released===null) {
    if (ready) return ['Steady hover','Glide (X) · Switch the field off'];
    if (run.lowHover) return ['Low hover','Tap Rise (R) to climb to '+run.target+' m'];
    if (f.field==='hover') {
      return ['Hover · Settling','Wait for the climb rate to fall below 0.4 m/s'];
    }
    if (!f.field) return ['Runway 36','Tap Rise (R) to take off'];
    if (height>=(run.target===65 ? 59 : run.target)) return ['Target · '+run.target+' m','Tap Hover (G) now'];
    if (f.field<run.rise) return ['Target · '+run.target+' m','Tap Rise (R) to climb higher'];
    return ['Climbing','At '+run.target+' m tap Hover (G)'];
  }
  const target = gate ? 'Gate '+(gateIndex+1)+' · '+Math.ceil(gate.distance-distance)+' m' :
    distance<ZONE.start ? 'Zone · '+Math.ceil(ZONE.start-distance)+' m' : 'Touchdown zone';
  if (!assist) return [target,'Enable Assist for glide trim'];
  if (-f.velocity[2]<22) return [target,'Let the nose dip to build airspeed'];
  if (gate) return [target,'Field off · Glide straight through the lit ring'];
  return [target,'Keep wings level · Land between the amber lines'];
}

export function soaringPanel(s,run,back) {
  s.controls.assist = true;
  const {flight} = run;
  const heading = node('strong'), guide = node('p'), path = node('div','','soar-path');
  heading.id = 'courseTarget';
  const steps = ['Rise','Hover','Glide','Land'].map(text => node('small',text));
  path.append(...steps);
  let auto = false;
  const pilot = button('Auto-fly',() => {
    auto = !auto;
    if (auto) s.controls.assist = true;
    s.pause(false);
    update();
  });
  pilot.id = 'soarAuto';
  pilot.className = 'primary';
  const menu = button('Missions',back);
  menu.id = 'soarBack';
  s.panel.classList.add('course-panel');
  s.panel.append(heading,path,pilot,menu,guide);

  // Keyboard shortcuts dispatch the same clicks and slider events as the touch controls.
  const events = new AbortController();
  function manual() {
    if (!auto) return;
    auto = false;
    update();
  }
  for (const id of ['flightRise','flightHover','flightGlide','flightAssist','flightField']) {
    el(id).addEventListener(id==='flightField' ? 'input' : 'click',manual,{signal:events.signal});
  }

  function update() {
    const {result} = flight;
    const done = result==='Landed';
    const stage = done ? 4 : !run.gate ? 3 : run.released!==null ? 2 : flight.field==='hover' ? 1 : 0;
    steps.forEach((step,i) => step.className = i<stage ? 'ready' : i===stage ? 'warn' : '');
    const [target,hint] = guidance(run,s.controls.assist);
    s.sailplaneHint = (auto ? 'Auto-fly · ' : '')+hint;
    heading.textContent = done ? 'Silent Flight complete' : result ? 'Try again' : target;
    guide.className = result ? done ? 'ready' : 'error' : '';
    const elapsed = (flight.elapsed-run.released).toFixed(1);
    guide.textContent = done ? Math.round(run.distance)+' m · '+elapsed+' s unpowered' :
      result ? 'Retry · '+(advice[result] ?? 'Hover near 65 m and aim for the lit ring.') :
      auto ? 'Move a control to take over.' :
      run.released===null ? 'Two rings, then land in the amber zone.' :
      run.gateIndex+' / '+RINGS.length+' gates · '+elapsed+' s unpowered';
    pilot.hidden = !!result;
    pilot.title = pilot.textContent = auto ? 'Manual' : 'Auto-fly';
    pilot.setAttribute('aria-label',pilot.title);
    menu.classList.toggle('primary',!!result);
  }

  function step(input) {
    if (input.pitch || input.yaw || input.roll || input.up || input.right || input.forward || input.brake) manual();
    s.input = run.step(input,auto);
  }
  update();
  return {update,step,dispose:() => events.abort()};
}

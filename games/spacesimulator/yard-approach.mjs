import { CAPTURE } from './yard-fleet.mjs';
import { forward } from './yard-blueprint.mjs';
import { button, node } from './yard-ui.mjs';

const axes = ['Right','Up','Back','Left','Down','Fwd'];
export function portDirection(port) {
  const vector = forward(port);
  const axis = vector.findIndex(v => v!==0);
  return axes[axis+(vector[axis]<0 ? 3 : 0)];
}

export function closeHint(port,translate) {
  const direction = portDirection(port);
  if (!translate && direction!=='Up' && direction!=='Down') return 'Select Translate (Z), then tap '+direction+'.';
  return 'Tap '+direction+' to close.';
}

function gauge(label,units,limit) {
  const box = node('div'), value = node('b');
  box.append(node('small',label),value);
  if (limit) box.title = 'Capture limit · '+limit+units;
  return {
    box,
    write(n) {
      value.textContent = (Math.abs(n)>99 ? Math.round(n) : n.toFixed(2))+units;
      value.className = limit && n<=limit ? 'ready' : limit && label!=='Gap' ? 'warn' : '';
    },
  };
}

/** Keep port readings distinct from the deck's inertial speed and range. */
export function approachPanel(session,ship,host,convoy,manage,cancel) {
  const { panel } = session;
  const port = ship.flight.blueprint.parts.find(p => p.id===ship.target.portId);
  const target = node('strong',host.name);
  const meters = node('div','','port-meters');
  const fields = {
    rangeM:gauge('Gap',' m',CAPTURE.rangeM),
    closingMps:gauge('Closing',' m/s'),
    speedMps:gauge('Relative',' m/s',CAPTURE.speedMps),
    offsetM:gauge('Offset',' m',CAPTURE.offsetM),
    angleDeg:gauge('Angle','°',CAPTURE.angleDeg),
  };
  meters.append(...Object.values(fields).map(field => field.box));
  const auto = button('Auto-dock',() => {
    convoy.assist(!convoy.assisted);
    session.cut();
    session.pause(false);
  },'focus');
  auto.id = 'autoDock';
  auto.className = 'primary';
  const hint = node('p');
  const route = node('small',port.id+' → '+ship.target.targetPortId);
  const nav = node('div','','port-actions');
  const end = button('End approach',cancel);
  end.id = 'endApproach';
  nav.append(end,manage);
  const title = node('div','','port-title');
  title.append(target,route);
  panel.classList.add('approaching');
  panel.append(title,meters,auto,hint,nav);
  const constraints = 'Capture within '+CAPTURE.rangeM+' m at ≤ '+CAPTURE.speedMps+
    ' m/s, offset ≤ '+CAPTURE.offsetM+' m and angle ≤ '+CAPTURE.angleDeg+'°.';
  return info => {
    for (const [key,field] of Object.entries(fields)) field.write(info[key]);
    const issue = !info.working ? 'Damaged port · repair before docking.' :
      ship.flight.eva || host.flight.eva ? 'Board both ships to dock.' :
      !info.assisted ? 'Auto-dock needs RCS fuel and working controls.' : '';
    if (issue) convoy.assist(false);
    auto.disabled = !!issue;
    const text = convoy.assisted ? 'Stop auto-dock' : 'Auto-dock';
    if (auto.title!==text) {
      auto.title = text;
      auto.setAttribute('aria-label',text);
      auto.lastChild.textContent = text;
    }
    const manual = closeHint(port,session.controls.translate)+' Brake early. '+constraints;
    hint.textContent = issue || (convoy.assisted ? 'RCS guiding · '+constraints : manual);
    hint.className = issue ? 'warn' : '';
  };
}

import { canCoast, STEP, stepFlight } from './yard-flight.mjs';
import { ATMOSPHERE } from './yard-earth.mjs';
import { fieldLift } from './yard-contra.mjs';
import { flightPath } from './yard-trajectory.mjs';
import { drawFlightPath } from './yard-path-map.mjs';
import { isRoundTripDesign } from './yard-roundtrip.mjs';
import { roundTripPanel } from './yard-roundtrip-panel.mjs';
import { button, el, node, number } from './yard-ui.mjs';

const height = n => n===undefined ? '—' : n<0 ? 'Below ground' :
  Math.abs(n)<1000 ? number(n)+' m' : number(n/1000,1)+' km';

function status(f,path) {
  if (f.result || f.grounded) return f.result || 'On the ground';
  if (path.inAir) return 'In atmosphere';
  if (path.entry) return 'Atmospheric entry';
  if (path.preset) return 'Test gravity · 10 min';
  if (path.parabolic) return 'Parabolic escape';
  if (path.escape) return 'Escape trajectory';
  if (!path.tangentMS) return 'Stationary';
  return Math.abs(path.apoapsisM-path.periapsisM)<1 ? 'Circular orbit' : 'Elliptical orbit';
}

/** Flight-deck hooks for the three free Earth tests. */
export function earthTrial(autoStart=false) {
  let warp, map, title, half, data, note, halfLevel, guide;
  function start(s) {
    const panel = node('div','','path-panel');
    const row = node('div','','row');
    title = node('strong');
    title.id = 'pathStatus';
    row.append(title,button('',() => s.showContext(false),'close','Close flight path'));
    map = node('canvas');
    map.id = 'flightPath';
    map.setAttribute('role','img');
    map.setAttribute('aria-label','Projected coast around Earth. White dot marks the ship. Blue ring marks 100 km.');
    const time = node('label','Coast speed','row');
    warp = node('select');
    warp.id = 'coastWarp';
    for (const rate of [1,10,60,120,600]) warp.add(new Option(rate+'×',rate));
    warp.onchange = () => warp.blur();
    time.append(warp);
    data = node('dl');
    note = node('small');
    half = button('Offset 50% of weight',() => {
      s.controls.onManual?.();
      s.flight.field=halfLevel;
    });
    half.id = 'halfWeight';
    half.hidden = true;
    panel.append(row,map,time,data,half,note);
    if (s.flight.site==='runway' && isRoundTripDesign(s.flight.blueprint)) {
      guide = roundTripPanel(s);
      if (autoStart) s.startRoundTrip();
    } else s.showContext(s.flight.site==='orbit' && matchMedia('(min-width: 941px) and (min-height: 571px)').matches);
    s.panel.append(panel);
  }
  function step({flight:f,trip},input) {
    if (trip?.active) return guide.step();
    if (!canCoast(f,input)) warp.value='1';
    const duration = STEP*Number(warp.value);
    // Only coast steps may be long. Recheck at least once a second for
    // entry, depleted reserves, damage and loss of attitude control.
    for (let left=duration;left>0;left-=1) {
      const dt = Math.min(left,1);
      if (dt>STEP && f.velocity[1]<0 && f.position[1]+f.velocity[1]*dt-5*dt*dt<ATMOSPHERE) {
        warp.value='1';
        stepFlight(f,input);
        break;
      }
      stepFlight(f,input,dt);
      if (!canCoast(f,input)) {
        warp.value='1';
        break;
      }
    }
  }
  function metrics(s,report) {
    if (!warp) return;
    const f = s.flight;
    guide?.metrics(report);
    warp.disabled = !!s.trip?.active || !canCoast(f,s.input);
    if (warp.disabled) warp.value='1';
    const toggle = el('flightContextToggle');
    const label = 'Flight path'+(warp.value==='1' ? '' : ' · '+warp.value+'×');
    if (toggle.textContent!==label) toggle.textContent=label;
    const full = el('flightMap');
    if (s.panel.hidden && full.hidden) return;
    const path = flightPath(f,report);
    map.hidden = !full.hidden;
    drawFlightPath(full.hidden ? map : full,path);
    if (s.trip?.active || s.trip?.phase==='landed') return;
    if (s.panel.hidden) return;
    title.textContent = status(f,path);
    title.className = path.entry || path.inAir ? 'warn' : 'ready';
    const rows = [
      ['Apoapsis',path.escape ? 'Escape' : height(path.apoapsisM)],
      ['Periapsis',height(path.periapsisM)],
      ['Tangent speed',number(path.tangentMS,1)+' m/s'],
      ['Circular · field off',number(path.circularMS,1)+' m/s'],
    ];
    if (path.periodS && !path.entry && !path.inAir) rows.push(['Period',number(path.periodS/60,1)+' min']);
    if (path.entry) rows.push(['Entry', '100 km']);
    data.replaceChildren(...rows.flatMap(([k,v]) => [node('dt',k),node('dd',v)]));
    const {contra,massKg,gravity} = report;
    half.hidden = !contra || !!f.eva || f.environment==='air';
    if (!half.hidden) {
      halfLevel = .5/fieldLift(contra.targetKW,massKg,gravity).relief;
      half.disabled = s.locked || !(halfLevel<=1 && contra.availableKW>=contra.targetKW*halfLevel);
      half.title = half.disabled ? 'Requires more heat and nonzero gravity' : 'Set Field for half weight at this mass';
    }
    note.textContent = 'White dot · ship. Blue ring · 100 km. Coast assumes no thrust or drag and constant weight relief.'+
      (warp.disabled ? ' Cut thrust and stop turning in space to speed up.' : ' Steering or thrust returns to 1×.');
  }
  return { context:'Flight path', start, step, metrics };
}

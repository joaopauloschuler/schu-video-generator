const paths = {
  pen:'M4 20l5-1L21 7l-4-4L5 15zM14 6l4 4',
  orbit:'M18 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0ZM6 12Q0 18 2 20C6 23 25 7 22 4Q21 2 15 6',
  runway:'M3 21 8 3h8l5 18M12 4v2m0 4v3m0 4v4',
  up:'M4 16v4h16v-4M12 16V3m-6 6 6-6 6 6',
  down:'M4 16v4h16v-4M12 3v13m-6-6 6 6 6-6',
  close:'M5 5l14 14M5 19 19 5',
  plus:'M5 12h14m-7-7v14',
  minus:'M5 12h14',
  folder:'M2 19V5h7l3 3h10v11zM2 11h20',
  save:'M4 3h13l4 4v14H3V3zM7 3v6h9V3M7 21v-7h10v7',
  box:'M12 2 2 7.5v9L12 22l10-5.5v-9ZM2 7.5l10 5.4 10-5.4M12 13v9M7 5l10 5.5',
  pulse:'M2 12h5l3-8 4 16 3-8h5',
  tools:'M20 4l-4 4-2-2 4-4a6 6 0 0 0-8 7L3 16a3 3 0 0 0 5 5l7-8a6 6 0 0 0 5-9Z',
  undo:'M3 10h12a6 6 0 0 1 0 12h-4M8 5l-5 5 5 5',
  redo:'M21 10H9a6 6 0 0 0 0 12h4M16 5l5 5-5 5',
  turn:'M20 10a8 8 0 1 0-1 7m1-13v6h-6',
  focus:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 0v7m0 10v7M0 12h7m10 0h7',
  frame:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  eye:'M2 12Q12-4 22 12 12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  trash:'M3 6h18m-15 0 1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7',
  move:'M2 12h20m-4-4 4 4-4 4M6 8l-4 4 4 4M12 2v20m-4-4 4 4 4-4M8 6l4-4 4 4',
  mirror:'M12 2v20M8 5v14H2zM16 5v14h6z',
  balance:'M12 21a9 9 0 1 0 0-18 9 9 0 1 0 0 18Zm0 0V3m-9 9h18M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3l-1 2m0 3v.2',
  copy:'M8 8h13v13H8zM3 16V3h13',
  camera:'M2 6h13v12H2zM15 10l7-4v12l-7-4',
};

export const el = id => document.getElementById(id);
export const number = (n, digits = 0) => n.toLocaleString('en-US',{ maximumFractionDigits:digits });
export const antigravityHint = 'Antigravity lift directly opposes local gravity and scales with it.';

/** Preserve small nonzero instrument readings without adding decimals to normal values. */
export function reading(n,digits=0) {
  return n && Math.abs(n)<10**-digits ? String(Number(n.toPrecision(3))) : number(n,digits);
}

export function force(n) {
  if (n>0 && n<1) return reading(n*1000,2)+' mN';
  return n>=1000 ? number(n/1000,2)+' kN' : number(n,2)+' N';
}

export const kW = (n,digits=1) => reading(n,digits)+' kW';
export const heatPower = kw => kw>=1000 ? reading(kw/1000,2)+' MW' : kW(kw,2);

/** Ignore subtraction noise from earlier draws, but keep even tiny untouched gas flows. */
export function exhaustReadingKW({contra,recovery}) {
  const {engineGasKW,engineExhaustKW} = recovery;
  const roundoff = 4 * Number.EPSILON * contra.externalDrawKW;
  return engineExhaustKW<engineGasKW && engineExhaustKW<=roundoff ? 0 : engineExhaustKW;
}

export const torque = n => reading(n/1000,2)+' kN·m';
export const momentum = n => reading(Math.abs(n)<1e-6 ? 0 : n/1000,2)+' kN·m·s';

export function torqueLegend({ grossThrustN, torqueNm, turnAxis }) {
  if (!turnAxis) return 'Torque 0 N·m · '+(grossThrustN ? 'Balanced' : 'No main thrust');
  const components = turnAxis.map(Math.abs);
  const axis = components.indexOf(Math.max(...components));
  const positive = turnAxis[axis] > 0;
  // In the cockpit +X is right, +Y is up and the nose points along −Z.
  const action = positive ? ['Nose up','Yaw left','Bank left'] : ['Nose down','Yaw right','Bank right'];
  const magnitude = Math.hypot(...torqueNm);
  const amount = magnitude >= 1000 ? torque(magnitude) : force(magnitude)+'·m';
  return 'Torque '+amount+' · '+action[axis]+' ('+(positive ? '+' : '−')+'XYZ'[axis]+')';
}

export function node(tag, text = '', className = '') {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = className;
  return item;
}

/** Save a local file without keeping an object URL after the download starts. */
export function download(blob,name,extension) {
  const link = node('a');
  const url = URL.createObjectURL(blob);
  link.href = url;
  link.download = (name.replace(/[^a-z0-9_-]+/gi,'-') || 'shipyard')+'.'+extension;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url),30000);
}

export function icon(key) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  const path = document.createElementNS(svg.namespaceURI,'path');
  svg.setAttribute('aria-hidden','true');
  svg.setAttribute('viewBox','0 0 24 24');
  path.setAttribute('d',paths[key]);
  svg.append(path);
  return svg;
}

export function label(button, text) {
  button.replaceChildren(icon(button.dataset.icon), text);
}

export function button(text, action, glyph, title = text) {
  const item = node('button',text);
  if (glyph) item.prepend(icon(glyph));
  item.title = title;
  item.setAttribute('aria-label',title);
  item.onclick = action;
  return item;
}

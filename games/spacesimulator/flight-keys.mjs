/** Physical controls shared by the flight decks. Keep the original code as the release source. */
export const flightKeys = Object.freeze({
  noseDown:'KeyW', noseUp:'KeyS', bankLeft:'KeyA', bankRight:'KeyD', yawLeft:'KeyQ', yawRight:'KeyE',
  up:'KeyR', down:'KeyF', increase:'Equal', decrease:'Minus', cut:'KeyX', brake:'KeyB',
  translate:'KeyZ', home:'Home',
});
const k = flightKeys;

export function flightCode(code) {
  return code==='NumpadAdd' ? k.increase : code==='NumpadSubtract' ? k.decrease : code;
}

export function keyLabel(code) {
  return code===k.increase ? '+' : code===k.decrease ? '−' : code.replace(/^Key/,'');
}

export const steering = [
  [k.yawLeft,'Yaw L'], [k.noseDown,'Nose ↓','Fwd'], [k.yawRight,'Yaw R'],
  [k.bankLeft,'Bank L','Left'], [k.noseUp,'Nose ↑','Back'], [k.bankRight,'Bank R','Right'],
];
export const movement = [
  [k.bankLeft,'Left'], [k.noseDown,'Fwd'], [k.up,'Up'],
  [k.bankRight,'Right'], [k.noseUp,'Back'], [k.down,'Down'],
];
const holds = new Set([...steering.map(([code]) => code), k.up,k.down,k.increase,k.decrease,k.brake]);
export const flightHold = code => holds.has(code);
export const cameraArrow = code => /^Arrow(Left|Right|Up|Down)$/.test(code);

export function cameraAxes(held) {
  return {lookRight:held('ArrowRight')-held('ArrowLeft'),lookUp:held('ArrowUp')-held('ArrowDown')};
}

/** Signed stick inputs. Positive pitch raises the nose, positive roll and yaw turn right. */
export function flightAxes(held,translate=false) {
  const lateral = held(k.bankRight)-held(k.bankLeft);
  return {
    pitch:translate ? 0 : held(k.noseUp)-held(k.noseDown), roll:translate ? 0 : lateral,
    yaw:held(k.yawRight)-held(k.yawLeft), up:held(k.up)-held(k.down),
    forward:translate ? held(k.noseDown)-held(k.noseUp) : 0, right:translate ? lateral : 0,
    thrust:held(k.increase)-held(k.decrease), brake:held(k.brake),
  };
}

/** The engine throttle traverses its full range in four seconds. */
export function throttleStep(value,{thrust,brake},dt) {
  return brake ? 0 : Math.max(0,Math.min(1,value+thrust*dt*.25));
}

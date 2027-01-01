import { keyLabel } from './flight-keys.mjs';
import { missionKey } from './mission-keys.mjs';

const byId = id => document.getElementById(id);
const rates = [1, 2, 4, 0.5];

function timestamp(seconds) {
  const ticks = Math.round(seconds * 100);
  const two = n => String(n).padStart(2, '0');
  return Math.floor(ticks / 6000) + ':' + two(Math.floor(ticks / 100) % 60) + '.' + two(ticks % 100);
}

/** Operate the recorder without dispatching flight controls or advancing physics. */
export function recorderControls(main, render, back, takeOver) {
  const player = byId('recorder');
  const play = byId('playback');
  const rate = byId('rate');
  const timeline = byId('timeline');
  const chapters = byId('chapters');
  const practice = byId('takeover');
  const exit = byId('backToDebrief');
  let review, speed;

  function setRate(value) {
    speed = value;
    rate.textContent = speed + '×';
    rate.setAttribute('aria-label', 'Playback speed ' + rate.textContent);
  }

  function update() {
    const { frame, index, playing } = review;
    const time = timestamp(frame.flight.elapsed);
    const keys = frame.commands.map(code => frame.physical ? keyLabel(code) : missionKey(frame.commandStage, code));
    if (frame.action === 'Throttle') keys.push(Math.round(frame.pilot.throttle * 100) + '%');
    if (frame.action === 'Assist') keys.push(frame.pilot.assist ? 'Assist on' : 'Assist off');
    byId('recordedKeys').textContent = keys.join(' ') || 'No input';
    byId('elapsed').textContent = time;
    timeline.value = index;
    timeline.setAttribute('aria-valuetext', time + (frame.label ? ' · ' + frame.label : ''));
    play.classList.toggle('playing', playing);
    play.querySelector('span').textContent = playing ? 'Pause' : 'Play';
    practice.disabled = Boolean(frame.flight.result);
    practice.querySelector('small').textContent = practice.disabled ? 'Seek back' : 'Practice';
    render();
  }

  function show(visible) {
    main.classList.toggle('reviewing', visible);
    exit.hidden = player.hidden = byId('recorderHeader').hidden = !visible;
  }

  function open(recording) {
    review = recording;
    setRate(1);
    timeline.max = review.last;
    byId('duration').textContent = timestamp(review.duration);
    chapters.length = 1;
    const marks = byId('marks');
    marks.replaceChildren();
    for (const { index, label, elapsed } of review.chapters) {
      chapters.add(new Option(timestamp(elapsed) + ' · ' + label, index));
      if (index && index !== review.last) {
        const tick = document.createElement('span');
        tick.style.left = 100 * index / review.last + '%';
        marks.append(tick);
      }
    }
    show(true);
    update();
    play.focus();
  }

  function close() {
    review = null;
    show(false);
    chapters.length = 1;
    byId('marks').replaceChildren();
  }

  function seek(index) {
    if (!review) return;
    review.seek(index);
    update();
  }

  function advance(now) {
    if (review?.advance(now, speed)) update();
  }

  play.onclick = () => {
    review.toggle(performance.now());
    update();
  };
  rate.onclick = () => setRate(rates[(rates.indexOf(speed) + 1) % rates.length]);
  timeline.oninput = () => seek(timeline.valueAsNumber);
  chapters.onchange = () => {
    seek(Number(chapters.value));
    chapters.selectedIndex = 0;
  };
  practice.onclick = () => {
    const { index } = review;
    close();
    takeOver(index);
  };
  exit.onclick = () => {
    close();
    back();
  };
  window.addEventListener('blur', () => {
    if (review?.playing) seek(review.index);
  });

  function keydown(event) {
    const { code, target } = event;
    if (code === 'Escape') exit.click();
    else if (code === 'KeyP' || (code === 'Space' && !target.matches('button, select'))) {
      if (!event.repeat) play.click();
    } else if (target !== chapters && (code === 'ArrowLeft' || code === 'ArrowRight')) {
      seek(review.index + (code === 'ArrowLeft' ? -1 : 1));
    } else return;
    event.preventDefault();
  }

  return { open, close, advance, keydown, get frame() { return review?.frame; } };
}

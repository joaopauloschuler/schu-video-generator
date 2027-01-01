const byId = id => document.getElementById(id);
const digits = n => String(n).padStart(2,'0');

/** Keep solar time separate from rover time warp. Sample the pinned or occupied site. */
export function environmentPanel(world, flight, refresh, faceSun) {
  const button = byId('environment'), panel = byId('conditions');
  const {clock} = flight, {thermal, solarDaySeconds = 86400, rotationSeconds} = world.climate;
  const cycle = byId('cycle'), hour = byId('hour');
  const protection = byId('protection');
  const day = solarDaySeconds/86400;
  byId('day-length').textContent = 'Solar day · '+Number(day.toFixed(3))+' Earth days'+(rotationSeconds < 0 ? ' · Retrograde' : '');
  function toggle() {
    panel.hidden = !panel.hidden;
    button.setAttribute('aria-expanded',!panel.hidden);
    refresh(true);
  }
  button.onclick = byId('close-conditions').onclick = toggle;
  hour.oninput = () => {
    flight.setHour(hour.valueAsNumber/60);
    refresh(false);
  };
  hour.onchange = flight.checkpoint;
  cycle.onchange = () => {
    clock.rate = cycle.value === 'fast' ? solarDaySeconds/120 : cycle.value === 'real' ? 1 : 0;
    flight.checkpoint();
    refresh(true);
  };
  const sunset = byId('sunset');
  sunset.hidden = world.systemSeed == null;
  byId('sunrise').onclick = () => setSun(false);
  sunset.onclick = () => setSun(true);
  function setSun(dusk) {
    flight.setHour(dusk ? 17.25 : 5.8);
    cycle.value = 'fast';
    cycle.onchange();
    faceSun(dusk);
    toggle();
  }
  protection.onclick = () => {
    if (flight.rover) {
      flight.rover.protected = !flight.rover.protected;
      flight.checkpoint();
    }
    refresh(true);
  };
  return function update(weather) {
    const {rover} = flight;
    const minutes = Math.round(weather.hour*60)%1440;
    const local = digits(Math.floor(minutes/60))+':'+digits(minutes%60);
    const warning = !flight.plane && !rover?.racer && (rover?.limited || rover?.stress > .7);
    button.classList.toggle('warning',Boolean(warning));
    byId('local-time').textContent = warning ? 'Thermal' : local;
    if (panel.hidden) return;
    hour.value = minutes;
    byId('hour-text').textContent = local;
    hour.setAttribute('aria-valuetext',local);
    cycle.value = !clock.rate ? 'fixed' : clock.rate === 1 ? 'real' : 'fast';
    byId('conditions').querySelector('h2').textContent = flight.dive ? 'Surface conditions' : 'Local solar time';
    byId('temperature').textContent = Math.round(weather.temperatureC)+' °C';
    const pressure = weather.pressureKPa;
    byId('pressure').textContent = pressure ? Number(pressure.toPrecision(3))+' kPa' : 'Vacuum · 0 kPa';
    const wind = weather.windMps;
    const label = weather.temperatureC > 100 ? 'Hot wind' : 'Wind';
    byId('weather').textContent = wind ? label+' · '+wind.toFixed(1)+' m/s toward '+Math.round(weather.bearing)+'°'
      : world.vents ? 'Volcanic plumes · No wind' : 'Airless · No wind';
    byId('thermal').hidden = !rover || !thermal || !!flight.dive || !!flight.plane || !!rover.racer;
    if (!rover || !thermal) return;
    byId('stress').textContent = 'Stress '+Math.round(rover.stress*100)+'%';
    protection.textContent = 'Protection '+(rover.protected ? 'on' : 'off');
    protection.setAttribute('aria-pressed',rover.protected);
  };
}

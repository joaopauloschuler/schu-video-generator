import { createWorkbench } from './yard-editor.mjs';
import { installFlight } from './yard-pilot.mjs';
import { installOrbit } from './yard-orbit.mjs';
import { installTrials } from './yard-trials.mjs';
import { installExpeditions } from './yard-expeditions.mjs';
import { installCinema } from './yard-cinema.mjs';

export let yard, deck, fleet, trials;
try {
  yard = createWorkbench();
  deck = installFlight(yard);
  fleet = installOrbit(yard,deck);
  trials = installTrials(yard,deck);
  installExpeditions(trials);
  installCinema(yard,deck);
} catch (error) {
  document.getElementById('loading').textContent =
    'The assembly bay needs WebGL 2. Enable hardware acceleration and reload the page.';
  console.error(error);
}

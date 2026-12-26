import { createWorkbench } from './yard-editor.mjs';
import { installFlight } from './yard-pilot.mjs';
import { installOrbit } from './yard-orbit.mjs';

export let yard, deck, fleet;
try {
  yard = createWorkbench();
  deck = installFlight(yard);
  fleet = installOrbit(yard,deck);
} catch (error) {
  document.getElementById('loading').textContent =
    'The assembly bay needs WebGL 2. Enable hardware acceleration and reload the page.';
  console.error(error);
}

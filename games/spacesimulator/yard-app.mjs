import { createWorkbench } from './yard-editor.mjs';
import { installFlight } from './yard-pilot.mjs';

export let yard, deck;
try {
  yard = createWorkbench();
  deck = installFlight(yard);
} catch (error) {
  document.getElementById('loading').textContent =
    'The assembly bay needs WebGL 2. Enable hardware acceleration and reload the page.';
  console.error(error);
}

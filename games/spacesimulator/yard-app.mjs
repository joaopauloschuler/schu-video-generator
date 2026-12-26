import { createWorkbench } from './yard-editor.mjs';

export let yard;
try {
  yard = createWorkbench();
} catch (error) {
  document.getElementById('loading').textContent =
    'The assembly bay needs WebGL 2. Enable hardware acceleration and reload the page.';
  console.error(error);
}

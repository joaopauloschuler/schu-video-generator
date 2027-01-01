import { createWorkbench } from './yard-editor.mjs';
import { installFlight } from './yard-pilot.mjs';
import { installOrbit } from './yard-orbit.mjs';
import { installTrials } from './yard-trials.mjs';
import { installExpeditions } from './yard-expeditions.mjs';
import { installVoyage } from './yard-voyage.mjs';
import { installCinema } from './yard-cinema.mjs';
import { createVoyageSession } from './universe-voyage.mjs';

export const session = createVoyageSession();
export const yard = createWorkbench();
yard.session = session;
export const deck = installFlight(yard);
export const fleet = installOrbit(yard,deck);
export const trials = installTrials(yard,deck);
installExpeditions(trials);
installCinema(yard,deck);
installVoyage(yard,deck,trials);

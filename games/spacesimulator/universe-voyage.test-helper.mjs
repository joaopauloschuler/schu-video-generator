import { createVoyage, performVoyage } from './universe-voyage.mjs';

/** A legacy Mars save, with the original Cinder survey and colony founding date. */
export function glassLakeVoyage() {
  const v=createVoyage();
  const order=command=>performVoyage(v,{op:'genesis',command});
  order({op:'scan',rock:'cinder'});
  order({op:'mine',rock:'cinder',seam:0});
  performVoyage(v,{op:'depart',to:'mars'});
  performVoyage(v,{op:'skip'});
  order({op:'found'});
  return v;
}

import * as THREE from '../../src/vidgen/data/three/three.core.js';
import { createSeaCity } from '../../src/vidgen/data/web/modules/space-sea-city.js';
import { PIGMENT_COLORS,evolution } from './universe-journal.mjs';

export function seaCity(scene,sea,glow) {
  const update=createSeaCity(THREE,scene,sea,glow);
  let memory;
  return (c,greeting,t)=>{
    if (greeting) memory??=evolution(sea.lineage,greeting.month,greeting.pressure);
    return update(c,greeting?.pulses,t,memory && PIGMENT_COLORS[memory.pigment]);
  };
}

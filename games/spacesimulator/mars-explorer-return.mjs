import { advance, distance } from 'vidgen/planet-surface';
import { streetClearance } from 'vidgen/planet-settlements';

/** Detour around the first obstruction on a leg home, using visible building corners. */
export function detour(rover, metres) {
  const {world, up, forward} = rover;
  if (!world.settlements?.length) return [];
  const end = advance(up,forward,metres,world.radius);
  const clear = streetClearance(world,up,end.up);
  if (clear === 1) return [];
  const hit = advance(up,forward,metres*clear,world.radius);
  const range = (a,b) => distance(a.up,b.up,world.radius);
  const corners = [];
  for (const town of world.settlements) {
    if (range(town,hit) > town.maxZ+500) continue;
    for (const {x,z,width,depth} of town.buildings) {
      for (const dx of [-1,1]) for (const dz of [-1,1])
        corners.push(town.pose(x+dx*(width/2+4),z+dz*(depth/2+4)));
    }
  }
  // A* along unobstructed great circles. A waypoint has a metre to spare on each side.
  const start = {up, cost:0, estimate:0};
  const open = [start];
  const nodes = [end,...corners];
  for (const point of nodes) point.cost = Infinity;
  while (open.length) {
    const current = open.pop();
    if (current === end) {
      const route = [];
      for (let p = end.previous; p !== start; p = p.previous) route.push(p);
      return route;
    }
    current.visited = true;
    for (const next of nodes) {
      if (next.visited) continue;
      const cost = current.cost+range(current,next);
      if (cost >= next.cost || streetClearance(world,current.up,next.up) < 1) continue;
      if (next.cost === Infinity) open.push(next);
      Object.assign(next,{cost,estimate:cost+range(next,end),previous:current});
    }
    open.sort((a,b) => b.estimate-a.estimate);
  }
  return null;
}

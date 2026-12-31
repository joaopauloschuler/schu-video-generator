// Equidistant cylindrical atlas. A texel is 0.25 degrees at the equator.
import {latLon} from "./planet-surface.js";
import {rings, rivers} from "./planet-earth-data.js";
import {clamp, mix, ramp} from "./planet-noise.js";

const scale = 4, width = 360*scale, height = 180*scale;
const km = 111.195/scale;
const index = (x,y) => y*width + (x+width)%width;
const east = y => Math.cos(Math.PI*((y+.5)/height-.5));
let atlas;

// Half-width in km, peak weight and the rough course of each mountain belt.
const belts = [
  [440, .86, -155,63, -138,60, -119,50, -111,44, -106,38, -106,28, -93,16],
  [240, .65, -124,48, -120,38, -116,34],
  [250, .36, -85,35, -74,43, -62,48],
  [350, .89, -74,9, -76,0, -74,-12, -66,-20, -70,-34, -73,-52],
  [250, .62, 6,45, 10,46.6, 16,47, 24,46],
  [230, .52, -9,31, 1,35, 10,36],
  [300, .46, 6,60, 17,68],
  [410, .71, 28,38, 44,40, 60,34, 72,37, 89,48],
  [490, 1, 73,34, 80,30, 88,28, 96,30, 102,24],
  [220, .52, 131,33, 139,36, 143,44],
  [240, .55, 98,4, 111,-8, 119,-8],
  [300, .78, 133,-3, 149,-7],
  [200, .69, 167,-46, 172,-42],
  [340, .55, 39,13, 36,4, 36,-7, 34,-15],
  [220, .35, 148,-37, 152,-29, 146,-19],
];

function segments(path, deltas, visit) {
  let lon = 0, lat = 0, a, b;
  for (let i = 0; i < path.length; i += 2) {
    lon = deltas ? lon+path[i] : 100*path[i];
    lat = deltas ? lat+path[i+1] : 100*path[i+1];
    const x = (180 + lon/100)*scale-.5, y = (90 + lat/100)*scale-.5;
    if (i) visit(a,b,x,y);
    a = x;
    b = y;
  }
}

// Squared distance to a segment in cells, correcting for longitude.
function distance2(x,y,a,b,c,d,cos) {
  const u = (c-a)*cos, v = d-b, dx = (x-a)*cos, dy = y-b;
  const t = clamp((u*dx + v*dy)/(u*u+v*v || 1));
  return (dx-t*u)**2 + (dy-t*v)**2;
}

function trace(a,b,c,d,reach,plot) {
  const start = Math.max(0,Math.ceil(Math.min(b,d)-reach));
  const end = Math.min(height-1,Math.floor(Math.max(b,d)+reach));
  for (let y = start; y <= end; y++) {
    const cos = east(y), span = Math.min(width/2,reach/cos);
    const left = Math.ceil(Math.min(a,c)-span), right = Math.floor(Math.max(a,c)+span);
    for (let x = left; x <= right; x++) {
      const r = distance2(x,y,a,b,c,d,cos);
      if (r < reach*reach) plot(index(x,y), Math.sqrt(r));
    }
  }
}

/** Lazily rasterize signed shore distance, river lines and relief for terrain and orbital shading. */
export function earthMap() {
  if (atlas) return atlas;
  const pixels = new Uint8Array(width*height*4), streams = new Map();
  const rows = Array.from({length:height}, () => []);
  pixels.fill(255);
  for (let i = 2; i < pixels.length; i += 4) pixels[i] = 0;
  for (const ring of rings) segments(ring,true,(a,b,c,d) => {
    for (let y = Math.ceil(Math.min(b,d)); y < Math.max(b,d); y++) {
      rows[y].push(Math.ceil(a+(c-a)*(y-b)/(d-b)));
    }
    // The map cuts across Antarctica and Siberia. Neither edge is a beach.
    if (a === c && (a === -.5 || a === width-.5) || b === d && b === -.5) return;
    trace(a,b,c,d,7,(i,r) => {
      pixels[4*i] = Math.min(pixels[4*i],128+Math.round(127*r/7));
    });
  });
  for (let y = 0; y < height; y++) {
    const crossings = rows[y].sort((a,b) => a-b);
    let k = 0;
    for (let x = 0; x < width; x++) {
      while (x >= crossings[k]) k++;
      const i = 4*index(x,y);
      if (!(k%2)) pixels[i] = 255-pixels[i];
    }
  }
  for (const path of rivers) segments(path,true,(a,b,c,d) => {
    const line = [a,b,c,d];
    trace(a,b,c,d,2,(i,r) => {
      pixels[4*i+1] = Math.min(pixels[4*i+1],Math.round(r*127));
      if (!streams.has(i)) streams.set(i,[]);
      streams.get(i).push(line);
    });
  });
  for (const [reach,strength,...path] of belts) segments(path,false,(a,b,c,d) => {
    trace(a,b,c,d,reach/km,(i,r) => {
      pixels[4*i+2] = Math.max(pixels[4*i+2],Math.round(255*strength*ramp(reach,0,r*km)));
    });
  });
  atlas = {width,height,pixels,streams};
  return atlas;
}

/** Interpolate distances in metres. Resolve sub-texel channels against their original lines. */
export function geography(lon,lat,out) {
  const {pixels, streams} = earthMap();
  const x = (lon+180)*scale-.5, y = Math.min(height-1,Math.max(0,(lat+90)*scale-.5));
  const i = Math.floor(x), j = Math.floor(y), next = Math.min(height-1,j+1);
  const a = 4*index(i,j), b = 4*index(i+1,j), c = 4*index(i,next), d = 4*index(i+1,next);
  const read = n => mix(mix(pixels[a+n],pixels[b+n],x-i),mix(pixels[c+n],pixels[d+n],x-i),y-j);
  out.coast = (read(0)/127.5-1)*7000*km;
  out.belt = read(2)/255;
  let squared = 1;
  const nearby = streams.get(index(Math.round(x),Math.round(y)));
  if (nearby) {
    const cos = Math.cos(lat*Math.PI/180);
    for (const line of nearby) squared = Math.min(squared,distance2(x,y,...line,cos));
  }
  out.river = 1000*km*Math.sqrt(squared);
}

/** Copy the coast atlas for rendering, storing light falloff in the spare alpha channel.
 * Sample the graph's great circles at orbital scale without surveying any roads. */
export function illuminatedMap(atlas,graph,road,towns) {
  const pixels = atlas.pixels.slice();
  function plot(a,b,reach,strength) {
    const [lat,lon] = latLon(a), [endLat,endLon] = latLon(b);
    const x = (lon+180)*scale-.5;
    const dx = (endLon-lon)-360*Math.round((endLon-lon)/360);
    trace(x,(lat+90)*scale-.5,x+dx*scale,(endLat+90)*scale-.5,reach,(i,r) => {
      const k = 4*i+3;
      pixels[k] = Math.min(pixels[k],255-strength*ramp(reach,0,r));
    });
  }
  function line(length,at) {
    const count = Math.ceil(length/55000);
    let start = at(0);
    for (let j = 1; j <= count; j++) {
      const end = at(j/count);
      plot(start,end,1.4,56);
      start = end;
    }
  }
  for (const edge of graph.edges) {
    const a = graph.byId.get(edge.a).up, b = graph.byId.get(edge.b).up;
    line(edge.length,t => a.map((x,i) => mix(x,b[i],t)));
  }
  line(road.length,t => road.sample(t*road.length).up);
  for (const {city,up} of towns) plot(up,up,city ? 2.5+.5*city.importance : 1.6,city ? 255 : 105);
  return {width,height,pixels};
}

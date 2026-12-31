import { latLon } from 'vidgen/planet-surface';
import { clamp } from 'vidgen/music-time';

// The terrain atlas stores signed coast distance, rivers and relief south to north.
function terrain({width,height,pixels}) {
  const tile = document.createElement('canvas');
  tile.width = width;
  tile.height = height;
  const ctx = tile.getContext('2d'), image = ctx.createImageData(width,height);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const i = 4*(y*width+x), k = 4*((height-y-1)*width+x);
    const coast = pixels[i], light = 1-Math.abs(coast-128)/128;
    const relief = pixels[i+2]/255, river = 1-pixels[i+1]/255;
    const land = coast >= 128, shade = light*32+relief*26-river*16;
    image.data[k] = land ? 34+shade : 9;
    image.data[k+1] = land ? 76+shade : 32+light*20;
    image.data[k+2] = land ? 85+shade : 54+light*26;
    image.data[k+3] = 255;
  }
  ctx.putImageData(image,0,0);
  return tile;
}

/** Unwrap each great circle at the date line. Paint adjacent copies to clip both shores. */
export function roadArc(graph,edge) {
  const a = graph.byId.get(edge.a), b = graph.byId.get(edge.b);
  const count = Math.ceil(edge.length/75000);
  return Array.from({length:count+1},(_,n) => {
    const [lat,lon] = latLon(a.up.map((v,i) => v+(b.up[i]-v)*n/count));
    return [lon-360*Math.round((lon-a.lon)/360),lat];
  });
}

/** Interactive overview using only unsurveyed graph edges, even at maximum zoom. */
export function roadMap(canvas,world,pick) {
  const {graph} = world, ctx = canvas.getContext('2d');
  const background = terrain(world.earthMap());
  const arcs = new Map(graph.edges.map(edge => [edge,roadArc(graph,edge)]));
  const label = document.getElementById('map-hover');
  const plus = document.getElementById('map-in'), minus = document.getElementById('map-out');
  const amber = '#ffca62', mint = '#70f7d3', blue = '#62b4ff', ink = '#071929';
  let plan, here, width, height, scale, drag, zoom = 1, lon = 0, lat = 7;
  const x = degrees => width/2+(degrees-lon)*scale;
  const y = degrees => height/2-(degrees-lat)*scale;
  const wrap = degrees => degrees-360*Math.round((degrees-lon)/360);

  function draw() {
    if (!plan || !canvas.clientWidth) return;
    const ratio = Math.min(2,devicePixelRatio);
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    canvas.width = width*ratio;
    canvas.height = height*ratio;
    scale = width*zoom/360;
    const margin = Math.max(0,90-height/(2*scale));
    lat = clamp(lat,-margin,margin);
    lon -= 360*Math.round(lon/360);
    ctx.scale(ratio,ratio);
    ctx.lineJoin = ctx.lineCap = 'round';
    for (const offset of [-360,0,360]) {
      ctx.drawImage(background,x(offset-180),y(90),scale*360,scale*180);
      ctx.beginPath();
      for (let i = -180; i <= 180; i += 30) {
        ctx.moveTo(x(i+offset),0);
        ctx.lineTo(x(i+offset),height);
        if (Math.abs(i) < 90 && !offset) {
          ctx.moveTo(0,y(i));
          ctx.lineTo(width,y(i));
        }
      }
      ctx.strokeStyle = '#bbe5ff1b';
      ctx.lineWidth = .7;
      ctx.stroke();
    }
    function lines(edges,color,lineWidth) {
      ctx.beginPath();
      for (const edge of edges) for (const offset of [-360,0,360]) {
        arcs.get(edge).forEach(([longitude,latitude],i) => {
          if (i) ctx.lineTo(x(longitude+offset),y(latitude));
          else ctx.moveTo(x(longitude+offset),y(latitude));
        });
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = lineWidth;
      ctx.stroke();
    }
    lines(graph.edges,'#86c3d4a8',1);
    const route = plan.legs.slice(0,-1).map(leg => leg.link.edge);
    lines(route,ink,4);
    lines(route,amber,2.3);
    function dot(node,r,fill,stroke) {
      ctx.beginPath();
      ctx.arc(x(wrap(node.lon)),y(node.lat),r,0,2*Math.PI);
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 1.4;
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.stroke();
    }
    for (const city of graph.cities) dot(city,clamp(scale*.6,1.85,3.6),'#daeef4',ink);
    function pin(node,title,color,below) {
      dot(node,5,color,ink);
      ctx.font = 'bold 12px Inter, sans-serif';
      ctx.textAlign = 'center';
      const half = ctx.measureText(title).width/2+5;
      const px = clamp(x(wrap(node.lon)),half,width-half), py = y(node.lat);
      if (Math.abs(x(wrap(node.lon))-width/2) > width/2 || py < 0 || py > height) return;
      const baseline = py+(below && py < height-25 || py < 24 ? 20 : -10);
      ctx.strokeStyle = ink;
      ctx.lineWidth = 4;
      ctx.strokeText(title,px,baseline);
      ctx.fillText(title,px,baseline);
    }
    const start = graph.byId.get(plan.from), end = graph.byId.get(plan.to);
    if (start !== end) pin(end,end.name,amber,true);
    else if (zoom > 1 && plan.path.length > 1) {
      const via = graph.byId.get(plan.path[1]);
      pin(via,via.name,amber,true);
    }
    pin(start,start.name,mint,false);
    if (here) dot(here,4.5,blue,'white');
    minus.disabled = zoom === 1;
    plus.disabled = zoom === 16;
    canvas.style.cursor = zoom === 1 ? 'crosshair' : 'grab';
  }
  // A short pair of city markers would obscure the entire road at world scale.
  function fitRoute() {
    const points = plan.path.map(id => graph.byId.get(id));
    const xs = points.map(n => n.lon), ys = points.map(n => n.lat);
    const west = Math.min(...xs), east = Math.max(...xs);
    const north = Math.max(...ys), south = Math.min(...ys);
    zoom = 1;
    while (zoom < 16 && zoom*(east-west) < 132 && zoom*(north-south) < 48) zoom *= 2;
    lon = zoom === 1 ? 0 : (west+east)/2;
    lat = zoom === 1 ? 7 : (north+south)/2;
  }
  function magnify(factor) {
    if (zoom === 1) {
      const focus = here ?? graph.byId.get(plan.to);
      lon = focus.lon;
      lat = focus.lat;
    }
    zoom = clamp(zoom*factor,1,16);
    if (zoom === 1) { lon = 0; lat = 7; }
    draw();
  }
  plus.onclick = () => magnify(2);
  minus.onclick = () => magnify(.5);
  function nearest(e) {
    let best, gap = 16;
    for (const city of graph.cities) {
      const r = Math.hypot(e.offsetX-x(wrap(city.lon)),e.offsetY-y(city.lat));
      if (r < gap) { best = city; gap = r; }
    }
    return best;
  }
  canvas.onpointerdown = e => {
    canvas.setPointerCapture(e.pointerId);
    drag = {x:e.offsetX,y:e.offsetY,lon,lat};
    label.hidden = true;
  };
  canvas.onpointermove = e => {
    if (drag) {
      const dx = e.offsetX-drag.x, dy = e.offsetY-drag.y;
      if (Math.hypot(dx,dy) > 5) drag.moved = true;
      if (!drag.moved || zoom === 1) return;
      lon = drag.lon-dx/scale;
      lat = drag.lat+dy/scale;
      draw();
      return;
    }
    const city = nearest(e);
    label.hidden = !city;
    if (city) label.textContent = city.name+' · '+city.region;
  };
  canvas.onpointerup = e => {
    const city = drag && !drag.moved && nearest(e);
    drag = null;
    if (city) pick(city.id);
  };
  canvas.onpointerleave = () => label.hidden = true;
  canvas.onpointercancel = () => drag = null;
  new ResizeObserver(draw).observe(canvas);
  return (route,position,reset) => {
    plan = route;
    if (position) {
      const [lat,lon] = latLon(position);
      here = {lat,lon};
    } else here = null;
    if (reset) fitRoute();
    draw();
  };
}

import { button, el, node } from './yard-ui.mjs';
import { block, field, picker } from './universe-colony-ui.mjs';
import { duration } from './universe-colony-plans.mjs';
import { calendar } from './universe-bearing.mjs';
import { hullOf } from './universe-voyage.mjs';
import { MAX_ADVANCE, MAX_MONTH } from './universe-genesis.mjs';
import { LINEAGE } from './universe-cloud-flight.mjs';
import { comparison, discovery, PIGMENTS, traits } from './universe-journal.mjs';
import { installSurvey } from './universe-survey.mjs';

function image(photo) {
  return Object.assign(node('img'),{src:photo.thumb,alt:photo.stage+' · '+photo.behavior});
}

function album(app,entry,index,select) {
  const {photos}=entry, photo=photos[index], last=app.survey.last;
  const plate=block('journalPlate',last?.photo===photo?last.image:image(photo));
  const date=node('time',calendar(photo.month));
  const details=block('journalCaption',node('strong',photo.location),date);
  const gallery=block('journalGallery',plate,details);
  if (photos.length>1) {
    const strip=block('journalStrip');
    photos.forEach((p,i)=>{
      const frame=button('',()=>select(i),null,[calendar(p.month),p.stage,p.behavior].join(' · '));
      frame.append(image(p));
      frame.setAttribute('aria-pressed',String(i===index));
      strip.append(frame);
    });
    gallery.append(strip);
  }
  if (last?.photo===photo) {
    const save=button('Download PNG · '+last.image.width+' × '+last.image.height,()=>{
      last.save(entry.name+'-'+(photo.month+1)+'-'+photo.stage);
    },'down');
    save.id='photoDownload';
    gallery.append(save);
  }
  gallery.append(node('small','The journal keeps the first photo and four more per species. Download the latest full image before another shot or reload.'));
  return gallery;
}

function naming(app,entry,refresh) {
  const name=field('speciesName','Species name',entry.name);
  const save=button('Save name',()=>{
    if (app.act('species',{lineage:entry.lineage,name:name.value})) {
      refresh('Species named · '+entry.name);
    }
  },'pen');
  save.id='saveSpecies';
  name.onkeydown=e=>{if (e.key==='Enter' && !e.isComposing) save.click();};
  name.onfocus=()=>name.select();
  const tag=node('label','Species name');
  tag.htmlFor=name.id;
  return block('journalNaming',tag,block('journalPair',name,save));
}

function readings(entry,photo,other) {
  const t=traits(entry,photo);
  const group=block('journalReadings');
  const rows=[
    ['Stage',p=>p.stage],['Behavior',p=>p.behavior],['Range',p=>p.range+' m'],
    ['Pigment',(_,t)=>PIGMENTS[t.pigment]],['Bands',(_,t)=>t.bands],['Span',(_,t)=>t.span+'%'],
  ];
  const before=other && traits(entry,other);
  group.append(node('span'),node('small',other?'Earlier':''),node('small',other?'Later':'Sighting'));
  for (const [name,read] of rows) {
    const a=other?read(other,before):'',b=read(photo,t);
    group.append(node('span',name),node('b',a),node('b',b,other && a!==b?'changed':''));
  }
  return group;
}

function calendarControls(app,refresh) {
  const month=app.v.genesis.month;
  const box=block('journalTime',node('time',calendar(month)));
  for (const months of [1200,MAX_ADVANCE]) {
    const advance=button('+'+duration(months),()=>{
      if (app.act('genesis',{command:{op:'advance',months}})) {
        refresh('Genesis advanced · '+calendar(app.v.genesis.month));
      }
    },null,'Advance all settlements by '+duration(months));
    advance.disabled=months>MAX_ADVANCE || month+months>MAX_MONTH;
    if (months===MAX_ADVANCE) advance.id='journalAdvance';
    box.append(advance);
  }
  return block('journalClock',box,node('small','This advances every settlement and freight route. Revisit a species to see how its markings and span evolve.'));
}

function launch(app) {
  const fly=button('Saturn expedition',()=>{
    app.close();
    document.querySelector('[data-station=clouds]').click();
  },'focus');
  fly.className='primary';
  return fly;
}

function fieldTrip(app,lake=false) {
  const go=button(lake?'Visit Glass Lake':'Drive to Lantern grove',()=>{
    app.open('surface',{world:app.v.here,grove:!lake,lake});
  },'focus');
  go.id=lake?'journalLake':'journalGrove';
  return go;
}

function research(app,entry,a,b,refresh) {
  const {v}=app, hull=hullOf(v);
  const {photos,lineage}=entry;
  const cloud=lineage===LINEAGE;
  const forest=/^(mars|proxima)-(walker|fern|moth)$/.test(lineage);
  const mason=/^(mars|proxima)-mason$/.test(lineage);
  const ray=/^(mars|proxima)-ray$/.test(lineage);
  const pair=comparison(entry,photos[a],photos[b]);
  const rest=app.mode==='flight' || app.mode==='aboard';
  const available=rest && !v.transit && !v.incident && !v.flight.eva;
  const room=hull.byId.get(v.player.room);
  const atLab=room.type==='science' || room.id===hull.root;
  const fieldLab=app.mode==='surface' && app.city.pose.room==='lab';
  const section=block('journalResearch');
  const status=entry.studied?'Research complete':pair?.distinct?'Ready for analysis':'Collect a second view';
  section.append(node('h3',status));
  if (entry.studied) {
    const result=cloud?'Cirrus now tracks the nearest spore plume. Follow the arrow to find warm feeding grounds.':
      mason?'The builders teach their young to pass light from shell to shell. Their gate preserves the shell pigment from your first greeting. Dive again to compare it with their descendants.':
      ray?'Prism rays ride currents through the lamp court. Compare their bands after feeding the reservoir or aiming mirrors at Glass Lake.':
      forest?'Your scanner counts the flashes that answer the grove from under Glass Lake. Follow the glowing trail or guide the rover to the lake.':
      'The scanner now identifies this species by name.';
    section.append(node('p',result));
  } else if (!pair?.distinct) {
    section.append(node('p',cloud?'Use Next to follow a calf, or catch a change between gliding and feeding. Compare two different sightings aboard to map spore plumes.':
      mason?'Frame the adult and juvenile with Wildlife and Next (N) in the lamp court. Study their shells to read the gate.':
      ray?'Watch the fins. Compare a downstroke with a glide to identify the rays.':
      forest?'Use Wildlife and Next (N) to find a calf or catch a change in behavior. Study the pair to read the flashes under Glass Lake.':
      'Photograph this species at another life stage, during different behavior or after its traits change.'));
  } else if ((available && atLab)||fieldLab) {
    const study=button(cloud?'Analyze · Map feeding grounds':'Analyze sightings',()=>{
      if (app.act('study',{lineage,a,b,settlement:fieldLab?v.here:undefined})) refresh('Research complete · '+entry.name);
    },'pulse');
    study.id='analyze';
    study.className='primary';
    section.append(node('small',fieldLab?'Field lab · '+v.genesis.colonies[v.here].name:room.name+' · '+(room.id===hull.root?'Bridge console':'Science lab')),study);
  }
  if (app.glassLake) {
    section.append(button('Resume survey',app.close));
  } else if (app.survey.leave) {
    const ship=button('Return to ship',()=>{
      app.survey.leave();
      app.open('journal',{lineage});
    },'undo');
    ship.id='returnShip';
    const resume=button('Resume survey',app.close);
    (pair?.distinct && !entry.studied?ship:resume).className='primary';
    section.append(block('journalPair',resume,ship));
  } else if (fieldLab) {
    section.append(button('Back to field lab',app.close,'undo'));
  } else if (!available) {
    section.append(node('small','Use a science lab or the bridge in safe orbit to study sightings and advance time.'));
  } else {
    const lab=hull.rooms.find(r=>r.type==='science');
    if (!entry.studied && room!==lab && room.type!=='science') {
      const target=lab??hull.byId.get(hull.root);
      if (target.id!==room.id) section.append(button(lab?'Walk to science lab':'Walk to bridge',()=>{
        app.aboard.go(target.id,false,()=>app.open('journal',{lineage}));
      },'move'));
    }
    if (cloud && v.here==='saturn') section.append(launch(app));
    section.append(calendarControls(app,refresh));
  }
  if ((available || fieldLab) && v.genesis.colonies[v.here]) section.append(fieldTrip(app),fieldTrip(app,true));
  return section;
}

function journal(app,body,{lineage,first=false}={}) {
  const {v}=app;
  const clear=['flight','aboard'].includes(app.mode) && !v.transit && !v.incident && !v.flight.eva;
  if (!v.journal.length) {
    if ((clear || app.mode==='surface' && app.city.pose.room==='lab') && v.genesis.colonies[v.here]) {
      body.append(node('h3','Field assignment · Lantern grove'),
        node('p','The orchids light up underfoot. Something at Glass Lake flashes back. Choose Wildlife to frame a harpback, then Photo and Next to compare an adult with a calf.'),
        fieldTrip(app),fieldTrip(app,true));
    }
    body.append(node('h3','First assignment · Saturn'),
      node('strong','Find the sky grazers'),
      node('p','Take the Cirrus skiff into the storm belt. Use Follow to frame a grazer, then choose Photo or press C. Name your discovery here.'),
      node('p','Bring two different sightings back to the bridge or a science lab. Compare an adult with a calf to chart the nearest feeding current.'));
    if (app.mode==='surface' && app.city.pose.room==='lab') {
      body.append(node('p','Bring your photos here to study them at the field lab.'),button('Back to field lab',app.close,'undo'));
    } else if (clear && v.here==='saturn') body.append(launch(app));
    else if (app.mode==='clouds') body.append(button('Resume survey',app.close));
    else if (clear) body.append(button('Plot course to Saturn',()=>app.open('navigation',{to:'saturn'})));
    if (clear) body.append(calendarControls(app,()=>app.open('journal')));
    return;
  }
  let entry=discovery(v,lineage)??v.journal[0], index=entry.photos.length-1;
  function render(message) {
    const {photos}=entry;
    const select=i=>{index=i;first=false;render();};
    const gallery=album(app,entry,index,select);
    const side=block('journalDetails');
    if (v.journal.length>1) {
      side.append(picker('journalSpecies','Species',v.journal.map(e=>[e.lineage,e.name]),entry.lineage,key=>{
        entry=discovery(v,key);
        select(entry.photos.length-1);
      }));
    }
    const badge=first?'New species':entry.kind;
    const refresh=message=>{first=false;render(message);};
    side.append(node('h3',badge+' · '+photos.length+(photos.length===1?' photo':' photos')),
      naming(app,entry,refresh));
    // Pair the selected frame with the original unless another view supplies the missing contrast.
    let reference=index?0:photos.length-1;
    if (!comparison(entry,photos[index],photos[reference])?.distinct) {
      const different=photos.findIndex(p=>comparison(entry,p,photos[index])?.distinct);
      if (different>=0) reference=different;
    }
    const a=Math.min(reference,index), b=Math.max(reference,index);
    const pair=comparison(entry,photos[a],photos[b]);
    if (pair) {
      const label=pair.months?duration(pair.months)+' apart':'Same month';
      const note=pair.changes.length?'Inherited traits changed':'Inherited traits match';
      const other=photos[index===a?b:a];
      side.append(block('journalReference',image(other),block('',node('strong',note+' · '+label),
        node('small','Compared with '+calendar(other.month)))));
    }
    side.append(readings(entry,photos[b],pair?photos[a]:null),research(app,entry,a,b,refresh));
    body.replaceChildren(block('journalSpread',gallery,side));
    if (!app.store.saved) app.notice(app.store.reason,true,0);
    else if (message) app.notice(message);
  }
  render();
}

export function installJournal(app) {
  installSurvey(app);
  const station=app.panel('journal','Field journal',(body,data)=>journal(app,body,data),
    {wide:true,nav:!app.glassLake && 'Journal',icon:'folder'});
  if (station) el('stations').querySelector('[data-station=navigation]').after(station);
}

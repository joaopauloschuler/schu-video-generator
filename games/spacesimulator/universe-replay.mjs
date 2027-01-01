import { journeyRecorder } from '../../src/vidgen/data/web/modules/journey.js';
import { button, download, node } from './yard-ui.mjs';
import { roverVelocity } from './universe-rover.mjs';

function tripPose(visit,greeting,previous,dt) {
  const {pose:c,plan,view:{field}}=visit;
  const {x,z,yaw,pitch}=c;
  const mode=c.vehicleId??'hike';
  const sub=mode==='sub';
  const y=sub?c.y:field.height(x,z);
  const delta=(key,value)=>dt?(value-previous[key])/dt:0;
  const land=c.shore??c;
  const parked=land.parked??(sub?land:null);
  const travel=land.travel;
  const pose={
    mode,x,y,z,yaw,pitch,travel,steer:c.steer??0,
    month:plan.month,frozen:field.frozen,greeting:greeting?.pulses??0,
    parked:parked && {mode:parked.vehicleId,x:parked.x,y:field.height(parked.x,parked.z),z:parked.z,yaw:parked.yaw,travel},
    dive:null,
  };
  if (sub) {
    const {vx,vy,vz,seconds,sent,sentAt=null,litAt,matched,sea:{response,districtCount}}=c;
    return {...pose,vx,vy,vz,speed:Math.hypot(vx,vy,vz),dive:{seconds,response,districtCount,sent,sentAt,litAt,matched}};
  }
  const vy=delta('y',y);
  if (mode==='hike') {
    const vx=delta('x',x),vz=delta('z',z);
    return {...pose,vx,vy,vz,speed:Math.hypot(vx,vy,vz)};
  }
  return {...pose,...roverVelocity(c),vy,speed:c.speed};
}

/** Read the live visit again after each boarding or replacement of the voyage. */
export function tripRecorder(app) {
  const visit=app.city;
  return journeyRecorder('glass-lake',(prev,dt)=>tripPose(visit,app.v.greetings[visit.plan.world],prev,dt));
}

/** Installed after the local checkpoint loads. The recording lives only in the open trip. */
export function installTripReplay(app) {
  const recorder=tripRecorder(app);
  app.city.recorder=recorder;
  app.on('step',recorder.step);
  app.on('restartTrip',recorder.reset);
  const replay=app.panel('replay','Trip replay',body=>{
    const save=button('Download trip.json',()=>{
      try {
        const text=JSON.stringify(recorder.snapshot());
        download(new Blob([text],{type:'application/json'}),'trip','json');
      } catch (error) {
        app.notice('Could not export this recording. '+error.message,true);
      }
    },'down');
    save.className='primary';
    save.id='downloadTrip';
    const reset=button('New recording',()=>{
      recorder.reset();
      app.close();
      app.notice('Recording from here');
    });
    reset.id='newRecording';
    body.append(node('strong',recorder.duration.toFixed(1)+' s recorded · Up to 2 minutes'),
      node('p','Download the route and vehicle movements for a vidgen film. Your journal and photos stay on this device.'),
      save,node('p','New recording clears the replay and starts here. Reloading or restarting the trip also clears it. Your voyage keeps the trip position.'),
      reset);
  },{nav:'Replay'});
  replay.prepend(node('strong','Glass Lake ·'));
}

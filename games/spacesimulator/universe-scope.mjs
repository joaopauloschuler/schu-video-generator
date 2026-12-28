import { rng } from 'vidgen/music-time';
import { CHANNEL, CALLS, RHYTHM, coherence } from './universe-signal.mjs';

function ridge(ctx) {
  const random=rng(5841);
  const sky=ctx.createLinearGradient(0,0,0,220);
  sky.addColorStop(0,'#041022');
  sky.addColorStop(.5,'#203960');
  sky.addColorStop(.71,'#b95e62');
  sky.addColorStop(.84,'#ffc487');
  sky.addColorStop(1,'#0c182c');
  ctx.fillStyle=sky;
  ctx.fillRect(0,0,1200,220);
  for(let i=0;i<290;i++) {
    ctx.fillStyle=i%5?'#bae8ff8c':'white';
    ctx.fillRect(1200*random(),138*random(),1+random()*2,2);
  }
  const haze=ctx.createRadialGradient(844,189,34,844,189,235);
  haze.addColorStop(0,'#ffc465');
  haze.addColorStop(1,'#fb645200');
  ctx.fillStyle=haze;
  ctx.fillRect(560,0,600,220);
  for (const [x,y,r] of [[844,189,53],[940,108,13]]) {
    ctx.fillStyle='#fffacc';
    ctx.beginPath();
    ctx.arc(x,y,r,0,Math.PI*2);
    ctx.fill();
  }
  for (let i=0;i<3;i++) {
    ctx.beginPath();
    ctx.moveTo(0,232);
    for (let x=0;x<=1210;x+=10) {
      const mountains=Math.abs(Math.sin(x*.017+i)*Math.sin(x*.009));
      ctx.lineTo(x,148+29*i-random()*12-mountains*(50-i*18));
    }
    ctx.lineTo(1210,232);
    ctx.fillStyle=['#5c405a','#322a44','#061423'][i];
    ctx.fill();
  }
}

function dish(ctx,x,scale,turn,flash) {
  ctx.save();
  ctx.translate(x,209);
  ctx.scale(scale,scale);
  ctx.fillStyle='#061423';
  ctx.beginPath();
  ctx.moveTo(-33,0);
  ctx.lineTo(-7,-89);
  ctx.lineTo(7,-89);
  ctx.lineTo(33,0);
  ctx.fill();
  ctx.translate(0,-91);
  ctx.rotate(turn);
  ctx.strokeStyle='#adc2d8';
  ctx.lineWidth=2;
  ctx.beginPath();
  ctx.moveTo(-113,-43);
  ctx.quadraticCurveTo(0,62,113,-43);
  ctx.fill();
  ctx.stroke();
  ctx.strokeStyle='#051322';
  for (const k of [-105,-30,30,105]) {
    ctx.beginPath();
    ctx.moveTo(k,-4-k*k*.0036);
    ctx.lineTo(0,-97);
    ctx.stroke();
  }
  ctx.beginPath();
  ctx.arc(0,-97,7,0,2*Math.PI);
  ctx.fillStyle=flash?'#9efffd':'#fa7f55';
  ctx.shadowColor=ctx.fillStyle;
  ctx.shadowBlur=20;
  ctx.fill();
  ctx.restore();
}

/** The illuminated cursor and radio dishes track the same channel as the slider. */
export function scope(canvas,c) {
  const ctx=canvas.getContext('2d');
  canvas.width=1200;
  canvas.height=356;
  const backdrop=document.createElement('canvas');
  backdrop.width=1200;
  backdrop.height=230;
  ridge(backdrop.getContext('2d'));
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  let last=-1,channel;
  return ()=>{
    const time=reduced ? 0 : performance.now()/1000;
    if (channel===c.channel && time-last<.055) return;
    channel=c.channel;
    last=time;
    ctx.drawImage(backdrop,0,0);
    for (const [x,s] of [[286,1],[527,.62],[697,.38],[1100,.55]]) {
      dish(ctx,x,s,.06+channel*.014,c.locked || Math.cos(time*4)>1-coherence(channel));
    }
    ctx.fillStyle='#051624';
    ctx.fillRect(0,220,1200,136);
    const call=CALLS[c.round]?.call ?? RHYTHM;
    const beat=call.length;
    ctx.fillStyle='#9eddf426';
    for (let i=0;i<1200;i+=c.locked?1198/beat:75) ctx.fillRect(i,220,2,136);
    for (let i=222;i<356;i+=32) ctx.fillRect(0,i,1200,1);
    const active=Math.floor(time*1.8)%beat;
    const gain=coherence(channel);
    for (let i=0;i<1200;i+=4) {
      const x=i/15,phase=i/1200*beat,index=Math.floor(phase);
      const noise=Math.sin(i*1.6+time*6)*Math.cos(i*.28-time);
      const envelope=Math.pow(Math.sin(Math.PI*(phase%1*call[index])),4);
      const level=c.locked ? envelope*54+3+3*noise :
        4+7*noise+16*Math.exp(-(((x-20)/2)**2))+coherence(x)**3*(55+6*noise);
      ctx.fillStyle=(c.locked ? index===active : level>19)?'#79fff0':'#4097aa';
      ctx.fillRect(i,c.locked?288-level:344-level*1.83,3,c.locked?2*level:level*1.83);
    }
    if (!c.locked) {
      ctx.fillStyle='#ffbe6227';
      ctx.fillRect(15*channel-17,220,34,136);
      ctx.fillStyle=gain>.95?'#ffffff':'#ffc265';
      ctx.fillRect(15*channel-2,220,4,136);
    }
  };
}

import { button, node } from './yard-ui.mjs';
import { CALLS, CHANNEL, GLYPHS, GLYPH_PATHS, RHYTHM, coherence, listening, response } from './universe-signal.mjs';
import { scope } from './universe-scope.mjs';
import { MACHINES } from './universe-vault.mjs';
import { record } from './universe-council.mjs';

const format=n=>(1420+n/100).toFixed(2)+' MHz';

function tuner(app,body,c) {
  const channel=node('input');
  Object.assign(channel,{id:'frequency',type:'range',min:0,max:80,value:c.channel});
  channel.setAttribute('aria-label','Tune carrier frequency');
  const panel=node('div','','carrier');
  const label=node('b'),gain=node('span');
  panel.append(label,gain);
  function read() {
    label.textContent=format(c.channel);
    channel.setAttribute('aria-valuetext',label.textContent);
    gain.textContent=Math.round(100*coherence(c.channel))+'% coherence';
    panel.classList.toggle('aligned',coherence(c.channel)>.95);
  }
  read();
  channel.oninput=()=>{
    if (app.act('tune',{channel:channel.valueAsNumber})) {
      read();
      const tip=body.querySelector('.radioHint span');
      if (tip) tip.textContent=tuningHint(c);
    }
  };
  const lock=button('Lock carrier',()=>{if (app.act('lock')) app.open('radio');},'focus');
  lock.id='lockCarrier';
  lock.className='primary';
  body.append(panel,channel,node('p','Something repeats above the noise. Move the line to the strongest peak.'),lock);
  return tuningHint(c);
}

function tuningHint(c) {
  return c.hints===2 ? 'Lock the carrier at '+format(CHANNEL)+'.' : c.channel>CHANNEL ?
    'Sweep left toward a lower frequency.' : c.channel<CHANNEL ? 'Sweep right toward a higher frequency.' : 'Lock the signal now.';
}

// Reuse the three marks exactly on the machines inside the Meridian.
export function mark(n) {
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  const path=document.createElementNS(svg.namespaceURI,'path');
  svg.setAttribute('viewBox','0 0 32 32');
  svg.setAttribute('aria-hidden','true');
  path.setAttribute('d',GLYPH_PATHS[n]);
  svg.append(path);
  return svg;
}

function strip(text,sequence,gap=-1) {
  const row=node('div','','pulseStrip');
  row.append(node('b',text));
  sequence.forEach((n,i)=>{
    const tile=node('div');
    if (i===gap) tile.textContent='?';
    else {
      tile.append(mark(n),node('span',String(n)));
      tile.setAttribute('aria-label',GLYPHS[n]+' · '+n);
    }
    row.append(tile);
  });
  return row;
}

function echoes(app,body,c) {
  const {call,gap,reverse}=CALLS[c.round],echo=response(c.round);
  const choices=node('div','','replyKeys');
  for (const n of [1,2,3]) {
    const label=GLYPHS[n]+' · '+n;
    const answer=button(label,()=>{
      if (app.act('echo',{glyph:n})) app.open('radio');
    });
    answer.prepend(mark(n));
    answer.dataset.glyph=n;
    choices.append(answer);
  }
  const prompt=c.round ? 'The echo comes back in reverse. Which pulse is missing?' :
    'The array hears a call and a broken echo. Fill the gap to answer.';
  body.append(node('h3','Carrier locked · Echo '+(c.round+1)+' / '+CALLS.length),
    strip('Call',call),strip('Echo',echo,gap),node('p',prompt),choices);
  if (c.hints===2) return 'Answer with '+GLYPHS[echo[gap]]+' · '+echo[gap]+'.';
  return reverse ? 'Count from the right in the call. The missing mark matches pulse '+(call.length-gap)+'.' :
    'Compare the middle marks. The echo repeats the call.';
}

function reply(app,body) {
  body.append(node('h3','A request for our bearings'),
    node('p','The last echo drew a map with one star missing. How much should we tell them?'));
  for (const [key,text,detail] of [
    ['open','Share our sky map','Reveal the colonies. The ring can open its shutters wider.'],
    ['veil','Send only the rhythm','Keep our location private. A quiet transmitter leaves more cooling for the approach.'],
  ]) {
    const b=button(text,()=>{if (app.act('reply',{reply:key})) app.open('radio');});
    b.className='option';
    b.append(node('small',detail));
    b.dataset.reply=key;
    b.setAttribute('aria-label',text+' · '+detail);
    body.append(b);
  }
}

function radio(app,body) {
  const {v}=app,c=v.contact;
  if (v.incident || v.transit || v.flight.eva || (!listening(v) && !c.reply)) {
    body.append(node('p',v.incident?'Resolve the alarm first.':v.transit?'The array is offline during crossings.':
      v.flight.eva?'Return aboard to reach the receiver.':'Build a radio observatory on Proxima b.'),
      button('Colony operations',()=>app.open('genesis',{world:'proxima'})));
    return;
  }
  const canvas=node('canvas');
  canvas.setAttribute('aria-hidden','true');
  const draw=scope(canvas,c);
  draw();
  body.append(canvas);
  let hint;
  if (!c.locked) hint=tuner(app,body,c);
  else if (c.round<CALLS.length) hint=echoes(app,body,c);
  else if (!c.reply) reply(app,body);
  else {
    const local=v.here==='ember';
    const plot=button(local?'Visit the ring':'Plot course to Ember',()=>local ?
      app.open('approach') : app.open('navigation',{to:'ember'}),'up');
    const signed=v.genesis.accord!=='none';
    if (!signed) plot.className='primary';
    plot.id='plotEmber';
    body.append(node('h3','Ember · Coordinates recovered'),strip('Reply',RHYTHM));
    if (signed) record(body,v);
    else if (v.archive.stage) {
      body.append(node('strong',MACHINES[v.archive.stage-1].discovery),
        node('p','Return to the Meridian · '+(MACHINES[v.archive.stage]?.name ?? 'Garden council')));
    } else body.append(
      node('p','A broken ring circles a dying red giant. Its lights flash back our rhythm. The strongest pulse comes from a dock on the rim.'),
      node('strong',c.reply==='open'?'Sky map shared · Wider shutters':'Location private · Extra cooling'));
    body.append(plot);
  }
  if (hint) {
    const row=node('div','','radioHint');
    if (c.hints) row.append(node('span',hint));
    if (c.hints<2) {
      const help=button(c.hints?'Show solution':'Hint',()=>{if (app.act('hint')) app.open('radio');},'help');
      help.id='radioHint';
      row.append(help);
    }
    body.append(row);
  }
  return app.on('frame',draw);
}

export function installRadio(app) {
  const radioButton=app.panel('radio','Proxima radio array',body=>radio(app,body),{nav:'Radio',icon:'pulse',wide:true});
  function refresh() {
    const {v}=app;
    radioButton.hidden=(!listening(v) && !v.contact.reply) || !!v.incident || !!v.transit ||
      !!v.flight.eva || !['flight','aboard','surface'].includes(app.mode);
  }
  for (const event of ['action','mode','arrival','replace','repaired','board']) app.on(event,refresh);
  refresh();
}

import { node, button, number } from './yard-ui.mjs';
import { DESTINATIONS, previewOrder } from './universe-voyage.mjs';
import { RESOURCES, DEPOT_LIMIT } from './universe-genesis.mjs';
import { signed, tenderTarget } from './universe-colony-plans.mjs';

export function block(style,...children) {
  const element=node('div','',style);
  element.append(...children);
  return element;
}

export const hint=(label,warn=false)=>node('span',label,warn?'danger':'g-hint');
export const row=(...children)=>block('row',...children);
export const stack=(...children)=>block('g-stack',...children);
export const split=(...children)=>block('g-split',...children);

export function picker(id,label,options,value,change) {
  const select=node('select');
  select.id=id;
  select.setAttribute('aria-label',label);
  for (const [key,text] of options) select.add(new Option(text,key));
  select.value=String(value);
  if (change) select.onchange=()=>change(select.value);
  return select;
}

export function field(id,label,value='',max) {
  const input=node('input');
  Object.assign(input,{id,value,placeholder:label});
  input.setAttribute('aria-label',label);
  if (max) Object.assign(input,{type:'number',min:1,max,step:1,inputMode:'numeric'});
  else input.maxLength=64;
  return input;
}

export function labeled(label,input) {
  const tag=node('label',label);
  tag.append(input);
  return tag;
}

export function toggle(label,pressed,action) {
  const item=button(label,action);
  item.setAttribute('aria-pressed',String(pressed));
  return item;
}

export function courseButton(app,to) {
  const b=button('Plot course to '+DESTINATIONS[to],()=>app.open('navigation',{to}));
  b.dataset.course=to;
  b.className='primary';
  return b;
}

/** Preview with the same voyage locks and model validation as the action.
 * Dynamic commands can be rebound to any of the controls in the form. */
export function order(ui,label,command,success,{primary=true,inputs=[],confirm,quote}={}) {
  const read=()=>typeof command==='function'?command():command;
  const b=button(label,()=>{
    if (confirm && !window.confirm(confirm)) return;
    const cmd=read();
    if (ui.app.act('genesis',{command:cmd})) success(cmd);
  });
  const detail=hint('');
  detail.setAttribute('role','status');
  b.dataset.op=read().op;
  if (primary) b.className='primary';
  function refresh() {
    const cmd=read(), preview=previewOrder(ui.app.v,cmd);
    b.disabled=!preview.ok;
    detail.textContent=preview.reason ?? quote?.(preview,cmd) ?? '';
    detail.hidden=!detail.textContent;
    detail.className=preview.ok?'g-hint':'danger';
  }
  for (const input of inputs) input.addEventListener('input',refresh);
  refresh();
  return block('g-command',b,detail);
}

export const tenderTitle=g=>node('h3','Landing tender · Aboard / '+(g.colonies.proxima?'capacity':'required'));

export function stock(g,report=null) {
  const header=block('g-stock');
  const value=(label,n,limit,delta,short=false)=>{
    const cell=block('g-stock-item',node('span',label),node('b',number(n)));
    const meter=node('progress');
    meter.max=limit;
    meter.value=n;
    meter.setAttribute('aria-label',label+' · '+n+' of '+limit);
    cell.append(meter);
    if (delta!=null) cell.append(node('span',delta,'g-delta'));
    if (short) cell.classList.add('g-low');
    header.append(cell);
  };
  if (!report) {
    for (const key of ['people',...RESOURCES]) {
      const people=key==='people', count=people?g.colonists:g.hold[key], target=tenderTarget(g,key);
      value(people?'Settlers':key,count,target,'/ '+target,!g.colonies.proxima && count<target);
    }
  } else {
    for (const key of RESOURCES) {
      const {stock,rates,incoming,shortages}=report;
      value(key,stock[key],DEPOT_LIMIT,signed(rates[key]),shortages.includes(key) || rates[key]<0);
      header.lastChild.title=key+' · '+stock[key]+' stored, '+incoming[key]+' inbound, '+signed(rates[key])+' next month before freight';
    }
  }
  return header;
}

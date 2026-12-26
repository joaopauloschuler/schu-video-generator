import { button, node } from './yard-ui.mjs';
import { ACCORDS } from './universe-genesis.mjs';
import { MACHINES } from './universe-vault.mjs';

export const ENDINGS={
  exchange:{
    title:'Anchor a trade gate',landmark:'Mirror gate',
    offer:'Supply the ring with food and shielding. The gardeners stay at Ember and open their freight lanes.',
    open:'They have marked both ends of a direct trade lane on our sky map.',
    veil:'They agree to trade through a relay. The colonies stay off their charts.',
    ending:'The first cargo through the gate is a crate of soil. In it, the gardeners have written the history of a forest in pollen.',
  },
  stewardship:{
    title:'Welcome the garden ships',landmark:'Hanging gardens',
    offer:'Give the threatened families sanctuary above Proxima b. Their nurseries will serve both peoples.',
    open:'The fleet has traced our chart to Proxima. They ask permission to settle.',
    veil:'This invitation reveals Proxima to the refugees. Mars stays private.',
    ending:'The arks moor above the landing hub. Their first translation of our word “home” comes back in the plural.',
  },
  autonomy:{
    title:'Let the ring sail free',landmark:'Archive spindle',
    offer:'Help launch the gardens beyond Ember. The fleet chooses its own course and leaves a library of machine designs.',
    open:'The gardeners erase our sky map before they go.',
    veil:'Neither fleet will learn the other’s destination.',
    ending:'The gardens slip out of radio range. The last file we open holds plans for the machine that taught them to listen.',
  },
};

export function record(body,v) {
  const {accord}=v.genesis, path=ENDINGS[accord];
  body.append(node('h3',ACCORDS[accord].name+' · '+path.landmark),
    node('strong',v.genesis.colonies.proxima.name+' · Proxima b'),
    node('p',path.ending),node('p',path[v.contact.reply]),node('strong',ACCORDS[accord].effect));
}

export function installCouncil(app) {
  app.panel('council','The garden council',(body,choice)=>{
    const {v}=app;
    const back=()=>app.open('council');
    if (v.genesis.accord!=='none') {
      record(body,v);
      const home=button('Return to Proxima b',()=>app.open('navigation',{to:'proxima'}),'up');
      home.id='returnProxima';
      home.className='primary';
      body.append(node('p','Mirror drive online. All crossings are fuel free. In manual flight, tap Mirror or press M for a forward pulse.'),
        home,button('Stay in the gallery',app.close));
      return;
    }
    if (choice) {
      const path=ENDINGS[choice];
      const sign=button('Send our answer',()=>{
        if (app.act('accord',{accord:choice})) back();
      });
      sign.className='primary';
      sign.id='signAccord';
      body.append(node('strong',path.title),node('p',path.offer),node('p',path[v.contact.reply]),
        node('h3',ACCORDS[choice].name+' · '+path.landmark),
        node('p',ACCORDS[choice].effect+' This agreement is permanent.'),
        button('Consider other offers',back,'undo'),sign);
      return;
    }
    body.append(node('strong',MACHINES.at(-1).discovery),
      node('p',v.contact.reply==='open'?'Your map hangs in the chamber. They know the names of both our worlds.':
        'They know us only by our rhythm. Our homes are still hidden.'));
    for (const [id,path] of Object.entries(ENDINGS)) {
      const item=button(path.title,()=>app.open('council',id));
      const detail=path.offer+' '+ACCORDS[id].effect;
      item.dataset.accord=id;
      item.className='option';
      item.setAttribute('aria-label',path.title+' · '+detail);
      item.append(node('small',detail));
      body.append(item);
    }
  });
}

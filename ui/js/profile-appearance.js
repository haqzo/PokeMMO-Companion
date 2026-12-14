// Local-only appearance: existing MediaService and settings/backup.
// Keep original GIF bytes. Preview and display share the same crop geometry.
import { h, mount, icon, setting, saveSettings, post, modal, toast } from './core.js';
import { t } from './i18n.js';
const fresh=()=>({id:null,mime:null,x:50,y:50,zoom:100});
const mediaURL=id=>id&&/^[a-f0-9]{12}$/.test(id)?'/media/'+id:null;
function frame(slot,crop,src,interactive=false){
  const el=h('div',{class:'profile-art-frame '+slot,dataset:{profileArt:slot}});
  const fallback=h('span',{class:'profile-art-fallback','aria-hidden':'true'},icon(slot==='avatar'?'profile':'sparkle'));
  el.append(fallback);
  let img=null,ratio=slot==='avatar'?1:4,overflow={x:0,y:0};
  const paint=()=>{
    if(!img?.naturalWidth)return;
    const ar=img.naturalWidth/img.naturalHeight,z=crop.zoom/100;
    const width=Math.max(100,ar/ratio*100)*z,height=Math.max(100,ratio/ar*100)*z;
    overflow={x:width-100,y:height-100};
    Object.assign(img.style,{width:width+'%',height:height+'%',left:(100-width)*crop.x/100+'%',top:(100-height)*crop.y/100+'%'});
    fallback.hidden=true;
  };
  if(src&&(interactive||!setting('appearance.reduced_motion')||!['image/gif','image/webp'].includes(crop.mime))){
    img=h('img',{alt:'',draggable:'false',onload:paint,onerror:()=>{img.remove();fallback.hidden=false;}});
    el.append(img);img.src=src;
  }
  return {el,paint,overflow:()=>overflow,loaded:()=>!!img?.naturalWidth};
}
export function profileArt(slot,crop=(setting('profile.appearance')||{})[slot]){
  const value=crop||fresh();return frame(slot,value,mediaURL(value.id)).el;
}
function readImage(file){
  return new Promise((resolve,reject)=>{
    if(!file||file.size>5*1024*1024||!['image/png','image/jpeg','image/gif','image/webp'].includes(file.type)){
      reject(new Error(t('profile.art_file')));return;
    }
    const reader=new FileReader();
    reader.onerror=()=>reject(new Error(t('profile.art_file')));
    reader.onload=()=>{
      const img=new Image();
      img.onload=()=>img.naturalWidth>8192||img.naturalHeight>8192||img.naturalWidth*img.naturalHeight>32000000
        ?reject(new Error(t('profile.art_file'))):resolve(String(reader.result));
      img.onerror=()=>reject(new Error(t('profile.art_file')));
      img.src=String(reader.result);
    };
    reader.readAsDataURL(file);
  });
}
export async function editProfileArt(slot,redraw){
  if(!['avatar','banner'].includes(slot))return;
  const previous=(setting('profile.appearance')||{})[slot];
  const crop={...fresh(),...previous};
  let src=mediaURL(crop.id),file=null,serial=0,reading=false,saving=false,closed=false,removed=false,view;
  const host=h('div',{class:'profile-crop-preview'}),msg=h('div',{class:'small muted',role:'status'});
  const sliders={};
  function renderPreview(){
    view=frame(slot,crop,src,true);mount(host,view.el);
    const el=view.el;
    let drag=null;
    el.addEventListener('pointerdown',e=>{
      if(!src||!view.loaded()||e.button!==0)return;
      el.setPointerCapture(e.pointerId);drag={id:e.pointerId,x:e.clientX,y:e.clientY,cx:crop.x,cy:crop.y};
      e.preventDefault();
    });
    el.addEventListener('pointermove',e=>{
      if(!drag||drag.id!==e.pointerId)return;
      const rect=el.getBoundingClientRect(),o=view.overflow();
      if(o.x>0)crop.x=Math.round(Math.max(0,Math.min(100,drag.cx-(e.clientX-drag.x)*10000/(rect.width*o.x))));
      if(o.y>0)crop.y=Math.round(Math.max(0,Math.min(100,drag.cy-(e.clientY-drag.y)*10000/(rect.height*o.y))));
      sync();
    });
    for(const ev of ['pointerup','pointercancel','lostpointercapture'])el.addEventListener(ev,()=>drag=null);
  }
  function sync(){for(const k of Object.keys(sliders)){sliders[k].value=String(crop[k]);}view?.paint();}
  const picker=h('input',{class:'input',type:'file',accept:'image/png,image/jpeg,image/gif,image/webp','aria-label':t('profile.art_choose'),dataset:{profileArtFile:slot},
    onchange:async e=>{
      const chosen=e.target.files?.[0];if(!chosen)return;
      const seq=++serial;reading=true;msg.textContent=t('common.loading');
      try{
        const data=await readImage(chosen);if(closed||seq!==serial)return;
        file=chosen;src=data;Object.assign(crop,{x:50,y:50,zoom:100,mime:chosen.type});removed=false;renderPreview();sync();msg.textContent=chosen.name;
      }catch(err){if(!closed&&seq===serial)msg.textContent=err.message;}
      finally{if(seq===serial)reading=false;}
    }});
  const controls=[['zoom',100,300,'profile.art_zoom'],['x',0,100,'profile.art_x'],['y',0,100,'profile.art_y']].map(([key,min,max,label])=>{
    const input=sliders[key]=h('input',{type:'range',min,max,step:1,value:crop[key],'aria-label':t(label),dataset:{cropControl:key},oninput:e=>{crop[key]=Number(e.target.value);view?.paint();}});
    return h('label',{class:'profile-crop-control'},h('span',null,t(label)),input);
  });
  const body=h('div',{class:'stack profile-crop-editor'},h('p',{class:'small muted'},t('profile.art_help')),picker,host,controls,
    h('div',{class:'row wrap'},h('button',{class:'btn ghost small',onclick:()=>{Object.assign(crop,{x:50,y:50,zoom:100});sync();}},t('common.reset')),
      h('button',{class:'btn ghost small',onclick:()=>{serial++;reading=false;file=null;src=null;removed=true;picker.value='';Object.assign(crop,fresh());renderPreview();sync();msg.textContent='';}},t('common.remove'))),msg);
  renderPreview();
  const result=await modal({title:t('profile.art_'+slot),body,wide:true,onClose:()=>{closed=true;serial++;},actions:[
    {label:t('common.cancel'),value:false,kind:'ghost'},
    {label:t('common.save'),value:true,kind:'primary',handler:async()=>{
      if(saving||reading)return false;
      if(!removed&&!src){msg.textContent=t('profile.art_choose');return false;}
      saving=true;picker.disabled=true;let next=removed?null:{...crop};
      try{
        if(file){
          const uploaded=await post('/api/media',{filename:file.name,data_b64:src.split(',')[1],label:'Profile '+slot});
          if(closed)return false;
          next={...crop,id:uploaded.id,mime:uploaded.mime};
        }
        await saveSettings({'profile.appearance':{...(setting('profile.appearance')||{}),[slot]:next}});
        return true;
      }catch(e){msg.textContent=e.message;return false;}
      finally{saving=false;picker.disabled=false;}
    }}]});
  if(result===true)redraw();
}

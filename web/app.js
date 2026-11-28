'use strict';
const $=id=>document.getElementById(id);
const paths={
 film:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16m10-16v16M3 9h4m-4 5h4m10-5h4m-4 5h4"/>',
 layers:'<path d="m3 8 9-5 9 5-9 5zM3 12l9 5 9-5M3 16l9 5 9-5"/>',
 monitor:'<rect x="2" y="4" width="20" height="14" rx="2"/><path d="M8 21h8m-4-3v3"/>',
 cube:'<path d="m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5m-9 5v10"/>',
 expand:'<path d="M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6"/>',
 play:'<path d="m6 3 14 9-14 9z"/>',pause:'<path d="M6 4h4v16H6zm8 0h4v16h-4z"/>',
 prev:'<path d="M5 5v14m13 0L8 12l10-7z"/>',next:'<path d="M19 5v14M6 19l10-7L6 5z"/>',
 note:'<path d="M20 14v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h9M9 14l1-4 8-8 4 4-8 8-5 1z"/>',
 pin:'<path d="M6 3h12v18l-6-4-6 4z"/>',plus:'<path d="M12 4v16M4 12h16"/>',
 save:'<path d="M4 3h13l4 4v14H3V3zM7 3v6h10V3M7 21v-8h10v8"/>',
 strip:'<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M2 8h20M2 16h20M9 8v8m6-8v8"/>',
 back:'<path d="m15 5-7 7 7 7"/>',forward:'<path d="m9 5 7 7-7 7"/>',
 empty:'<path d="M21 15a2 2 0 0 1-2 2H9l-6 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2zM7 8h10M7 12h6"/>',
 trash:'<path d="M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/>'
};
function icon(name){return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">'+paths[name]+'</svg>';}
document.querySelectorAll('[data-icon]').forEach(e=>e.outerHTML=icon(e.dataset.icon));
const video=$('video'),scrub=$('scrub'),text=$('noteText');
const projectHeading=document.querySelector('.project h1');
const defaultHeading=projectHeading.cloneNode(true),defaultTitle=document.title;
let fps=24,total=144,frame=0,mode='render',version='',shots=[],active=-1,notes=[],drafts=[],anchor=null;
let grid=false,opening=false;
let cutIn=0,cutOut=0,playingCut=false,exporting=false;
let revisionRequest=0,mediaRequest=0,saving=false,ready=false,editingTime=false,displayedFrame=null;
const pad=n=>String(n).padStart(2,'0');
const tc=f=>[Math.floor(f/(fps*60)),Math.floor(f/fps)%60,f%fps].map(pad).join(':');
async function json(url,options){
 const response=await fetch(url,options);
 if(!response.ok){let error={};try{error=await response.json();}catch{}throw Error(error.error||'Сервер недоступен');}
 return response.json();
}
function say(msg){$('message').textContent=msg;}
let projectInstance;
function key(){return 'forest-flight-'+projectInstance+'-'+version;}
function persist(){
 try{localStorage.setItem(key(),JSON.stringify({drafts,text:text.value,anchor,category:$('category').value}));}
 catch{say('Браузер не смог сохранить черновик. Сохраните пакет в проект.');}
}
function restore(){
 let cached={};
 try{cached=JSON.parse(localStorage.getItem(key())||'{}')||{};}catch{}
 const saved=new Set(notes.map(n=>n.id));
 drafts=(Array.isArray(cached.drafts)?cached.drafts:[]).filter(d=>d&&typeof d.text==='string'&&!saved.has(d.id));
 text.value=cached.text||'';
 anchor=Number.isInteger(cached.anchor)?cached.anchor:null;
 $('category').value=cached.category||'Камера';
}
function updateControls(){
 $('camera').disabled=!ready||opening;
 for(const id of ['markIn','markOut','clipPlay','cut'])$(id).disabled=!ready||exporting;
 $('add').disabled=!ready||saving||!text.value.trim();
 $('save').disabled=!ready||saving||!drafts.length;
 $('version').disabled=saving;
 $('save').querySelector('span').textContent=saving?'Сохранение…':drafts.length?'Сохранить пакет · '+drafts.length:'Сохранить пакет';
}
function update(f){
 frame=Math.max(0,Math.min(total-1,f));
 scrub.value=frame;
 scrub.style.setProperty('--pct',(frame/Math.max(1,total-1)*100)+'%');
 if(!editingTime)$('tc').value=tc(frame);
 $('frame').textContent='Кадр '+(frame+1)+' / '+total;
 $('stamp').textContent=tc(anchor??frame);
 const i=shots.findIndex(s=>s.start<=frame&&frame<=s.end);
 if(i<0||i===active)return;
 active=i;
 $('burnShot').textContent='ПЛАН '+pad(i+1);
 $('shotPosition').textContent=pad(i+1)+' / '+pad(shots.length);
 $('backShot').disabled=i===0;
 $('forwardShot').disabled=i===shots.length-1;
 const strip=$('strip');
 [...strip.children].forEach((card,n)=>card.setAttribute('aria-current',String(i===n)));
 const card=strip.children[i];
 if(card){
  const rect=card.getBoundingClientRect(),view=strip.getBoundingClientRect();
  if(rect.left<view.left||rect.right>view.right)strip.scrollLeft+=rect.left-view.left-12;
 }
}
function seek(f){
 playingCut=false;
 video.pause();
 displayedFrame=null;
 update(f);
 if(video.readyState>=1)video.currentTime=(frame+.25)/fps;
}
function setMedia(){
 const token=++mediaRequest;
 const target=frame;
 const resume=!video.paused;
 ready=false;updateControls();
 video.pause();
 video.muted=true;
 video.onloadedmetadata=()=>{
  if(token!==mediaRequest)return;
  seek(target);ready=true;updateControls();
  if(resume)video.play().catch(e=>say(e.message));
 };
 video.onerror=()=>{ready=false;updateControls();say('Не удалось открыть видео. Проверьте файл выбранной версии.');};
 video.src='/renders/'+version+'/preview.mp4';
 video.load();
}
$('camera').onclick=async()=>{
 capture();video.pause();opening=true;updateControls();say('Открываю кадр в Blender…');
 try{
  await json('/api/camera',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version,frame:frame+1})});
  say('Рабочий дубль открыт в Blender. Управление — во вкладке «Полёт».');
 }catch(e){say(e.message);}
 finally{opening=false;updateControls();}
};
$('gridToggle').onclick=()=>{
 grid=!grid;
 $('screen').classList.toggle('gridded',grid);$('gridToggle').setAttribute('aria-pressed',String(grid));
};
function paintStrip(){
 const strip=$('strip');strip.replaceChildren();
 shots.forEach((s,i)=>{
  const card=document.createElement('button');
  card.className='shot';
  card.innerHTML='<span class="thumb"><img alt=""><small></small></span><span class="shottitle"></span>';
  card.querySelector('img').src='/renders/'+version+'/thumbs/'+pad(s.id)+'.jpg';
  card.querySelector('small').textContent=tc(s.start);
  card.querySelector('.shottitle').textContent=pad(i+1)+' · '+s.title;
  card.title=s.title+' · '+s.location;
  card.onclick=()=>seek(s.start);
  strip.append(card);
 });
 active=-1;update(frame);
}
function paintNotes(){
 const list=$('notes'),pins=$('pins');
 list.replaceChildren();pins.replaceChildren();
 const rows=[...notes.filter(n=>n.version===version).map(n=>({...n,saved:true})),...drafts].sort((a,b)=>a.frame-b.frame);
 $('noteCount').textContent=rows.length;
 $('draftCount').textContent=drafts.length?'В пакете: '+drafts.length:'';
 if(!rows.length){
  const empty=document.createElement('div');empty.className='empty';
  empty.innerHTML=icon('empty')+'<p>Здесь появятся ваши замечания к кадрам.</p>';
  list.append(empty);
 }
 for(const n of rows){
  const row=document.createElement('div');row.className='nrow';
  const meta=document.createElement('div');meta.className='nmeta';
  const jump=document.createElement('button');jump.textContent=tc(n.frame);jump.onclick=()=>seek(n.frame);
  const cat=document.createElement('span');cat.textContent=n.category;
  meta.append(jump,cat);
  if(n.saved){
   const status=document.createElement('span');status.className='saved';status.textContent='Сохранено';meta.append(status);
  }else{
   const del=document.createElement('button');del.className='del';del.title='Убрать из пакета';del.setAttribute('aria-label',del.title);del.innerHTML=icon('trash');del.disabled=saving;
   del.onclick=()=>{drafts=drafts.filter(d=>d.id!==n.id);persist();paintNotes();say('');};
   meta.append(del);
  }
  const p=document.createElement('p');p.textContent=n.text;row.append(meta,p);list.append(row);
  const pin=document.createElement('b');pin.style.left=n.frame/Math.max(1,total-1)*100+'%';pins.append(pin);
 }
 updateControls();
}
async function loadVersion(v){
 const token=++revisionRequest;
 video.pause();
 ready=false;updateControls();
 try{
  const [s,all]=await Promise.all([json('/renders/'+v+'/shots.json'),json('/api/notes')]);
  if(token!==revisionRequest)return;
  version=v;shots=s;notes=all;restore();say('');
  if(shots[0]?.projectTitle){
   projectHeading.textContent=shots[0].projectTitle;
   document.title=shots[0].projectTitle+' · Монтажная';
  }else{
   projectHeading.replaceChildren(...defaultHeading.cloneNode(true).childNodes);
   document.title=defaultTitle;
  }
  total=shots[shots.length-1].end+1;
  playingCut=false;
  let marks={};
  try{marks=JSON.parse(localStorage.getItem('cut-'+key()))||{};}catch{}
  cutIn=Number.isInteger(marks.first)?Math.max(0,Math.min(total-1,marks.first)):0;
  cutOut=Number.isInteger(marks.last)?Math.max(cutIn,Math.min(total-1,marks.last)):total-1;
  refreshCut();
  scrub.max=total-1;$('endTime').textContent='/ '+tc(total-1);
  frame=Math.min(frame,total-1);active=-1;
  const endings={one:'план',few:'плана',many:'планов',other:'плана'};
  $('shotTotal').textContent=shots.length+' '+endings[new Intl.PluralRules('ru').select(shots.length)];
  paintStrip();paintNotes();setMedia();
 }catch(e){say(e.message);}
}
$('version').onchange=e=>loadVersion(e.target.value);
function refreshCut(){
 $('inTime').textContent=tc(cutIn);
 $('outTime').textContent=tc(cutOut);
 $('cutBand').style.left=(100*cutIn/total)+'%';
 $('cutBand').style.width=(100*(cutOut-cutIn+1)/total)+'%';
 $('clipStatus').textContent=((cutOut-cutIn+1)/fps).toLocaleString('ru',{maximumFractionDigits:2})+' с';
 $('clipFile').hidden=true;
}
function markCut(start){
 capture();video.pause();playingCut=false;
 if(start){cutIn=frame;cutOut=Math.max(cutOut,frame);}
 else{cutOut=frame;cutIn=Math.min(cutIn,frame);}
 refreshCut();
 try{localStorage.setItem('cut-'+key(),JSON.stringify({first:cutIn,last:cutOut}));}catch{}
}
$('markIn').onclick=()=>markCut(true);
$('markOut').onclick=()=>markCut(false);
$('clipPlay').onclick=()=>{
 if(playingCut&&!video.paused){video.pause();playingCut=false;return;}
 seek(cutIn);playingCut=true;video.play().catch(e=>say(e.message));
};
$('cut').onclick=async()=>{
 const source=version;
 exporting=true;updateControls();$('clipFile').hidden=true;$('clipStatus').textContent='Вырезаю…';
 try{
  const clip=await json('/api/clip',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({version:source,first:cutIn,last:cutOut})});
  if(source!==version)return;
  $('clipFile').href=clip.url;$('clipFile').download=clip.name;$('clipFile').hidden=false;
  $('clipStatus').textContent='Фрагмент сохранён';
 }catch(e){if(source===version)$('clipStatus').textContent=e.message;}
 finally{exporting=false;updateControls();}
};
function showPlaybackFrame(f){
 if(playingCut&&f>=cutOut){seek(cutOut);return;}
 displayedFrame=f;update(f);
}
function play(){if(ready){if(video.paused){if(frame===total-1)seek(0);video.play().catch(e=>say(e.message));}else video.pause();}}
$('play').onclick=play;video.onclick=play;
function playbackButton(){
 const playing=!video.paused&&!video.ended;
 $('play').innerHTML=icon(playing?'pause':'play');
 $('play').setAttribute('aria-label',playing?'Пауза':'Воспроизвести');$('play').title=$('play').getAttribute('aria-label')+' (пробел)';
}
video.onplay=playbackButton;video.onpause=playbackButton;
video.onended=()=>{update(total-1);playbackButton();};
if(video.requestVideoFrameCallback){
 const onFrame=(_,m)=>{
  if(!video.paused&&!video.seeking){showPlaybackFrame(Math.round(m.mediaTime*fps));}
  video.requestVideoFrameCallback(onFrame);
 };
 video.requestVideoFrameCallback(onFrame);
}else video.ontimeupdate=()=>{if(!video.paused)showPlaybackFrame(Math.floor(video.currentTime*fps));};
scrub.oninput=()=>seek(Number(scrub.value));
$('prev').onclick=()=>seek(frame-1);$('next').onclick=()=>seek(frame+1);
$('backShot').onclick=()=>seek(shots[Math.max(0,active-1)].start);
$('forwardShot').onclick=()=>seek(shots[Math.min(shots.length-1,active+1)].start);
$('tc').onfocus=e=>{video.pause();editingTime=true;e.target.select();};
$('tc').onblur=()=>{
 const m=/^(\d{1,2}):(\d{2}):(\d{2})$/.exec($('tc').value);
 editingTime=false;
 if(m&&Number(m[2])<60&&Number(m[3])<fps){seek((Number(m[1])*60+Number(m[2]))*fps+Number(m[3]));}
 else{update(frame);say('Введите таймкод в формате ММ:СС:КК.');}
};
$('tc').onkeydown=e=>{if(e.key==='Enter')e.target.blur();};
$('full').onclick=async()=>{
 try{
  if(document.fullscreenElement)await document.exitFullscreen();
  else if($('screen').requestFullscreen)await $('screen').requestFullscreen();
  else if(video.webkitEnterFullscreen)video.webkitEnterFullscreen();
 }catch(e){say(e.message);}
};
function capture(){
 if(!video.paused)seek(displayedFrame??frame);
}
text.onfocus=capture;
text.oninput=()=>{capture();if(text.value&&anchor===null)anchor=frame;if(!text.value)anchor=null;update(frame);persist();updateControls();};
$('category').onchange=persist;
$('composer').onsubmit=e=>{
 e.preventDefault();
 if(!ready||saving||!text.value.trim())return;
 drafts.push({id:crypto.randomUUID(),frame:anchor??frame,category:$('category').value,text:text.value.trim()});
 anchor=null;text.value='';persist();update(frame);paintNotes();say('');
};
$('save').onclick=async()=>{
 if(saving||!drafts.length)return;
 saving=true;paintNotes();say('');
 try{
  const sent=drafts.slice(0,500);
  notes=await json('/api/notes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({version,notes:sent})});
  const ids=new Set(sent.map(n=>n.id));drafts=drafts.filter(n=>!ids.has(n.id));persist();
  say('Сохранено в проекте: '+sent.length+'.');
 }catch(e){say('Не удалось сохранить пакет. '+e.message);}
 finally{saving=false;paintNotes();}
};
document.addEventListener('keydown',e=>{
 if(e.target.closest('input,textarea,select,button')||e.altKey||e.metaKey||e.ctrlKey||!ready)return;
 if(!exporting&&(e.code==='KeyI'||e.code==='KeyO')){e.preventDefault();markCut(e.code==='KeyI');}
 if(e.code==='Space'){e.preventDefault();play();}
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();seek(frame+(e.key==='ArrowLeft'?-1:1));}
});
(async()=>{
 try{
  const p=await json('/api/project');projectInstance=p.instance;fps=p.fps;total=p.frames;scrub.max=total-1;
  if(!p.versions.length)throw Error('Рендер ещё не готов.');
  for(const v of p.versions){const o=document.createElement('option');o.value=v;o.textContent='Версия '+v.slice(1);$('version').append(o);}
  const query=new URLSearchParams(location.search);
  const requested=query.get('v');
  const initial=p.versions.includes(requested)?requested:p.versions[p.versions.length-1];
  if(query.get('grid')==='1')$('gridToggle').click();
  $('version').value=initial;await loadVersion(initial);
 }catch(e){say(e.message);}
})();

// Keep the playhead and draft notes in place when Blender finishes a take.
setInterval(async()=>{
 if(document.hidden)return;
 try{
  const {versions}=await json('/api/project');
  for(const v of versions){
   if([...$('version').options].some(o=>o.value===v))continue;
   $('version').add(new Option('Версия '+v.slice(1),v));
   say('Готов новый дубль · версия '+v.slice(1)+'. Выберите его над плеером.');
  }
 }catch{}
},4000);

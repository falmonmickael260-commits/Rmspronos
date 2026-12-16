const expiry=Number(document.body.dataset.end)*1000;
if(expiry){
 function check(){
 if(Date.now()>=expiry){document.body.replaceChildren();location.replace('/abonnements')}
 }
 setInterval(check,500);window.addEventListener('pageshow',check);
 document.addEventListener('visibilitychange',check);
}
const daily=document.getElementById('daily');
if(daily){
 const fields=daily.querySelectorAll('[role=timer] span');
 const offset=Number(daily.dataset.now)-Date.now();
 function tick(){
  const left=Math.ceil((Number(daily.dataset.kick)-Date.now()-offset)/1000);
  if(left<=0){daily.remove();return}
  const values=[Math.floor(left/3600),Math.floor(left/60)%60,left%60];
  fields.forEach((field,i)=>field.textContent=String(values[i]).padStart(2,'0'));
  setTimeout(tick,1000);
 }
 tick();
}
const compose=document.querySelector('#compose');
if(compose){
 const f=compose.elements;
 const put=(id,t)=>document.getElementById(id).textContent=t;
 function preview(){
  const date=f.kick.value;
  put('category',f.sport.value+' · '+f.cat.value+(f.daily.checked?' ★':''));
  put('match',f.title.value||'Votre rencontre');
  put('when',[f.league.value,date?date.slice(0,10).split('-').reverse().join('/')+' · '+date.slice(11)+' (Paris)':'Horaire à définir'].filter(Boolean).join(' · '));
  put('choice',f.selection.value||'Votre sélection');
  put('price',f.odds.value.replace('.',',')||'—');
  put('analysis',f.body.value||'Votre analyse apparaîtra ici.');
  put('audience',f.public.checked?'Visible sur l’accueil sans inscription.':'Réservé aux abonnés VIP.');
 }
 preview();
 compose.addEventListener('input',preview);
 compose.addEventListener('submit',e=>{
  if(!f.title.value.trim()){e.preventDefault();f.title.focus();return}
  if(f.odds.value && (!f.odds.validity.valid || Number(f.odds.value.replace(',','.'))<1)){e.preventDefault();alert('Cote requise à partir de 1,00 ou laissez le champ vide.');return}
  if(e.submitter?.value!=='draft'&&!f.body.value.trim()){e.preventDefault();f.body.focus();return}
  if(e.submitter?.value==='draft'&&f.edit.value&&e.submitter.textContent.includes('Dépublier')&&!confirm('Retirer ce prono des pages publiques et VIP ?'))e.preventDefault();
 });
}
document.querySelectorAll('[data-confirm]').forEach(form=>form.onsubmit=()=>confirm(form.dataset.confirm));
const search=document.querySelector('#search');
if(search){
 const filter=()=>{
  const cat=document.querySelector('#filterCat')?.value;
  const state=document.querySelector('#state')?.value;
  const entries=[...document.querySelectorAll('.entry')];
  entries.forEach(row=>row.hidden=!row.textContent.toLowerCase().includes(search.value.trim().toLowerCase())||!!(cat&&row.dataset.cat!==cat)||!!(state&&!row.dataset.state.includes(state)));
  document.querySelector('#none').hidden=!entries.length||entries.some(row=>!row.hidden);
 };
 document.addEventListener('input',filter);filter();
}
function hundredths(value,max){
 const raw=value.trim().replace(',','.');
 if(!/^[0-9]{1,7}([.][0-9]{1,2})?$/.test(raw))return null;
 const [a,b='']=raw.split('.');
 const n=Number(a)*100+Number(b.padEnd(2,'0'));
 return n<=max?n:null;
}
if(compose){
 const rate=compose.elements.rate;
 function showRate(){
  const n=hundredths(rate.value,10000);
  const invalid=rate.value!==''&&n===null;
  rate.setCustomValidity(invalid?'Saisissez de 0 à 100 %, avec deux décimales au maximum.':'');
  document.getElementById('ratePreview').textContent=invalid?rate.validationMessage:n===null?'':'Simulation · '+rate.value+' % du solde personnel';
 }
 rate.addEventListener('input',showRate);
 compose.addEventListener('submit',e=>{if(!rate.reportValidity())e.preventDefault()});
 showRate();
}
const balance=document.querySelector('#balance');
if(balance){
 const euro=new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR'});
 function simulate(){
  const cents=hundredths(balance.value,999999999);
  const pct=hundredths(document.querySelector('#portion').value,10000);
  const total=cents===null||pct===null?null:Math.floor(cents*pct/10000);
  document.getElementById('stake').textContent=total===null?'—':euro.format(total/100);
  document.getElementById('remaining').textContent=total===null?'—':euro.format((cents-total)/100);
 }
 document.addEventListener('input',simulate);simulate();
}
const carousel=document.querySelector('.carousel');
if(carousel && carousel.querySelector('.arrows')){
 const track=carousel.querySelector('.slides'),controls=carousel.querySelector('.arrows');
 const [prev,next,pause]=controls.querySelectorAll('button');
 const reduce=matchMedia('(prefers-reduced-motion: reduce)');
 const size=track.children.length;
 let stopped=reduce.matches,timer;
 try{if(localStorage.getItem('rms-motion')==='off')stopped=true}catch{}
 window.addEventListener('motionoff',()=>{stopped=true;run()});
 const index=()=>Math.round(track.scrollLeft/track.clientWidth);
 function move(step){
  track.scrollTo({left:((index()+step+size)%size)*track.clientWidth,behavior:reduce.matches||document.body.classList.contains('still')?'instant':'smooth'});
 }
 function run(){
  clearInterval(timer);
  carousel.classList.toggle('paused',stopped||document.hidden);
  pause.textContent=stopped?'Lecture':'Pause';
  if(!stopped&&!document.hidden)timer=setInterval(()=>move(1),4500);
 }
 function stop(){stopped=true;run()}
 controls.hidden=false;
 track.addEventListener('scroll',()=>controls.querySelector('output').textContent=(index()+1)+' / '+size);
 track.addEventListener('pointerdown',stop);
 prev.onclick=()=>{stop();move(-1)};
 next.onclick=()=>{stop();move(1)};
 pause.onclick=()=>{stopped=!stopped;run()};
 document.addEventListener('visibilitychange',run);
 run();
}
if (carousel && window.IntersectionObserver) {
 const observer=new IntersectionObserver(entries=>{
   for (const e of entries) e.target.classList.toggle('visible',e.intersectionRatio>.55);
 },{threshold:.55});
 carousel.querySelectorAll('.slide').forEach(s=>observer.observe(s));
}

// Les onglets en arrière-plan ne téléchargent pas le journal.
const journal = document.querySelector('#actualites[data-feed]');
if (journal) {
 let last = Date.now(), busy = false;
 const list = journal.querySelector('[data-news-list]');
 let previous = list.innerHTML, etag = '';
 async function updateJournal() {
  if (busy || document.hidden || Date.now()-last < 60000 || list.contains(document.activeElement)) return;
  busy = true;
  try {
   const response = await fetch(journal.dataset.feed, {
    credentials: 'omit', cache: 'no-store', signal: AbortSignal.timeout(12000),
    headers: etag ? {'If-None-Match': etag} : {}
   });
   if (response.status === 304) { last = Date.now(); return; }
   if (!response.ok) return;
   const page = new DOMParser().parseFromString(await response.text(), 'text/html');
   const next = page.querySelector('[data-news-list]');
   if (!next || list.contains(document.activeElement)) return;
   journal.querySelector('[data-status]').textContent = page.querySelector('[data-status]').textContent.trim();
   if (next.innerHTML !== previous) {
    previous = next.innerHTML;
    list.replaceChildren(...next.childNodes);
    window.ScrollTrigger?.refresh();
   }
   etag = response.headers.get('ETag');
   last = Date.now();
  } catch { /* Conserver les actualités affichées en cas de coupure. */ }
  finally { busy = false; }
 }
 setInterval(updateJournal, 120000);
 document.addEventListener('visibilitychange', updateJournal);
}

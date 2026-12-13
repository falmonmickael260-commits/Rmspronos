(()=>{
 const $=s=>document.querySelector(s), all=s=>Array.from(document.querySelectorAll(s));
 const media=matchMedia('(prefers-reduced-motion: reduce)');
 const fx=$('#fx');
 let off=media.matches,first=true;
 try{off ||= localStorage.getItem('rms-motion')==='off';first=!sessionStorage.getItem('rms-intro');sessionStorage.setItem('rms-intro','1')}catch{}
 document.body.classList.toggle('still',off);
 if(!window.anime)return;
 fx.hidden=media.matches;
 fx.textContent=off?'Activer les animations':'Désactiver les animations';
 function toggle(value){
  off=value;
  document.body.classList.toggle('still',off);
  fx.textContent=off?'Activer les animations':'Désactiver les animations';
  if(off){
   window.dispatchEvent(new Event('motionoff'));
   [...anime.running].forEach(anim=>{anim.seek(anim.duration);anim.pause()});
   $('#loader')?.remove();
  }
 }
 fx.onclick=()=>{toggle(!off);try{localStorage.setItem('rms-motion',off?'off':'on')}catch{}};
 media.addEventListener('change',()=>{fx.hidden=media.matches;toggle(true)});
 const intro=!off&&first&&$('.hero')&&!location.hash;
 const delay=intro?2820:0;
 if(intro){
  const loader=$('#loader');
  loader.classList.add('play');
  setTimeout(()=>loader.remove(),3300);
  anime.timeline({easing:'easeOutExpo'})
   .add({targets:'.slashes u',translateY:[48,0],opacity:[0,1],delay:anime.stagger(60),duration:490},480)
   .add({targets:'.word',clipPath:['inset(0 100% 0 0)','inset(0 0% 0 0)'],duration:600},610)

   .add({targets:loader,clipPath:['polygon(0% 0,120% 0,100% 100%,0% 100%)','polygon(0% 0,0% 0,-20% 100%,0% 100%)'],duration:425},2730);
  const c=$('#kickoff').getContext('2d'),tau=Math.PI*2;
  // Quadratic flights with successively lower launch speeds on wet grass.
  const sphere=new Image();
  sphere.src='/static/leather.webp';
  const signature=$('.signature'),motto=$('.motto'),tennis=$('.tennis');
  const start=performance.now();
  function frame(now){
   const t=Math.max(0,(now-start)/1000);
   if(t>3.3||!loader.isConnected)return;
   const f=Math.min(1,Math.max(0,(t-.90)/1.20));
   const travel=f*(1.55-.55*f);
   const length=signature.offsetWidth,diameter=tennis.offsetWidth||1;
   const distance=(length+diameter*1.35)*travel;
   tennis.style.opacity=Math.min(1,f*12);
   tennis.style.transform='translateX('+(distance-diameter)+'px)';
   const spin=Math.floor(distance*36/(Math.PI*diameter))%36;
   tennis.style.backgroundPosition=(spin%6*20)+'% '+(Math.floor(spin/6)*20)+'%';
   motto.style.clipPath='inset(0 '+Math.max(0,length-distance+diameter*.65)+'px 0 0)';
   c.clearRect(0,0,900,580);c.save();c.translate(450,405);
   const u=t-.48, h=u<0?1500*(.48*.48-t*t):u<.55?1500*u*(.55-u):u<.8?1500*(u-.55)*(.8-u):u<.91?1500*(u-.8)*(.91-u):0;
   const x=-168*Math.pow(Math.max(0,1-t/1.53),2);
   c.save();c.translate(x+8,1);c.scale(1+h/300,.128+h/1750);
   const shadow=c.createRadialGradient(0,0,0,0,0,182);
   shadow.addColorStop(0,'#00030b');shadow.addColorStop(.44,'#01050ded');shadow.addColorStop(1,'#01031300');
   c.globalAlpha=1/(1+h/95);c.fillStyle=shadow;c.fillRect(-182,-182,364,364);c.restore();
   if(sphere.naturalWidth){
    const i=Math.min(35,Math.floor(t*22));
    const squash=.062*Math.exp(-Math.abs(u)*48)+.03*Math.exp(-Math.abs(u-.55)*52);
    c.save();c.translate(x,-127*(1-squash)-h);c.scale(1+squash*.65,1-squash);
    c.drawImage(sphere,(i%6)*256,Math.floor(i/6)*256,256,256,-131,-131,262,262);
    c.restore();
   }
   for(const hit of [0,.55]){
    const age=u-hit;
    if(age<0||age>.55)continue;
    for(let i=0;i<95;i++){
     const v=(103+(i*79)%424)*(hit?.58:1);
     const y=age*(1030*age-v);
     if(y>0)continue;
     const dx=Math.cos(i*44.3);
     c.globalAlpha=(1-age/.55)*(.25+.7*Math.abs(dx));
     c.fillStyle=i%4?'#ddf8ff':'#83d0ff';
     c.beginPath();c.ellipse((hit?-18:-80)+dx*(42+age*(210+i%7*39)),y,1+i%3*.55,1+i%5*.6,dx*.7,tau*0,tau);c.fill();
    }
   }
   c.restore();
   requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
 }
 const enter=(targets,d=0)=>anime({targets,translateY:[18,0],opacity:[0,1],duration:530,delay:anime.stagger(64,{start:d}),easing:'easeOutCubic',complete:a=>a.animatables.forEach(({target:t})=>{t.style.removeProperty('transform');t.style.removeProperty('opacity')})});
 if(!off)enter('.hero small,.headline,.hero p,.hero .actions,.sportbar a',delay);
 const canvas=$('#trails');
 if(canvas&&!off){
  const ctx=canvas.getContext('2d');
  const motes=Array.from({length:76},(_,i)=>({x:Math.random(),y:Math.random(),s:Math.random()*.55+.25,line:i%9===0}));
  let start=performance.now()+delay;
  function paint(now){
   const t=(now-start)/1000;
   if(t<0){requestAnimationFrame(paint);return}
   const w=canvas.clientWidth,h=canvas.clientHeight;
   if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
   ctx.clearRect(0,0,w,h);
   if(off||t>=4.8)return;
   for(const p of motes){
    const x=(p.x*w+t*110*p.s)%w,y=(p.y*h-t*55*p.s+h*2)%h;
    if(w>700?x<w*.36:y>w*.46)continue;
    ctx.globalAlpha=Math.min(1,4.8-t,t*3)*p.s;
    if(p.line){
     const len=w*.11;
     const grad=ctx.createLinearGradient(x-len,y+len*.5,x,y);
     grad.addColorStop(0,'transparent');grad.addColorStop(.9,'#52baff');grad.addColorStop(1,'#e5ffff');
     ctx.strokeStyle=grad;ctx.beginPath();ctx.moveTo(x-len,y+len*.5);ctx.lineTo(x,y);ctx.stroke();
    }else{ctx.fillStyle='#8cdcff';ctx.fillRect(x,y,2,2)}
   }
   requestAnimationFrame(paint);
  }
  requestAnimationFrame(paint);
 }
 const reveal=new IntersectionObserver(items=>{
  for(const item of items)if(item.isIntersecting){
   reveal.unobserve(item.target);if(off)continue;
   const el=item.target;
   if(el.matches('.scoreboard')){
    anime({targets:el.querySelectorAll('progress'),scaleX:[0,1],duration:920,easing:'easeOutCubic',delay:anime.stagger(70)});
   }
   enter(el.matches('.grid,.metrics,.scoreboard,.plans')?[...el.children]:el);
  }
 },{threshold:0.03});
 all('.grid,.metrics,.scoreboard,.plans,.tip,.entry,.login,.empty,#daily,.editor>aside .preview,#suivi>small').forEach(el=>reveal.observe(el));
 const track=$('.slides');
 if(track){
  const observer=new IntersectionObserver(entries=>{
   for(const entry of entries)if(!off&&entry.isIntersecting&&entry.intersectionRatio>.55){
    const el=entry.target;
    const ring=el.querySelector('.ring'),mark=el.querySelector('.stamp');
    const parts=el.querySelectorAll('.orbit,.ring,.stamp,.matchcopy,.verdict');
    anime.remove(parts);
    anime({targets:el.querySelector('.orbit'),rotate:[-150,0],duration:1350,easing:'easeOutQuart'});
    anime({targets:[ring,mark],strokeDashoffset:[anime.setDashoffset,0],delay:anime.stagger(275),duration:620,easing:'easeOutCubic'});
    anime({targets:el.querySelector('.matchcopy'),opacity:[0,1],translateX:[-18,0],duration:550,easing:'easeOutQuart'});
    anime({targets:el.querySelector('.verdict'),opacity:[0,1],scale:[1.25,1],duration:450,delay:200,easing:'easeOutBack'});
   }
  },{threshold:[0,.56]});
  all('.slide').forEach(el=>observer.observe(el));
 }
 const preview=$('.preview');
 if(preview)document.querySelectorAll('.choices input,.switch input').forEach(el=>el.addEventListener('change',()=>{
  if(off)return;
  anime.remove(preview);anime({targets:preview,translateY:[-5,0],duration:300,easing:'easeOutCubic'});
 }));
})();

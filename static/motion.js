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
  const unit=v=>v.map(x=>x/Math.hypot(...v));
  const mix=(a,b,t)=>unit(a.map((x,i)=>x+(b[i]-x)*t));
  // Truncate an icosahedron, then project its curved seams onto the sphere.
  const phi=(1+Math.sqrt(5))/2,V=[];
  for(const a of [-1,1])for(const b of [-phi,phi])V.push([0,a,b],[a,b,0],[b,0,a]);
  const faces=[],seams=[];
  V.forEach((v,i)=>{
   const near=V.filter(w=>Math.abs(Math.hypot(...w.map((x,j)=>x-v[j]))-2)<.01);
   const zero=v.indexOf(0),j=(zero+1)%3,k=(zero+2)%3;
   const angle=w=>Math.atan2((w[j]*v[k]-w[k]*v[j])/Math.hypot(...v),w[zero]);
   near.sort((a,b)=>angle(a)-angle(b));
   const face=[];
   near.forEach((w,n)=>{
    const a=mix(v,w,1/3),b=mix(v,near[(n+1)%5],1/3);
    for(let m=0;m<8;m++)face.push(mix(a,b,m/8));
    if(i<V.indexOf(w))seams.push(Array.from({length:10},(_,l)=>mix(v,w,(1+l/9)/3)));
   });
   faces.push(face);
  });
  const ellipse=(x,y,w,h)=>{c.beginPath();c.ellipse(x,y,w,h,0,0,tau)};
  function ball(t){
   const a=4.8*t-.96*t*t,b=t*1.6;
   function project([x,y,z]){
    const u=x*Math.cos(a)-z*Math.sin(a),d=x*Math.sin(a)+z*Math.cos(a);
    return [u*Math.cos(b)-y*Math.sin(b),y*Math.cos(b)+u*Math.sin(b),d];
   }
   c.save();c.scale(112,112);ellipse(0,0,1,1);c.clip();c.fillStyle='#eef7ff';c.fill();
   c.lineWidth=.014;c.strokeStyle='#687b94';c.lineJoin='round';
   for(const seam of seams){
    c.beginPath();for(const v of seam){const [x,y,z]=project(v);if(z>=0)c.lineTo(x,y);else c.moveTo(x,y)}c.stroke();
   }
   for(const face of faces){
    const pts=face.map(project);
    if(pts.every(p=>p[2]<0))continue;
    c.beginPath();
    for(let [x,y,z] of pts){if(z<0)[x,y]=unit([x,y]);c.lineTo(x,y)}
    c.closePath();c.fillStyle='#0b1c39';c.fill();c.stroke();
   }
   const shade=c.createRadialGradient(-.36,-.48,0,0,0,1);
   for(const [s,color] of [[0,'#ffffff68'],[.42,'#dbedff08'],[.75,'#04194757'],[.93,'#001448b8'],[1,'#52b9ff']])shade.addColorStop(s,color);
   c.fillStyle=shade;c.fillRect(-1,-1,2,2);
   c.restore();
  }
  const signature=$('.signature'),motto=$('.motto'),tennis=$('.tennis'),seam=tennis.querySelector('svg');
  const start=performance.now();
  function frame(now){
   const t=Math.max(0,(now-start)/1000);
   if(t>3.3||!loader.isConnected)return;
   const f=Math.min(1,Math.max(0,(t-.90)/1.20));
   const travel=f+0.12*Math.sin(Math.PI*f);
   const length=signature.offsetWidth,diameter=tennis.offsetWidth;
   const distance=(length+diameter*1.35)*travel;
   tennis.style.opacity=Math.min(1,f*12);
   tennis.style.transform='translateX('+(distance-diameter)+'px)';
   seam.style.transform='rotate('+(distance*2/diameter)+'rad)';
   motto.style.clipPath='inset(0 '+Math.max(0,length-distance+diameter*.65)+'px 0 0)';
   c.clearRect(0,0,900,580);c.save();c.translate(450,405);
   const u=t-.48, h=u<0?475*(1-(t/.48)**2):u<.6?132*Math.sin(Math.PI*u/.6):u<.86?22*Math.sin(Math.PI*(u-.6)/.26):0;
   const x=t<.48?-150*(1-t/.48):0;
   c.shadowColor='#228aff';c.shadowBlur=18;
   for(let i=0;i<3;i++){
    c.strokeStyle=['#1573ff','#1a59b3','#9edfff'][i];c.lineWidth=3;
    c.beginPath();c.ellipse(0,-95,199+i*14,154+i*13,-.45,t*2+i*2,t*2+i*2+1.6);c.stroke();
   }
   if(u>=0){
    const pulse=Math.min(1,u*1.7);
    c.globalAlpha=1-.7*pulse;c.strokeStyle='#45d3ff';
    ellipse(0,0,100+275*pulse,12+39*pulse);c.stroke();c.globalAlpha=1;
    for(let i=0;i<55;i++){
     const life=.45+.65*(i%9)/9;
     if(u>life)continue;
     c.globalAlpha=1-u/life;c.fillStyle='#8feaff';
     c.fillRect(Math.sin(i*18)*u*490,-u*(150+i%7*74)+u*u*340,4,4);
    }
   }
   c.globalAlpha=1;c.fillStyle='#3ea6ff';ellipse(0,2,112,6);c.fill();
   c.shadowBlur=0;
   const squash=.10*Math.exp(-Math.abs(u)*32)+.05*Math.exp(-Math.abs(u-.6)*45);
   c.translate(x,-112*(1-squash)-h);c.scale(1+squash,1-squash);ball(Math.min(t,2.5));c.restore();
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

(() => {
  'use strict';
  const $ = sel => document.querySelector(sel);
  const all = sel => Array.from(document.querySelectorAll(sel));
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const fx = $('#fx'), engine = window.gsap;
  let disabled = false, effects, ready = false;
  try { disabled = localStorage.getItem('rms-motion') === 'off'; } catch {}
  const moving = () => !disabled && !motion.matches;
  const animate = () => moving() && engine;
  function preference() {
    document.body.classList.toggle('still', !moving());
    fx.hidden = motion.matches;
    fx.textContent = moving() ? 'Désactiver les animations' : 'Activer les animations';
    window.dispatchEvent(new Event(moving() ? 'motionon' : 'motionoff'));
    if (effects) { effects.revert(); effects = null; }
    if (ready && animate()) scrollEffects();
  }
  fx.onclick = () => {
    disabled = !disabled;
    try { localStorage.setItem('rms-motion', disabled ? 'off' : 'on'); } catch {}
    preference();
  };
  motion.addEventListener?.('change', preference);
  const menu = $('#menu'), toggle = $('.menu-open');
  toggle.onclick = () => {
    menu.showModal();
    toggle.setAttribute('aria-expanded', 'true');
    if (!animate()) return;
    engine.fromTo(menu, {clipPath:'inset(0 0 100% 0)'}, {clipPath:'inset(0 0 0% 0)',duration:.38,ease:'power3.out'});
    engine.fromTo('#menu nav a',{y:26, opacity:0, rotationX:55},{y:0, opacity:1,rotationX:0,duration:.36,stagger:.05,delay:.1});
  };
  $('.menu-close').onclick = () => menu.close();
  menu.onclose = () => toggle.setAttribute('aria-expanded','false');
  menu.addEventListener('click', e => { if (e.target.closest('a')) menu.close(); });
  addEventListener('resize', () => { if (menu.open && !toggle.offsetWidth) menu.close(); });
  const mailLink = $('#mail-link');
  if (mailLink && /^#[A-Za-z0-9_-]{43}$/.test(location.hash)) {
    mailLink.elements.key.value = location.hash.slice(1);
    history.replaceState(null, '', location.pathname);
    mailLink.requestSubmit();
  }
  const password = $('#password');
  if (password) $('.password button').onclick = e => {
    const show = password.type === 'password';
    password.type = show ? 'text' : 'password';
    e.currentTarget.setAttribute('aria-pressed', show);
    e.currentTarget.setAttribute('aria-label', show ? 'Masquer le mot de passe' : 'Afficher le mot de passe');
  };
  const video = $('.banner video');
  if (video) {
    const control = $('.banner button');
    function sync() {
      control.hidden = false;
      control.classList.toggle('playing', !video.paused);
      control.setAttribute('aria-label',video.paused ? 'Lire la bannière' : 'Suspendre la bannière');
    }
    function play() { video.play().catch(sync); }
    video.onplay = video.onpause = sync;
    control.onclick = () => video.paused ? play() : video.pause();
    video.onerror = () => video.parentElement.hidden = true;
    addEventListener('motionoff', () => video.pause());
    addEventListener('motionon', play);
    sync();
  }

  // La photo change par balayage oblique. Un geste manuel suspend la rotation.
  const field = $('.field');
  function cover() {
    const scenes = all('.scene'), sports = all('.sportbar a');
    const [prev, pause, next] = all('.transport button');
    let index = 0, pending = 0, timer, stopped = !moving(), visible = true, start;
    const schedule = () => {
      clearTimeout(timer);
      pause.classList.toggle('paused', stopped);
      pause.setAttribute('aria-label',stopped ? 'Faire défiler les sports' : 'Mettre en pause');
      if (!stopped && visible && !document.hidden) timer = setTimeout(() => change(index+1), 7600);
    };
    async function change(n, byHand=false) {
      if (byHand) stopped=true;
      const to = (n+4)%4, id = ++pending;
      schedule();
      if (to !== index) {
        const image = scenes[to].querySelector('img');
        if (image.dataset.src && !image.src) image.src=image.dataset.src;
        try { await image.decode(); } catch { if (!image.naturalWidth) return; }
        if (id !== pending) return;
        const old = scenes[index], scene = scenes[to];
        if (engine) engine.killTweensOf(scenes);
        scenes.forEach(s => { s.classList.toggle('current',s===scene); s.style.zIndex=''; s.style.clipPath=''; });
        if (animate()) {
          old.classList.add('current');
          scene.style.zIndex='0';
          engine.fromTo(scene,{clipPath:'polygon(120% 0,120% 0,100% 100%,100% 100%)'},
            {clipPath:'polygon(0% 0,120% 0,100% 100%,-20% 100%)',duration:.77,ease:'power3.inOut',
             onComplete:()=>{old.classList.remove('current');scene.style.clipPath='';}});
          engine.fromTo(image,{scale:1.12},{scale:1,duration:1.3,ease:'power3.out',overwrite:true});
        }
        index=to;
        $('.position b').textContent='0'+(index+1);
        $('.position i').style.setProperty('--pos',(index*100)+'%');
      }
      sports.forEach((s,i) => {
        s.classList.toggle('active',i===index);
        s.setAttribute('aria-pressed',i===index);
      });
      const link=$('#see-sport');
      if (byHand || link.dataset.selected) {
        link.dataset.selected='yes';
        link.href=sports[index].href;
      }
      schedule();
    }
    sports.forEach((s,i) => {
      s.setAttribute('role','button');
      s.onclick = e => { if(!e.metaKey && !e.ctrlKey) {e.preventDefault();change(i,true);} };
      s.onkeydown = e => {if (e.key===' ') {e.preventDefault();s.click();}};
    });
    prev.onclick = () => change(index-1,true);
    next.onclick = () => change(index+1,true);
    pause.onclick = () => {stopped=!stopped;schedule();};
    field.addEventListener('touchstart', e => { start=e.touches.length===1 ? e.touches[0] : null; },{passive:true});
    field.addEventListener('touchend', e => {
      if(!start) return;
      const dx=e.changedTouches[0].clientX-start.clientX, dy=e.changedTouches[0].clientY-start.clientY;
      if(Math.abs(dx)>50 && Math.abs(dx)>Math.abs(dy)*1.5) change(index-Math.sign(dx),true);
      start=null;
    });
    document.addEventListener('visibilitychange',schedule);
    addEventListener('motionoff',()=>{stopped=true;schedule();});
    addEventListener('motionon',()=>{stopped=false;schedule();});
    if (window.IntersectionObserver) new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;schedule();}).observe(field);
    change(0);
  }

  const divisions=all('.division'), photos=all('.court img');
  function illustrate(i) {
    if (photos[i].classList.contains('current')) return;
    photos.forEach((image,j) => {
      image.classList.toggle('current',i===j);
      divisions[j].classList.toggle('active',i===j);
    });
    $('.court span').textContent='0'+(i+1);
    if (animate()) engine.fromTo(photos[i],{scale:1.16},{scale:1,duration:.7,ease:'power3.out',overwrite:true});
  }
  divisions.forEach((link,i) => {
    link.addEventListener('pointerenter',()=>illustrate(i));
    link.addEventListener('focus',()=>illustrate(i));
  });
  function scrollEffects() {
    if (!window.ScrollTrigger) return;
    engine.registerPlugin(ScrollTrigger);
    effects=engine.context(()=>{
      const reveal=(target, from, duration=.74) => engine.from(target,{...from,duration,ease:'power3.out',scrollTrigger:{trigger:target,start:'top 96%',once:true}});
      all('[data-mask]').forEach(node => {
        if(node.getBoundingClientRect().top>innerHeight*.8)
          reveal(node,{clipPath:'inset(0 95% 0 0)'});
      });
      all('[data-title]').forEach(node=>reveal(node,{x:-20,rotationX:-45,transformPerspective:460}));
      all('.feature .photo img,.waiting svg').forEach(node=>{
        engine.fromTo(node,{yPercent:-6,scale:1.15},{yPercent:6,scale:1.15,ease:'none',scrollTrigger:{trigger:node.parentElement,start:'top bottom',end:'bottom top',scrub:.6}});
      });
      if (field) {
        engine.to('.scenes',{yPercent:12,scale:1.08,ease:'none',scrollTrigger:{trigger:field,start:'top top',end:'bottom top',scrub:.45}});
        engine.to('.signed',{y:-52,ease:'none',scrollTrigger:{trigger:field,start:'top top',end:'bottom top',scrub:.4}});
      }
      divisions.forEach((link,i)=>{
        ScrollTrigger.create({trigger:link,start:'top 73%',end:'bottom 73%',onEnter:()=>illustrate(i),onEnterBack:()=>illustrate(i)});
      });
      all('.score progress').forEach(node=>reveal(node,{scaleX:0,transformOrigin:'left'},1));
      all('[data-number]').forEach(node=>{
        if(!node.dataset.number) return;
        const v={p:0}, original=node.textContent;
        engine.to(v,{p:Number(node.dataset.number),duration:1.2,
          onUpdate:()=>node.textContent=v.p.toFixed(1).replace('.',',')+' %',
          onComplete:()=>node.textContent=original,onInterrupt:()=>node.textContent=original,
          scrollTrigger:{trigger:node,start:'top 94%',once:true}});
      });
      if ($('.meter')) reveal($('.meter circle+circle'),{strokeDasharray:'0 100'},1.2);
    });
  }
  function launch() {
    if (ready) return;
    ready=true;
    if (field) cover();
    if (!animate()) return;
    if (field && !location.hash && scrollY<20) {
      engine.timeline({defaults:{ease:'power3.out'}})
        .from('.hero h1 span',{duration:.74,y:42,x:-14,opacity:0,stagger:.08},0)
        .from('.hero-copy p,.hero-copy .actions',{duration:.48,y:14,opacity:0,stagger:.08},.26)
        .from('.signed .signature-art',{duration:.68,clipPath:'inset(-50% 110% -50% -10%)'},.42);
    }
    scrollEffects();
  }
  preference();
  if (field) {
    addEventListener('rms:ready',launch,{once:true});
    setTimeout(launch,4400);
  } else launch();
})();

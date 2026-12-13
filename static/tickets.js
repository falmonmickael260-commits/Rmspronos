(() => {
  const zoom = document.querySelector('.ticket-zoom');
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  let stopped = false;
  try { stopped = localStorage.getItem('rms-motion') === 'off'; } catch {}
  const animated = () => window.gsap && !media.matches && !stopped;
  const reel = document.querySelector('.reel');
  const picture = zoom.querySelector('img');
  function openPhoto(button) {
    zoom.querySelector('strong').textContent = button.querySelector('img').alt;
    picture.src = button.dataset.enlarge;
    zoom.showModal();
    if (animated()) gsap.fromTo(zoom,{scale:.9,opacity:.2},{scale:1,opacity:1,duration:.32,ease:'power3.out'});
  }
  document.querySelectorAll('[data-enlarge]').forEach(button => {
    button.addEventListener('click',()=>openPhoto(button));
  });
  zoom.querySelector('button').onclick = () => zoom.close();
  zoom.onclick = e => { if (e.target===zoom) zoom.close(); };
  zoom.onclose = () => picture.removeAttribute('src');
  picture.onerror = () => { picture.alt='Photo indisponible. Recharge la page.'; };

  // Chaque photo n’existe qu’une fois dans le document, y compris au bouclage.
  if (reel) {
    const film = reel.querySelector('.film');
    const cards = [...film.children];
    const controls = reel.querySelector('.reel-controls');
    const n = cards.length;
    film.classList.add('live');
    let index=0, timer, start, paused=stopped || media.matches, visible=false, hover=false;
    const play = controls?.querySelector('[data-play]');
    function schedule() {
      if (!controls) return;
      clearTimeout(timer);
      play.textContent=paused?'Lecture':'Pause';
      if (visible && !hover && !paused && !document.hidden && !zoom.open)
        timer=setTimeout(()=>move(1),4500);
    }
    function move(step=0,manual=false) {
      if (manual) paused=true;
      index=(index+step+n)%n;
      cards.forEach((card,i)=>{
        let offset=(i-index+n)%n;
        if (offset>n/2) offset-=n;
        const center=i===index, side=Math.sign(offset);
        const hidden=Math.abs(offset)>1;
        const props={
          xPercent:side*(hidden?164:86), scale:center?1:.86,
          rotationY:-side*19, rotation:side*5, opacity:center?1:hidden?0:.62
        };
        card.style.zIndex=center?3:hidden?0:1;
        card.setAttribute('aria-hidden',!center);
        card.querySelector('button').tabIndex=center?0:-1;
        const crossed=Number(card.dataset.side)*side<0;
        card.dataset.side=side;
        if (window.gsap) {
          if (step && animated()) {
            if(crossed) gsap.set(card,{xPercent:side*140,opacity:0});
            gsap.to(card,{...props,overwrite:true,duration:.76,ease:'power3.inOut'});
          } else {
            gsap.killTweensOf(card);
            gsap.set(card,props);
          }
        } else card.hidden=!center;
      });
      if(controls) controls.querySelector('output').textContent=(index+1)+' / '+n;
      schedule();
    }
    move();
    if (controls) {
      controls.hidden=false;
      const [prev,next]=controls.querySelectorAll('button');
      prev.onclick=()=>move(-1,true);
      next.onclick=()=>move(1,true);
      play.onclick=()=>{paused=!paused;hover=false;schedule();};
      reel.onkeydown=e=>{
        if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
          e.preventDefault();
          move(e.key==='ArrowRight'?1:-1,true);
          cards[index].querySelector('button').focus({preventScroll:true});
        }
      };
      film.onfocusin=()=>{paused=true;schedule();};
      film.onpointerenter=e=>{if(e.pointerType==='mouse'){hover=true;schedule();}};
      film.onpointerleave=()=>{hover=false;schedule();};
      film.addEventListener('touchstart',e=>{
        start=e.touches.length===1 ? e.touches[0] : null;
      },{passive:true});
      film.addEventListener('touchend',e=>{
        if(!start) return;
        const dx=e.changedTouches[0].clientX-start.clientX;
        const dy=e.changedTouches[0].clientY-start.clientY;
        if(Math.abs(dx)>40 && Math.abs(dx)>1.4*Math.abs(dy)){
          if(e.cancelable)e.preventDefault();
          move(-Math.sign(dx),true);
        }
        start=null;
      },{passive:false});
      if(window.IntersectionObserver) new IntersectionObserver(([entry])=>{
        visible=entry.isIntersecting;schedule();
      },{threshold:.15}).observe(reel);
      else { visible=true;schedule(); }
      document.addEventListener('visibilitychange',schedule);
      zoom.addEventListener('close',schedule);
      media.addEventListener?.('change',()=>{paused=media.matches||stopped;move();});
    }
    addEventListener('motionoff',()=>{stopped=true;paused=true;move();});
    addEventListener('motionon',()=>{stopped=false;paused=media.matches;move();});
  }

  const form=document.querySelector('.send-ticket');
  if(form){
    const f=form.elements;
    const button=form.querySelector('button[type=submit]');
    const offer=form.querySelector('.offer');
    const note=form.querySelector('.privacy-note');
    const privateNote=note.textContent;
    const admin=offer.textContent.includes('Publier');
    function update(){
      for(const option of f.post.options){
        option.hidden=option.disabled=!!option.value && option.dataset.sport!==f.sport.value;
        if(option.disabled && option.selected)f.post.value='';
      }
      offer.hidden=f.result.value!=='Gagné';
      if(offer.hidden)f.share.checked=false;
      f.checked.disabled=form.querySelector('.consent').hidden=!f.share.checked;
      f.checked.required=f.share.checked;
      if(!f.share.checked)f.checked.checked=false;
      note.textContent=!f.share.checked?privateNote:admin?'Le ticket sera visible par tous dès sa publication.':'La photo sera visible par l’équipe puis, si elle est validée, sur la page d’accueil.';
      button.firstChild.nodeValue=(f.share.checked?(admin?'Publier le ticket':'Proposer le ticket'):'Enregistrer en privé')+' ';
    }
    form.onchange=update;
    update();
    f.odds.addEventListener('input',()=>{
      f.odds.setCustomValidity(Number(f.odds.value.replace(',','.'))<1?'La cote minimale est de 1,00.':'');
    });
  }
  document.querySelectorAll('.photo-actions').forEach(actions=>{
    actions.onsubmit=e=>{
      if(e.submitter?.value==='delete')return confirm('Supprimer définitivement la photo et la retirer du mur ?');
      if(e.submitter?.value==='reject')return confirm('Écarter cette photo ? Seul son propriétaire pourra encore la consulter.');
    };
  });

  // Coordonnées normalisées pour que le tracé reste aligné après rotation du téléphone.
  document.querySelectorAll('.mask-editor').forEach(editor=>{
    const input=editor.querySelector('input[type=file]');
    const pad=editor.querySelector('canvas'), ctx=pad.getContext('2d');
    const work=editor.querySelector('.mask-work'),img=editor.querySelector('img');
    const undo=editor.querySelector('.undo-mask');
    const hidden=editor.querySelector('[name=masks]');
    const label=editor.querySelector('[role=status]');
    const approve=editor.closest('form').querySelector('[value=approve],button[type=submit]');
    const masks=[];
    let cursor=[.5,.5], first=null, url;
    function rect(){
      return [Math.min(cursor[0],first[0]),Math.min(cursor[1],first[1]),
        Math.max(cursor[0],first[0]),Math.max(cursor[1],first[1])];
    }
    function paint(keyboard=false){
      const w=pad.width,h=pad.height;
      ctx.clearRect(0,0,w,h);
      ctx.fillStyle='#101010';
      for(const [x,y,r,b] of first?[...masks,rect()]:masks)ctx.fillRect(x*w,y*h,(r-x)*w,(b-y)*h);
      if(keyboard){
        ctx.strokeStyle='#ff5527';ctx.lineWidth=4;
        ctx.strokeRect(cursor[0]*w-7,cursor[1]*h-7,14,14);
      }
      undo.disabled=!masks.length;
      hidden.value=JSON.stringify(masks);
      label.textContent=masks.length+' / 24 zones masquées';
    }
    function finish(keyboard=false){
      if(first && masks.length<24) {
        const [x,y,r,b]=rect();
        if(x<r && y<b)masks.push([x,y,r,b]);
      }
      first=null;
      if(input)form.elements.checked.checked=false;
      paint(keyboard);
    }
    const point=e=>{
      const r=pad.getBoundingClientRect();
      return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height].map(v=>Math.max(0,Math.min(1,v)));
    };
    pad.onpointerdown=e=>{
      if(!e.isPrimary || masks.length>=24)return;
      pad.setPointerCapture(e.pointerId);
      cursor=first=point(e);
    };
    pad.onpointermove=e=>{if(first&&pad.hasPointerCapture(e.pointerId)){cursor=point(e);paint();}};
    pad.onpointerup=e=>{if(first&&pad.hasPointerCapture(e.pointerId)){cursor=point(e);finish();}};
    pad.onpointercancel=()=>{first=null;paint();};
    pad.onkeydown=e=>{
      if (e.key==='Enter'||e.key===' '){
        e.preventDefault();
        if(first) finish(true);else if(masks.length<24)first=[...cursor];
      }
      if(e.key==='Escape')first=null;
      if(e.key.startsWith('Arrow')){
        e.preventDefault();
        const i=['ArrowLeft','ArrowRight'].includes(e.key)?0:1;
        cursor[i]=Math.max(0,Math.min(1,cursor[i]+(['ArrowLeft','ArrowUp'].includes(e.key)?-.01:.01)));
      }
      paint(true);
    };
    pad.onfocus=()=>paint(true);
    pad.onblur=()=>{first=null;paint();};
    undo.onclick=()=>{masks.pop();first=null;paint();};
    img.onload=()=>{
      if(input && img.naturalWidth*img.naturalHeight>18000000){
        input.setCustomValidity('Image de plus de 18 Mpx. Choisis une image moins grande.');
        input.reportValidity();return;
      }
      const ratio=img.naturalWidth/img.naturalHeight;
      pad.parentElement.style.width='min(100%, '+img.naturalWidth+'px, '+(68*ratio)+'vh)';
      pad.width=Math.min(1200,Math.round(1600*ratio));
      pad.height=Math.round(pad.width/ratio);
      work.hidden=false;approve.disabled=false;paint();
    };
    img.onerror=()=>{
      approve.disabled=true;
      if(input){input.setCustomValidity('Photo illisible. Choisis un JPEG, PNG ou WebP.');input.reportValidity();}
      else label.textContent='Photo indisponible. Recharge la page.';
    };
    if(input){
      input.onchange=()=>{
        if(url)URL.revokeObjectURL(url);
        first=null;masks.length=0;paint();
        work.hidden=true;
        approve.disabled=true;
        form.elements.checked.checked=false;
        const file=input.files[0];
        input.setCustomValidity('');
        if(!file)return;
        if(file.size>8388608 || !['image/jpeg','image/png','image/webp'].includes(file.type)){
          input.setCustomValidity('Choisis un JPEG, PNG ou WebP de 8 Mo maximum.');
          input.reportValidity();return;
        }
        img.src=url=URL.createObjectURL(file);
      };
    }else{
      approve.disabled=true;
      editor.closest('details').ontoggle=e=>{
        if(e.target.open&&!img.src) img.src=img.dataset.original;
      };
    }
  });
})();

(() => {
  const panel = document.getElementById('loader');
  const replay = document.querySelector('[data-replay]');
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  const supported = panel?.showModal && window.gsap && window.createImageBitmap && window.ResizeObserver;
  let entered = false, finish = null;
  function ready() {
    if (entered) return;
    entered = true;
    window.dispatchEvent(new Event('rms:ready'));
  }

  let off = false;
  try { off = localStorage.getItem('rms-motion') === 'off'; } catch {}
  const enabled = () => supported && !media.matches && !off;
  function preferences() {
    if (replay) replay.hidden = !enabled();
    if (!enabled()) finish?.();
  }
  window.addEventListener('motionoff', () => { off = true; preferences(); });
  window.addEventListener('motionon', () => { off = false; preferences(); });
  window.addEventListener('storage', e => {
    if (e.key === 'rms-motion') { off = e.newValue === 'off'; preferences(); }
  });
  media.addEventListener?.('change', preferences);
  preferences();
  if (!supported) { ready(); return; }

  // Textures 3D pré-calculées, 24 images par planche par ballon.
  function sphere(ctx, image, frame, diameter, angle) {
    const size = image.width / 6;
    ctx.rotate(angle);
    ctx.drawImage(image, (frame % 6) * size, Math.floor(frame / 6) * size, size, size,
                  -diameter / 2, -diameter / 2, diameter, diameter);
  }

  // Le terrain et les trajectoires partagent le même point de contact à 53 % de la hauteur.
  function football(ctx, ball, particles, t) {
    const { width, height } = ctx.canvas;
    const floor = height * 53 / 57;
    const d = Math.min(width * .46, height * .56, 320 * Math.min(devicePixelRatio, 1.5));
    const u = t - .60;
    const travel = Math.max(0, 1 - t / 1.62) ** 2;
    const x = width / 2 - 1.53 * travel * d;
    const lift = d * 5.85 * (u < 0 ? .36 - t*t :
      u < .52 ? u * (.52 - u) :
      u < .77 ? (u - .52) * (.77 - u) :
      u < .89 ? (u - .77) * (.89 - u) : 0);
    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.translate(x + d * .03, floor);
    ctx.scale(.7 + lift / d, .089 + lift / d * .26);
    ctx.globalAlpha = 1 / (1 + lift * 4 / d);
    const shadow = ctx.createRadialGradient(0, 0, 0, 0, 0, d);
    shadow.addColorStop(0, '#000');
    shadow.addColorStop(.4, '#000f');
    shadow.addColorStop(1, '#0000');
    ctx.fillStyle = shadow;
    ctx.fillRect(-d, -d, d * 2, d * 2);
    ctx.restore();

    if (ball) {
      // Compression aux impacts. La rotation dépend du chemin parcouru.
      const squash = .073 * Math.exp(-Math.abs(u) * 55) + .032 * Math.exp(-Math.abs(u - .52) * 60);
      const frame = 23 * (1 - travel);
      ctx.save();
      ctx.translate(x, floor - .5 * d * (1 - squash) - lift);
      ctx.scale(1 + .58 * squash, 1 - squash);
      sphere(ctx, ball, Math.round(frame), d / .97, .119 * (frame - Math.round(frame)));
      ctx.restore();
    }

    // Gouttelettes arrachées à la pelouse par les deux premiers rebonds.
    for (const impact of [0, .52]) {
      const age = u - impact;
      if (age <= 0 || age > .64) continue;
      const origin = width / 2 - 1.53 * (1 - (impact + .60) / 1.62) ** 2 * d;
      const power = impact ? .54 : 1;
      for (const p of particles) {
        const y = age * (age * 5 - p.speed * power);
        if (y >= 0) continue;
        const dx = p.side * (.13 + age * power * p.speed);
        const size = p.size * d * power;
        ctx.globalAlpha = p.light * (1 - age / .64);
        ctx.fillStyle = p.side > .36 ? '#ffad7f' : '#f6f5ef';
        ctx.beginPath();
        ctx.ellipse(origin + dx * d, floor + y * d, size, size * 2.1, p.side, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
  }

  function play() {
    if (!enabled() || finish) return;
    const select = selector => panel.querySelector(selector);
    const stage = select('.opening'), pitch = select('.opening-pitch');
    const stadium = select('.opening-stands canvas');
    const signature = select('.opening-sign'), motto = select('.signature-art');
    const count = select('.opening-count'), track = select('.opening-track span');
    const foot = select('#kickoff').getContext('2d');
    const tennis = signature.querySelector('canvas').getContext('2d');
    const assets = {};
    const controller = new AbortController();
    const { signal } = controller;

    // Aucun chargement avant la lecture. Ni la page ni la chronologie n’attendent les images.
    async function texture(name) {
      try {
        const response = await fetch(panel.dataset[name], { signal });
        if (!response.ok) return;
        const image = await createImageBitmap(await response.blob());
        if (signal.aborted) { image.close(); return; }
        if (name === 'stadium') {
          stadium.width = image.width;
          stadium.height = image.height;
          stadium.getContext('2d').drawImage(image, 0, 0);
          image.close();
        } else assets[name] = image;
      } catch { /* La marque et la signature restent lisibles hors connexion. */ }
    }

    let distance, diameter, timeline, watchdog;
    const measure = new ResizeObserver(() => {
      const canvas = foot.canvas;
      const scale = Math.min(1.5, devicePixelRatio, 1920 / canvas.clientWidth);
      canvas.width = Math.round(canvas.clientWidth * scale);
      canvas.height = Math.round(canvas.clientHeight * scale);
      diameter = tennis.canvas.offsetWidth;
      distance = signature.offsetWidth + diameter * 1.6;
    });
    const close = () => {
      if (signal.aborted) return;
      controller.abort();
      clearTimeout(watchdog);
      measure.disconnect();
      timeline?.kill();
      Object.values(assets).forEach(image => image.close());
      foot.canvas.width = stadium.width = 0;
      if (panel.open) panel.close();
      finish = null;
      ready();
    };
    finish = close;
    watchdog = setTimeout(close, 3800);
    try {
      motto.style.clipPath = "inset(0 100% 0 0)";
      tennis.canvas.style.opacity = 0;
      panel.showModal();
      measure.observe(foot.canvas);
      measure.observe(signature);
      select('button').addEventListener('click', close, { signal });
      panel.addEventListener('cancel', close, { signal });
      window.addEventListener('pagehide', close, { signal });
      document.addEventListener('visibilitychange', () => { if (document.hidden) close(); }, { signal });
      ['foot', 'stadium', 'tennis'].forEach(texture);
      const particles = Array.from({ length: 136 }, () => ({
        side: 2 * Math.random() - 1, speed: .85 + Math.random() * 2.3,
        size: .002 + Math.random() * .0045, light: .4 + Math.random() * .6
      }));
      const cut = 2.88;
      function frame() {
        const t = timeline.time();
        const fraction = Math.min(t / cut, 1);
        const label = Math.floor(fraction * 100) + ' %';
        if (count.textContent !== label) count.textContent = label;
        track.style.transform = 'scaleX(' + fraction + ')';
        if (!diameter) return;
        football(foot, assets.foot, particles, t);
        const roll = Math.max(0, Math.min(1, (t - 1.12) / 1.29));
        const elapsed = roll * (1.74 - .74 * roll);
        const x = distance * elapsed;
        motto.style.clipPath = 'inset(0 ' + (100 - elapsed * 100) + '% 0 0)';
        const { canvas } = tennis;
        canvas.style.opacity = Math.min(1, roll * 12);
        canvas.style.transform = 'translateX(' + (x - 1.38 * diameter) + 'px)';
        if (assets.tennis) {
          const spin = x * 24 / (diameter * Math.PI);
          const radius = canvas.width * .5;
          tennis.setTransform(1, 0, 0, 1, radius, radius);
          tennis.clearRect(-radius, -radius, canvas.width, canvas.height);
          sphere(tennis, assets.tennis, Math.round(spin) % 24, canvas.width, (spin - Math.round(spin)) * Math.PI / 12);
        }
      }

      timeline = gsap.timeline({ paused: true, onUpdate: frame, onComplete: close });
      const curtain = { duration: .48, ease: 'power2.inOut' };
      timeline
        .fromTo(pitch, { scale: 1.24, y: 0 }, { scale: 1.025, duration: .60, ease: 'power2.out' }, 0)
        .to(pitch, { y: 8, duration: .06, ease: 'power1.out' }, .60)
        .to(pitch, { y: 0, duration: .55, ease: 'elastic.out(1,.48)' }, .66)
        .to(pitch, { scale: 1.11, duration: 2.4, ease: 'power1.out' }, .60)
        .fromTo(select('.opening-lockup'),
          { clipPath: 'polygon(0% 0%,0% 0%,-10% 100%,0% 100%)' },
          { clipPath: 'polygon(0% 0%,110% 0%,100% 100%,0% 100%)', duration: .68, ease: 'power3.out' }, .52)
        .fromTo(select('.brand'), { yPercent: 110 }, { yPercent: 0, duration: .60, ease: 'power4.out' }, .52)
        .fromTo(select('.brand svg'), { xPercent: -55 }, { xPercent: 0, duration: .57, ease: 'power3.out' }, .55)
        .call(ready, [], cut)
        .fromTo(select('.opening-controls'), { opacity: 1 }, { opacity: 0, duration: .16 }, cut)
        .fromTo(stage, { clipPath: 'polygon(0% -19%,100% -65%,100% 100%,0% 100%)' },
          { clipPath: 'polygon(0% 165%,100% 119%,100% 100%,0% 100%)', ...curtain }, cut)
        .fromTo(select('.opening-wipe'), { yPercent: -92, y: 0 }, { yPercent: 92, ...curtain }, cut)
        .play(0);
    } catch { close(); }
  }

  replay?.addEventListener('click', play);
  // Respecter les liens profonds et une éventuelle interaction avant le chargement du script.
  let first = false;
  const painted = performance.getEntriesByName('first-contentful-paint')[0];
  const pageInUse = painted && performance.now() - painted.startTime > 650;
  if (enabled() && location.pathname === '/' && !location.hash && !document.hidden &&
      !pageInUse && !window.scrollY && document.activeElement === document.body) {
    try {
      first = !sessionStorage.getItem('rms-intro');
      sessionStorage.setItem('rms-intro', '1');
    } catch {}
  }
  if (first) play();
  else ready();
})();

(() => {
  const section = document.querySelector('.broadcast');
  if (!section || !('IntersectionObserver' in window)) return;
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const play = () => {
    if (!reduced.matches && !document.body.classList.contains('still')) {
      section.classList.add('is-on-air');
    }
  };
  const observer = new IntersectionObserver(entries => {
    if (!entries.some(entry => entry.isIntersecting)) return;
    if (document.querySelector('#loader.play')) {
      window.addEventListener('rms:intro-ended', play, { once: true });
    } else {
      play();
    }
    observer.disconnect();
  }, { threshold: 0.3 });
  observer.observe(section);
})();

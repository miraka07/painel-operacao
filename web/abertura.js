'use strict';
/* Abertura em 3D (ninja.webm, gravado da cena em n3d): os olhos acendem no escuro, a câmera abre, ele olha para os dois lados, os olhos brilham, encolhe e voa para o canto do menu.
   Só termina depois que o painel leu tudo (abertura.pronto). Clique ou qualquer tecla pula. Sem gsap ou sem o desenho, sai da frente. */
window.abertura = (() => {
  const ab = document.getElementById('abertura'), q = s => ab.querySelector(s);
  if (!ab) return null;
  let chega = null, saindo = false, fim = false, tl, ninja, vigia;
  const acabou = () => { if (fim) return; fim = true; clearTimeout(vigia); removeEventListener('keydown', pular, true); tl?.kill(); ab.remove(); document.documentElement.classList.remove('abrindo'); };
  const entra = () => { const f = chega; chega = null; try { f?.(); } catch (e) { console.error(e); } };
  const pular = e => { if (e.type === 'keydown') { if (e.ctrlKey || e.altKey || e.metaKey || /^F\d/.test(e.key)) return; e.preventDefault(); e.stopImmediatePropagation(); } if (chega) sair(true); else pulou = true; };
  let pulou = false, olhou = false;
  addEventListener('keydown', pular, true); ab.addEventListener('pointerdown', pular);
  vigia = setTimeout(() => sair(true), 15000); // leitura travou: mostra o painel do jeito que estiver

  function sair(rapido) {
    if (saindo || fim) return; saindo = true;
    const alvo = document.querySelector('#menu .marca img'), r = alvo?.getBoundingClientRect(), n = q('.ab-ninja');
    if (!window.gsap || !ninja || calmo) { entra(); ab.style.transition = 'opacity 250ms ease-out'; ab.style.opacity = 0; setTimeout(acabou, 260); return; }
    // janela escondida pausa a animação: o painel entra mesmo assim
    setTimeout(() => { if (fim) return; entra(); if (alvo) alvo.style.visibility = ''; s.kill(); acabou(); }, 3500);
    tl?.kill(); gsap.killTweensOf(ab.querySelectorAll('*'));
    const s = gsap.timeline({onComplete: acabou});
    s.to(n, {scale: 1.06, duration: .26, ease: 'power2.out'}, 0)
     .to(q('.ab-fundo'), {opacity: 0, duration: .55, ease: 'power2.inOut'}, .3)
     .add(entra, .34);
    if (r && r.width) {
      // O ícone do menu é o recorte (155,14 410x485) do quadro de 720: o ninja grande pousa exatamente em cima dele.
      alvo.style.visibility = 'hidden';
      const c = n.getBoundingClientRect(), atual = gsap.getProperty(n, 'scale') || 1, lado = c.width / atual, e = Math.min(r.width / 410, r.height / 485);
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2 + (360 - 256.5) * e, x0 = c.left + c.width / 2, y0 = c.top + c.height / 2;
      s.to(n, {scale: e * 720 / lado, duration: .78, ease: 'power3.inOut'}, .26)
       .to(n, {x: '+=' + (cx - x0), duration: .78, ease: 'power2.inOut'}, .26)
       .to(n, {y: '+=' + (cy - y0), duration: .78, ease: 'power4.inOut'}, .26)
       .add(() => { alvo.style.visibility = ''; }, 1.03)
       .to(n, {opacity: 0, duration: .14}, 1.05)
       .fromTo(alvo, {scale: 1.16}, {scale: 1, duration: .7, ease: 'elastic.out(1,.5)', clearProps: 'transform'}, 1.03);
    } else s.to(n, {opacity: 0, scale: .9, duration: .3}, .26);
    if (rapido) s.timeScale(1.6);
  }

  const calmo = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const talvezSair = () => { if (olhou && chega) sair(); };

  const FIM = 4.12, LACO = 1.56; // o trecho entre os dois começa e termina na mesma pose: espera o painel repetindo o olhar
  async function montar() {
    const v = ninja = q('.ab-ninja');
    if (!window.gsap || calmo) { olhou = true; talvezSair(); return; }
    v.muted = true; v.src = '/web/ninja.webm';
    gsap.set(v, {transformPerspective: 900});
    await v.play();
    if (fim || saindo) return;
    ab.classList.add('viva');
    const olha = () => { if (fim || saindo) return; if (v.currentTime >= FIM || v.ended) { olhou = true; talvezSair(); if (saindo) { v.pause(); return; } v.currentTime = LACO; v.play().catch(() => {}); } requestAnimationFrame(olha); };
    olha();
    if (pulou && chega) sair(true);
  }
  if (document.hidden) olhou = true; // abriu escondido: não espera a cena
  montar().catch(e => { console.error(e); ninja = null; olhou = true; talvezSair(); });

  return {pronto(f) {
    if (fim || saindo) return f(); // já saiu (demorou demais): o painel entra na hora
    const im = [...document.querySelectorAll('#tela img')].slice(0, 24).filter(i => !i.complete).map(i => new Promise(k => { i.onload = i.onerror = k; }));
    Promise.race([Promise.all(im), new Promise(k => setTimeout(k, 3000))]).then(() => { chega = f; if (pulou) sair(true); else talvezSair(); if (fim || saindo) entra(); });
  }};
})();

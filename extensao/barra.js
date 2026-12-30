// Conta ao painel qual vídeo está aberto e mostra a barrinha. Nunca curte, comenta, rola ou toca: isso é da pessoa.
(() => {
  if (window.top !== window) return;
  const YT = location.hostname.endsWith('youtube.com');
  let ultimo = '', enviado = 0, visivel = null, resposta = {de: '', nota: '', salvo: false}, laco = 0;

  // ---------- o que está aberto ----------
  const eVideo = () => YT ? /^\/(shorts\/[\w-]{11}|watch$)/.test(location.pathname)
    : /^\/(reels?\/\d+|watch\/?$|[^/]+\/videos\/)/.test(location.pathname) && (!/^\/watch/.test(location.pathname) || /[?&]v=\d/.test(location.search));

  function titulo() {
    const t = document.title.replace(/^\(\d+\+?\)\s*/, '').replace(/\s*[-|]\s*(YouTube|Facebook)$/, '').trim();
    return /^(YouTube|Facebook)?$/.test(t) ? '' : t.slice(0, 300);
  }

  function autor() {
    const s = YT ? 'yt-reel-channel-bar-view-model a[href^="/@"], ytd-reel-video-renderer[is-active] a[href^="/@"], ytd-watch-metadata ytd-channel-name a, ytm-slim-owner-renderer a' : '[role="main"] h2 a[role="link"]';
    for (const a of document.querySelectorAll(s)) { // o site deixa prontos os vizinhos: vale o que está à vista
      const r = a.getBoundingClientRect(), t = a.textContent.trim();
      if (t && r.width && r.bottom > 0 && r.top < innerHeight) return t.slice(0, 120);
    }
    return '';
  }

  const ficha = () => ({url: location.href, titulo: titulo(), autor: autor()});

  // ---------- recados ----------
  async function mandar(rota, dados) {
    try {
      return await chrome.runtime.sendMessage({rota, dados}) || {erro: 'Sem resposta do painel.'};
    } catch { // extensão atualizada ou removida com a página aberta
      clearInterval(laco);
      return {erro: 'Recarregue a página (F5).'};
    }
  }

  function pausar() {
    for (const v of document.querySelectorAll('video')) if (!v.paused) v.pause();
  }

  async function sinal(forca) {
    const f = eVideo() ? ficha() : {url: location.origin + '/', titulo: '', autor: ''}; // fora de vídeo, a página não é contada
    const agora = JSON.stringify(f);
    if (!forca && agora === ultimo && Date.now() - enviado < 8000) return;
    ultimo = agora; enviado = Date.now();
    const de = location.href, r = await mandar('sinal', {...f, oculto: document.hidden});
    if (r.erro) return r;
    if (r.visivel === false && visivel !== false) pausar(); // só na passagem: não briga com quem apertar o play depois
    visivel = r.visivel;
    resposta = {de, nota: r.nota || '', salvo: !!r.salvo, url: r.url || ''};
    pintar();
    return r;
  }

  // ---------- barrinha ----------
  let casa, caixa, campo, aviso, botoes = {}, dona = null, some = 0;
  const no = (tag, classe, texto) => Object.assign(document.createElement(tag), {className: classe || '', textContent: texto || ''});

  function montar() {
    if (casa?.isConnected || !document.body) return;
    if (casa) return void document.body.append(casa); // o site refez a página: volta a mesma, com o que estava escrito
    casa = no('div');
    const raiz = casa.attachShadow({mode: 'closed'});
    const estilo = new CSSStyleSheet();
    estilo.replaceSync(`
      :host{all:initial;position:fixed;left:10px;top:70px;z-index:2147483000;font:13px/1.35 "Segoe UI",system-ui,sans-serif;color:#f4f5f3}
      :host([hidden]){display:none}
      *{box-sizing:border-box;font:inherit}
      .barra{display:flex;flex-direction:column;gap:2px;width:max-content;padding:4px;border-radius:12px;background:#0a0b0ad9;border:1px solid #ffffff24;opacity:.6;transition:opacity .15s ease-out}
      .barra:hover,.barra:focus-within,.barra.usa{opacity:1}
      button{padding:6px 10px;border:0;border-radius:8px;background:none;color:inherit;text-align:left;cursor:pointer}
      button:hover{background:#ffffff1c}
      button:focus-visible,textarea:focus-visible{outline:2px solid #baff3d;outline-offset:1px}
      button.sim{color:#baff3d}
      .nota{display:none;width:230px;margin-top:6px;padding:8px;border-radius:12px;background:#0a0b0af2;border:1px solid #ffffff24}
      .nota.usa{display:block}
      textarea{display:block;width:100%;height:92px;padding:7px 8px;resize:vertical;border:1px solid #ffffff2e;border-radius:8px;background:#ffffff12;color:inherit}
      .fim{display:flex;justify-content:flex-end;gap:4px;margin-top:6px}
      .fim .ok{background:#f4f5f3;color:#0a0b0a}
      p{margin:6px 0 0;padding:6px 10px;border-radius:10px;background:#0a0b0af2;max-width:230px}
      p:empty{display:none}
      @media (prefers-reduced-motion:reduce){.barra{transition:none}}`);
    raiz.adoptedStyleSheets = [estilo];
    const barra = no('div', 'barra');
    for (const [id, nome, tecla, f] of [['copiar', 'Copiar link', 'C', copiar], ['salvar', 'Salvar', 'S', salvar], ['anotar', 'Anotar', 'A', anotar], ['trello', 'Trello', 'T', trello]]) {
      const b = botoes[id] = no('button', '', nome);
      b.type = 'button'; b.title = `Alt+${tecla}`;
      b.addEventListener('click', e => { if (e.isTrusted) f(); });
      barra.append(b);
    }
    caixa = no('div', 'nota');
    campo = no('textarea');
    campo.placeholder = 'O que prende neste vídeo?'; campo.maxLength = 5000; campo.setAttribute('aria-label', 'Nota do vídeo');
    const fim = no('div', 'fim'), sair = no('button', '', 'Fechar'), ok = no('button', 'ok', 'Guardar');
    sair.type = ok.type = 'button';
    sair.addEventListener('click', e => { if (e.isTrusted) fechar(); });
    ok.addEventListener('click', e => { if (e.isTrusted) guardar(); });
    fim.append(sair, ok); caixa.append(campo, fim);
    aviso = no('p'); aviso.setAttribute('role', 'status');
    raiz.append(barra, caixa, aviso);
    document.body.append(casa);
  }

  function pintar() {
    if (!casa) return;
    casa.hidden = !eVideo() && !dona;
    const salvo = resposta.de === location.href && resposta.salvo;
    botoes.salvar.textContent = salvo ? 'Salvo' : 'Salvar';
    botoes.salvar.classList.toggle('sim', salvo);
  }

  function dizer(t) {
    aviso.textContent = t; clearTimeout(some);
    some = setTimeout(() => { aviso.textContent = ''; }, 3500);
  }

  async function copiar() {
    if (!eVideo()) return;
    try {
      await navigator.clipboard.writeText(resposta.de === location.href && resposta.url || location.href);
      dizer('Link copiado.');
    } catch { dizer('O navegador não deixou copiar.'); }
  }

  async function salvar() {
    if (!eVideo()) return;
    const r = await mandar('salvar', ficha());
    dizer(r.erro || 'Salvo no garimpo.');
    sinal(true);
  }

  async function trello() {
    if (!eVideo()) return;
    const r = await mandar('salvar', {...ficha(), trello: true});
    dizer(r.erro || 'Salvo. Escolha a lista no painel.');
    sinal(true);
  }

  async function anotar() {
    if (dona) return void campo.focus();
    if (!eVideo()) return;
    const minha = dona = {...ficha(), antes: ''}; // a nota é deste vídeo, mesmo que o site passe para o próximo
    campo.readOnly = true; campo.placeholder = 'Buscando a nota…'; // só libera com a nota que está guardada agora
    caixa.classList.add('usa'); campo.focus();
    const r = await sinal(true);
    if (dona !== minha) return;
    if (r.erro) { fechar(true); return dizer(r.erro); }
    campo.value = dona.antes = r.nota || '';
    campo.placeholder = 'O que prende neste vídeo?'; campo.readOnly = false;
  }

  async function guardar() {
    if (!dona || campo.readOnly) return;
    const minha = dona, nota = campo.value.trim();
    if (!nota || nota === minha.antes) return fechar(); // vazio não apaga: para limpar, use o painel
    campo.readOnly = true;
    const r = await mandar('nota', {...minha, nota}); // `antes` vai junto: o painel não troca o que não foi visto aqui
    dizer(r.erro || (r.nota === nota ? 'Nota guardada.' : 'Nota guardada junto da que já havia.'));
    if (dona !== minha) return;
    campo.readOnly = false;
    if (!r.erro) { fechar(true); sinal(true); }
  }

  function fechar(guardada) {
    if (!dona) return;
    if (guardada !== true && campo.value.trim() && campo.value.trim() !== dona.antes && !aviso.dataset.certeza) {
      aviso.dataset.certeza = '1'; setTimeout(() => delete aviso.dataset.certeza, 3500);
      return dizer('A nota não foi guardada. Feche de novo para descartar.');
    }
    delete aviso.dataset.certeza;
    dona = null; campo.value = ''; campo.readOnly = false; caixa.classList.remove('usa'); pintar();
  }

  // ---------- teclas ----------
  const digitando = e => { const a = e.composedPath()[0]; return a?.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a?.tagName || ''); };
  const TECLAS = {KeyC: copiar, KeyS: salvar, KeyA: anotar, KeyT: trello};

  for (const tipo of ['keydown', 'keypress', 'keyup']) window.addEventListener(tipo, e => {
    if (!e.isTrusted || !casa) return;
    if (dona && e.target === casa) { // escrevendo a nota: os atalhos do site não podem ouvir
      e.stopImmediatePropagation();
      if (tipo === 'keydown' && !e.isComposing) {
        if (e.key === 'Escape') fechar();
        else if (e.key === 'Enter' && e.ctrlKey) { e.preventDefault(); guardar(); }
      }
      return;
    }
    const f = TECLAS[e.code];
    if (tipo === 'keydown' && f && e.altKey && !e.ctrlKey && !e.shiftKey && !e.metaKey && !e.repeat && !digitando(e) && eVideo()) {
      e.preventDefault(); e.stopImmediatePropagation(); f();
    }
  }, true);

  // ---------- vida ----------
  document.addEventListener('visibilitychange', () => sinal(true)); // janela escondida: pergunta na hora se é para pausar
  laco = setInterval(() => { montar(); pintar(); sinal(); }, 1000);
})();

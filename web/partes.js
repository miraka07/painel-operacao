'use strict';
// Diagnóstico, Oficina, Chats em gaveta, leitor de notas e Conexões. Carrega antes do app.js e só usa o que é dele na hora de desenhar.

// ---------- texto das notas e das conversas ----------
const linhaMd = t => h(t).replace(/\[\[(?:[^\]|]*\|)?([^\]]+)\]\]/g, '$1').replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
  .replace(/\[([^\]]+)\]\((https:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>').replace(/\[([^\]]+)\]\([^\s)]+\)/g, '<b>$1</b>');
function textoMd(t) {
  const r = []; let lista = null, tab = null, cod = null, par = [];
  const fecha = () => { if (par.length) r.push(`<p>${par.map(linhaMd).join('<br>')}</p>`); if (lista) r.push(`<ul>${lista.map(x => `<li>${linhaMd(x)}</li>`).join('')}</ul>`);
    if (tab) r.push(`<div class="md-t"><table>${tab.map((l, i) => `<tr>${l.map(c => i ? `<td>${linhaMd(c)}</td>` : `<th>${linhaMd(c)}</th>`).join('')}</tr>`).join('')}</table></div>`); par = []; lista = tab = null; };
  for (const l of String(t || '').split('\n')) {
    if (/^\s*```/.test(l)) { if (cod) { r.push(`<pre>${h(cod.join('\n'))}</pre>`); cod = null; } else { fecha(); cod = []; } continue; }
    if (cod) { cod.push(l); continue; }
    let m; if (!l.trim() || /^\s*(-{3,}|\*{3,})\s*$/.test(l)) fecha();
    else if (m = l.match(/^#{1,6}\s+(.*)/)) { fecha(); r.push(`<h3>${linhaMd(m[1])}</h3>`); }
    else if (/^\s*\|.*\|\s*$/.test(l)) { if (!tab) fecha(); tab = tab || []; const c = l.trim().slice(1, -1).split('|').map(x => x.trim()); if (!c.every(x => /^:?-+:?$/.test(x))) tab.push(c); }
    else if (m = l.match(/^\s*(?:[-*+]|\d+[.)])\s+(.*)/)) { if (!lista) fecha(); (lista = lista || []).push(m[1]); }
    else { if (lista || tab) fecha(); par.push(l.replace(/^\s*>\s?/, '')); }
  }
  if (cod) r.push(`<pre>${h(cod.join('\n'))}</pre>`); fecha(); return r.join('');
}
// O botão vira a peça: o cartão clicado cresce até a caixa aberta. Sem animação para quem pediu menos movimento.
function vira(de, abre) {
  if (!document.startViewTransition || !anima() || !de) { abre(); return; }
  de.style.viewTransitionName = 'peca';
  const t = document.startViewTransition(() => { de.style.viewTransitionName = ''; abre(); caixa.style.viewTransitionName = 'peca'; });
  t.finished.catch(() => {}).finally(() => { caixa.style.viewTransitionName = ''; });
}
function abreCaixa(html, classe) { caixa.className = classe; caixa.innerHTML = html; if (!caixa.open) caixa.showModal(); caixa.focus(); }

// ---------- chats em gaveta ----------
const CH = {id: '', falas: null, antes: false, lido: 0, erro: '', busca: '', voo: ''};
const ESTADO_CH = {pergunta: ['espera você', 'nao'], ativo: ['trabalhando agora', 'az'], parado: ['parou no meio', 'aj'], terminou: ['terminou a vez', 'ok']};
const diaCh = t => { const d = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(t * 1e3).setHours(0, 0, 0, 0)) / 864e5); return d < 1 ? 'Hoje' : d < 2 ? 'Ontem' : 'Antes'; };
function listaCh() {
  const p = semAcento(CH.busca).split(/\s+/).filter(Boolean), l = D.chats.filter(c => p.every(x => semAcento(`${c.titulo} ${c.recado} ${c.pergunta}`).includes(x))).sort((a, b) => b.ultimo - a.ultimo);
  const it = c => `<button class="ch-i" data-chat="${h(c.id)}" ${c.id === CH.id ? 'aria-current="true"' : ''}><i class="ponto ${ESTADO_CH[c.estado][1]}" aria-hidden="true"></i><span><b>${h(c.titulo)}</b><span class="sub peq corta">${h(c.estado === 'pergunta' && c.pergunta || c.recado || ESTADO_CH[c.estado][0])}</span></span><span class="sub peq">${dura(agora() - c.ultimo)}</span></button>`;
  const g = [['Esperando você', l.filter(c => c.estado === 'pergunta')], ...['Hoje', 'Ontem', 'Antes'].map(d => [d, l.filter(c => c.estado !== 'pergunta' && !c.rotina && diaCh(c.ultimo) === d)])], r = l.filter(c => c.rotina && c.estado !== 'pergunta');
  return g.filter(x => x[1].length).map(([t, x]) => `<h3>${t}</h3>${x.map(it).join('')}`).join('') + (r.length ? `<details data-livre="ch-rot" ${p.length ? 'open' : ''}><summary>${pl(r.length, 'rotina', 'rotinas')}</summary>${r.map(it).join('')}</details>` : '') || '<p class="sub">Nenhuma conversa com essa busca.</p>';
}
const falaCh = f => f.quem === 'acao' ? `<details class="ch-a" data-livre="${h(CH.id)}-${f.ini}"><summary>${h(f.feitas.at(-1))}${f.n > 1 ? ` <span>e mais ${pl(f.n - 1, 'ação', 'ações')}</span>` : ''}</summary><ul>${f.feitas.map(x => `<li>${h(x)}</li>`).join('')}</ul></details>` : `<div class="ch-f ${f.quem}"><div>${textoMd(f.texto)}</div>${f.em ? `<time>${quando(f.em)}</time>` : ''}</div>`;
function conversaCh() {
  const c = D.chats.find(x => x.id === CH.id); if (!c) return '<div class="ch-v"><h2>Escolha uma conversa</h2><p class="sub">Ela abre aqui, com as mensagens e o que o Claude fez.</p></div>';
  const [t, cor] = ESTADO_CH[c.estado];
  return `<header><div><h2>${h(c.titulo)}</h2><p class="sub peq">Mexida há ${dura(agora() - c.ultimo)}${c.contexto ? `, ${num(Math.round(c.contexto / 1000))} mil tokens abertos` : ''}${c.gasto ? `, ${num(c.gasto)}% do gasto de 48 h` : ''}</p></div><span class="et ${cor}">${t}</span></header>
  <div class="ch-m rola" data-rol="ch-${h(c.id)}" tabindex="0" aria-label="Mensagens">${CH.erro ? `<p class="av">${h(CH.erro)}</p>` : !CH.falas ? '<p class="sub">Abrindo a conversa…</p>' : `${CH.antes ? '<p class="sub peq ch-x">Só o trecho mais recente aparece aqui.</p>' : ''}${CH.falas.map(falaCh).join('') || '<p class="sub">Sem mensagens para mostrar.</p>'}`}</div>
  ${c.estado === 'pergunta' && c.pergunta ? `<div class="ch-p"><b>Ele perguntou</b><p>${h(c.pergunta)}</p></div>` : ''}<footer class="sub peq">Aqui é leitura. Para responder, abra esta conversa no app do Claude. O painel esconde o que parece senha ou chave.</footer>`;
}
function vChats() {
  if (!D.chats.some(c => c.id === CH.id)) { const c = D.chats.filter(c => !c.rotina).sort((a, b) => (b.estado === 'pergunta') - (a.estado === 'pergunta') || b.ultimo - a.ultimo)[0]; Object.assign(CH, {id: c?.id || '', falas: null, erro: '', lido: 0}); }
  const c = D.chats.find(x => x.id === CH.id); if (c && c.ultimo > CH.lido) lerCh();
  if (!$('#ch-c')) queueMicrotask(() => { const m = $('.ch-m'); if (m) m.scrollTop = m.scrollHeight; }); // voltou para a tela: abre na última mensagem
  return `<h1 class="ch-h">Chats</h1><section class="ch"><aside><label class="busca-v">${ti('busca')}<input id="ch-busca" type="search" placeholder="Buscar conversa" aria-label="Buscar conversa" value="${h(CH.busca)}"></label><div class="ch-l rola" data-rol="ch-lista" id="ch-lista">${listaCh()}</div></aside><article class="cx" id="ch-c">${conversaCh()}</article></section>`;
}
function pintaCh(fim) {
  const a = $('#ch-c'); if (!a) return; const m = $('.ch-m', a), y = m?.scrollTop, perto = !m || m.scrollHeight - m.scrollTop - m.clientHeight < 80, ab = new Set([...a.querySelectorAll('details[open]')].map(d => d.dataset.livre));
  const novo = document.createElement('template'); novo.innerHTML = conversaCh(); const nm = $('.ch-m', novo.content), html = nm?.innerHTML, sel = getSelection();
  if (m && nm && !fim && m.dataset.rol === nm.dataset.rol && (html === CH.pintado || !sel.isCollapsed && m.contains(sel.anchorNode))) { // nada novo nas mensagens, ou há texto selecionado: troca só o que está em volta
    if (html !== CH.pintado) CH.lido = 0; [...a.children].forEach(x => x !== m && x.remove()); let antes = true; for (const x of [...novo.content.children]) { if (x === nm) antes = false; else if (antes) m.before(x); else a.append(x); } return; }
  const foco = m && document.activeElement === m; a.replaceChildren(novo.content); CH.pintado = html; if (foco) $('.ch-m', a)?.focus({preventScroll: true}); a.querySelectorAll('details').forEach(d => { d.open = ab.has(d.dataset.livre); }); const n = $('.ch-m', a); if (n) n.scrollTop = fim || perto ? n.scrollHeight : y;
}
function atualizaCh() { // leitura nova: só a lista e a conversa mudam
  const l = $('#ch-lista'), y = l.scrollTop, ab = $('details', l)?.open; const foco = document.activeElement?.dataset?.chat; l.innerHTML = listaCh(); if (ab && $('details', l)) $('details', l).open = true; l.scrollTop = y; if (foco) $(`[data-chat="${CSS.escape(foco)}"]`, l)?.focus({preventScroll: true});
  const c = D.chats.find(x => x.id === CH.id); if (!c) desenhar(); else if (c.ultimo > CH.lido) lerCh(); else pintaCh();
}
async function lerCh() {
  const id = CH.id, c = D.chats.find(x => x.id === id); if (!c || CH.voo === id) return; CH.voo = id; const novo = !CH.falas;
  try { const r = await pedir(`/api/chat/${id}`); if (CH.id !== id) return; Object.assign(CH, {falas: r.falas, antes: r.antes, erro: '', lido: c.ultimo}); }
  catch (e) { if (CH.id === id) Object.assign(CH, {erro: e instanceof TypeError ? 'O painel não respondeu.' : e.message, lido: c.ultimo}); }
  finally { if (CH.voo === id) CH.voo = ''; } pintaCh(novo);
}
document.addEventListener('input', e => { if (e.target.id === 'ch-busca') { CH.busca = e.target.value; $('#ch-lista').innerHTML = listaCh(); } });

// ---------- oficina ----------
const OF = {itens: null, erro: ''}, PASSO_OF = {cenas: 'Cenas', voz: 'Voz', som: 'Som', montagem: 'Montagem', conferencia: 'Conferência'};
const fotoOf = v => `<button class="of-q" data-obra="${v.id}" data-selo="${v.selo}" data-tipo="${v.tipo}" data-nome="${h(v.nome)}" aria-label="Abrir ${h(v.nome)}"><img src="/oficina_quadro/${v.id}?s=${v.selo}" alt="" loading="lazy" decoding="async">${v.tipo === 'video' ? PLAY : ''}<span class="peq">${v.final ? 'versão inteira' : PASSO_OF[v.passo].toLowerCase()}</span></button>`;
function vOficina() {
  if (!OF.itens && !OF.erro) setTimeout(lerOf);
  const l = OF.itens, vivo = i => agora() - i.em < 600, pa = i => `<ol class="of-p">${Object.entries(PASSO_OF).map(([k, t]) => `<li class="${i.passos[k] ? vivo(i) && i.passos[k] > agora() - 600 ? 'vez' : 'foi' : ''}">${t}</li>`).join('')}</ol>`;
  const um = (i, n) => `<li class="cx of-i"><div class="cab"><div><h2>${h(i.nome)}</h2><p class="sub peq">Mexido há ${dura(agora() - i.em)}, ${pl(i.total, 'arquivo', 'arquivos')} em 24 h</p></div>${vivo(i) ? '<span class="et ok">nascendo agora</span>' : ''}</div>${pa(i)}<div class="of-t rola" data-rol="of-${h(i.nome)}">${i.vistas.slice(0, n).map(fotoOf).join('')}</div></li>`;
  return cab('Oficina', 'O que o Claude está montando: cenas, voz, som e versão pronta, direto das pastas de vídeo.', '<button class="bt" data-ir="garimpo">Abrir o Flow</button>')
  + (OF.erro ? `<p class="av erro">${h(OF.erro)}</p>` : !l ? '<p class="sub">Lendo as pastas…</p>' : l.length ? `<ul class="of">${l.map((i, k) => um(i, k < 4 ? 8 : 5)).join('')}</ul>` : '<section class="cx"><p class="sub">Nenhum arquivo de vídeo novo nas últimas 24 horas.</p></section>');
}
async function lerOf() {
  if (OF.voo || !D || document.hidden || qual() !== 'oficina' || caixa.open) return; OF.voo = true;
  try { const r = await pedir('/api/oficina'), s = JSON.stringify(r.itens); if (s === OF.s && !OF.erro && Date.now() - desenhada < 6e4) return; Object.assign(OF, {itens: r.itens, s, erro: ''}); } catch (e) { OF.erro = e instanceof TypeError ? 'O painel não respondeu.' : e.message; } finally { OF.voo = false; }
  if (qual() === 'oficina' && !caixa.open) desenhar();
}
setInterval(lerOf, 10000); addEventListener('hashchange', () => setTimeout(lerOf));

// ---------- diagnóstico ----------
const PE = {notas: null, erro: ''};
async function lerNotas() { PE.em = Date.now(); try { PE.notas = (await pedir('/api/notas')).notas; PE.erro = ''; } catch (e) { PE.notas = PE.notas || []; PE.erro = e.message; } if (qual() === 'diagnostico' && !caixa.open) desenhar(); }
const mediana = l => { const s = [...l].sort((a, b) => a - b), n = s.length; return n ? n % 2 ? s[n >> 1] : (s[n / 2 - 1] + s[n / 2]) / 2 : null; };
function diagnostico() {
  const t = agora(), sit = D.canais.map(situacaoDe), hoje = new Date().setHours(0, 0, 0, 0) / 1000, metaD = c => c.meta_dia || (c.horarios || []).length, meta = D.canais.reduce((a, c) => a + metaD(c), 0);
  const dias = Array.from({length: 14}, (_, i) => { const d = new Date(hoje * 1000); d.setDate(d.getDate() - 13 + i); const f = new Date(d); f.setDate(f.getDate() + 1); return {t: d / 1000, f: f / 1000, n: 0}; });
  for (const s of sit) for (const x of s.foi) { const d = x.t && dias.find(d => x.t >= d.t && x.t < d.f); if (d) d.n++; }
  const ini7 = dias[6].t, ritmo = sit.map(s => ({c: s.c, n: s.foi.filter(x => x.t >= ini7 && x.t < hoje).length, m: metaD(s.c) * 7})), est = sit.map(s => { const n = s.n('ok') + s.n('hora') + s.n('prog'); return {c: s.c, n, d: metaD(s.c) ? n / metaD(s.c) : null}; });
  const soma = k => sit.reduce((a, s) => a + s.n(k), 0), semHora = soma('hora'), parado = [['Esperando o seu ok', soma('ok'), 'aprovar'], ['Em ajuste', soma('aj'), 'aprovar'], ['Sem horário marcado', semHora, 'postados'], ['Programados', soma('prog'), 'postados'], ['Hora passou, sem confirmação', soma('passou'), 'postados']];
  const mot = new Map(); for (const x of D.historico) if (x.acao !== 'aprovado') for (const m of x.motivos) mot.set(m, (mot.get(m) || 0) + 1);
  const dec = D.historico.length, ok = D.historico.filter(x => x.acao === 'aprovado').length, semMot = D.historico.filter(x => x.acao !== 'aprovado' && !x.motivos.length).length;
  const views = D.canais.filter(c => c.rede === 'youtube').map(c => { const l = (D.postados[c.id] || []).filter(x => x.views != null && x.quando < t - 86400 && x.quando > t - 31 * 86400).map(x => x.views); return {c, n: l.length, v: mediana(l)}; }).filter(x => x.n).sort((a, b) => b.v - a.v);
  const off = D.canais.filter(c => !ligado(c.id)), usam = D.trava?.dentro.length || 0, com = D.agenda_fb.itens.filter(devendo).length, ontem7 = dias.slice(6, 13).reduce((a, d) => a + d.n, 0) / 7;
  const zerados = ritmo.filter(r => r.m && !r.n), seco = est.filter(e => e.d != null && e.d < 3), nomes = l => l.map(x => (x.c || x).nome).join(', '), P = [];
  const poe = (peso, cor, tt, txt, ir, bt) => P.push({peso, cor, tt, txt, ir, bt});
  if (off.length) poe(100, 'nao', `${pl(off.length, 'canal depende', 'canais dependem')} do Chrome para postar`, `Todos dividem um navegador só.${usam ? ` Agora ${pl(usam, 'chat está', 'chats estão')} nele.` : ''} Com o login feito, o painel posta em todos ao mesmo tempo.`, 'conexoes', 'Ligar contas');
  if (zerados.length) poe(90, 'nao', `${pl(zerados.length, 'canal não postou', 'canais não postaram')} em 7 dias`, `${nomes(zerados)}. Canal parado não escala: ou ganha vídeo, ou sai da meta.`, 'postados', 'Ver canais');
  if (seco.length) poe(80, 'nao', `${pl(seco.length, 'canal tem', 'canais têm')} menos de 3 dias de vídeo pela frente`, `Conta o que está pronto e o que já está programado: ${seco.slice(0, 8).map(e => `${e.c.nome} (${e.n})`).join(', ')}${seco.length > 8 ? ` e mais ${seco.length - 8}` : ''}.`, 'oficina', 'Ver o que está nascendo');
  if (soma('passou')) poe(75, 'nao', `${pl(soma('passou'), 'horário passou', 'horários passaram')} sem confirmação`, 'Sem confirmar, não dá para saber se o vídeo saiu nem medir.', 'postados', 'Conferir');
  if (com) poe(70, 'nao', `${pl(com, 'vídeo no ar', 'vídeos no ar')} sem o comentário da Shopee`, 'Página de afiliado sem link não vende.', 'postados', 'Ver quais');
  if (soma('ok')) poe(60, 'aj', `${pl(soma('ok'), 'vídeo espera', 'vídeos esperam')} o seu ok`, 'É a única etapa que só anda com você.', 'aprovar', 'Aprovar');
  if (semHora) poe(55, 'aj', `${pl(semHora, 'vídeo pronto', 'vídeos prontos')} sem horário`, 'Já aprovados ou na agenda, faltando programar.', 'publicar', 'Programar');
  if (soma('aj')) poe(50, 'aj', `${pl(soma('aj'), 'vídeo parado', 'vídeos parados')} em ajuste`, 'Você pediu a mudança e a versão nova não chegou.', 'postados', 'Ver quais');
  return {dias, meta, ontem7, ritmo, parado, mot: [...mot].sort((a, b) => b[1] - a[1]), semMot, dec, ok, views, trava: P.sort((a, b) => b.peso - a.peso)};
}
const barrasD = (l, dica) => { const m = Math.max(1, ...l.map(x => x[1])); return `<ul class="dg-b">${l.map(([n, v, ir, txt]) => `<li data-dica="${h(dica ? dica(n, v, txt) : '')}"><span class="n">${ir ? `<button data-ir="${ir}">${h(n)}</button>` : h(n)}</span><span class="t" aria-hidden="true"><i style="width:${v ? Math.max(1.5, v / m * 100) : 0}%"></i></span><b>${txt || num(v)}</b></li>`).join('')}</ul>`; };
function vDiagnostico() {
  { if (!PE.voo && Date.now() - (PE.em || 0) > (PE.erro ? 3e4 : 3e5)) { PE.voo = 1; lerNotas().finally(() => { PE.voo = 0; }); } }
  const x = diagnostico(), [um, ...resto] = x.trava, maior = Math.max(1, ...x.dias.map(d => d.n)), ds = t => 'dom seg ter qua qui sex sáb'.split(' ')[new Date(t * 1e3).getDay()];
  const lin = p => `<li><i class="ponto ${p.cor}" aria-hidden="true"></i><div class="txt"><h3>${h(p.tt)}</h3><p class="sub peq">${h(p.txt)}</p></div><button class="bt" data-ir="${p.ir}">${p.bt}</button></li>`;
  const r = x.ritmo.filter(r => r.m).sort((a, b) => b.n / b.m - a.n / a.m);
  return cab('Diagnóstico', 'Onde a operação trava e o que mexer primeiro. Tudo sai dos dados do painel.')
  + (um ? `<section class="cx palco dg-um"><p class="sub">O que mais segura a escala agora</p><h2>${h(um.tt)}</h2><p>${h(um.txt)}</p><button class="bt forte" data-ir="${um.ir}">${um.bt}</button></section>` : '<section class="cx palco dg-um"><h2>Nada travado agora</h2></section>')
  + (resto.length ? `<section class="cx"><h2>Depois disso, nesta ordem</h2><ul class="lista">${resto.map(lin).join('')}</ul></section>` : '')
  + `<div class="dg-d"><section class="cx"><h2>Vídeos no ar por dia</h2><p class="sub peq">Média dos últimos 7 dias: <b>${num(x.ontem7)}</b>. A meta somada dos canais é <b>${num(x.meta)}</b> por dia.</p><div class="dg-c">${x.dias.map((d, i) => `<div data-dica="${dia(d.t)}: ${pl(d.n, 'vídeo', 'vídeos')}${i === 13 ? ', até agora' : ''}"><b>${d.n || ''}</b><i class="${i === 13 ? 'hj' : ''}" style="height:${d.n ? Math.max(3, d.n / maior * 100) : 0}%"></i><span>${i === 13 ? 'hoje' : ds(d.t)}</span></div>`).join('')}</div></section>
  <section class="cx"><h2>Ritmo por canal, 7 dias</h2><p class="sub peq">Quanto da meta de cada canal foi ao ar, sem contar hoje.</p>${barrasD(r.map(r => [r.c.nome, Math.min(100, r.n / r.m * 100), `postados/${r.c.id}`, `${r.n} de ${r.m}`]), (n, v, t) => `${n}: ${t}, ${num(Math.round(v))}% da meta`)}</section>
  <section class="cx"><h2>Onde os vídeos estão parados</h2><p class="sub peq">Vídeos que ainda não foram ao ar, por etapa.</p>${barrasD(x.parado, (n, v) => `${n}: ${pl(v, 'vídeo', 'vídeos')}`)}</section>
  <section class="cx"><h2>Por que você recusa</h2><p class="sub peq">Você aprovou ${num(x.ok)} de ${num(x.dec)}. Abaixo, os motivos marcados em ajustes e reprovações.${x.semMot ? ` Outras ${num(x.semMot)} ficaram sem motivo: marcar ajuda a corrigir a causa.` : ''}</p>${x.mot.length ? barrasD(x.mot.map(([n, v]) => [n, v, '']), (n, v) => `${n}: ${pl(v, 'vez', 'vezes')}`) : '<p class="sub">Nenhum motivo marcado ainda.</p>'}</section>
  <section class="cx"><h2>Views do vídeo típico</h2><p class="sub peq">O do meio da lista em cada canal do YouTube, vídeos de 1 a 31 dias. Facebook entra quando for ligado.</p>${x.views.length ? barrasD(x.views.map(v => [v.c.nome, v.v, `canais/${v.c.id}`, curto(Math.round(v.v))]), (n, v) => `${n}: ${num(Math.round(v))} views no vídeo do meio, de ${pl(x.views.find(y => y.c.nome === n).n, 'vídeo', 'vídeos')}`) : '<p class="sub">Sem leitura de views ainda.</p>'}</section>
  <section class="cx"><h2>Pesquisas mais recentes</h2><p class="sub peq">O que as sessões estudaram e guardaram no cofre.</p>${PE.erro ? `<p class="av">${h(PE.erro)}</p>` : !PE.notas ? '<p class="sub">Lendo o cofre…</p>' : `<ul class="dg-n">${[...PE.notas].filter(n => n.grupo !== 'Painéis').sort((a, b) => b.em - a.em).slice(0, 8).map(n => `<li><button data-nota-abre="${h(n.id)}"><b>${h(n.titulo)}</b><span class="sub peq corta2">${h(n.resumo)}</span><span class="sub peq">${n.grupo}, ${quando(n.em)}</span></button></li>`).join('')}</ul>`}</section></div>`;
}
// Dica ao passar o mouse, uma só para todos os gráficos.
document.addEventListener('pointermove', e => {
  const b = e.target.closest?.('[data-dica]'); let d = $('#dica'); if (!b?.dataset.dica) { if (d) d.hidden = true; return; }
  if (!d) { d = document.createElement('div'); d.id = 'dica'; document.body.append(d); } d.hidden = false; d.textContent = b.dataset.dica;
  d.style.transform = `translate(${Math.min(innerWidth - d.offsetWidth - 10, e.clientX + 14)}px,${Math.max(8, e.clientY - d.offsetHeight - 12)}px)`;
}, {passive: true});

document.addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return; const d = b.dataset;
  if (d.chat) { if (d.chat !== CH.id) { Object.assign(CH, {id: d.chat, falas: null, erro: '', lido: 0}); $('#ch-lista [aria-current]')?.removeAttribute('aria-current'); b.setAttribute('aria-current', 'true'); pintaCh(); } lerCh(); if (innerWidth < 981) $('#ch-c').scrollIntoView({block: 'start'}); }
  else if (d.obra) vira(b, () => abreCaixa(`<header class="lt"><h2>${h(d.nome)}</h2><button class="bt" data-fechar="1">Fechar</button></header>${d.tipo === 'video' ? `<video src="/oficina/${d.obra}?s=${d.selo}" controls autoplay playsinline></video>` : `<img src="/oficina/${d.obra}?s=${d.selo}" alt="${h(d.nome)}">`}`, 'tj ver'));
  else if (d.notaAbre) { try { const n = await pedir(`/api/nota/${d.notaAbre}`); vira(b, () => abreCaixa(`<header class="lt"><div><h2>${h(n.titulo)}</h2><p class="sub peq">Mexida ${quando(n.em)}</p></div><button class="bt" data-fechar="1">Fechar</button></header><div class="lt-c">${textoMd(n.texto)}</div>`, 'tj ler')); } catch (x) { falhou(x); } }
});

// ---------- conexões ----------
let escritaT = true; // a escolha da caixa sobrevive ao redesenho: quem quis só leitura não ganha escrita sem ver
const venceLogin = i => D.conexoes.canais[i]?.vence || 0, vencendo = () => D.canais.filter(c => ligado(c.id) && venceLogin(c.id) > agora() && venceLogin(c.id) < agora() + 2 * 86400);
// ---------- WhatsApp e Trello ----------
let zapQ = {qr: ''}, zapT = 0; // o QR vem numa pergunta à parte, só com esta tela aberta
const TIPOS_Z = {erro: 'Algo deu errado', viral: 'Vídeo passou de uma marca de views', postado: 'Vídeo foi ao ar'};
function vWhats(z) {
  const [t, cor] = {ligado: [`ligado${z.numero ? ` no número ${z.numero}` : ''}`, 'ok'], qr: ['esperando você ler o QR', 'aj'], abrindo: ['abrindo', 'aj'], caiu: ['sem sinal, tentando de novo', 'aj']}[z.estado] || ['desligado', 'off'];
  const corpo = z.estado === 'desligado' ? `<button class="bt forte" data-zap="ligar">Ligar WhatsApp</button><p class="sub peq">Os avisos do sino chegam no seu WhatsApp. Este caminho não é o oficial: o WhatsApp pode bloquear o número. O painel só manda para você e não lê suas conversas.</p>`
    : z.estado === 'ligado' ? `<form class="z-a" data-zap-a="1"><fieldset><legend>O que avisar</legend>${Object.entries(TIPOS_Z).map(([k, n]) => `<label><input type="checkbox" name="${k}" ${z.tipos.includes(k) ? 'checked' : ''}> ${n}</label>`).join('')}</fieldset>
      <label class="cp">Mandar para outro número seu<input type="tel" name="para" value="${h(z.para)}" placeholder="Vazio: para o mesmo número" autocomplete="off"></label><p class="sub peq">Mensagem para o próprio número costuma chegar sem tocar o celular. Para tocar, ligue com um segundo número e escreva aqui o principal.</p>
      <div class="bts"><button class="bt forte">Salvar</button><button type="button" class="bt" data-zap="testar">Mandar um teste</button><button type="button" class="bt leve" data-zap="desligar">Desligar</button></div></form>`
    : `<div class="z-qr">${z.estado === 'qr' && zapQ.qr ? `<img src="${zapQ.qr}" width="260" height="260" alt="QR para ligar o WhatsApp">` : '<p class="sub">Um instante…</p>'}</div>${z.estado === 'qr' ? '<ol class="pt"><li>No celular, abra o WhatsApp.</li><li>Entre em <b>Aparelhos conectados</b> e toque em <b>Conectar aparelho</b>.</li><li>Aponte a câmera para este código. Ele muda sozinho.</li></ol>' : ''}<button class="bt leve" data-zap="desligar">Cancelar</button>`;
  return `<section class="cx co co-r" id="co-whats"><div class="co-t"><span class="rede">${ICONES.sino}</span><div><h2>Avisos no WhatsApp</h2><p class="sub peq"><i class="ponto ${cor}" aria-hidden="true"></i> ${h(t)}</p></div></div>${z.motivo ? `<p class="co-e aj">${h(z.motivo)}</p>` : ''}${corpo}</section>`;
}
const vTrelloCo = (tem, pouco) => `<section class="cx co co-r"><div class="co-t"><span class="rede">${ICONES.trello}</span><div><h2>Trello</h2><p class="sub peq">${!tem ? 'não conectado' : pouco ? 'mostra os quadros, mas ainda não cria cartões' : D.trello.escreve ? 'mostra os quadros e cria cartões' : 'conectado'}</p></div></div>${tem && !pouco ? '<button class="bt" data-ir="trello">Abrir os quadros</button>' : `<button class="bt forte" data-abre-guia="trello">${tem ? 'Liberar a criação de cartões' : 'Conectar Trello'}</button><p class="sub peq">Falta um token novo, gerado por você no Trello e colado aqui. Leva um minuto.</p>`}</section>`;
async function ouvirZap() {
  if (!D || document.hidden || qual() !== 'conexoes' || !['abrindo', 'qr', 'caiu'].includes(D.conexoes.whats.estado)) return;
  try { const {qr, ...z} = await pedir('/api/whats'); poeZap(z, qr); } catch { /* o aviso de painel desligado vem da leitura geral */ }
}
function poeZap(z, qr = '') {
  const mudou = JSON.stringify(z) !== JSON.stringify(D.conexoes.whats) || qr !== zapQ.qr; zapQ = {qr}; D.conexoes = {...D.conexoes, whats: z};
  const s = $('#co-whats'); if (mudou && s && !s.contains(document.activeElement?.closest('input'))) s.outerHTML = vWhats(z);
}
setInterval(ouvirZap, 1500);
document.addEventListener('click', async e => {
  const b = e.target.closest('[data-zap]'); if (!b || b.disabled) return; b.disabled = true;
  try { const r = await pedir('/api/whats_' + b.dataset.zap, {}); if (r.recado) recado(r.recado); const {qr, ...z} = await pedir('/api/whats'); document.activeElement?.blur(); poeZap(z, qr); } catch (x) { falhou(x); } finally { b.disabled = false; }
});
document.addEventListener('submit', async e => {
  const f = e.target.closest('[data-zap-a]'); if (!f) return; e.preventDefault();
  try { await pedir('/api/whats_ajustar', {tipos: Object.keys(TIPOS_Z).filter(k => f.elements[k].checked), para: f.elements.para.value}); const {qr, ...z} = await pedir('/api/whats'); document.activeElement?.blur(); poeZap(z, qr); recado('Avisos salvos.'); } catch (x) { falhou(x); }
});
function vConexoes() {
  const x = D.conexoes, k = i => x.canais[i] || {}, nome = i => D.canais.find(z => z.id === i)?.nome || i, pausa = i => D.limites.pausas[i], venceu = i => k(i).ligado && venceLogin(i) && venceLogin(i) <= agora(), caiu = i => pausa(i) && !pausa(i).ate || venceu(i);
  const est = i => caiu(i) ? [venceu(i) ? 'login venceu, entre de novo' : 'caiu, entre de novo', 'nao'] : !k(i).ligado ? ['desligado', 'off'] : pausa(i) ? [`em pausa, volta ${quando(pausa(i).ate)}`, 'aj'] : venceLogin(i) && venceLogin(i) < agora() + 2 * 86400 ? [`vence ${quando(venceLogin(i))}`, 'aj'] : ['ligado', 'ok'];
  const conta = c => {
    const yt = c.rede === 'youtube', falta = c.canais.filter(i => !k(i).ligado || caiu(i)), prox = falta[0] || c.canais.filter(i => vencendo().some(v => v.id === i))[0], pode = yt ? c.canais.every(i => k(i).app) : x.meta, n = c.canais.length - falta.length;
    const bt = !pode && prox ? `<button class="bt" data-abre-guia="${c.rede}">Falta o app ${yt ? 'do Google' : 'da Meta'}</button>` : prox ? `<button class="bt forte" data-entrar="${c.id}" ${yt ? `data-canal="${prox}"` : ''}>${yt ? `Entrar em ${h(nome(prox))}` : 'Entrar e ligar as páginas'}</button>` : '<span class="et ok">tudo ligado</span>';
    return `<li class="cx co"><div class="co-t"><span class="rede">${ICONES[c.rede]}</span><div><h2>${h(c.nome)}</h2><p class="sub peq">${n} de ${c.canais.length} ${yt ? pl(c.canais.length, 'canal', 'canais').replace(/^\S+ /, '') : pl(c.canais.length, 'página', 'páginas').replace(/^\S+ /, '')}</p></div>${bt}</div>
    <ul class="co-c">${c.canais.map(i => { const [t, cor] = est(i); return `<li><i class="ponto ${cor}" aria-hidden="true"></i><b>${h(nome(i))}</b><span class="sub peq">${h(t)}</span>${pausa(i) ? `<span class="motivo peq">${h(pausa(i).motivo)}</span>` : ''}${k(i).nota && !vencendo().some(v => v.id === i) ? `<span class="sub peq">${h(k(i).nota)}</span>` : ''}</li>`; }).join('')}</ul>
    <details data-livre="co-${c.id}"><summary>Outras opções</summary><label class="cp">Onde entrar<select data-chrome="${c.id}"><option value="janela" selected>Janela própria desta conta</option>${Object.entries(x.chromes).map(([p, n]) => `<option value="${h(p)}">Chrome ${h(n)}${p === c.chrome ? ', onde ela já está' : ''}</option>`).join('')}</select></label>
    ${pode ? `<div class="bts">${yt ? c.canais.map(i => `<button class="bt leve" data-entrar="${c.id}" data-canal="${i}">${k(i).ligado ? 'Entrar de novo em' : 'Entrar em'} ${h(nome(i))}</button>`).join('') : `<button class="bt leve" data-entrar="${c.id}">Entrar de novo</button>`}</div>` : ''}</details></li>`;
  };
  // Dois botões e as contas gravadas. O resto fica em Ajustes.
  const rede = (r, titulo, pronto) => {
    const cs = x.contas.filter(c => c.rede === r).sort((a, b) => b.canais.length - a.canais.length), todos = cs.flatMap(c => c.canais.map(i => [i, c])), abertos = todos.filter(([i]) => !k(i).ligado || caiu(i));
    const [i, c] = abertos[0] || [], l = todos.map(([z]) => k(z).login).filter(Boolean).sort((a, b) => b.em - a.em)[0], yt = r === 'youtube';
    const bt = !pronto ? `<button class="bt forte" data-abre-guia="${r}">Conectar ${titulo}</button>` : c ? `<button class="bt forte" data-entrar="${c.id}" ${yt ? `data-canal="${i}"` : ''}>Conectar ${titulo}</button>` : '<span class="et ok">tudo conectado</span>';
    const aviso = !pronto ? `<p class="co-e aj">Falta criar o app ${yt ? 'do Google' : 'da Meta'}. É uma vez só, para todas as contas.</p>` : l && c ? l.estado === 'aberto' ? '<p class="co-e az">Janela aberta. Escolha o canal, marque todas as caixas e clique em Continuar.</p>' : l.estado === 'venceu' ? '<p class="co-e aj">O tempo desse login acabou. Clique em Conectar de novo.</p>' : `<p class="co-e nao">Não conectou. ${h(l.texto)}</p>` : '';
    return `<section class="cx co co-r"><div class="co-t"><span class="rede">${ICONES[r]}</span><div><h2>${titulo}</h2><p class="sub peq">${todos.length - abertos.length} de ${todos.length} ${yt ? 'canais conectados' : 'páginas conectadas'}</p></div></div>${bt}${aviso}
    <ul class="co-c">${todos.map(([z, d]) => { const [t, cor] = est(z), on = k(z).ligado && !caiu(z); return `<li><i class="ponto ${cor}" aria-hidden="true"></i><b>${h(nome(z))}</b><span class="sub peq">${on ? h(t === 'ligado' ? 'conectado' : t) : k(z).ligado ? h(t) : 'não conectado'}</span>${on ? `<button class="bt leve" data-ir="canais/${z}">Ver métricas</button>` : ''}</li>`; }).join('')}</ul></section>`;
  };
  const app = (id, a, b, tem) => `<form class="bts" data-app="${id}">${id === 'google' ? `<label class="cp">Vale para<select name="conta"><option value="">Todas as contas</option>${x.contas.filter(c => c.rede === 'youtube').map(c => `<option value="${c.id}">Só ${h(c.nome)}</option>`).join('')}</select></label>` : ''}<label class="cp" style="flex:1 1 180px">${a}<input type="text" name="id" required autocomplete="off"></label><label class="cp" style="flex:1 1 180px">${b}<input type="password" name="segredo" required autocomplete="off"></label><button class="bt ${tem ? '' : 'forte'}" style="align-self:end">${tem ? 'Trocar' : 'Salvar'}</button></form>`;
  // Um passo por vez, e o painel lembra onde você parou.
  const guia = (r, passos, form) => { const i = Math.min(+localStorage.getItem('passo-' + r) || 0, passos.length - 1), f = passos.findIndex(p => p.includes('cole abaixo'));
    return `<div class="passo"><p class="sub peq">Passo ${i + 1} de ${passos.length}</p><div class="regua" aria-hidden="true">${passos.map((_, k) => `<i class="${k <= i ? 'on' : ''}"></i>`).join('')}</div><p>${passos[i]}</p>${i === f ? form : ''}<div class="bts">${i ? `<button class="bt leve" data-passo="${r}" data-vai="${i - 1}">Voltar</button>` : ''}${i < passos.length - 1 ? `<button class="bt ${i === f ? '' : 'forte'}" data-passo="${r}" data-vai="${i + 1}">${i === f ? 'Já salvei, próximo' : 'Feito, próximo'}</button>` : ''}</div></div>`; };
  const peca = (id, r, t, tem, corpo) => `<details data-livre="guia-${id}"><summary>${ICONES[r]}<b>${t}</b><span class="et ${tem ? 'ok' : 'aj'}">${tem ? 'pronto' : 'falta fazer'}</span></summary><div class="co-g">${corpo}</div></details>`;
  const pouco = x.trello && D.trello.escreve === false, vence = vencendo();
  return cab('Conexões', 'Clique, entre na conta e pronto. O painel grava.') + `
  ${vence.length ? `<p class="av">O login de ${h(vence.map(c => c.nome).join(', '))} vence em breve. Conecte de novo antes para nenhuma postagem parar.</p>` : ''}
  ${x.arquivo_google ? `<div class="cx passo"><p><b>Achei a chave do Google na pasta Downloads</b>, baixada ${quando(x.arquivo_google)}. O painel guarda a chave no Windows e apaga o arquivo.</p><div class="bts"><button class="bt forte" data-arquivo="${x.arquivo_google}">Usar esta chave</button></div></div>` : ''}
  <div class="co-2">${rede('youtube', 'YouTube', x.google)}${rede('facebook', 'Facebook', x.meta)}${vWhats(x.whats)}${vTrelloCo(x.trello, pouco)}</div>
  <details class="co-m" data-livre="co-aj"><summary>Ajustes</summary><ul class="co-l">${x.contas.map(conta).join('')}</ul>
  <section class="cx co-a"><h2>Configuração, só uma vez</h2>
  ${peca('facebook', 'facebook', 'App da Meta', x.meta, guia('facebook', x.passos.meta, app('meta', 'ID do app', 'Chave secreta do app', x.meta)) + (x.meta ? `<p class="sub peq">O botão Entrar não funcionou? Abra o <a href="https://developers.facebook.com/tools/explorer/" target="_blank" rel="noopener">Explorador da Graph API</a> com o perfil certo, escolha o seu app, marque as permissões e as páginas, gere o token e cole aqui. Um por perfil.</p><form class="bts" data-token="1"><label class="cp" style="flex:1 1 180px">Token do perfil<input type="password" name="token" required autocomplete="off"></label><button class="bt" style="align-self:end">Buscar páginas</button></form>` : ''))}
  ${peca('youtube', 'youtube', 'App do Google', x.google, x.google ? `<p class="sub">Já está pronto. Só mexa aqui se trocar o app.</p>${app('google', 'ID do cliente', 'Chave secreta do cliente', true)}` : guia('youtube', x.passos.google, app('google', 'ID do cliente', 'Chave secreta do cliente', false)))}
  ${peca('trello', 'trello', 'Chave do Trello', x.trello && !pouco, `<ol class="pt">${x.passos.trello.map(p => `<li>${p}</li>`).join('')}</ol><form class="bts" data-trello="1"><label class="cp" style="flex:1 1 200px">Chave da API<input type="password" name="chave" required autocomplete="off"></label><label class="peq" style="flex:1 1 100%;order:-1"><input type="checkbox" name="escrita" ${escritaT ? 'checked' : ''}> Gerar token que também cria cartões. O painel só cria quando você clica em Trello no Garimpo.</label><a class="bt" id="gerar" aria-disabled="true" target="_blank" rel="noopener" style="align-self:end">Gerar token</a><label class="cp" style="flex:1 1 200px">Token<input type="password" name="token" required autocomplete="off"></label><button class="bt ${x.trello ? '' : 'forte'}" style="align-self:end">${x.trello ? 'Trocar' : 'Conectar'}</button></form>`)}
  <p class="sub peq">Limite de 24 h: YouTube ${num(D.limites.youtube)} de ${D.limites.max.youtube} envios, Facebook ${D.limites.max.facebook} reels por página. As chaves ficam no Windows, nunca em arquivo de texto, nota ou chat. Instagram e TikTok ainda não têm conexão.</p></section></details>`;
}
document.addEventListener('click', e => { const b = e.target.closest('[data-abre-guia]'); if (b) abreGuia(b.dataset.abreGuia, 10); });
function abreGuia(qualG, vezes) { // vindo de outra aba, a tela de Conexões ainda está sendo montada
  const g = $(`details[data-livre="guia-${qualG}"]`); if (!g) { if (vezes) setTimeout(abreGuia, 100, qualG, vezes - 1); return; }
  { for (let d = g; d; d = d.parentElement.closest('details')) d.open = true; g.scrollIntoView({block: 'start', behavior: anima() ? 'smooth' : 'auto'}); }
}

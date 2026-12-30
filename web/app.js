'use strict';
const $ = (s, r = document) => r.querySelector(s), tela = $('#tela'), caixa = $('#caixa');
const h = t => String(t ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const TELAS = {agora: 'Agora', aprovar: 'Aprovar', publicar: 'Publicar', postados: 'Postados', canais: 'Ao vivo', garimpo: 'Garimpo', oficina: 'Oficina', diagnostico: 'Diagnóstico', trello: 'Trello', chats: 'Chats', conexoes: 'Conexões'};
const MOTIVOS = ['Gancho fraco', 'História confusa', 'Ritmo lento', 'Rosto mudou', 'Erro de imagem', 'Fala ou voz', 'Som ou música', 'Legenda', 'Final', 'Tema repetido', 'Risco de política'];
let D = null, atual = null, rasc = {motivos: new Set(), notas: [], analise: '', nota: ''}, mudo = false;
let grupo = null, abertos = new Set(); // grupo na tela Aprovar, listas inteiras abertas
let tocando = null; // o que o player tem agora: {chave, selo, canal, nome}. O ok vale para isto

// ---------- utilidades ----------
const agora = () => Date.now() / 1000;
const dois = n => String(n).padStart(2, '0');
const hora = t => { const d = new Date(t * 1000); return `${dois(d.getHours())}:${dois(d.getMinutes())}`; };
const dia = t => { const d = new Date(t * 1000); return `${dois(d.getDate())}/${dois(d.getMonth() + 1)}`; };
const quando = t => { if (!t) return 'assim que liberar'; const dd = Math.round((new Date(t * 1e3).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 864e5); return `${({0: 'hoje', 1: 'amanhã', '-1': 'ontem'})[dd] ?? dia(t)} ${hora(t)}`; };
const dura = s => { const m = Math.max(0, Math.round(s / 60)); return m < 60 ? `${m} min` : m < 2880 ? `${Math.floor(m / 60)} h${m % 60 ? ' ' + dois(m % 60) : ''}` : `${Math.floor(m / 1440)} dias`; };
const num = n => n == null ? 'não medido' : Number(n).toLocaleString('pt-BR', {maximumFractionDigits: 1});
const casas = () => [...D.canais, ...D.perfis]; // canais, páginas e perfis: tudo que já recebeu vídeo nosso
const canal = id => casas().find(c => c.id === id) || {nome: id};
const REDES = {youtube: 'YouTube', facebook: 'Facebook', instagram: 'Instagram', tiktok: 'TikTok'};
// Título de gente no lugar do nome do arquivo.
const rotulo = v => { const s = v.nome.replace(/^(s\d{4}-)?([cwf]\d+-)?(motor3d-|3d-)?/i, '').replace(/[-_]+/g, ' ').trim() || v.nome; return v.titulo || (/^[A-Z]{2}\d+/.test(v.nome) ? v.nome : s[0].toUpperCase() + s.slice(1)); };
const codigo = v => /^[A-Z]{2}\d+/.test(v.nome) ? v.nome : '';
const data = t => { const d = new Date(t * 1e3); return dia(t) + (d.getFullYear() === new Date().getFullYear() ? '' : `/${d.getFullYear()}`); };
const relogio = s => `${Math.floor(s / 60)}:${dois(Math.floor(s % 60))}`;
const paraCampo = t => t ? `${new Date(t * 1e3).getFullYear()}-${dia(t).split('/').reverse().join('-')}T${hora(t)}` : '';

function recado(texto, acao, f) {
  const d = document.createElement('div'); d.className = 'rec'; d.innerHTML = `<span>${h(texto)}</span>`;
  const erro = acao === 'Fechar'; // erro espera você ler; os iguais viram um só, e nunca mais de três
  if (erro) { d.classList.add('erro'); f = () => {}; const e = [...document.querySelectorAll('.rec.erro')]; for (const x of e) if (x.firstChild.textContent === texto) x.remove(); while (document.querySelectorAll('.rec.erro').length > 2) $('.rec.erro').remove(); }
  if (acao) { const b = document.createElement('button'); b.textContent = acao; b.onclick = () => { d.remove(); f(); }; d.append(b); }
  const r = $('#recados'); r.append(d);
  if (r.showPopover) { r.popover = 'manual'; if (r.matches(':popover-open')) r.hidePopover(); r.showPopover(); } // volta ao topo, acima da caixa aberta
  if (!erro) setTimeout(() => d.remove(), acao ? 9000 : 6000);
}
const falhou = e => recado(e instanceof TypeError ? 'O painel não respondeu.' : e.message, 'Fechar');
async function pedir(rota, corpo, mais) {
  const r = await fetch(rota, corpo === undefined ? {} : {...mais, method: 'POST', headers: {'Content-Type': 'application/json', 'X-Painel': $('meta[name=token]').content}, body: JSON.stringify(corpo)});
  const j = await r.json().catch(() => ({erro: 'O painel respondeu algo que não entendi.'}));
  if (!r.ok) throw Object.assign(new Error(j.erro || `Falhou (${r.status}).`), {status: r.status});
  return j;
}
async function fazer(rota, corpo, ok) {
  if (mudo) { recado('Um instante: ainda estou terminando a ação anterior.'); return; } mudo = true;
  // Nas ações da fila, a releitura vem depois e não prende o próximo clique. As de conexão precisam dela antes de seguir.
  try { const j = await pedir(rota, corpo); if (ok) recado(ok); const l = ler(true); if (/app|trello|paginas|entrar/.test(rota)) await l; return j; }
  catch (e) { falhou(e); } finally { mudo = false; }
}

// ---------- contas em cima dos dados ----------
const decisao = v => D.decisoes_videos[v.arquivo];
let porChave = new Map(), porArquivo = new Map(), postDe = new Map(), usados = new Set(), daAgenda = new Map(), ordem = {};
function indice() { // uma vez por leitura: as telas consultam por chave em vez de varrer a lista inteira
  const m = (l, k) => { const r = new Map(); for (const x of l) if (x[k] && !r.has(x[k])) r.set(x[k], x); return r; };
  porChave = m(D.videos, 'chave'); porArquivo = m(D.videos, 'arquivo'); postDe = m(D.postagens.filter(p => p.estado !== 'cancelada'), 'arquivo');
  usados = new Set(D.usados); daAgenda = m([...D.agenda_fb.itens].sort((a, b) => !!b.marcado - !!a.marcado), 'codigo'); ordem = Object.fromEntries(D.canais.map((c, i) => [c.id, i]));
}
const postagemDe = v => postDe.get(v.arquivo);
// O mesmo reel na agenda do Facebook, que outra sessão também usa. O código vale em qualquer página.
const naAgenda = v => canal(v.canal).rede === 'facebook' ? daAgenda.get(v.nome.match(/^[A-Z]{1,2}\d+/)?.[0]) : null;
const jaFoi = v => { const a = naAgenda(v); return !!a && (a.marcado || a.situacao === 'postado') || usados.has(v.arquivo) && !postDe.has(v.arquivo); };
const filaDe = g => doGrupo(paraAprovar(), g).sort((a, b) => ordem[a.canal] - ordem[b.canal]); // a mesma ordem da lista na tela
const paraAprovar = () => D.videos.filter(v => v.etapa === 'pronto' && v.chave && !decisao(v));
const doGrupo = (l, g) => l.filter(v => v.grupo === g);
const atualDe = v => v?.etapa === 'decidido' ? D.videos.find(x => x.chave && x.etapa !== 'decidido' && x.canal === v.canal && x.nome === v.nome) : null; // a versão que está valendo no lugar desta
const vale = v => ['pronto', 'refazendo'].includes(v.etapa) || v.etapa === 'decidido' && !v.sem_setas && (a => !a || ['ajuste', 'reprovado'].includes(decisao(a)?.acao))(atualDe(v));
const semPostagem = () => D.videos.filter(v => vale(v) && decisao(v)?.acao === 'aprovado' && !postagemDe(v) && !jaFoi(v));
// Onde o vídeo está depois do ok: no ar, com hora marcada ou faltando programar. Versão antiga só conta se foi ela que saiu.
function situ(v) {
  const p = postagemDe(v), a = naAgenda(v), nosso = a && (a.arquivo === v.arquivo || !atualDe(v)) ? a : null;
  if (p?.estado === 'publicada') return {k: 'ar', t: 'no ar', c: 'ok', link: p.url};
  if (nosso?.situacao === 'postado') return {k: 'ar', t: 'no ar', c: 'ok', link: nosso.link};
  if (p?.estado === 'agendada') return {k: 'prog', t: `programado ${quando(p.quando)}`, c: 'az', link: p.url};
  if (nosso?.situacao === 'programado') return {k: 'prog', t: `programado ${quando(nosso.quando)}`, c: 'az', link: nosso.link};
  if (nosso?.situacao === 'conferir') return nosso.marcado === false ? {k: 'falta', t: `falta programar, o horário passou (${quando(nosso.quando)})`, c: 'nao'} : {k: 'conf', t: `conferir se saiu ${quando(nosso.quando)}`, c: 'aj'};
  if (nosso) return {k: 'falta', t: `falta programar, vai ${quando(nosso.quando)}`, c: 'aj'};
  if (v.etapa === 'postado') return {k: 'ar', t: 'no ar', c: 'ok'};
  if (v.etapa === 'agendado') return {k: 'prog', t: `programado${v.agendado ? ' ' + quando(v.agendado) : ''}`, c: 'az'};
  return canal(v.canal).rede === 'facebook' && decisao(v)?.acao === 'aprovado' && vale(v) && !p ? {k: 'falta', t: 'aprovado, sem horário', c: 'aj'} : null;
}
const passoDe = v => { const s = situ(v); return s ? `<i class="pos ${s.c}">${h(s.t)}</i>` : ''; };
// Conta por página: a agenda manda, e o aprovado que ainda não está nela entra como falta.
function porPagina(id) {
  const n = {ar: 0, prog: 0, falta: 0, conf: 0, ultimo: 0}, tem = new Set();
  for (const x of D.agenda_fb.itens) if (x.canal === id) { tem.add(x.codigo); n[{postado: 'ar', programado: 'prog', 'a programar': 'falta', conferir: x.marcado === false ? 'falta' : 'conf'}[x.situacao]]++; if (x.situacao === 'programado') n.ultimo = Math.max(n.ultimo, x.quando); }
  for (const v of D.videos) if (v.canal === id && v.chave && !tem.has(codigo(v) || v.nome)) { const s = situ(v); if (s) { tem.add(codigo(v) || v.nome); n[s.k]++; if (s.k === 'prog') n.ultimo = Math.max(n.ultimo, postagemDe(v)?.quando || 0); } }
  return {...n, total: n.ar + n.prog + n.falta + n.conf};
}
const porEstado = (...e) => D.postagens.filter(p => e.includes(p.estado));
const noEstoque = c => D.videos.filter(v => v.canal === c.id && (v.etapa === 'pronto' || vale(v) && decisao(v)?.acao === 'aprovado') && !['reprovado', 'ajuste'].includes(decisao(v)?.acao)
  && !['enviando', 'agendada', 'publicada', 'incerta'].includes(postagemDe(v)?.estado) && !jaFoi(v));
const estoque = c => noEstoque(c).length;
const idDe = x => x.id || x.link?.split(/[?#]/)[0].replace(/\/$/, '').split('/').pop() || '';
function compromissos(c) { // tudo que tem hora marcada neste canal
  const r = [], pos = t => ({t, e: t < agora() ? 'posto' : 'marcado'}), perto = (a, b) => a && b && Math.abs(a - b) < 60;
  const ps = D.postagens.filter(p => p.canal === c.id && p.estado !== 'cancelada'), stem = p => p.arquivo.split(/[\\/]/).pop().replace(/\.mp4$/i, '');
  // O mesmo vídeo pode estar na fila do painel e na nota: conta uma vez, e a fila do painel manda.
  const naFila = a => ps.some(p => a.arquivo && (stem(p) === a.arquivo || stem(p).startsWith(a.arquivo + '-')) || perto(p.quando, a.quando));
  const ag = D.agenda.filter(a => a.canal === c.id);
  for (const a of ag) if (!naFila(a)) r.push({...(a.link ? pos(a.quando) : {t: a.quando, e: a.quando < agora() ? 'furo' : 'espera'}), n: D.videos.find(v => v.canal === c.id && a.arquivo && v.arquivo?.includes(a.arquivo))?.titulo || a.titulo, link: !a.link || a.link.startsWith('http') ? a.link : `https://www.youtube.com/shorts/${a.link}`});
  // Reels do Facebook: a agenda única diz o que está programado na página e o que ainda falta programar.
  const fb = D.agenda_fb.itens.filter(a => a.canal === c.id && a.quando && !naFila({arquivo: a.codigo, quando: a.quando}) && !ag.some(x => perto(x.quando, a.quando)));
  for (const a of fb) r.push({t: a.quando, e: {postado: 'posto', programado: 'marcado', 'a programar': 'espera', conferir: 'furo'}[a.situacao], n: `${a.codigo}, ${a.titulo}`, link: a.link, v: porArquivo.get(a.arquivo)});
  for (const v of D.videos) { const t = v.agendado || (v.publicado > 1 && v.publicado);
    if (v.canal === c.id && t && ![...ag, ...fb].some(a => perto(a.quando, t)) && !ps.some(p => p.arquivo === v.arquivo)) r.push({...pos(t), n: rotulo(v), v}); }
  for (const p of ps) { const foi = ['agendada', 'publicada'].includes(p.estado), t = foi ? p.saiu || p.quando : p.quando;
    if (t) r.push({...(foi ? pos(t) : {t, e: t < agora() ? 'furo' : 'espera'}), n: p.titulo || p.descricao.split('\n')[0], link: p.url, v: porArquivo.get(p.arquivo)}); }
  // O que o próprio YouTube diz que está agendado manda na hora: vale para o que foi programado ou mudado fora do painel.
  for (const x of D.aovivo.lugares[c.id]?.agendados || []) if (x.quando > agora()) {
    const y = r.find(y => idDe(y) === x.id) || r.find(y => perto(y.t, x.quando) && !idDe(y)), novo = {t: x.quando, e: 'marcado', link: x.link, id: x.id};
    if (y) Object.assign(y, novo); else r.push({...novo, n: x.titulo});
  }
  return r;
}

const leAgenda = c => c.agenda || c.rede === 'facebook' && !D.agenda_fb.erro || D.conexoes.canais[c.id]?.ligado; // sem isto, "vazio" seria chute

// ---------- telas ----------
const pl = (n, um, mais) => `${num(n)} ${n === 1 ? um : mais}`;
const cab = (t, s, b = '') => `<header class="cab"><div><h1>${t}</h1><p class="sub">${s}</p></div>${b ? `<div class="bts">${b}</div>` : ''}</header>`;
const ic = d => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
const ICONES = {
  garimpo: ic('<path d="M7 4h10l4 5.500L12 20.500 3 9.500z"/><path d="M3 9.500h18M9.500 9.500l2.500 11 2.500-11L12 4z"/>'), sino: ic('<path d="M6 10a6 6 0 0 1 12 0c0 5.500 2 6.500 2 7H4c0-.5 2-1.500 2-7z"/><path d="M10 20.500h4"/>'),
  agora: ic('<path d="M3 12h4l3-8 4 16 3-8h4"/>'), aprovar: ic('<rect x="6" y="3" width="12" height="18" rx="3"/><path d="m9.5 12.2 1.8 1.8 3.4-3.8"/>'),
  publicar: ic('<path d="M21 3 10 14M21 3l-7 18-4-7-7-4z"/>'), postados: ic('<circle cx="12" cy="12" r="9"/><path d="m8 12.4 2.700 2.700L16 9.600"/>'), canais: ic('<rect x="3" y="4" width="7" height="16" rx="2.5"/><rect x="14" y="4" width="7" height="16" rx="2.5"/>'),
  oficina: ic('<path d="m14.500 6.500 3 3M4 20l1-4L16 5a2.100 2.100 0 0 1 3 3L8 19z"/><path d="M13 20h7"/>'), diagnostico: ic('<path d="M4 4v16h16"/><path d="M8.500 16v-4M13 16V8M17.500 16v-6"/>'), pinterest: ic('<circle cx="12" cy="12" r="9"/><path d="m10 20 2.200-9.500M9 12.500c-1.400-3 .6-5.500 3.300-5.500 2.500 0 3.900 1.700 3.400 4.200-.5 2.300-2.700 3.800-4.300 2.600"/>'), flow: ic('<path d="M12 3c.6 5.200 3.800 8.400 9 9-5.200.6-8.400 3.800-9 9-.6-5.200-3.800-8.400-9-9 5.200-.6 8.400-3.800 9-9z"/>'),
  chats: ic('<path d="M20 11.5a7.5 7.5 0 0 1-11 6.6L4 20l1.9-5A7.5 7.5 0 1 1 20 11.5z"/>'), chrome: ic('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.500"/><path d="M12 8.500h8.300M9 13.800 4.800 6.700M15 13.800 10.900 21"/>'), conexoes: ic('<path d="M9 7V3m6 4V3M6 7h12v4a6 6 0 0 1-12 0zM12 17v4"/>'),
  youtube: ic('<rect x="2.5" y="5.5" width="19" height="13" rx="4"/><path d="m10.3 9.3 4.7 2.7-4.7 2.7z" fill="currentColor"/>'), facebook: ic('<path d="M10.200 21v-7.500H7.500v-3.200h2.700V8c0-2.900 1.700-4.500 4.300-4.500 1 0 2 .15 2 .15v2.700h-1.300c-1.300 0-1.700.8-1.700 1.650v2.300h2.900l-.5 3.200h-2.400V21z" fill="currentColor" stroke="none"/>'),
  instagram: ic('<rect x="3.5" y="3.5" width="17" height="17" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="16.800" cy="7.200" r=".6" fill="currentColor"/>'), tiktok: ic('<path d="M13.500 3.500v11.300a3.700 3.700 0 1 1-3.700-3.700M13.500 3.500c.3 2.700 2.200 4.600 5 4.800"/>'),
  trello: ic('<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M8.500 7.500v9M15.500 7.500v5" stroke-width="3"/>')};
// Quadro do próprio vídeo. O selo na URL troca a imagem quando o arquivo muda.
const quadro = v => v?.chave ? `<img src="${v.capa ? `/midia/${v.capa}` : `/quadro/${v.chave}?s=${v.selo}`}" alt="" loading="lazy" decoding="async">` : '';
const PLAY = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.500v11l9.500-5.500z"/></svg>';
const regua = (d, classe) => `<div class="regua ${classe}" role="img" aria-label="${pl(d, 'dia', 'dias')} de estoque">${Array.from({length: 14}, (_, i) => `<i ${i < Math.ceil(d) ? 'class="on"' : ''}></i>`).join('')}</div>`;
const folga = d => d < 1 ? 'nao' : d < 3 ? 'aj' : 'ok';
const mini = v => `<span class="mini">${quadro(v)}</span>`;

function vAgora() {
  const pend = [], ap = paraAprovar(), lib = porEstado('aguardando'), duv = porEstado('incerta', 'erro');
  const caiu = Object.entries(D.limites.pausas).filter(([, p]) => !p.ate);
  if (caiu.length) pend.push([`Entre de novo em ${pl(caiu.length, 'canal', 'canais')}`, `${caiu.map(([c]) => canal(c).nome).join(', ')}. Os envios esperam você.`, 'conexoes', 'Entrar', 'nao']);
  if (duv.length) pend.push([`${pl(duv.length, 'postagem', 'postagens')} com problema`, duv[0].erro || 'O envio caiu no meio e preciso que você confira.', 'publicar', 'Resolver', 'nao']);
  if (lib.length) pend.push([`${pl(lib.length, 'postagem', 'postagens')} para liberar`, 'Título, capa e horário já montados.', 'publicar', 'Liberar', 'az']);
  if (semPostagem().length) pend.push([`${pl(semPostagem().length, 'aprovado', 'aprovados')} sem postagem montada`, 'Falta escolher o horário.', 'publicar', 'Montar', 'aj']);
  for (const c of D.chats.filter(c => c.estado === 'pergunta')) pend.push([`${c.titulo} espera sua resposta`, c.pergunta, 'chats', 'Ver', 'aj']);
  const off = D.canais.filter(c => !D.conexoes.canais[c.id]?.ligado);
  if (off.length) pend.push([`${pl(off.length, 'canal ainda depende', 'canais ainda dependem')} do Chrome`, off.map(c => c.nome).join(', '), 'conexoes', 'Conectar', 'aj']);
  if (!D.trello.ligado) pend.push(['Trello ainda não conectado', 'Falta a sua chave e o seu token. O passo a passo está em Conexões.', 'conexoes', 'Conectar', 'aj']);
  const porCanal = D.canais.map(c => [c, ap.filter(v => v.canal === c.id)]).filter(g => g[1].length);
  // Uma vitrine por grupo: história de IA, 3D e meme nunca aparecem na mesma fileira.
  const vitrine = ([g, nome]) => { const l = doGrupo(ap, g), pc = porCanal.map(x => [x[0], doGrupo(x[1], g)]).filter(x => x[1].length), palco = [];
    for (let i = 0; palco.length < Math.min(12, l.length); i++) for (const x of pc) if (x[1][i] && palco.length < 12) palco.push(x[1][i]);
    return `<section class="cx palco"><div class="cab"><div><h2>${nome}</h2><p class="sub">${l.length ? `${pl(l.length, 'vídeo espera', 'vídeos esperam')} o seu ok: ${pc.map(x => `${x[1].length} ${h(x[0].nome)}`).join(', ')}` : 'Tudo decidido.'}</p></div>${l.length ? `<button class="bt ${g === cheio ? 'forte vivo' : ''}" data-assistir="${l[0].chave}">${PLAY}Assistir e decidir</button>` : ''}</div>
    ${l.length ? `<div class="reels">${palco.map(v => `<button class="reel" data-assistir="${v.chave}" aria-label="Assistir ${h(rotulo(v))}, ${h(canal(v.canal).nome)}">${quadro(v)}<i class="play">${PLAY}</i><span class="leg2"><b>${h(rotulo(v))}</b><span>${h(canal(v.canal).nome)}${codigo(v) && v.titulo ? ', ' + codigo(v) : ''}</span></span></button>`).join('')}</div>` : ''}</section>`; };
  const gr = Object.entries(D.grupos), cheio = gr.find(([g]) => doGrupo(ap, g).length)?.[0];
  let blocos = ''; // sempre na mesma ordem; dois grupos curtos seguidos dividem a linha
  for (let i = 0; i < gr.length; i++) { const curto = k => gr[k] && doGrupo(ap, gr[k][0]).length < 5, par = curto(i) && curto(i + 1); blocos += par ? `<div class="duas">${vitrine(gr[i])}${vitrine(gr[++i])}</div>` : vitrine(gr[i]); }
  const noAr = casas().flatMap(noArDe), semana = noAr.filter(x => x.quando > agora() - 7 * 86400).length;
  const t = D.trava, usam = t?.dentro || [], demora = v => v.previsto && agora() - v.desde > v.previsto * 120;
  const sete = [0, 0, 0, 0, 0, 0, 0], hoje0 = new Date().setHours(0, 0, 0, 0) / 1e3;
  for (const c of D.canais) for (const x of compromissos(c)) { const i = Math.floor((x.t - hoje0) / 86400); if (x.e === 'marcado' && i >= 0 && i < 7) sete[i]++; }
  const marcados = sete.reduce((a, b) => a + b, 0), maior = Math.max(1, ...sete), comEst = D.canais.filter(c => estoque(c)).length;
  const kpi = (ir, nome, valor, nota, desenho, n) => `<button class="kpi" data-ir="${ir}"><span class="topo">${nome}${ICONES[nome === 'Chrome' ? 'chrome' : ir]}</span><span><strong ${n == null ? '' : `data-n="${n}"`}>${valor}</strong><em>${nota}</em></span>${desenho}</button>`;
  const dias = Array.from({length: 6}, (_, i) => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + i); return d / 1e3; });
  return cab('Agora', `Lido às ${hora(D.lido)}. O painel se atualiza sozinho.`) + blocos
  + `<section class="kpis" aria-label="Resumo">${[
    kpi('aprovar', 'Para aprovar', num(ap.length), porCanal.length ? `em ${pl(porCanal.length, 'canal', 'canais')}` : 'tudo decidido', `<span class="fatias">${porCanal.map(g => `<i style="flex:${g[1].length}" title="${h(g[0].nome)}: ${g[1].length}"></i>`).join('')}</span>`, ap.length),
    kpi('publicar', 'Agendados', num(marcados), 'nos próximos 7 dias', `<span class="colunas">${sete.map((q, i) => `<i class="${q ? '' : 'zero'}" style="height:${q ? 30 + 70 * q / maior : 12}%" title="${i ? dia(hoje0 + i * 86400 + 43200) : 'Hoje'}: ${q}"></i>`).join('')}</span>`, marcados),
    kpi('postados', 'Postados', num(noAr.length), semana ? `${num(semana)} nos últimos 7 dias` : 'nenhum nos últimos 7 dias', `<span class="regua" title="Canais com vídeo pronto em estoque: ${comEst} de ${D.canais.length}">${D.canais.map(c => `<i class="${estoque(c) ? 'on' : ''}" title="${h(c.nome)}: ${pl(estoque(c), 'vídeo pronto', 'vídeos prontos')}"></i>`).join('')}</span>`, noAr.length),
    kpi('chats', 'Chrome', !t ? 'Sem leitura' : usam.length ? pl(usam.length, 'chat', 'chats') : 'Livre', !t ? 'não consegui ler o quadro' : usam.length ? 'usando agora' : 'ninguém usando', `<span class="regua">${usam.map(v => `<i class="on" title="${h(v.sessao)}"></i>`).join('')}</span>`)].join('')}</section>`
  + (D.alertas.length ? `<section aria-label="Avisos">${D.alertas.map(a => `<p class="av ${a.nivel}">${h(a.texto)}</p>`).join('')}</section>` : '')
  + `<div class="duas"><section class="cx"><h2>Precisa de você</h2>${pend.length ? `<ul class="lista">${pend.map(p => `<li><i class="ponto ${p[4]}"></i><div class="txt"><h3>${h(p[0])}</h3><p class="sub peq corta">${h(p[1])}</p></div><button class="bt" data-ir="${p[2]}">${p[3]}</button></li>`).join('')}</ul>` : '<p class="vazio">Nada parado em você.</p>'}</section>
  <section class="cx"><h2>Quem está no Chrome</h2>${!t ? '<p class="vazio">Não consegui ler o quadro.</p>' : usam.length ? `<ul class="lista">${usam.map(v => `<li><i class="ponto ${v.vencida ? 'nao' : 'aj'}"></i><div class="txt"><h3>${h(v.sessao)}</h3><p class="sub peq corta">${h(v.fazendo)}</p><p class="sub peq">${[v.lugar, v.perfil && `Chrome ${v.perfil}`].filter(Boolean).map(h).join(', ')}, há ${dura(agora() - v.desde)}${v.vencida ? '. Sem sinal há mais de 30 min' : demora(v) ? '. Passou do dobro do previsto' : ''}</p></div></li>`).join('')}</ul>` : '<p><i class="ponto"></i>&ensp;Chrome livre.</p>'}
  ${t?.fila.length ? `<p class="sub">Esperando: ${t.fila.map(f => `${h(f.sessao)} há ${dura(agora() - f.desde)}`).join(', ')}</p>` : ''}
  ${t?.avisos.length ? `<details><summary>Recados entre os chats (${t.avisos.length})</summary><ul class="pt peq">${t.avisos.map(a => `<li><b>${h(a.sessao)}</b>, ${quando(a.em)}: ${h(a.texto)}</li>`).join('')}</ul></details>` : ''}
  <p class="sub peq">Nos últimos 3 dias: ${h(D.uso_chrome)}</p></section></div>
  <section class="cx"><h2>Próximos dias</h2><div class="rola"><table class="grade"><thead><tr><th>Canal</th>${dias.map((d, i) => `<th>${i ? dia(d) : 'Hoje'}</th>`).join('')}<th>Estoque</th></tr></thead><tbody>${D.canais.filter(c => c.meta_dia).map(c => {
    const co = compromissos(c), n = estoque(c), d = n / c.meta_dia;
    return `<tr><td><b>${h(c.nome)}</b></td>${dias.map(ini => { const x = co.filter(k => k.t >= ini && k.t < ini + 86400).sort((a, b) => a.t - b.t); if (!x.length && !leAgenda(c)) return '<td class="sub peq">não lida</td>'; while (x.length < c.meta_dia) x.push({e: ''}); return `<td><div class="vagas" role="img" aria-label="${x.map(k => k.t ? `${hora(k.t)} ${NOMES[k.e]}` : 'horário vago').join(', ')}">${x.map(k => `<i class="${k.e}" title="${k.t ? hora(k.t) + ' ' + NOMES[k.e] : 'horário vago'}"></i>`).join('')}</div></td>`; }).join('')}<td><span class="et ${folga(d)}">${pl(n, 'vídeo', 'vídeos')}, ${pl(d, 'dia', 'dias')}</span></td></tr>`; }).join('')}</tbody></table></div>
  <div class="leg vagas">${Object.entries(NOMES).map(([k, n]) => `<span><i class="${k}"></i>${n}</span>`).join('')}<span><i></i>vago</span></div><p class="sub peq">"Não lida": a agenda desse canal não está nas notas e a API não está ligada. Confira no site.</p></section>
  <div class="duas"><section class="cx"><h2>Decisões no cofre</h2>${D.decisoes.length ? `<ul class="lista">${D.decisoes.map(d => `<li><div class="txt"><details><summary>${h(d.titulo)}</summary><pre class="peq">${h(d.corpo.replace(/\*\*/g, ''))}</pre></details></div><span class="sub peq">${h(d.data)}</span><span class="et ${d.peso === 'ALTA' ? 'nao' : ''}">${h((d.peso || 'sem peso').toLowerCase())}</span></li>`).join('')}</ul>` : '<p class="vazio">Nenhuma pendente.</p>'}</section>
  <section class="cx"><h2>Rotinas</h2><ul class="lista">${D.rotinas.map(r => `<li><div class="txt">${h(r.nome)}</div><span class="sub peq">próxima ${quando(r.proxima)}${r.ultima ? `<br>última ${quando(r.ultima)}` : ''}</span></li>`).join('')}</ul></section></div>`;
}
// ---------- aprovar e programar ----------
// A prévia mostra o que vai sair, inteiro, antes do clique. O servidor só aceita se ainda for igual ao que está aqui.
let prev = null, maisP = false, relogioP = 0;
const FIMP = {liberada: 1, enviando: 1, agendada: 1, publicada: 1, incerta: 1};
function buscaPrev(k, forca) {
  if (!forca && prev?.chave === k && Date.now() - prev.em < 60000) return;
  const p = prev = {chave: k, em: Date.now(), d: prev?.chave === k ? prev.d : null, erro: ''};
  pedir(`/api/previa?chave=${k}`).then(d => { p.d = d; }, e => { p.d = null; p.erro = e instanceof TypeError ? 'O painel não respondeu.' : e.message; }).then(() => { if (prev === p) pintaSai(); });
}
function vSai(v) {
  const p = postagemDe(v), dec = decisao(v)?.acao;
  if (p && (p.libera_em || FIMP[p.estado])) return passosSai(p);
  if (dec === 'ajuste' || dec === 'reprovado' || v.etapa === 'refazendo') return '';
  if (!p && ['ar', 'prog'].includes(situ(v)?.k)) return '';
  buscaPrev(v.chave); const d = prev.d;
  if (!d) return `<h3>O que vai sair</h3><p class="sub peq">${prev.erro ? h(prev.erro) : 'Montando a prévia…'}</p>`;
  if (d.motivo) return `<h3>O que vai sair</h3><p class="av peq">${h(d.motivo)}</p>`;
  const c = canal(d.canal), yt = c.rede === 'youtube', falta = d.falta.filter(x => x !== 'horário'), verbo = dec === 'aprovado' ? 'Programar' : 'Aprovar e programar';
  const cont = !d.ligado ? `<button class="bt forte larga" data-ir="conexoes">Ligar ${h(c.nome)}</button><p class="sub peq">Falta ligar o canal ao painel. Até lá, nada sai daqui.</p>`
    : falta.length ? `<p class="av peq">Falta ${h(falta.join(' e '))}.</p><button class="bt forte larga" data-mudar="${v.chave}">Completar</button>`
    : `<div class="dois">${d.quando ? `<button class="bt forte larga" data-postar="${d.quando}">${verbo}, ${quando(d.quando)}</button>` : `<button class="bt forte larga" data-mudar="${v.chave}">Escolher horário</button>`}<button class="bt seta" data-mais aria-expanded="${maisP}" aria-label="Outras opções">${ti('seta')}</button></div>
      ${maisP ? `<div class="opc"><button class="bt" data-postar="ja">${dec === 'aprovado' ? 'Postar agora' : 'Aprovar e postar agora'}</button><button class="bt" data-mudar="${v.chave}">Mudar texto, thumb ou horário</button></div>` : ''}`;
  return `<h3>O que vai sair</h3><div class="prev">${d.capa ? `<img src="${h(d.capa)}" alt="Capa que vai sair" loading="lazy">` : '<div class="semcapa">sem thumb</div>'}<div class="txt"><p class="quem">${avatar(c)}<b>${h(c.nome)}</b><span class="sub peq">${REDES[c.rede]}</span></p>
    ${yt ? `<p class="tt">${h(d.titulo) || '<span class="sub">sem título</span>'}</p>` : ''}<pre class="peq">${h(d.descricao) || (yt ? 'sem descrição' : 'sem legenda')}</pre></div></div>
    <p class="peq sub">${d.comentario ? `1º comentário: ${h(d.comentario)}` : 'Sem 1º comentário.'}</p><p class="etq">${d.ia ? '<span class="et">marcado como IA</span>' : '<span class="et aj">sem marca de IA</span>'}${d.afiliado && !d.comentario ? '<span class="et aj">página da Shopee sem o link no comentário</span>' : ''}</p>
    ${postagemDe(v)?.erro ? `<p class="av erro peq">${h(postagemDe(v).erro)}</p>` : ''}${cont}`;
}
function passosSai(p) {
  const n = {liberada: 1, enviando: 1, incerta: 1, agendada: 2, publicada: 3}[p.estado] ?? 1, ts = ['Aprovado', p.estado === 'enviando' ? 'Enviando' : p.estado === 'incerta' ? 'Em dúvida' : n > 1 ? 'Enviado' : 'Na fila', p.quando ? `Programado, ${quando(p.quando)}` : 'Sai na hora', 'No ar'];
  const seg = p.libera_em ? Math.max(0, Math.ceil(p.libera_em - agora())) : 0;
  return `<h3>${h(canal(p.canal).nome)}</h3><ol class="linha-p">${ts.map((t, i) => `<li class="${i < n || p.estado === 'publicada' ? 'foi' : i === n ? 'vez' : ''}">${t}</li>`).join('')}</ol>
    ${p.erro ? `<p class="av erro peq">${h(p.erro)}</p>` : ''}${p.aviso ? `<p class="av peq">${h(p.aviso)}</p>` : ''}
    <div class="bts">${p.desfaz ? `<button class="bt" data-volta="${p.id}">Desfazer${p.libera_em ? ` <span data-ate="${p.libera_em}">${seg} s</span>` : ''}</button>` : ''}${p.url ? `<a class="bt" href="${h(p.url)}" target="_blank" rel="noopener">${p.estado === 'publicada' ? 'Ver no canal' : 'Abrir'}</a>` : ''}${p.estado === 'incerta' ? '<button class="bt" data-ir="publicar">Conferir</button>' : ''}<button class="bt leve" data-seguinte>Próximo vídeo</button></div>`;
}
function pintaSai() { // só este pedaço: o vídeo e o que você escreve ficam como estão
  const s = $('.sai', tela), v = porChave.get(atual); if (!s || !v) return;
  const novo = vSai(v); if (novo === s.pintado) return;
  const f = s.contains(document.activeElement) ? [...document.activeElement.attributes].find(a => a.name.startsWith('data-'))?.name : ''; s.innerHTML = s.pintado = novo; s.hidden = !novo; if (f) $(`[${f}]`, s)?.focus({preventScroll: true});
}
// Enquanto um vídeo está saindo, a tela acompanha de perto.
setInterval(() => {
  if (!D || document.hidden || qual() !== 'aprovar') return; const v = porChave.get(atual), p = v && postagemDe(v), e = $('[data-ate]', tela);
  if (e) e.textContent = `${Math.max(0, Math.ceil(+e.dataset.ate - agora()))} s`;
  if (p && (p.libera_em ? agora() > p.libera_em + 1 : ['liberada', 'enviando'].includes(p.estado)) && Date.now() - relogioP > 3000 && !mudo && !caixa.open) { relogioP = Date.now(); ler(); }
  if (v && prev?.chave === atual && Date.now() - prev.em > 60000 && !mudo) buscaPrev(atual);
}, 500);
async function postarJa(q) {
  const v = porChave.get(atual), d = prev?.d; if (mudo || !v || !tocando || falando()) return; if (d?.chave !== v.chave) { buscaPrev(v.chave, true); pintaSai(); recado('A prévia estava velha. Confira e clique de novo.'); return; }
  if (rasc.motivos.size || rasc.notas.length || rasc.analise.trim() || rasc.nota.trim()) { recado('Você marcou algo para mudar neste vídeo. Limpe os motivos ou use Pedir ajuste.'); return; }
  mudo = true; maisP = false; tela.querySelectorAll('.sai button').forEach(b => { b.disabled = true; });
  try {
    const r = await pedir('/api/postar', {chave: v.chave, selo: tocando.selo, marca: d.marca, quando: q});
    if (r.mudou) { prev = {chave: v.chave, em: Date.now(), d: r.mudou, erro: ''}; recado(r.mudou.marca === d.marca && r.mudou.quando ? `Nada saiu: o horário mudou para ${quando(r.mudou.quando)}. Confira e clique de novo.` : 'Nada saiu: o texto ou a thumb mudou. Confira e clique de novo.', 'Fechar'); }
    else prev = null;
  } catch (e) { falhou(e); prev = null; } finally { mudo = false; }
  await ler(true); const s = $('.sai', tela); if (s) s.pintado = null; pintaSai();
}
async function mudarPost(v) {
  const p = postagemDe(v); if (p) { editarPost(p); return; }
  const d = prev?.chave === v.chave && prev.d || {};
  abrirPost({canal: v.canal, titulo: d.titulo, descricao: d.descricao, comentario: d.comentario, capa: v.capa_arquivo, quando: d.quando}, c => fazer('/api/criar', {canal: v.canal, arquivo: v.arquivo, ...c}, 'Salvo. Confira a prévia e programe.').then(r => { if (r) prev = null; return r; }), true);
}
// Todos os aprovados de uma vez: você vê a lista inteira, com o horário de cada um, e dá um ok só.
const programaveis = so => [...new Set([...semPostagem(), ...porEstado('aguardando').filter(p => podeLiberar(p) && !p.libera_em).map(p => porArquivo.get(p.arquivo)).filter(v => v?.chave)])].filter(v => ligado(v.canal) && (!so || v.canal === so));
async function programarTodos(so, b) {
  if (mudo) return; const vs = programaveis(so).slice(0, 200), t = b.textContent; let r; mudo = true; b.disabled = true; b.textContent = 'Montando a lista…';
  try { r = await pedir('/api/previas', {chaves: vs.map(v => v.chave)}); } catch (e) { falhou(e); return; } finally { mudo = false; b.disabled = false; b.textContent = t; }
  const bons = r.certas.filter(d => !d.motivo && !d.falta.length && d.quando).sort((a, b) => a.quando - b.quando), fora = [...r.certas.filter(d => !bons.includes(d)).map(d => ({chave: d.chave, erro: d.motivo || `falta ${d.falta.join(' e ')}`})), ...r.erros], nome = k => h(rotulo(porChave.get(k) || {nome: 'vídeo'}));
  caixa.innerHTML = `<form method="dialog"><h2>Programar todos os aprovados</h2><p class="sub">Confira e desmarque o que não deve sair.</p><ul class="lista varias">${bons.map(d => `<li><label><input type="checkbox" name="k" value="${d.chave}" checked>${d.capa ? `<img class="mc" src="${h(d.capa)}" alt="" loading="lazy">` : ''}<span class="txt"><b>${quando(d.quando)}, ${h(canal(d.canal).nome)}</b><span>${h(d.titulo || d.descricao)}</span><span class="sub peq">${d.comentario ? `1º comentário: ${h(d.comentario)}` : 'Sem 1º comentário'}</span></span></label></li>`).join('') || '<li>Nenhum vídeo completo para programar.</li>'}</ul>
  ${fora.length ? `<h3>Ficam de fora</h3><ul class="lista fora">${fora.map(x => `<li><div class="txt"><b>${nome(x.chave)}</b><span class="sub peq">${h(x.erro)}</span></div></li>`).join('')}</ul>` : ''}<div class="bts"><button type="button" class="bt forte"></button><button type="button" class="bt leve" data-nao>Fechar</button></div></form>`;
  const f = $('form', caixa), ok = $('.bt.forte', f), ks = () => new FormData(f).getAll('k'), conta = () => { const n = ks().length; ok.textContent = `Programar ${pl(n, 'vídeo', 'vídeos')}`; ok.disabled = !n; };
  f.onchange = conta; conta(); caixa.showModal(); f.onsubmit = e => e.preventDefault(); $('[data-nao]', f).onclick = () => caixa.close();
  ok.onclick = async e => {
    if (!e.detail) { recado('Para programar a lista, clique no botão com o mouse. Tecla não publica.'); return; } if (mudo) return; mudo = true; const l = bons.filter(d => ks().includes(d.chave)); let ids = [], erros = [];
    f.querySelectorAll('input,button').forEach(x => { x.disabled = true; });
    ok.textContent = `Programando ${pl(l.length, 'vídeo', 'vídeos')}…`; l.forEach(d => { recusas.delete(d.chave); recusas.delete(d.id); });
    try { const x = await pedir('/api/postar_lote', {itens: l.map(({chave, selo, marca, quando}) => ({chave, selo, marca, quando}))}); ({ids, erros} = x); }
    catch (x) { mudo = false; caixa.close(); recado(x instanceof TypeError ? 'O painel não respondeu. Veja em Publicar o que ficou esperando.' : x.message, 'Fechar'); ler(true); return; }
    for (const x of erros) { recusas.set(x.chave, x.erro); const d = l.find(d => d.chave === x.chave); if (d?.id) recusas.set(d.id, x.erro); }
    mudo = false; caixa.close();
    if (ids.length) recado(`${pl(ids.length, 'vídeo vai', 'vídeos vão')} para a fila em 10 s.`, 'Desfazer', async () => { let n = 0; for (const id of ids) try { await pedir('/api/postar_cancelar', {id}); n++; } catch { /* este já saiu da espera */ } recado(n === ids.length ? 'Desfeito.' : `${n} de ${ids.length} desfeitos. O resto já tinha começado a sair.`, n === ids.length ? '' : 'Fechar'); ler(true); });
    if (erros.length) recado(`${pl(erros.length, 'ficou de fora', 'ficaram de fora')}. O motivo está em cada linha.`, 'Fechar'); ler(true);
  };
}

const NOMES = {posto: 'postado', marcado: 'agendado', espera: 'esperando liberar', furo: 'passou sem postar'};

// Os ajustes que o dono pediu em outra versão da mesma história, do mais novo para o mais antigo.
const versaoDe = d => (d.arquivo.match(/-(v\d+)/) || [])[1] || 'antes';
const pedidosDe = v => codigo(v) ? D.historico.filter(d => d.acao !== 'aprovado' && d.nome === v.nome && d.canal === v.canal && d.arquivo !== v.arquivo && d.em < v.feito) : [];
function vAprovar() {
  const ap = paraAprovar(), todosRefaz = D.videos.filter(v => v.etapa === 'refazendo' && v.chave), gDe = d => porArquivo.get(d.arquivo)?.grupo || canal(d.canal).grupo;
  const escolhido = atual && (porChave.get(atual) || D.historico.find(d => d.chave === atual));
  if (escolhido) grupo = escolhido.grupo || gDe(escolhido);
  if (!grupo) grupo = Object.keys(D.grupos).find(g => doGrupo(ap, g).length) || Object.keys(D.grupos)[0];
  const fila = filaDe(grupo), refaz = doGrupo(todosRefaz, grupo), hist = D.historico.filter(d => gDe(d) === grupo);
  const naFila = new Set(ap.map(v => v.chave)), noHist = new Set(D.historico.map(d => d.chave));
  const passados = [...hist.filter(d => !naFila.has(d.chave)), ...D.videos.filter(v => v.etapa === 'decidido' && v.grupo === grupo && !noHist.has(v.chave))] // depois do Desfazer, continua na lista
    .map(d => { const w = porChave.get(d.chave); return {chave: d.chave, w: w || {nome: d.nome}, acao: w ? decisao(w)?.acao || 'sem' : d.acao}; });
  const todos = [...fila, ...refaz], abas = `<div class="abas" role="group" aria-label="Tipo de vídeo">${Object.entries(D.grupos).map(([g, n]) => `<button data-grupo="${g}" aria-pressed="${g === grupo}">${n}<b>${doGrupo(ap, g).length}</b></button>`).join('')}</div>`;
  if (!atual || ![...todos, ...passados].some(v => v.chave === atual)) trocar(todos[0]?.chave);
  const v = atual && porChave.get(atual), dec = v && decisao(v);
  tocando = v ? {chave: v.chave, selo: v.selo, canal: v.canal, nome: v.nome} : null;
  const foi = hist.find(d => d.chave === atual), atualDela = atualDe(v);
  const pediu = v ? pedidosDe(v) : [], ouca = v?.laudo && !v.laudo.velho ? v.laudo.ouvir || [] : [];
  const linha = v => `<button class="it" data-video="${v.chave}" title="${h(rotulo(v))}" ${v.chave === atual ? 'aria-current="true"' : ''}>${mini(v)}<span class="nm">${codigo(v) ? `<b>${codigo(v)}</b>` : ''}${codigo(v) && !v.titulo ? '' : `<span>${h(rotulo(v))}</span>`}${passoDe(v)}</span><span class="sub peq">${h(v.versao || '')}</span></button>`;
  const ps = semAcento(buscaV).split(/\s+/).filter(Boolean), acha = v => !ps.length || (t => ps.every(p => t.includes(p)))(semAcento([v.nome, v.titulo, canal(v.canal).nome].join(' ')));
  const grupos = D.canais.map(c => [c.nome, fila.filter(v => v.canal === c.id && acha(v))]).filter(g => g[1].length), novas = refaz.filter(acha), antigos = passados.filter(d => acha(d.w));
  // Os decididos crescem para sempre: mostra os 20 mais recentes, e o que está aberto sempre aparece.
  const recentes = a => { const l = antigos.filter(d => d.acao === a); return [l, abertos.has('dec-' + a) ? l : l.filter((d, i) => i < 20 || d.chave === atual)]; };
  return cab('Aprovar', fila.length ? `${num(fila.length)} esperando em ${D.grupos[grupo]}.<span class="teclas"> Teclas: A aprova, J pede ajuste, R reprova, G grava sua fala, espaço toca e pausa, ↑ ↓ troca de vídeo, ← → anda 3 s, V acelera, / busca.</span>` : `Tudo decidido em ${D.grupos[grupo]}.`, abas)
  + resumoFb()
  + `<div class="sala"><div class="cx lado"><label class="busca-v">${ti('busca')}<input id="busca-v" type="search" placeholder="Buscar por código, título ou canal" aria-label="Buscar vídeo" value="${h(buscaV)}"></label><div class="pilha">${ps.length && !grupos.length && !novas.length && !antigos.length ? '<p class="vazio">Nenhum vídeo com esse texto aqui.</p>' : ''}${grupos.map(g => `<h3>${h(g[0])}</h3>${g[1].map(linha).join('')}`).join('')}${novas.length ? `<h3>Versão nova a caminho</h3>${novas.map(linha).join('')}` : ''}${Object.keys(DECIDIDOS).map(a => [a, ...recentes(a)]).filter(x => x[1].length).map(([a, todas, l]) => `<h3>${DECIDIDOS[a]} (${todas.length})</h3>${l.map(d => { const w = d.w; return `<button class="it" data-video="${d.chave}" ${d.chave === atual ? 'aria-current="true"' : ''}>${mini(w)}<span class="nm">${codigo(w) ? `<b>${codigo(w)}</b>` : `<span>${h(rotulo(w))}</span>`}${w.chave ? passoDe(w) : ''}</span><span class="sub peq">${h(w.chave ? w.versao || '' : 'apagado')}</span></button>`; }).join('')}${l.length < todas.length ? `<button class="bt leve mais-v" data-pilha="dec-${a}">Mostrar os ${num(todas.length)}</button>` : ''}`).join('')}</div></div>
  ${v ? `<div class="quadro"><canvas id="luz" width="18" height="32" aria-hidden="true"></canvas><video id="player" src="/midia/${v.ver || v.chave}?s=${v.selo}" controls playsinline preload="auto" poster="${v.capa ? `/midia/${v.capa}` : `/quadro/${v.chave}?s=${v.selo}`}"></video><button class="veloz" data-veloz="1" title="Velocidade do vídeo (tecla V)" aria-label="Velocidade do vídeo">${num(veloz)}x</button></div>
  <div class="cx ficha"><div><p class="sub etq">${h(canal(v.canal).nome)}${codigo(v) ? ', ' + codigo(v) : ''} ${h(v.versao || '')} ${v.teste ? '<span class="et">teste</span>' : ''} ${v.aprovado_fora ? '<span class="et ok">nota diz que você já aprovou</span>' : ''} ${v.laudo?.vermelhos.length && !v.laudo.conferido ? '<span class="et nao">laudo com vermelho</span>' : ''} ${dec ? `<span class="et ${ET[dec.acao]}">${dec.acao}</span>` : ''} ${(s => s ? `<span class="et ${s.c}">${s.link ? linkado(s.link, s.t) : h(s.t)}</span>` : '')(situ(v))}</p><h2>${h(rotulo(v))}</h2>${codigo(v) ? '' : `<p class="sub peq">Arquivo: ${h(v.nome)}</p>`}</div>
  ${v.gancho ? `<p class="gancho">${h(v.gancho)}</p>` : ''}${v.etapa === 'refazendo' ? `<p class="av">Tem conserto em andamento: ${h(v.nota)}</p>` : ''}
  ${v.ok_sem_setas && !dec ? '<p class="av">Você já aprovou este vídeo sem as setas. Falta o ok nesta versão, com setas.</p>' : ''}
  ${atualDela ? `<p class="av">Esta é uma versão antiga. <button class="bt leve" data-video="${atualDela.chave}">Ver a atual${atualDela.versao ? ` (${h(atualDela.versao)})` : ''}</button></p>` : ''}
  ${foi ? `<div class="peq"><p>Sua decisão: <b>${foi.acao}</b>, ${quando(foi.em)}.${dec ? '' : ' O arquivo mudou depois disso: decida de novo.'}</p>${foi.motivos.length ? `<p class="sub">Motivos: ${h(foi.motivos.join(', '))}</p>` : ''}${foi.notas.map(n => `<p class="sub">Aos ${relogio(n.t)}: ${h(n.texto)}</p>`).join('')}${foi.analise ? `<p class="sub">${h(foi.analise)}</p>` : ''}</div>` : ''}
  ${pediu.length ? `<section class="pediu"><h3>${pediu.length > 1 ? `Você já pediu ajuste ${pediu.length} vezes nesta história` : 'O que você pediu na versão anterior'}</h3><p class="sub peq">Confira se foi corrigido. Os segundos são os da versão antiga.</p>${pediu.map(d => `<div class="peq"><p><b>${h(versaoDe(d))}</b>, ${quando(d.em)}${d.motivos.length ? `: ${h(d.motivos.join(', '))}` : ''}</p>${d.notas.map(n => `<p><button class="bt leve" data-pular="${n.t}">${relogio(n.t)}</button> ${h(n.texto)}</p>`).join('')}${d.analise ? `<p>${h(d.analise)}</p>` : ''}</div>`).join('')}</section>` : ''}
  ${ouca.length ? `<section class="ouca"><p class="sub peq">O laudo ouviu diferente do roteiro. Ouça nestes segundos:</p><div class="bts">${ouca.map(o => `<button class="bt leve" data-pular="${Math.max(0, o.t - 1)}">${relogio(o.t)} “${h(o.era)}” ${o.veio ? `soou “${h(o.veio)}”` : 'não se ouve'}</button>`).join('')}</div></section>` : ''}
  <div class="decide"><button class="bt ok vivo" data-decidir="aprovado">Aprovar<kbd>A</kbd></button><button class="bt aj" data-decidir="ajuste">Pedir ajuste<kbd>J</kbd></button><button class="bt nao" data-decidir="reprovado">Reprovar<kbd>R</kbd></button></div>
  ${(x => `<section class="sai" ${x ? '' : 'hidden'}>${x}</section>`)(vSai(v))}
  ${vVoz('analise')}<label class="cp">Sua análise<textarea id="analise" placeholder="O que funcionou e o que mudar">${h(rasc.analise)}</textarea></label>
  <form id="nota" class="bts"><input type="text" name="t" placeholder="Comentário no segundo atual do vídeo" aria-label="Comentário no segundo atual" value="${h(rasc.nota)}" style="flex:1 1 180px;width:auto">${vVoz('nota')}<button class="bt">Marcar</button></form>
  ${rasc.notas.length ? `<ul class="lista">${rasc.notas.map((n, i) => `<li><button class="bt leve" data-pular="${n.t}">${relogio(n.t)}</button><div class="txt">${h(n.texto)}</div><button class="bt leve" data-tirar="${i}" aria-label="Tirar comentário">Tirar</button></li>`).join('')}</ul>` : ''}
  <div class="chips" id="motivos">${MOTIVOS.map(m => `<label><input type="checkbox" value="${m}" ${rasc.motivos.has(m) ? 'checked' : ''}><span>${m}</span></label>`).join('')}</div>
  ${v.nota && v.etapa !== 'refazendo' ? `<p class="sub peq">${h(v.nota)}</p>` : ''}
  ${v.falas?.length ? `<details><summary>Falas do roteiro (${v.falas.length})</summary><ol class="pt">${v.falas.map(f => `<li>${h(f)}</li>`).join('')}</ol></details>` : ''}
  ${v.laudo ? `<details ${v.laudo.vermelhos.length && !v.laudo.conferido ? 'open' : ''}><summary>Laudo${v.laudo.velho ? ' (de uma versão anterior)' : ''}: ${h(v.laudo.veredito)}${v.laudo.conferido && /^REPROV/.test(v.laudo.veredito) ? ' pela trava; o chat conferiu e diz que é alarme falso' : ''}</summary><ul class="pt peq">${[...v.laudo.vermelhos.map(x => 'Vermelho: ' + x), ...v.laudo.avisos].map(x => `<li>${h(x)}</li>`).join('') || '<li>Sem avisos.</li>'}</ul></details>` : ''}
  ${v.anterior ? `<p><a href="/midia/${v.anterior}" target="_blank" class="peq">Ver a versão anterior</a></p>` : ''}
  ${dec ? `<button class="bt leve" data-desfazer="${dec.id}">Desfazer a decisão (${dec.acao})</button>` : ''}</div>` : `<section class="cx"><p class="vazio">${foi ? `O arquivo de ${h(foi.nome)} não está mais no computador: ${h(foi.arquivo)}` : passados.length ? 'Nenhum vídeo esperando você aqui. Para rever um já decidido, clique nele na lista.' : 'Nenhum vídeo pronto esperando você.'}</p></section>`}</div>`;
}
function resumoFb() { // responde "já está tudo programado?" sem sair da tela
  if (!D.canais.some(c => c.rede === 'facebook' && c.grupo === grupo) || D.agenda_fb.erro) return '';
  const n = D.canais.filter(c => c.rede === 'facebook').map(c => porPagina(c.id)), s = k => n.reduce((a, x) => a + x[k], 0);
  return `<p class="linha-fb"><span class="et ok">${num(s('ar'))} no ar</span><span class="et az">${pl(s('prog'), 'programado', 'programados')}</span>${s('falta') ? `<span class="et aj">${num(s('falta'))} sem programar</span>` : ''}${s('conf') ? `<span class="et aj">${num(s('conf'))} para conferir</span>` : ''}<button class="bt leve" data-ir="postados">Ver por página</button></p>`;
}
const DECIDIDOS = {sem: 'Decida de novo', ajuste: 'Pediu ajuste', reprovado: 'Reprovados', aprovado: 'Aprovados'};
const ET = {aprovado: 'ok', ajuste: 'aj', reprovado: 'nao', aguardando: 'aj', liberada: 'az', enviando: 'az', agendada: 'ok', publicada: 'ok', incerta: 'nao', erro: 'nao'};

// Horário a menos de 15 minutos não é aceito por ninguém: precisa de outro.
const atrasada = p => !!p.quando && p.quando < agora() + 900 && ['aguardando', 'liberada', 'erro'].includes(p.estado);
const ligado = c => !!D.conexoes.canais[c]?.ligado, aprovada = p => D.decisoes_videos[p.arquivo]?.acao === 'aprovado';
const podeLiberar = p => p.estado === 'aguardando' && aprovada(p) && ligado(p.canal) && !atrasada(p);
const recusas = new Map(); // vídeo ou postagem -> por que não deu, escrito na própria linha
const recusa = k => recusas.has(k) ? `<p class="av erro peq">${h(recusas.get(k))}</p>` : '';
// Lista longa abre aos poucos.
const cortada = (id, l, n) => abertos.has(id) || l.length <= n ? [l, ''] : [l.slice(0, n), `<p><button class="bt" data-tudo="${id}">Mostrar ${l.length === 1 ? 'tudo' : `os ${num(l.length)}`}</button></p>`];
const nomePost = p => p.titulo || p.descricao.split('\n')[0];
function vPublicar() {
  const comPost = new Set(D.postagens.filter(p => p.estado !== 'cancelada').map(p => p.canal)), semTudo = semPostagem(), comSem = new Set(semTudo.map(v => v.canal));
  const lugares = D.canais.filter(c => comPost.has(c.id) || comSem.has(c.id)), so = lugares.some(c => c.id === parte(1)) ? parte(1) : '', daqui = x => !so || x.canal === so;
  const hora0 = p => p.estado === 'publicada' ? p.saiu || p.quando || 0 : p.quando || 0, est = (...e) => porEstado(...e).filter(daqui).sort((a, b) => hora0(a) - hora0(b));
  const cartao = (p, bts) => { const v = porArquivo.get(p.arquivo), lig = ligado(p.canal), ok = aprovada(p), foi = p.estado === 'publicada';
    return `<li class="post"><img src="/capa/${p.id}" alt="" loading="lazy"><div><p class="sub peq">${h(canal(p.canal).nome)}, ${quando(foi ? p.saiu || p.quando : p.quando)}, pedido por ${h(p.sessao || p.origem)}</p><h3>${h(nomePost(p))}</h3><pre class="peq corta">${h(p.titulo ? p.descricao : p.descricao.split('\n').slice(1).join('\n').trim())}</pre>
    ${p.comentario ? `<p class="peq sub">1º comentário: ${h(p.comentario)}</p>` : ''}<p class="etq">${`<span class="et ${ET[p.estado]}">${ESTADO[p.estado] || p.estado}</span>`} ${p.ia ? '<span class="et">marcado como IA</span>' : ''} ${atrasada(p) ? '<span class="et nao">o horário passou</span>' : ''} ${p.estado === 'aguardando' && !p.quando ? '<span class="et aj">sai assim que liberar</span>' : ''} ${p.estado === 'aguardando' && !ok ? '<span class="et nao">vídeo ainda não aprovado</span>' : ''} ${!lig && ['aguardando', 'liberada'].includes(p.estado) ? '<span class="et aj">canal não conectado</span>' : ''}</p>
    ${p.erro ? `<p class="av erro peq">${h(p.erro)}</p>` : ''}${p.aviso ? `<p class="av peq">${h(p.aviso)}</p>` : ''}${recusa(p.id)}</div><div class="bts">${bts(p, ok, v)}</div></li>`; };
  const bloco = (t, l, bts, vazio = '', topo = '') => l.length || vazio ? `<section class="cx"><div class="cab"><h2>${t}</h2>${topo}</div>${l.length ? `<ul class="lista">${l.map(p => cartao(p, bts)).join('')}</ul>` : `<p class="vazio">${vazio}</p>`}</section>` : '';
  const sem = semTudo.filter(daqui).sort((a, b) => (naAgenda(a)?.quando || 9e9) - (naAgenda(b)?.quando || 9e9)), cancelar = p => `<button class="bt leve" data-cancelar="${p.id}">Cancelar</button>`, editar = p => `<button class="bt" data-editar="${p.id}">Editar</button>`;
  const outroHorario = p => `<button class="bt forte" data-livre="${p.id}">Próximo horário livre</button>`, liberar = (p, ok, t) => atrasada(p) ? outroHorario(p) : `<button class="bt forte" data-liberar="${p.id}" ${ok ? '' : 'disabled'}>${t}</button>`;
  const fim7 = new Date().setHours(0, 0, 0, 0) / 1e3 + 7 * 86400;
  const marc = D.canais.filter(c => !so || c.id === so).flatMap(c => compromissos(c).filter(x => x.e === 'marcado' && x.t < fim7 && !D.postagens.some(p => p.canal === c.id && ['agendada', 'publicada'].includes(p.estado) && Math.abs((p.saiu || p.quando) - x.t) < 60)).map(x => ({...x, c}))).sort((a, b) => a.t - b.t);
  const ver = p => p.url ? `<a class="bt" href="${h(p.url)}" target="_blank" rel="noopener">Abrir</a>` : '', espera = est('aguardando'), prontas = espera.filter(podeLiberar), montaveis = sem.filter(v => ligado(v.canal));
  const foram = [...est('agendada'), ...est('publicada').reverse()], [mSem, bSem] = cortada('sem-' + so, sem, 24), [mMarc, bMarc] = cortada('marc-' + so, marc, 12), [mFoi, bFoi] = cortada('foi-' + so, foram, 20);
  const conta = id => D.postagens.filter(p => (!id || p.canal === id) && ['aguardando', 'erro', 'incerta'].includes(p.estado)).length + semTudo.filter(v => !id || v.canal === id).length;
  const aba = (id, n) => `<button data-ir="publicar${id ? '/' + id : ''}" aria-pressed="${so === id}">${n}${conta(id) ? `<b>${conta(id)}</b>` : ''}</button>`;
  const pausas = Object.entries(D.limites.pausas).filter(([c]) => !so || c === so);
  const agendaDe = v => { const a = naAgenda(v); return !a ? '' : a.situacao === 'a programar' ? `Na agenda para ${quando(a.quando)}` : `Na agenda, ${quando(a.quando)}: a hora passou e ninguém confirmou`; };
  const todosP = programaveis(so).length;
  return cab('Publicar', 'Só sai o que você aprovou e liberou aqui. O envio é direto pela API, sem Chrome.', todosP ? `<button class="bt forte" data-programar-todos="${so}">Programar todos os aprovados (${num(todosP)})</button>` : '')
  + (lugares.length > 1 ? `<div class="abas" role="group" aria-label="Página ou canal">${aba('', 'Todos')}${lugares.map(c => aba(c.id, h(c.nome))).join('')}</div>` : '')
  + pausas.map(([c, p]) => `<p class="av ${p.ate ? '' : 'erro'}">${h(canal(c).nome)}: ${h(p.motivo)} ${p.ate ? `Volta sozinho ${quando(p.ate)}.` : '<button class="bt leve" data-ir="conexoes">Entrar de novo</button>'}</p>`).join('')
  + bloco('Preciso que você confira', est('incerta'), p => `${ver(p)}<button class="bt" data-saiu="${p.id}">Já saiu</button><button class="bt" data-resolver="${p.id}">Não saiu</button>`)
  + bloco('Com erro', est('erro'), (p, ok) => liberar(p, ok, 'Tentar de novo') + editar(p) + cancelar(p))
  + bloco('Esperando você liberar', espera, (p, ok, v) => `${ok ? liberar(p, ok, 'Liberar') : v?.chave ? `<button class="bt" data-assistir="${v.chave}">Assistir</button>` : ''}${editar(p)}${cancelar(p)}`,
    `Nenhuma postagem montada.${paraAprovar().length && !sem.length ? ` Aprove um vídeo para montar a primeira.</p><p><button class="bt forte vivo" data-ir="aprovar">${PLAY}Assistir e decidir</button>` : ''}`,
    prontas.length > 1 ? `<button class="bt forte" data-varias="${so}">Liberar várias (${num(prontas.length)})</button>` : '')
  + (sem.length ? `<section class="cx"><div class="cab"><div><h2>Aprovados sem postagem</h2><p class="sub peq">${montaveis.length ? 'Montar em lote usa o texto e o horário das notas e da agenda. Nada sai antes de você liberar.' : 'Para montar tudo de uma vez, primeiro ligue o canal em Conexões.'}</p></div>${montaveis.length ? `<button class="bt forte" data-montar-todos="${so}">Montar ${montaveis.length === 1 ? 'este' : `os ${num(montaveis.length)}`}</button>` : ''}</div>
  <ul class="lista">${mSem.map(v => `<li>${mini(v)}<div class="txt"><h3 class="corta2">${h(rotulo(v))}</h3><p class="sub peq">${[h(canal(v.canal).nome), codigo(v) && v.titulo ? codigo(v) : '', agendaDe(v)].filter(Boolean).join(', ')}</p>${recusa(v.chave)}</div><button class="bt" data-montar="${v.chave}">Montar postagem</button></li>`).join('')}</ul>${bSem}</section>` : '')
  + (marc.length ? `<section class="cx"><h2>Já marcados nos próximos 7 dias</h2><ul class="lista">${mMarc.map(marcado).join('')}</ul>${bMarc}</section>` : '')
  + bloco('Na fila de envio', est('liberada', 'enviando'), p => p.estado === 'liberada' ? (atrasada(p) ? outroHorario(p) : '') + editar(p) + cancelar(p) : '')
  + bloco('Agendadas e publicadas', mFoi, p => `${ver(p)}<button class="bt leve" data-apagada="${p.id}">Apaguei do canal</button>`) + bFoi;
}
const ESTADO = {aguardando: 'esperando você', liberada: 'na fila', enviando: 'enviando agora', incerta: 'em dúvida', erro: 'deu erro'};

// O que ainda não chegou em "pronto": quantos em cada passo e a lista com a nota do chat.
function esteira(c) {
  const vs = D.videos.filter(v => v.canal === c.id && (v.passo ? v.passo !== 'trocada' : ['refazendo', 'ideia'].includes(v.etapa))); if (!vs.length) return '';
  const passo = v => v.passo || {refazendo: 'versão nova a caminho', ideia: 'ideia'}[v.etapa], n = {}; for (const v of vs) n[passo(v)] = (n[passo(v)] || 0) + 1;
  return `<details><summary>Em produção: ${Object.entries(n).map(([k, q]) => `${q} ${k === 'ideia' && q > 1 ? 'ideias' : k}`).join(', ')}</summary><ul class="lista">${vs.sort((a, b) => passo(b).localeCompare(passo(a))).map(v => `<li>${v.chave ? mini(v) : ''}<div class="txt"><h3>${h(v.nome)}${v.titulo ? ', ' + h(v.titulo) : ''}</h3>${v.nota ? `<p class="sub peq">${h(v.nota)}</p>` : ''}</div><span class="et">${passo(v)}</span></li>`).join('')}</ul></details>`;
}

// ---------- canais e páginas ----------
const postadosDe = id => (D.postados[id] || []).filter(x => x.situacao === 'postado');
const somaViews = l => l.reduce((s, x) => s + (x.views || 0), 0);
const curto = n => n == null ? 'não lido' : n < 10000 ? num(n) : Number(n).toLocaleString('pt-BR', {notation: 'compact', maximumFractionDigits: 1});
const dataHora = x => !x.quando ? 'data não lida' : x.so_dia ? data(x.quando) : `${data(x.quando)} às ${hora(x.quando)}`;
const icRede = c => `<span class="rede">${ICONES[c.rede]}</span>`;
const capinha = (c, x) => `<span class="mini">${c.rede === 'youtube' && x.id ? `<img src="/foto/${encodeURIComponent(x.id)}" alt="" loading="lazy" decoding="async">` : ICONES[c.rede]}</span>`;
const linkado = (url, t, c = '') => url ? `<a href="${h(url)}" ${c ? `data-c="${h(c)}"` : ''} target="_blank" rel="noopener">${h(t)}</a>` : h(t);
const marcado = x => `<li>${x.v?.chave ? mini(x.v) : icRede(x.c)}<div class="txt"><h3 class="corta2">${linkado(x.link, x.n || 'Vídeo sem título nas notas')}</h3><p class="sub peq">${h(x.c.nome)}, ${REDES[x.c.rede]}</p></div><span class="sub">${quando(x.t)}</span></li>`;
const origem = c => c.rede === 'youtube' ? 'Título, data e views vêm da página pública do YouTube.' : c.rede === 'facebook' ? 'Vem das notas até a conexão com o Facebook ficar pronta.' : 'Vem das notas dos chats.';

function linhaPost(c, x, dono) {
  const extra = [x.curtidas != null && pl(x.curtidas, 'curtida', 'curtidas'), x.comentarios != null && pl(x.comentarios, 'comentário', 'comentários'), x.seguidores != null && pl(x.seguidores, 'seguidor novo', 'seguidores novos'), x.retencao != null && `${num(x.retencao)}% de retenção`, ...[24, 48].map(k => x['h' + k]?.views != null && `${num(x['h' + k].views)} em ${k} h`)].filter(Boolean);
  return `<li class="pub">${x.v?.chave && c.rede !== 'youtube' ? mini(x.v) : capinha(c, x)}<div class="txt"><h3>${linkado(x.link, x.titulo || 'Sem título', c.id)}</h3>${dono ? `<p class="peq dono">${ICONES[c.rede]}<b>${h(c.nome)}</b></p>` : ''}<p class="sub peq">${dataHora(x)}${x.codigo ? `, código ${h(x.codigo)}` : ''}${x.link ? '' : ', sem link nas notas'}</p>${x.obs ? `<p class="peq obs">${h(x.obs)}</p>` : ''}</div>
  <div class="res"><b>${x.views == null ? 'Views não lidas' : `${num(x.views)} views`}</b>${ganho(c, x) ? `<span class="c-ok">+${num(ganho(c, x))} em 24 h</span>` : ''}${extra.length ? `<span>${extra.join(', ')}</span>` : ''}${x.lido ? `<span>lido em ${data(x.lido)}</span>` : ''}</div></li>`;
}

// Todos os canais lado a lado no mesmo período. Mediana, porque um vídeo que estourou não representa o canal.
let periodo = 7;
function comparar(lugares) {
  const de = agora() - periodo * 86400, linhas = lugares.filter(c => D.canais.includes(c)).map(c => {
    const l = noArDe(c).filter(x => x.quando > de);
    const v = l.map(x => x.views).filter(x => x != null).sort((a, b) => a - b), m = v.length ? (v[(v.length - 1) >> 1] + v[v.length >> 1]) / 2 : null;
    return {c, n: l.length, soma: v.length ? v.reduce((a, b) => a + b, 0) : null, m, melhor: v.length ? l.reduce((a, b) => (b.views ?? -1) > (a.views ?? -1) ? b : a) : null};
  }).filter(x => x.n || x.c.meta_dia).sort((a, b) => (b.m ?? -1) - (a.m ?? -1) || b.n - a.n);
  const meta = c => (c.meta_dia || 0) * periodo;
  return `<section class="cx"><div class="cab"><div><h2>Comparar</h2><p class="sub peq">Só o que foi postado nos últimos ${periodo} dias. "Não lido" quer dizer sem leitura, não zero.</p></div><div class="abas" role="group" aria-label="Período">${[7, 30].map(n => `<button data-periodo="${n}" aria-pressed="${n === periodo}">${n} dias</button>`).join('')}</div></div>
  <table class="tp"><thead><tr>${['Canal', 'Postados', 'Views somadas', 'Mediana por vídeo', 'Melhor vídeo'].map(x => `<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${linhas.map(x => `<tr><td class="v"><span class="quem">${icRede(x.c)}<span><b>${h(x.c.nome)}</b><span class="sub peq">${REDES[x.c.rede]}</span></span></span></td>
  <td data-campo="Postados"><span class="${meta(x.c) && x.n < meta(x.c) / 2 ? 'motivo' : ''}">${num(x.n)}${meta(x.c) ? ` de ${num(meta(x.c))}` : ''}</span></td><td data-campo="Views somadas">${curto(x.soma)}</td><td data-campo="Mediana">${curto(x.m)}</td>
  <td data-campo="Melhor vídeo" class="largo">${x.melhor ? `${linkado(x.melhor.link, x.melhor.titulo || 'Sem título')} <span class="sub">${curto(x.melhor.views)}</span>` : 'não lido'}</td></tr>`).join('')}</tbody></table></section>`;
}

// ---------- ao vivo ----------
// Espelho de tudo que está no nosso controle: uma coluna por canal ou página, como no Trello.
let redeV = '';
const ID_FB = l => l?.match(/\d{9,}/)?.[0];
const parFB = (a, y) => a.link && a.link === y.link || a.codigo && a.codigo === y.codigo || ID_FB(a.link) && ID_FB(a.link) === y.id;
const agNoAr = c => D.agenda_fb.itens.filter(x => x.canal === c.id && x.situacao === 'postado');
// Nota antiga que diz "apagado" perde para a agenda, que é conferida na página; leitura do próprio site ganha das duas.
const foraDoAr = c => (D.postados[c.id] || []).filter(y => y.situacao !== 'postado' && !(y.origem === 'notas' && agNoAr(c).some(a => parFB(a, y))));
function noArDe(c) { // o que foi ao ar neste lugar, juntando a leitura do canal com a agenda do Facebook
  const ag = agNoAr(c), par = parFB, fora = foraDoAr(c);
  const l = postadosDe(c.id).map(y => ({...y, v: porArquivo.get(ag.find(a => par(a, y))?.arquivo)}));
  l.push(...ag.filter(a => ![...l, ...fora].some(y => par(a, y))).map(a => ({...a, id: ID_FB(a.link), v: porArquivo.get(a.arquivo)})));
  return l.sort((a, b) => (b.quando || 0) - (a.quando || 0));
}
const ganho = (c, x) => D.aovivo.ganhos[c.id]?.[x.id] || 0;
const lidoEm = id => { const t = D.lidos?.[id]; return t ? `lido ${quando(t)}` : ''; };
const avatar = c => { const f = D.aovivo.lugares[c.id]?.foto; return `<span class="avt">${f ? `<img src="/avatar/${c.id}?s=${h(f)}" alt="">` : ICONES[c.rede]}${f ? `<i>${ICONES[c.rede]}</i>` : ''}</span>`; };
function situLigacao(c) {
  if (!D.canais.includes(c)) return ['só registro', ''];
  const p = D.limites.pausas[c.id]; if (p && !p.ate) return ['pede login', 'nao'];
  return ligado(c.id) ? ['ligado', 'ok'] : c.rede === 'youtube' ? ['leitura pública', 'aj'] : ['falta ligar', 'aj'];
}
// Views por hora nas últimas 24 h. Hora sem leitura fica vazia, nunca vira zero.
function barrasH(horas, desde, estimadas = [], alto = '') {
  const fim = D.aovivo.fim, maior = Math.max(1, ...horas.map(x => x || 0)), faixa = i => { const t = fim - (23 - i) * 3600; return `${dois(new Date(t * 1e3).getHours())}h`; };
  horas = horas.map((x, i) => estimadas.includes(i) ? null : x); estimadas = []; // hora sem leitura fica vazia: nada de numero estimado
  const txt = i => horas[i] == null ? `${faixa(i)}: o painel não leu nesta hora` : `${faixa(i)}: ${pl(horas[i], 'view', 'views')}${estimadas.includes(i) ? ', estimado' : ''}`;
  return `<div class="hb ${alto}" role="img" aria-label="Views por hora: ${horas.map((x, i) => x ? txt(i) : '').filter(Boolean).join('; ') || 'nenhuma ainda'}">${horas.map((x, i) => `<i data-hb="${h(txt(i))}" class="${x == null ? 'sem' : estimadas.includes(i) ? 'est' : ''}"><b style="height:${x ? Math.max(6, x / maior * 100) : 0}%"></b></i>`).join('')}</div>`;
}
const legHb = (r, noAr) => `${agora() - r.desde > 23 * 3600 ? 'Por hora, últimas 24 h' : `Por hora. Leitura completa desde ${quando(r.desde)}`}${r.videos < noAr ? `, nos ${num(r.videos)} vídeos mais novos` : ''}`; // os antigos são relidos só a cada 2 dias
function cartaoV(c, x) {
  const g = ganho(c, x), img = c.rede === 'youtube' && x.id ? `<img src="/foto/${encodeURIComponent(x.id)}" alt="" loading="lazy" decoding="async">` : x.v?.chave ? quadro(x.v) : ICONES[c.rede];
  return `<li class="vc"><span class="vc-f">${img}</span><div><p class="vc-t">${linkado(x.link, x.titulo || 'Sem título', c.id)}</p><p class="vc-q">${x.so_dia ? data(x.quando) : x.quando ? quando(x.quando) : 'data não lida'}${x.codigo ? `, ${h(x.codigo)}` : ''}</p>
  <p class="vc-n">${x.views == null ? '<span>Views não lidas</span>' : `<b>${curto(x.views)}</b> ${x.views === 1 ? 'view' : 'views'}`}${g ? `<em>+${curto(g)} em 24 h</em>` : ''}</p>${x.curtidas || x.comentarios ? `<p class="vc-q">${[x.curtidas && pl(x.curtidas, 'curtida', 'curtidas'), x.comentarios && pl(x.comentarios, 'comentário', 'comentários')].filter(Boolean).join(', ')}</p>` : ''}</div></li>`;
}
const cartaoP = (c, x) => `<li class="vc vai"><span class="vc-f">${x.v?.chave ? quadro(x.v) : ti('relogio')}</span><div><p class="vc-t">${linkado(x.link, x.n || 'Vídeo sem título', c.id)}</p><p class="vc-n"><em class="p">${x.e === 'marcado' ? 'Programado' : 'Falta programar'}, ${quando(x.t)}</em></p></div></li>`;
function colunaV(c) {
  const nosso = D.canais.includes(c), L = D.aovivo.lugares[c.id] || {}, r = D.aovivo.ritmo[c.id], l = noArDe(c), vem = nosso ? compromissos(c).filter(x => ['marcado', 'espera'].includes(x.e) && x.t > agora()).sort((a, b) => a.t - b.t) : [], prog = vem.filter(x => x.e === 'marcado').length;
  const [t, cor] = situLigacao(c), g24 = r?.total, link = c.link || (c.youtube_id ? `https://www.youtube.com/channel/${c.youtube_id}` : L.link || '');
  const nome = c.rede === 'youtube' && !c.arroba ? L.arroba : c.arroba;
  return `<section class="tl cl"><header>${avatar(c)}<div><h2><button data-ir="canais/${c.id}">${h(c.nome)}</button></h2><p>${nome ? h(nome) : REDES[c.rede]}</p></div><span class="et ${cor}">${t}</span></header>
  <div class="cl-n"><p><b>${L.inscritos == null ? '?' : curto(L.inscritos)}</b>${c.rede === 'youtube' ? L.inscritos === 1 ? 'inscrito' : 'inscritos' : 'seguidores'}</p><p><b>${g24 == null ? '?' : `+${curto(g24)}`}</b>views em 24 h</p><p><b>${num(l.length)}</b>no ar</p></div>
  ${r ? `${barrasH(r.horas, r.desde, r.estimadas)}<p class="cl-l" data-leg="${h(legHb(r, l.length))}">${legHb(r, l.length)}</p>` : `<p class="cl-l so">${nosso ? c.rede === 'facebook' ? 'Views e seguidores aparecem quando a página for ligada.' : 'Esperando a primeira leitura.' : 'Aqui entra só o que as notas registram.'}</p>`}
  <div class="cl-b">${nosso ? `<button class="tq-b" data-janela="${c.id}">Abrir conta</button>` : link ? `<a class="tq-b" href="${h(link)}" target="_blank" rel="noopener">Abrir</a>` : ''}<button class="tq-b" data-ir="canais/${c.id}">Ver tudo</button><span data-lido="${c.id}">${lidoEm(c.id)}</span></div>
  <ul class="colt" data-rol="${c.id}">${vem.length ? `<li class="cl-s">${prog ? pl(prog, 'programado', 'programados') : 'Próximos'}</li>${vem.slice(0, 2).map(x => cartaoP(c, x)).join('')}` : nosso ? `<li class="cl-s">${leAgenda(c) ? 'Nada programado' : 'Agenda não lida'}</li>` : ''}<li class="cl-s">No ar</li>${l.slice(0, 12).map(x => cartaoV(c, x)).join('') || '<li class="cl-s">Nenhum vídeo confirmado.</li>'}</ul></section>`;
}
function vAoVivo() {
  const outra = c => !['youtube', 'facebook'].includes(c.rede), l = casas().filter(c => !redeV || (redeV === 'outras' ? outra(c) : c.rede === redeV)), nossos = l.filter(c => D.canais.includes(c)), visao = parte(1) || '';
  const rs = l.map(c => D.aovivo.ritmo[c.id]).filter(Boolean), soma = rs[0] ? rs[0].horas.map((_, i) => rs.some(r => r.horas[i] != null) ? rs.reduce((a, r) => a + (r.horas[i] || 0), 0) : null) : null, est = soma ? soma.map((_, i) => i).filter(i => rs.some(r => r.estimadas.includes(i))) : [];
  const tudo = l.flatMap(c => noArDe(c).map(x => ({...x, c}))).filter(x => x.quando).sort((a, b) => b.quando - a.quando), hoje0 = new Date().setHours(0, 0, 0, 0) / 1000, hoje = tudo.filter(x => x.quando >= hoje0).length;
  const prox = nossos.flatMap(c => compromissos(c).filter(x => x.e === 'marcado' && x.t > agora()).map(x => ({...x, c}))).sort((a, b) => a.t - b.t), top = tudo.map(x => [ganho(x.c, x), x]).sort((a, b) => b[0] - a[0])[0], lig = nossos.filter(c => ligado(c.id)).length, desde = rs.length ? Math.min(...rs.map(r => r.desde)) : 0;
  const bt = (v, t, k) => `<button ${k === 'rede' ? `data-rede="${v}"` : `data-ir="canais${v ? '/' + v : ''}"`} aria-pressed="${(k === 'rede' ? redeV : visao) === v}">${t}</button>`;
  const topo = `<header class="tq-topo"><h1>Ao vivo</h1><div class="abas" role="group" aria-label="Rede">${bt('', 'Todos', 'rede')}${bt('youtube', 'YouTube', 'rede')}${bt('facebook', 'Facebook', 'rede')}${D.perfis.some(outra) ? bt('outras', 'Outras', 'rede') : ''}</div><div class="abas" role="group" aria-label="Como mostrar">${bt('', 'Quadro')}${bt('_videos', 'Vídeos')}${bt('_comparar', 'Comparar')}</div></header>`;
  const leYt = l.some(c => c.rede === 'youtube' || ligado(c.id));
  const faixa = `<div class="av-s"><div class="av-g"><p><b>${soma ? `+${num(rs.reduce((a, r) => a + r.total, 0))}` : leYt ? 'Lendo' : 'Sem leitura'}</b><span ${soma ? `data-leg="views em 24 h, somando ${pl(rs.length, 'canal', 'canais')}"` : ''}>${soma ? `views em 24 h, somando ${pl(rs.length, 'canal', 'canais')}` : leYt ? 'a primeira contagem' : redeV === 'facebook' ? 'As views aparecem quando as páginas forem ligadas.' : 'Estes perfis são só registro.'}</span></p>${soma ? barrasH(soma, desde, est, 'alto') : ''}</div>
  <p><b>${num(hoje)}</b>${hoje === 1 ? 'vídeo foi' : 'vídeos foram'} ao ar hoje</p><p><b>${num(prox.length)}</b>${prox.length === 1 ? 'programado' : 'programados'}${prox[0] ? `. Próximo: ${h(prox[0].c.nome)}, ${quando(prox[0].t)}` : ''}</p>
  <p><b>${lig} de ${nossos.length}</b>ligados por API${lig < nossos.length ? '. <button class="lk" data-ir="conexoes">Ligar os outros</button>' : ''}</p>${top?.[0] ? `<p class="av-m"><b>+${curto(top[0])}</b><span>em 24 h: ${linkado(top[1].link, top[1].titulo || 'Sem título', top[1].c.id)}, em ${h(top[1].c.nome)}</span></p>` : ''}</div>`;
  if (visao === '_comparar') return `<div class="av-p">${topo}${comparar(l)}</div>`;
  if (visao === '_videos') { const m = abertos.has('_videos') ? tudo : tudo.slice(0, 40); return `<div class="av-p">${topo}<section class="cx"><div><h2>Tudo que foi ao ar</h2><p class="sub peq">Do mais novo para o mais antigo, com o canal que postou.</p></div><ul class="lista">${m.map(x => linhaPost(x.c, x, true)).join('')}</ul>${tudo.length > m.length ? `<p><button class="bt" data-tudo="_videos">Mostrar os ${num(tudo.length)}</button></p>` : ''}</section></div>`; }
  return `<section class="tq avq">${topo}${faixa}<div class="tq-l rola" data-rol="av-${redeV}">${[...l].sort((a, b) => !!D.aovivo.ritmo[b.id] - !!D.aovivo.ritmo[a.id]).map(colunaV).join('')}</div></section>`;
}
function vCanais() {
  const c = parte(1) && casas().find(x => x.id === parte(1)); return c ? vCanal(c) : vAoVivo();
}
function vCanal(c) {
  const nosso = D.canais.includes(c), l = noArDe(c), r = D.aovivo.ritmo[c.id], L = D.aovivo.lugares[c.id] || {}, fora = foraDoAr(c), co = nosso ? compromissos(c).sort((a, b) => a.t - b.t) : [], marc = co.filter(x => x.e === 'marcado'), furo = co.filter(x => x.e === 'furo');
  const est = nosso ? noEstoque(c) : [], n = est.length, dd = c.meta_dia ? n / c.meta_dia : null, lei = D.leituras[c.id], lig = D.conexoes.canais[c.id]?.ligado, lidos = l.filter(x => x.views != null), melhor = [...lidos].sort((a, b) => b.views - a.views)[0], tudo = abertos.has(c.id), mostra = tudo ? l : l.slice(0, 30);
  const SIT = {duvida: 'não confirmado', apagado: 'apagado', 'fora do ar': 'fora do ar'}, link = c.link || (c.youtube_id ? `https://www.youtube.com/channel/${c.youtube_id}` : '');
  return `<header class="cab"><div class="nome">${avatar(c)}<div><h1>${h(c.nome)}</h1><p class="sub">${REDES[c.rede]}${c.lingua ? ` em ${c.lingua === 'ES' ? 'espanhol' : 'português'}` : ''}, ${D.grupos[c.grupo]}${c.dinheiro ? `, ${h(c.dinheiro)}` : ''}</p></div></div><div class="bts">${nosso ? `<span class="et ${situLigacao(c)[1]}">${situLigacao(c)[0]}</span><button class="bt forte" data-janela="${c.id}">Abrir conta</button>${lig ? `<button class="bt" data-medir="${c.id}">Medir agora</button>` : ''}` : '<span class="et">só registro</span>'}${link ? `<a class="bt" href="${h(link)}" target="_blank" rel="noopener">Abrir no ${REDES[c.rede]}</a>` : ''}<button class="bt" data-ir="canais">Todos os canais</button></div></header>
  <section class="cx resumo">${L.inscritos == null ? '' : `<p><strong>${num(L.inscritos)}</strong>${c.rede === 'youtube' ? 'inscritos' : 'seguidores'}<br><span data-lido="${c.id}">${lidoEm(c.id)}</span></p>`}<p><strong>${num(l.length)}</strong>${l.length === 1 ? 'vídeo postado' : 'vídeos postados'}</p><p><strong>${lidos.length ? num(somaViews(lidos)) : 'Não lidas'}</strong>${lidos.length < l.length && lidos.length ? `views em ${num(lidos.length)} vídeos lidos` : 'views somadas'}</p><p><strong>${melhor ? num(melhor.views) : 'Não lido'}</strong>${melhor ? `no melhor: ${h(melhor.titulo)}` : 'melhor vídeo'}</p>${nosso ? `<p><strong>${marc.length || leAgenda(c) ? num(marc.length) : 'Não lidos'}</strong>${marc.length === 1 ? 'agendado' : 'agendados'}</p>` : ''}</section>
  ${r ? `<section class="cx av-g so"><p><b>+${num(r.total)}</b><span data-leg="views em 24 h">views em 24 h</span></p>${barrasH(r.horas, r.desde, r.estimadas, 'alto')}<p class="sub peq">${legHb(r, l.length)}. Passe o mouse para ver cada hora.</p></section>` : ''}
  ${marc.length || furo.length ? `<section class="cx"><h2>Agendados</h2><ul class="lista">${marc.map(x => marcado({...x, c})).join('')}</ul>${furo.length ? `<p class="av">${pl(furo.length, 'horário passou', 'horários passaram')} sem link de postagem nas notas: ${furo.map(x => `${quando(x.t)}${x.n ? ` (${h(x.n)})` : ''}`).join(', ')}.</p>` : ''}</section>` : ''}
  <section class="cx"><div><h2>Postados</h2><p class="sub peq">${origem(c)}</p></div>${l.length ? `<ul class="lista">${mostra.map(x => linhaPost(c, x)).join('')}</ul>${l.length > mostra.length ? `<p><button class="bt" data-tudo="${c.id}">Mostrar os ${num(l.length)}</button></p>` : ''}` : '<p class="vazio">Nenhum vídeo confirmado no ar até agora.</p>'}</section>
  ${fora.length ? `<section class="cx"><h2>Fora do ar ou sem confirmação</h2><ul class="lista">${fora.map(x => linhaPost(c, {...x, obs: x.obs?.startsWith('Apagado') ? x.obs : `${SIT[x.situacao] || x.situacao}. ${x.obs || ''}`.replace(/^./, k => k.toUpperCase())})).join('')}</ul></section>` : ''}
  ${nosso ? `<section class="cx"><h2>Prontos em estoque</h2>${n ? `<div class="tira">${est.slice(0, 9).map(mini).join('')}${n > 9 ? `<span class="mais sub">mais ${n - 9}</span>` : ''}</div>` : ''}<div class="folego"><p><span>${n ? pl(n, 'vídeo pronto', 'vídeos prontos') : 'Sem vídeo pronto'}</span><span class="sub">${dd == null ? '' : `dá para ${pl(dd, 'dia', 'dias')}, com ${c.meta_dia} por dia`}</span></p>${dd == null ? '' : regua(dd, folga(dd))}</div>${esteira(c)}
  ${lei ? `<details><summary>Análise nas notas${lei.lida ? `, de ${dia(lei.lida)}` : ''}</summary><p class="sub peq">${h(lei.titulo)}</p><pre class="peq">${h(lei.texto.replace(/\*\*/g, ''))}</pre></details>${lei.lida && agora() - lei.lida > 4 * 86400 ? `<p class="av peq">Leitura de ${Math.floor((agora() - lei.lida) / 86400)} dias atrás. Pode estar velha.</p>` : ''}` : ''}</section>` : ''}`;
}

// ---------- postados ----------
// O que foi ao ar em cada página, o que já foi comentado e o que falta. Sem link não é "postado".
const SITUACAO = {postado: ['postado', 'ok'], programado: ['programado', 'az'], 'a programar': ['a programar', ''], conferir: ['conferir', 'aj']};
const FEITO = {feito: ['feito', 'ok'], falta: ['falta', 'nao'], fazendo: ['fazendo agora', 'aj'], erro: ['deu erro', 'nao'], nao_leva: ['não leva', '']};
const sinal = ([t, c]) => `<span class="et ${c}">${t}</span>`;
const noAr = x => ['postado', 'conferir'].includes(x.situacao);
const devendo = x => x.situacao === 'postado' && ['falta', 'erro', 'fazendo'].includes(x.comentario);
function linhaPostado(x) {
  const c = canal(x.canal), foi = x.situacao === 'postado', id = x.link?.match(/\d{9,}/)?.[0], lido = foi && x.link && (D.postados[x.canal] || []).find(p => p.id === id || p.link === x.link);
  // A leitura vale entre 24 e 32 h (e 48 e 56 h) depois do post. Passou disso sem ler, não dá para recuperar.
  const med = k => { const t = x.quando + k * 3600, l = lido?.['h' + k]; return t > agora() ? quando(t) : l ? `<b>${curto(l.views)} views</b>${l.retencao != null ? `, ${num(l.retencao)}%` : ''}` : !ligado(x.canal) ? 'sem API' : agora() < t + 8 * 3600 ? 'lendo' : 'não medido'; };
  // Antes de ir ao ar, o comentário ainda não está devendo: ele só entra depois do vídeo.
  const passo = v => foi || ['feito', 'nao_leva', 'erro'].includes(v) ? FEITO[v] : ['depois do post', ''];
  return `<tr><td class="v"><span class="quem">${c.id ? icRede(c) : ''}<span><b>${linkado(x.link, x.codigo)}</b><span class="sub peq corta2">${h(x.titulo)}</span>${x.motivo ? `<span class="motivo peq">${h(x.motivo)}</span>` : ''}</span></span></td>
  <td data-campo="Página">${h(c.id ? c.nome : x.pagina)}</td><td data-campo="Horário">${x.quando ? quando(x.quando) : 'sem horário'}</td><td data-campo="Situação">${sinal(SITUACAO[x.situacao])}${foi && !x.link ? '<span class="sub peq">link não registrado</span>' : ''}</td>
  <td data-campo="Comentário">${sinal(passo(x.comentario))}</td>
  <td data-campo="Métrica" class="sub peq">${foi && x.quando ? `24 h: ${med(24)}<br>48 h: ${med(48)}` : 'depois do post'}</td></tr>`;
}
const tabelaP = (t, sub, l, vazio) => l.length || vazio ? `<section class="cx"><div><h2>${t}</h2>${sub ? `<p class="sub peq">${sub}</p>` : ''}</div>${l.length ? `<table class="tp"><thead><tr>${['Vídeo', 'Página', 'Horário', 'Situação', 'Comentário', 'Métrica'].map(x => `<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${l.map(linhaPostado).join('')}</tbody></table>` : `<p class="vazio">${vazio}</p>`}</section>` : '';
// Um canal, duas listas: o que está no ar e o que não está, com o motivo. A prova diz de onde veio a confirmação.
function situacaoDe(c) {
  const fb = D.agenda_fb.itens.filter(x => x.canal === c.id), nosso = D.canais.includes(c), foi = [], nao = [], tem = new Set(fb.map(x => x.codigo)), links = new Set();
  for (const x of fb) {
    const v = porArquivo.get(x.arquivo), b = {t: x.quando, titulo: x.titulo || x.codigo, cod: x.codigo, link: x.link, v};
    if (x.situacao === 'postado') { foi.push({...b, prova: x.link ? 'link do reel registrado' : 'a sessão marcou como postado, sem link', certo: !!x.link, com: x.comentario}); links.add(x.link); }
    else nao.push({...b, ...(x.situacao === 'programado' ? {k: 'prog', txt: `Programado, sai ${quando(x.quando)}`, cor: 'az'} : x.situacao === 'conferir' && x.marcado !== false ? {k: 'passou', txt: `Era ${quando(x.quando)}. Ninguém confirmou se saiu`, cor: 'nao'}
      : x.quando && x.quando < agora() ? {k: 'passou', txt: `Não foi programado. A hora passou (${quando(x.quando)})`, cor: 'nao'} : {k: 'hora', txt: x.quando ? `Falta programar para ${quando(x.quando)}` : 'Sem horário', cor: 'aj'})});
  }
  for (const x of postadosDe(c.id)) if (!(x.codigo && tem.has(x.codigo)) && !(x.link && links.has(x.link)))
    foi.push({t: x.quando, so_dia: x.so_dia, titulo: x.titulo, cod: x.codigo, link: x.link, id: x.id, v: x.v, views: x.views, prova: x.origem === 'youtube' ? 'visto na página do canal' : x.link ? 'link registrado nas notas' : 'só escrito nas notas, sem link', certo: x.origem === 'youtube' || !!x.link});
  if (nosso) {
    const negados = D.videos.filter(v => v.canal === c.id && v.chave && vale(v) && !situ(v) && ['ajuste', 'reprovado'].includes(decisao(v)?.acao)), ja = new Set();
    for (const v of negados) { const a = decisao(v).acao, k = codigo(v) || v.nome; if (ja.has(k) || tem.has(k)) continue; ja.add(k); nao.push({titulo: rotulo(v), cod: codigo(v), v, ...(a === 'ajuste' ? {k: 'aj', txt: 'Você pediu ajuste. Falta a versão nova', cor: 'aj'} : {k: 'repr', txt: 'Você reprovou. Não vai ao ar', cor: ''})}); }
    if (c.rede !== 'facebook') for (const x of compromissos(c)) if (x.e !== 'posto' && !(x.e === 'furo' && negados.some(v => rotulo(v) === x.n || v.titulo === x.n))) nao.push({t: x.t, titulo: x.n || 'Vídeo sem título', link: x.link, v: x.v, ...(x.e === 'marcado' ? {k: 'prog', txt: `Programado, sai ${quando(x.t)}`, cor: 'az'} : x.e === 'furo' ? {k: 'passou', txt: `Era ${quando(x.t)}. A hora passou e não há link`, cor: 'nao'} : {k: 'hora', txt: `Falta programar para ${quando(x.t)}`, cor: 'aj'})});
    for (const v of noEstoque(c)) { const cod = codigo(v); if (cod && tem.has(cod)) continue;
      nao.push({titulo: rotulo(v), cod, v, ...(decisao(v)?.acao === 'aprovado' ? {k: 'hora', txt: 'Você aprovou. Falta marcar o horário', cor: 'aj'} : {k: 'ok', txt: 'Esperando o seu ok', cor: 'aj'})}); }
  }
  foi.sort((a, b) => (b.t || 0) - (a.t || 0)); const o = {passou: 0, ok: 1, hora: 2, prog: 3, aj: 4, repr: 5}; nao.sort((a, b) => o[a.k] - o[b.k] || (a.t || 9e9) - (b.t || 9e9));
  return {c, foi, nao, n: k => nao.filter(x => x.k === k).length};
}
const MOTIVO = {passou: ['Hora passou, sem confirmação', 'nao'], ok: ['Esperando o seu ok', 'aj'], hora: ['Sem horário marcado', 'aj'], prog: ['Programados', 'az'], aj: ['Em ajuste', 'aj'], repr: ['Reprovados por você', '']};
function vPostados() {
  const sits = casas().map(situacaoDe).filter(s => s.foi.length || s.nao.length || D.canais.includes(s.c)), um = sits.find(s => s.c.id === parte(1)), so = um?.c.id || '', fbs = D.agenda_fb.itens.filter(x => !so || x.canal === so);
  const deve = fbs.filter(devendo), foi = fbs.filter(x => x.situacao === 'postado'), soma = f => sits.reduce((a, s) => a + f(s), 0);
  const bt = (id, n, q) => `<button data-ir="postados${id ? '/' + id : ''}" aria-pressed="${so === id}">${n}${q ? `<b>${q}</b>` : ''}</button>`;
  return cab('Postados', um ? `${REDES[um.c.rede]}. O que está no ar e o que ainda não foi, com o motivo.` : 'Canal por canal: o que está no ar e o que ainda não foi.', D.canais.some(c => ligado(c.id) && (!so || c.id === so)) ? `<button class="bt" data-medir="${h(so)}">Medir agora</button>` : '')
  + `<div class="abas" role="group" aria-label="Página ou canal">${bt('', 'Todos', soma(s => s.n('passou')))}${sits.map(s => bt(s.c.id, h(s.c.nome) + (D.perfis.includes(s.c) ? ` ${REDES[s.c.rede]}` : ''), s.n('passou'))).join('')}</div>`
  + (D.agenda_fb.erro ? `<p class="av">${h(D.agenda_fb.erro)}</p>` : '')
  + (um ? ladoALado(um) : tabelaCanais(sits))
  + (!um || um.c.rede === 'facebook' ? tabelaP('Falta comentar', 'Já estão no ar e ainda sem o 1º comentário confirmado.', deve) + tabelaP('Comentário e métrica dos reels no ar', '', foi.filter(x => !devendo(x)).reverse()) : '');
}
function tabelaCanais(sits) {
  const n = (q, cor = '') => `<span class="n ${q ? cor : 'z'}">${num(q)}</span>`;
  return `<section class="cx"><table class="tp sc"><thead><tr>${['Canal', 'Postados', 'Não postados', 'Por que não foram', 'Último no ar', 'Próximo'].map(x => `<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${sits.map(s => { const u = s.foi.find(x => x.t), p = s.nao.filter(x => x.k === 'prog').sort((a, b) => a.t - b.t)[0];
    return `<tr data-ir="postados/${s.c.id}"><td class="v"><span class="quem">${icRede(s.c)}<span><button class="bt leve" data-ir="postados/${s.c.id}">${h(s.c.nome)}</button><span class="sub peq">${REDES[s.c.rede]}</span></span></span></td><td data-campo="Postados">${n(s.foi.length)}</td><td data-campo="Não postados">${n(s.nao.length)}</td><td data-campo="Por que não foram"><span class="pq">${Object.entries(MOTIVO).filter(([k]) => s.n(k)).map(([k, [t, cor]]) => `<span class="et ${cor}">${num(s.n(k))} ${t.toLowerCase()}</span>`).join('') || '<span class="sub">nada parado</span>'}</span></td><td data-campo="Último no ar">${u ? u.so_dia ? data(u.t) : quando(u.t) : '<span class="sub">nenhum</span>'}</td><td data-campo="Próximo">${p ? quando(p.t) : '<span class="sub">nada marcado</span>'}</td></tr>`; }).join('')}</tbody></table></section>`;
}
function ladoALado({c, foi, nao, n}) {
  const foto = x => x.v?.chave ? mini(x.v) : capinha(c, x), [mF, bF] = cortada('foi-' + c.id, foi, 30);
  const linha = (x, baixo) => `<li>${foto(x)}<div class="txt"><h3>${linkado(x.link, x.titulo || 'Sem título', c.id)}</h3>${baixo}</div></li>`;
  return `<div class="dupla"><section class="cx sim"><div class="cab"><h2><span class="bola"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.6 4.6L19 7.5"/></svg></span>Postado</h2><b>${num(foi.length)}</b></div>
  ${foi.length ? `<ul class="lista">${mF.map(x => linha(x, `<p class="sub peq">${[x.t ? x.so_dia ? data(x.t) : quando(x.t) : 'data não lida', x.cod && `código ${h(x.cod)}`, x.views != null && `${num(x.views)} views`].filter(Boolean).join(', ')}</p><span class="et ${x.certo ? 'ok' : 'aj'}">${h(x.prova)}</span>`)).join('')}</ul>${bF}` : '<p class="vazio">Nenhum vídeo confirmado no ar.</p>'}</section>
  <section class="cx"><div class="cab"><h2><span class="bola"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 6.5V12l3.5 2.5"/></svg></span>Não postado</h2><b>${num(nao.length)}</b></div>
  ${nao.length ? Object.entries(MOTIVO).filter(([k]) => n(k)).map(([k, [t]]) => `<h3 class="gr">${t} (${num(n(k))})</h3><ul class="lista">${nao.filter(x => x.k === k).map(x => linha(x, `${x.cod ? `<p class="sub peq">código ${h(x.cod)}</p>` : ''}<span class="et ${x.cor}">${h(x.txt)}</span>`)).join('')}</ul>`).join('') : '<p class="vazio">Nada parado neste canal.</p>'}</section></div>`;
}
const tudoP = new Set(); // páginas em que você abriu a lista inteira dos próximos

// ---------- Trello ----------
// Mesma organização do Trello: fundo do quadro, listas lado a lado, etiquetas, capas e o cartão que abre por cima.
const TI = {mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>', seta: '<path d="m6 9.5 6 6 6-6"/>', quadros: '<rect x="3.5" y="4" width="7" height="16" rx="2"/><rect x="13.5" y="4" width="7" height="10" rx="2"/>', busca: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>', filtro: '<path d="M4 7h16M7 12h10M10 17h4"/>',
  sai: '<path d="M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>', texto: '<path d="M4 7h16M4 12h16M4 17h9"/>', fala: '<path d="M5 5h14a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 19 17h-7l-4.5 3.5V17H5a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 5 5z"/>',
  clipe: '<path d="m19.5 11.5-7.6 7.6a4.6 4.6 0 0 1-6.5-6.5l8-8a3 3 0 0 1 4.3 4.3l-8 8a1.5 1.5 0 0 1-2.1-2.1l7.2-7.2"/>', itens: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="m8 12.5 2.8 2.8L16 9.5"/>', relogio: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5.3l3.2 2"/>', fecha: '<path d="m6 6 12 12M18 6 6 18"/>', volta: '<path d="M19 12H5M11 6l-6 6 6 6"/>', recarrega: '<path d="M19.500 12a7.500 7.500 0 1 1-2.300-5.400M19.500 4v4.500H15"/>', feito: '<circle cx="12" cy="12" r="9"/><path d="m8 12.4 2.7 2.7L16 9.6"/>'};
const ti = n => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">${TI[n]}</svg>`;
const quadros = new Map(), pediu = new Map(); // conteúdo de cada quadro aberto, e a versão já pedida
let filtroT = {quadro: '', texto: '', etiquetas: new Set()}, nomesT = localStorage.getItem('etiquetas') === '1';
const quadroAtual = () => D.trello.quadros.find(q => q.id === parte(1));
const corT = c => /^(#[0-9a-f]{3,8}|rgba?\([\d., %]+\))$/i.test(c || '') ? c : '';
const fundoT = (f, qual) => `background:${corT(f.cor) || '#0079bf'}${f[qual] ? ` url(${h(f[qual])}) center/${f.lado ? 'auto' : 'cover'}` : ''}`;
const etqT = e => { const [c, tom] = (e.cor || 'nenhuma').split('_'); return `<span class="etq-t c-${h(c)} ${h(tom || '')}" title="${h(e.nome || 'Etiqueta sem nome')}">${h(e.nome)}</span>`; };
const fotoT = m => `<span class="foto-t" title="${h(m.nome)}">${m.foto ? `<img src="${h(m.foto)}" alt="${h(m.nome)}">` : h(m.letras || m.nome[0] || '?')}</span>`;
const diaT = t => new Date(t * 1e3).toLocaleDateString('pt-BR', {day: 'numeric', month: 'short', ...(new Date(t * 1e3).getFullYear() === new Date().getFullYear() ? {} : {year: 'numeric'})});
const linkT = n => { try { return /^https?:\/\/\S+$/.test(n.trim()) ? new URL(n.trim()) : null; } catch { return null; } };
const prazoT = c => { const cl = c.feito ? 'ok' : !c.prazo ? '' : c.prazo < agora() ? 'nao' : c.prazo < agora() + 86400 ? 'aj' : ''; return c.prazo || c.inicio ? `<span class="${cl}">${ti('relogio')}${[c.inicio, c.prazo].filter(Boolean).map(diaT).join(' - ')}</span>` : ''; };

function vTrello() { const q = quadroAtual(); return q ? vQuadro(q) : vQuadros(); }
function vQuadros() {
  const t = D.trello;
  return cab('Trello', t.quadros.length ? `${pl(t.quadros.length, 'quadro', 'quadros')}. Lido às <span id="lido-t">${hora(t.lido)}</span>.` : t.erro ? 'Nenhum quadro lido ainda.' : 'Lendo seus quadros…')
  + (t.erro ? `<p class="av erro">${h(t.erro)}</p>` : '')
  + `<div class="tqs">${t.quadros.map(q => `<button class="tqm" data-ir="trello/${h(q.id)}"><span class="tqm-f" style="${fundoT(q.fundo, 'mini')}"></span><b>${h(q.nome)}</b><small>${pl(q.cartoes, 'cartão', 'cartões')} em ${pl(q.listas, 'lista', 'listas')}</small></button>`).join('')}</div>`;
}
function vQuadro(q) {
  if (pediu.get(q.id) !== q.selo) trazerQuadro(q);
  if (filtroT.quadro !== q.id) filtroT = {quadro: q.id, texto: '', etiquetas: new Set()};
  const d = quadros.get(q.id), etqs = new Map(), n = filtroT.etiquetas.size;
  for (const l of d?.listas || []) for (const c of l.cartoes) for (const e of c.etiquetas) { const k = `${e.cor}|${e.nome}`; etqs.set(k, {...e, n: (etqs.get(k)?.n || 0) + 1}); }
  return `<section class="tq ${nomesT ? 'nomes' : ''}" style="${fundoT(q.fundo, 'imagem')}"><header class="tq-topo"><button class="tq-b" data-ir="trello" title="Todos os quadros" aria-label="Todos os quadros">${ti('quadros')}<span>Quadros</span></button><h1>${h(q.nome)}</h1>
  <div class="tq-dir">${(d?.membros || []).slice(0, 5).map(fotoT).join('')}<label class="tq-busca">${ti('busca')}<input id="busca-t" type="search" placeholder="Buscar cartão" aria-label="Buscar cartão neste quadro" value="${h(filtroT.texto)}"></label>
  ${etqs.size ? `<details class="tq-f"><summary class="tq-b" title="Filtrar por etiqueta">${ti('filtro')}<span>Etiquetas</span><b ${n ? '' : 'hidden'}>${n}</b></summary><div><p>Mostrar só cartões com</p>${[...etqs].sort((a, b) => b[1].n - a[1].n).map(([k, e]) => `<label><input type="checkbox" name="etq" value="${h(k)}" ${filtroT.etiquetas.has(k) ? 'checked' : ''}>${etqT({...e, nome: e.nome || 'Sem nome'})}<i>${e.n}</i></label>`).join('')}<label class="tq-n"><input type="checkbox" name="nomes" ${nomesT ? 'checked' : ''}>Mostrar o nome das etiquetas nos cartões</label></div></details>` : ''}
  <a class="tq-b" href="${h(q.link)}" target="_blank" rel="noopener" title="Abrir no Trello" aria-label="Abrir no Trello">${ti('sai')}<span>Abrir no Trello</span></a></div></header>
  ${D.trello.erro ? `<p class="tq-av" role="alert">${h(D.trello.erro)}</p>` : ''}
  ${d ? `<div class="tq-l rola">${d.listas.map(listaT).join('') || '<p class="tq-av">Este quadro não tem lista aberta.</p>'}</div>` : '<p class="tq-av" id="espera-t">Abrindo o quadro…</p>'}</section>`;
}
const listaT = l => `<section class="tl ${l.cor ? 'l-' + h(l.cor) : ''}"><header><h2>${h(l.nome)}</h2><span data-total="${l.cartoes.length}">${l.cartoes.length}</span></header><ul class="colt">${l.cartoes.map(cartaoT).join('')}</ul></section>`;
function cartaoT(c) {
  const k = c.capa, u = linkT(c.nome), selo = (n, v, dica) => v ? `<span title="${dica}">${ti(n)}${v === true ? '' : v}</span>` : '';
  const selos = prazoT(c) + selo('texto', c.texto, 'Este cartão tem descrição') + selo('fala', c.comentarios, 'Comentários') + selo('clipe', c.anexos, 'Anexos')
    + (c.itens ? `<span class="${c.itens === c.itens_feitos ? 'ok' : ''}" title="Itens da lista de tarefas">${ti('itens')}${c.itens_feitos}/${c.itens}</span>` : '');
  const busca = [c.nome, ...c.etiquetas.map(e => e.nome)].join(' ');
  return `<li class="tc ${k?.cheia && !k.imagem ? `cheia c-${h(k.cor)}` : ''}" data-busca="${h(semAcento(busca))}" data-etq="${h(JSON.stringify(c.etiquetas.map(e => `${e.cor}|${e.nome}`)))}"><button class="tc-abre" data-cartao="${h(c.id)}" aria-label="Abrir cartão: ${h(c.nome)}"></button>
  ${k?.imagem ? `<img class="tc-capa" src="${h(k.imagem)}" alt="" loading="lazy" style="aspect-ratio:${+k.l || 16}/${+k.a || 9};background:${corT(k.cor)}">` : k?.cor && !k.cheia ? `<i class="tc-cor c-${h(k.cor)}"></i>` : ''}
  <div class="tc-d">${c.etiquetas.length ? `<div class="tc-e">${c.etiquetas.map(etqT).join('')}</div>` : ''}
  <p>${c.feito ? `<span class="tc-ok" title="Concluído">${ti('feito')}</span>` : ''}${u ? `<a href="${h(u.href)}" target="_blank" rel="noopener">${ti('sai')}${h(u.hostname.replace(/^www\./, ''))}<small>${h(u.pathname.replace(/^\/|\/$/g, '') + u.search)}</small></a>` : h(c.nome)}</p>
  ${selos || c.membros.length ? `<div class="tc-s">${selos}${c.membros.length ? `<span class="tc-m">${c.membros.map(fotoT).join('')}</span>` : ''}</div>` : ''}</div></li>`;
}
const semAcento = t => String(t).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
// Mostra e esconde sem redesenhar: a busca responde na hora mesmo com 260 cartões.
function filtrar() {
  const q = $('.tq-l', tela); if (!q) return; const ps = semAcento(filtroT.texto).split(/\s+/).filter(Boolean), es = filtroT.etiquetas, ativo = ps.length || es.size;
  for (const l of q.querySelectorAll('.tl')) {
    let n = 0;
    for (const c of l.querySelectorAll('.tc')) { const v = ps.every(p => c.dataset.busca.includes(p)) && (!es.size || JSON.parse(c.dataset.etq).some(e => es.has(e))); c.hidden = !v; n += v; }
    const t = $('[data-total]', l); t.textContent = ativo ? `${n} de ${t.dataset.total}` : t.dataset.total; l.classList.toggle('apagada', !!ativo && !n);
  }
  const b = $('.tq-f summary b', tela); if (b) { b.hidden = !es.size; b.textContent = es.size; }
}
async function trazerQuadro(q) {
  const novo = !quadros.has(q.id); pediu.set(q.id, q.selo);
  try { quadros.set(q.id, await pedir('/api/trello/quadro/' + q.id)); }
  catch (e) { pediu.delete(q.id); const p = $('#espera-t'); if (p) p.innerHTML = `${h(e instanceof TypeError ? 'O painel não respondeu.' : e.message)} <button class="tq-b" data-ir="trello/${h(q.id)}">Tentar de novo</button>`; return; }
  if (qual() === 'trello' && quadroAtual()?.id === q.id) { desenhar(); if (novo) entrar(); }
}

// O texto do Trello vem em Markdown. Tudo é escapado antes, e só link http(s) vira link.
function linhaT(s) {
  const g = [], f = x => `\0${g.push(x) - 1}\0`, a = (u, t) => f(`<a href="${u.replace(/\\/g, '')}" target="_blank" rel="noopener">${t.replace(/\\/g, '')}</a>`);
  s = h(s.replace(/[\0\u200b\u200c]/g, '')).replace(/`([^`]+)`/g, (_, c) => f(`<code>${c}</code>`))
    .replace(/!?\[([^\]\0]*)\]\((https?:\/\/[^\s)\0]+)(?:\s+&quot;.*?&quot;)?\)/g, (_, t, u) => a(u, t || u)).replace(/\[([^\]\0]+)\]\(mailto:[^)]*\)/g, '$1')
    .replace(/https?:\/\/[^\s\0]+/g, u => { const c = u.search(/&(quot|gt|lt|#39);|\*\*/), v = (c < 0 ? u : u.slice(0, c)).replace(/[.,;:!?)\]]+$/, ''); return a(v, v) + u.slice(v.length); })
    .replace(/\\([\\`*_{}[\]()#+.!|~-])/g, (_, c) => f(c))
    .replace(/\*\*(?=\S)(.+?)\*\*/g, '<b>$1</b>').replace(/(^|[^\w])__(?=\S)(.+?)__(?!\w)/g, '$1<b>$2</b>').replace(/~~(?=\S)(.+?)~~/g, '<s>$1</s>')
    .replace(/(^|[^\w*])\*(?=[^\s*])([^*]+?)\*(?![\w*])/g, '$1<em>$2</em>').replace(/(^|[^\w])_(?=\S)([^_]+?)_(?!\w)/g, '$1<em>$2</em>');
  while (/\0\d+\0/.test(s)) s = s.replace(/\0(\d+)\0/g, (_, n) => g[n]);
  return s;
}
function textoT(t) {
  const ls = String(t || '').replace(/\r/g, '').split('\n'), r = []; let par = [];
  const solta = () => { if (par.length) r.push(`<p>${par.map(linhaT).join('<br>')}</p>`); par = []; }, celas = l => l.trim().replace(/^\||\|$/g, '').split(/(?<!\\)\|/).map(c => linhaT(c.trim()));
  for (let i = 0; i < ls.length; i++) {
    const l = ls[i]; let m;
    if (/^\s*```/.test(l)) { solta(); const c = []; while (++i < ls.length && !/^\s*```/.test(ls[i])) c.push(ls[i]); r.push(`<pre>${h(c.join('\n'))}</pre>`); }
    else if (!l.trim() || l.trim() === '\u200c') solta();
    else if (m = l.match(/^(#{1,6})\s+(.*)/)) { solta(); r.push(`<h4 class="t${Math.min(m[1].length, 3)}">${linhaT(m[2])}</h4>`); }
    else if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(l)) { solta(); r.push('<hr>'); }
    else if (/^\s*\|/.test(l) && /^\s*\|[\s:|-]+$/.test(ls[i + 1] || '')) { solta(); const c = celas(l), b = []; i++; while (/^\s*\|/.test(ls[i + 1] || '')) b.push(celas(ls[++i])); r.push(`<div class="tabela"><table><tr>${c.map(x => `<th>${x}</th>`).join('')}</tr>${b.map(x => `<tr>${x.map(y => `<td>${y}</td>`).join('')}</tr>`).join('')}</table></div>`); }
    else if (m = l.match(/^(\s*)(?:([-*+])|(\d+)[.)])\s+(.*)/)) { solta(); r.push(`<div class="item" style="--n:${Math.min(4, Math.floor(m[1].replace(/\t/g, '  ').length / 2))}"><i>${m[3] ? m[3] + '.' : '•'}</i><span>${linhaT(m[4])}</span></div>`); }
    else if (m = l.match(/^\s*>\s?(.*)/)) { solta(); r.push(`<blockquote>${linhaT(m[1])}</blockquote>`); }
    else par.push(l);
  }
  solta(); return r.join('');
}
async function abrirCartao(id) {
  const q = quadros.get(parte(1)), l = q?.listas.find(l => l.cartoes.some(c => c.id === id)), c = l?.cartoes.find(c => c.id === id); if (!c) return;
  const u = linkT(c.nome), parteT = (ic, t, x) => `<section><h3>${ti(ic)}${t}</h3><div>${x}</div></section>`;
  const corpo = x => `${c.etiquetas.length || c.prazo || c.inicio || c.membros.length ? `<div class="tj-m">${c.membros.length ? `<div><h4>Membros</h4><p>${c.membros.map(fotoT).join('')}</p></div>` : ''}${c.etiquetas.length ? `<div><h4>Etiquetas</h4><p>${c.etiquetas.map(etqT).join('')}</p></div>` : ''}${prazoT(c) ? `<div><h4>${c.prazo ? 'Data de entrega' : 'Início'}</h4><p class="tc-s">${prazoT(c)}</p></div>` : ''}</div>` : ''}`
    + (!x ? '<p class="tj-e">Abrindo o cartão…</p>' : (x.descricao?.trim() ? parteT('texto', 'Descrição', `<div class="tj-t">${textoT(x.descricao)}</div>`) : '')
    + (x.checklists || []).map(k => { const n = k.itens.filter(i => i.feito).length; return parteT('itens', h(k.nome), `<div class="tj-p"><span>${k.itens.length ? Math.round(n / k.itens.length * 100) : 0}%</span><i style="--p:${k.itens.length ? n / k.itens.length : 0}"></i></div><ul>${k.itens.map(i => `<li class="${i.feito ? 'ok' : ''}">${i.feito ? ti('itens') : '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3"/></svg>'}<span>${linhaT(i.nome)}</span></li>`).join('')}</ul>`); }).join('')
    + (x.anexos?.length ? parteT('clipe', 'Anexos', x.anexos.map(a => { const v = linkT(a.link); return `<a class="tj-a" ${v ? `href="${h(v.href)}" target="_blank" rel="noopener"` : ''}>${a.imagem ? `<img src="${h(a.imagem)}" alt="">` : `<span>${ti('sai')}</span>`}<b>${h(a.nome)}</b>${a.data ? `<small>${diaT(a.data)}</small>` : ''}</a>`; }).join('')) : '')
    + (!x.erro && !x.descricao?.trim() && !x.checklists?.length && !x.anexos?.length && !x.comentarios?.length ? '<p class="tj-e">Este cartão só tem o título.</p>' : ''));
  const falas = x => parteT('fala', 'Comentários', !x ? '<p class="tj-e">Lendo…</p>' : (x.erro ? `<p class="tj-e">${h(x.erro)}</p>` : '') + (x.comentarios || []).map(f => `<article>${fotoT(f.quem)}<div><p><b>${h(f.quem.nome || 'Alguém')}</b> <small>${quando(f.em)}</small></p><div class="tj-t">${textoT(f.texto)}</div></div></article>`).join(''));
  caixa.className = 'tj'; caixa.dataset.c = id; caixa.classList.toggle('larga', !!c.comentarios);
  caixa.innerHTML = `<header><span>${h(l.nome)}</span><a class="tq-b" href="${h(c.link)}" target="_blank" rel="noopener" title="Abrir no Trello">${ti('sai')}<span>Abrir no Trello</span></a><button class="tq-b" data-fechar="1" aria-label="Fechar cartão">${ti('fecha')}</button></header>
  <div class="tj-c"><div class="tj-1">${c.capa?.imagem ? `<img class="tj-capa" src="${h(c.capa.imagem)}" alt="" style="background:${corT(c.capa.cor)}">` : ''}<h2>${c.feito ? `<span class="tc-ok">${ti('feito')}</span>` : ''}${u ? `<a href="${h(u.href)}" target="_blank" rel="noopener">${h(c.nome)}</a>` : h(c.nome)}</h2><div class="tj-x">${corpo()}</div></div>${c.comentarios ? `<aside>${falas()}</aside>` : ''}</div>`;
  caixa.showModal(); caixa.focus();
  const x = await pedir('/api/trello/cartao/' + id).catch(e => ({erro: e instanceof TypeError ? 'O painel não respondeu.' : e.message}));
  if (!caixa.open || caixa.dataset.c !== id) return;
  $('.tj-x', caixa).innerHTML = corpo(x) + (x.erro && !c.comentarios ? `<p class="tj-e">${h(x.erro)}</p>` : ''); const as = $('aside', caixa); if (as) as.innerHTML = falas(x);
}
caixa.addEventListener('close', () => { if (caixa.classList.contains('tj')) { caixa.className = ''; caixa.innerHTML = ''; } });
caixa.addEventListener('pointerdown', e => { if (e.target === caixa && caixa.classList.contains('tj')) { const r = caixa.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) caixa.close(); } });
document.addEventListener('pointerdown', e => { const f = $('.tq-f[open]', tela); if (f && !f.contains(e.target)) f.open = false; });
// Clicar numa etiqueta mostra os nomes, igual ao Trello.
tela.addEventListener('click', e => { if (e.target.closest('.tc-e')) nomesEtq(!nomesT); });
function nomesEtq(v) { nomesT = v; localStorage.setItem('etiquetas', v ? '1' : '0'); $('.tq', tela)?.classList.toggle('nomes', v); const c = $('[name=nomes]', tela); if (c) c.checked = v; }
// Arrastar o fundo do quadro leva para os lados.
tela.addEventListener('pointerdown', e => {
  const q = e.target.closest('.tq-l'); if (!q || e.pointerType !== 'mouse' || e.button || e.target.closest('.tl') || e.offsetY > q.clientHeight) return;
  const x = e.clientX, de = q.scrollLeft, anda = v => { q.scrollLeft = de - (v.clientX - x); }, solta = () => { q.classList.remove('leva'); removeEventListener('pointermove', anda); removeEventListener('pointerup', solta); removeEventListener('pointercancel', solta); };
  e.preventDefault(); q.classList.add('leva'); addEventListener('pointermove', anda); addEventListener('pointerup', solta); addEventListener('pointercancel', solta);
});

// Chats, Conexões, Diagnóstico e Oficina ficam em partes.js.

// ---------- garimpo ----------
// O vídeo roda numa janela do Edge que o painel encaixa na área vazia desta tela. Aqui ficam o link, a nota e o banco.
const ETQ_G = ['gancho', 'história', 'personagem', 'edição', 'som', 'formato'];
const G = {atual: null, janela: 'fechada', extensao: true, extensao_viva: false, cabe: true, mostra: null, anotando: '', aberto: '', guia: false, marca: 0, pedido: ''}; // mostra = o vídeo que a coluna da direita tem agora: os botões valem para ele
let filtroG = {texto: '', rede: '', etiqueta: '', so: ''}, quantosG = 40, velhoG = false, filaG = Promise.resolve();
const notasG = new Map(); // nota digitada e ainda não guardada, por vídeo: nenhum redesenho apaga. base = o que o campo mostrava, idas = o que já foi mandado sem resposta
const etqsG = new Map(); // etiqueta digitada sem Enter, por vídeo
const chaveG = x => x ? `${x.rede}/${x.codigo}` : '';
const itemG = x => x && D.garimpo.itens.find(i => chaveG(i) === chaveG(x));
const alvoG = k => D.garimpo.itens.find(i => chaveG(i) === k) || (chaveG(G.mostra) === k ? G.mostra : null);
const vistasG = i => i.views != null ? `${curto(i.views)} views` : i.medido == null && D.garimpo.medidor ? 'medindo views' : 'views não medidas';
const botG = (g, k, t, mais = '') => `<button class="bt" data-g="${g}" data-x="${h(k)}" ${mais}>${t}</button>`;
const ligaG = v => `aria-pressed="${!!v}"`;
const etqG = (k, i) => `<div class="g-etqs" role="group" aria-label="Etiquetas">${[...new Set([...ETQ_G, ...(i?.etiquetas || [])])].map(e => `<button data-g="etq" data-x="${h(k)}" data-e="${h(e)}" ${ligaG(i?.etiquetas.includes(e))}>${h(e)}</button>`).join('')}<form data-getq="${h(k)}"><input type="text" name="e" maxlength="40" placeholder="Outra, e Enter" aria-label="Outra etiqueta" autocomplete="off" value="${h(etqsG.get(k) || '')}"></form></div>`;
const campoG = (k, i, onde) => { const n = notasG.get(k); return `<div class="g-nota"><textarea id="g-nota-${onde}" data-nota="${h(k)}" maxlength="5000" placeholder="O que prende neste vídeo?" aria-label="Nota do vídeo">\n${h(n ? n.texto : i?.nota || '')}</textarea><p class="sub" role="status" data-nota-e="${h(k)}">${h(n?.estado || 'Guarda sozinha enquanto você escreve.')}</p></div>`; };

function vGarimpo() { // só o esqueleto: cada pedaço é pintado por pintaG, sem mexer nos outros
  return `<section class="gar"><header class="tq-topo"><h1>Garimpo</h1><div class="tq-dir" id="g-topo"></div></header>
  <div class="g-sala"><div class="g-area" id="g-area"><div id="g-janela"></div><p class="g-estreita">A janela do painel está estreita. Aumente para ver o vídeo aqui. O banco continua funcionando embaixo.</p></div>
  <aside class="g-lado" aria-label="Vídeo atual"><div class="cx" id="g-atual"></div><p class="av" id="g-outro" hidden>O site já está em outro vídeo. Esta nota continua sendo do vídeo acima.</p><div id="g-partidas"></div></aside></div>
  <section class="cx g-banco" id="g-banco"><div class="cab"><div><h2>Banco do garimpo</h2><p class="sub peq" id="g-conta"></p></div><form class="bts" id="g-link"><input type="text" name="url" placeholder="Colar link de um vídeo" aria-label="Link de um vídeo" autocomplete="off"><button class="bt">Guardar</button></form></div>
  <label class="busca-v">${ti('busca')}<input id="g-busca" type="search" placeholder="Buscar por título, autor, nota ou etiqueta" aria-label="Buscar no garimpo" value="${h(filtroG.texto)}"></label><div id="g-aprende"></div><div id="g-filtros"></div><ul class="g-lista" id="g-lista"></ul></section></section>`;
}
const partidasG = () => D.garimpo.itens.filter(i => i.partida);
const comecosG = () => `<div class="g-portas"><button class="g-porta" data-g="abrir" data-x="youtube">${ICONES.youtube}<b>YouTube</b><span>Abrir os Shorts</span></button><button class="g-porta" data-g="abrir" data-x="facebook">${ICONES.facebook}<b>Facebook</b><span>Abrir os Reels</span></button><button class="g-porta" data-g="abrir" data-x="pinterest">${ICONES.pinterest}<b>Pinterest</b><span>Referência visual</span></button><button class="g-porta" data-g="abrir" data-x="flow">${ICONES.flow}<b>Flow</b><span>Ver o que está gerando</span></button></div>`;
function janelaG() {
  if (G.janela === 'indisponivel') return '<h2>Sem Microsoft Edge</h2><p class="sub">O vídeo aparece aqui numa janela do Edge, e não achei esse navegador neste computador. O banco embaixo funciona sem ele.</p>';
  if (G.guia) return `<h2>Instalar a extensão, uma vez só</h2><p class="sub">Ela conta ao painel qual vídeo está aberto. Não curte, não comenta e não rola nada.</p>
    <ol class="pt"><li>Clique em <b>Abrir a pasta da extensão</b>. Abre também uma janela do garimpo.</li><li>Nessa janela, digite <b>edge://extensions</b> e ligue o <b>Modo de desenvolvedor</b>.</li><li>Clique em <b>Carregar sem pacote</b> e escolha a pasta <b>extensao</b>.</li></ol>
    <p class="sub peq g-pasta">${h(D.garimpo.pasta_extensao)}</p><div class="bts"><button class="bt forte" data-g="extensao">Abrir a pasta da extensão</button><button class="bt" data-g="guia">Voltar</button></div>`;
  if (G.janela === 'abrindo') return '<p class="sub">Abrindo…</p>';
  if (G.janela === 'aberta') return `<p class="sub">${G.cabe ? 'O vídeo aparece aqui quando esta área está inteira na tela.' : 'Esta área ficou pequena para o vídeo. Aumente a janela do painel.'}</p>`;
  const p = partidasG().slice(0, 6);
  return `<h2>Por onde começar?</h2>${comecosG()}${G.extensao ? '' : '<p class="sub g-falta">Para o link do vídeo aparecer sozinho no painel, instale a extensão uma vez. <button class="bt leve" data-g="guia">Ver como</button></p>'}${p.length ? `<h3>Seus pontos de partida</h3><div class="g-part">${p.map(partidaG).join('')}</div>` : ''}`;
}
const partidaG = i => `<button class="it" data-g="abrir" data-x="${h(i.url)}">${ICONES[i.rede]}<span class="nm"><span>${h(i.titulo || i.url)}</span></span></button>`;
function atualG() {
  const x = G.mostra, k = chaveG(x), i = itemG(x);
  if (['pinterest', 'flow'].includes(pagG) && (APP || !x) && !escreveG($('#g-atual'))) return pagG === 'flow' ? '<h2>Flow</h2><p class="sub">O projeto aberto aparece ao lado. Ele fica no seu login: entre uma vez e o painel lembra.</p><button class="bt" data-ir="oficina">Ver o que já foi baixado</button>' : '<h2>Pinterest</h2><p class="sub">Use para buscar referência visual. Os pins ficam salvos nas suas pastas do próprio Pinterest.</p>';
  if (!x) return `<h2>Vídeo atual</h2><p class="sub">${G.janela !== 'aberta' ? 'Abra o YouTube ou o Facebook ao lado. O link do vídeo aparece aqui sozinho.' : G.extensao_viva ? 'Abra um vídeo ao lado. O link aparece aqui sozinho.' : 'A extensão não está dando sinal. Se acabou de abrir, espere um instante.'}</p>${G.janela === 'aberta' && !G.extensao_viva ? '<button class="bt" data-g="guia">Ver como instalar</button>' : ''}`;
  const nota = i?.nota || notasG.has(k) || G.anotando === k;
  return `<div class="g-quem">${ICONES[x.rede]}<div><h2>${h(x.titulo || i?.titulo || 'Vídeo sem título')}</h2><p class="sub peq">${h(x.autor || i?.autor || REDES[x.rede])}</p></div></div><p class="g-url peq">${h(x.url)}</p>
  <div class="g-bts">${botG('copiar', k, 'Copiar link')}${i ? '<span class="et ok">Salvo no banco</span>' : `<button class="bt forte" data-g="salvar" data-x="${h(k)}">Salvar</button>`}${botG('favorito', k, 'Favorito', ligaG(i?.favorito))}${botG('partida', k, 'Começar daqui', ligaG(i?.partida))}${botG('trello', k, i?.trello_cartao ? 'Ver no Trello' : 'Trello')}${nota ? '' : botG('anotar', k, 'Anotar')}</div>
  ${nota ? campoG(k, i, 'atual') : ''}${etqG(k, i)}<p class="sub peq">Curtir e comentar você faz no próprio site, ao lado.</p>`;
}
const redesG = {'': 'Todas', youtube: 'YouTube', facebook: 'Facebook', outras: 'Outras'}, SO_G = {favorito: 'Favoritos', replicar: 'Para replicar', partida: 'Pontos de partida', nosso: 'Nossos'};
const passaSo = (i, s) => s === 'nosso' ? i.origem === 'nosso' : i[s];
function filtradosG() {
  const ps = semAcento(filtroG.texto).split(/\s+/).filter(Boolean), f = filtroG;
  return D.garimpo.itens.filter(i => (!f.rede || (f.rede === 'outras' ? !['youtube', 'facebook'].includes(i.rede) : i.rede === f.rede)) && (!f.etiqueta || i.etiquetas.includes(f.etiqueta)) && (!f.so || passaSo(i, f.so))
    && (!ps.length || (t => ps.every(p => t.includes(p)))(semAcento([i.titulo, i.autor, i.nota, i.url, ...i.etiquetas].join(' ')))));
}
function filtrosG() {
  const n = new Map(), its = D.garimpo.itens; for (const i of its) for (const e of i.etiquetas) n.set(e, (n.get(e) || 0) + 1); if (filtroG.etiqueta && !n.has(filtroG.etiqueta)) n.set(filtroG.etiqueta, 0);
  const b = (g, v, t) => `<button data-g="filtro" data-x="${g}" data-e="${h(v)}" ${ligaG(filtroG[g] === v)}>${t}</button>`;
  return `<div class="abas" role="group" aria-label="Rede">${Object.entries(redesG).map(([v, t]) => b('rede', v, t)).join('')}</div><div class="g-etqs" role="group" aria-label="Filtros">${Object.entries(SO_G).filter(([v]) => filtroG.so === v || its.some(i => passaSo(i, v))).map(([v, t]) => b('so', v, t)).join('')}${[...n].sort((a, c) => c[1] - a[1]).map(([e, q]) => b('etiqueta', e, `${h(e)} <b>${q}</b>`)).join('')}</div>`;
}
// O que o painel aprendeu: do que você guarda e do que rende nos nossos canais. Toda frase diz em quantos vídeos se apoia.
const buscaG = {youtube: 'https://www.youtube.com/results?search_query=', facebook: 'https://www.facebook.com/search/videos?q='};
function aprendeG() {
  const a = D.garimpo.aprende; if (!a) return ''; const g = a.gosto, lista = (t, l) => l.length ? `<li><b>${t}</b><span>${l.map(x => `${h(x.nome)} (${num(x.videos)})`).join(', ')}</span></li>` : '';
  const gosto = lista('Você mais marca', g.etiquetas) + lista('Assuntos que se repetem', g.temas) + lista('Perfis que você mais guarda', g.autores);
  return `<details class="g-ap" data-livre="g-ap" open><summary><b>O que buscar agora</b></summary>
  ${a.buscas.length ? `<ul class="g-bu">${a.buscas.map(b => `<li><span><b>${h(b.termo)}</b><span class="sub peq">${h(b.por)}</span></span>${G.janela === 'indisponivel' ? '' : Object.keys(buscaG).map(r => `<button class="bt" data-g="buscar" data-x="${r}" data-e="${h(b.termo)}" aria-label="Buscar ${h(b.termo)} no ${REDES[r]}">${ICONES[r]}${REDES[r]}</button>`).join('')}</li>`).join('')}</ul>` : '<p class="sub">Ainda não há vídeo medido suficiente para sugerir uma busca.</p>'}
  ${gosto ? `<ul class="g-go">${gosto}</ul>` : `<p class="sub peq">${g.faltam ? `Guarde mais ${pl(g.faltam, 'vídeo de fora', 'vídeos de fora')} para o painel aprender o seu gosto.` : 'Nada se repetiu ainda no que você guardou.'}</p>`}
  ${a.rende.length ? `<details data-livre="g-re"><summary>De onde vêm os números dos nossos canais</summary><ul class="g-go">${a.rende.map(x => `<li><b>${h(x.trecho)}</b><span>${h(D.canais.find(c => c.id === x.canal)?.nome || x.canal)}: ${pl(x.videos, 'vídeo', 'vídeos')}, ${String(x.vezes).replace('.', ',')} vezes o normal do canal. O maior: ${h(x.exemplo)}</span></li>`).join('')}</ul><p class="sub peq">Comparo cada canal só com ele mesmo, em vídeos com mais de dois dias. É uma pista para testar, não uma garantia.</p></details>` : ''}</details>`;
}
function cartaoG(i) {
  const k = chaveG(i), ab = G.aberto === k, titulo = i.titulo || i.url;
  return `<li class="g-c ${ab ? 'aberta' : ''}"><button class="g-abre" data-g="ficha" data-x="${h(k)}" aria-expanded="${ab}"><span class="mini">${i.rede === 'youtube' ? `<img src="/foto/${encodeURIComponent(i.codigo)}" alt="" loading="lazy" decoding="async">` : ICONES[i.rede]}</span><span class="g-t"><b class="corta2">${h(titulo)}</b><span class="sub peq">${h([i.autor, REDES[i.rede], i.publicado && data(i.publicado), i.idioma].filter(Boolean).join(', '))}</span>
  <span class="etq"><span class="et ${i.views == null ? '' : 'az'}">${vistasG(i)}</span>${i.favorito ? '<span class="et aj">favorito</span>' : ''}${i.replicar ? '<span class="et ok">replicar esqueleto</span>' : ''}${i.origem === 'nosso' ? '<span class="et">nosso</span>' : ''}${i.trello_cartao ? '<span class="et">no Trello</span>' : ''}${ab ? '' : i.etiquetas.map(e => `<span class="et">${h(e)}</span>`).join('')}</span>${i.nota && !ab ? `<span class="corta peq g-previa">${h(i.nota)}</span>` : ''}</span></button>
  ${ab ? `<div class="g-ficha">${campoG(k, i, 'ficha')}${etqG(k, i)}<div class="bts">${botG('copiar', k, 'Copiar link')}${G.janela === 'indisponivel' ? '' : `<button class="bt" data-g="abrir" data-x="${h(i.url)}">Abrir na janela</button>`}${botG('trello', k, i.trello_cartao ? 'Ver no Trello' : 'Trello')}${botG('replicar', k, 'Replicar esqueleto', ligaG(i.replicar))}${botG('favorito', k, 'Favorito', ligaG(i.favorito))}${botG('partida', k, 'Começar daqui', ligaG(i.partida))}${D.garimpo.medidor ? `<button class="bt leve" data-g="medir" data-x="${h(k)}">Medir de novo</button>` : ''}<button class="bt leve" data-g="apagar" data-x="${h(k)}">Apagar</button></div></div>` : ''}</li>`;
}
const escreveG = el => { const f = document.activeElement; return document.hasFocus() && el.contains(f) && (f.tagName === 'TEXTAREA' || f.tagName === 'INPUT'); };
// Só troca o pedaço que mudou, e nunca o campo em que você está escrevendo: ele espera o campo ficar livre.
function troca(el, html) {
  if (!el || el.feito === html) return; if (escreveG(el)) { velhoG = true; return; }
  const f = document.activeElement, s = el.contains(f) ? alca(f) : '', {selectionStart: de, selectionEnd: ate, scrollTop: y} = f || {}; el.innerHTML = html; el.feito = html;
  const n = s && $(s, el); if (!n || n.dataset.nota !== f.dataset.nota) return; // o campo agora é de outro vídeo: o teclado não vai para ele
  n.focus({preventScroll: true}); if (de != null && n.setSelectionRange) { n.setSelectionRange(de, ate); n.scrollTop = y; }
}
// Mouse apertado: o botão embaixo dele não pode ser trocado antes de soltar, ou o clique se perde (ou cai em outro vídeo).
let apertado = false;
const soltaG = () => { apertado = false; setTimeout(() => { if (velhoG && !escrevendoG()) { velhoG = false; pintaG(); } }); };
const escrevendoG = () => document.hasFocus() && /^(TEXTAREA|INPUT)$/.test(document.activeElement.tagName);
document.addEventListener('pointerdown', () => { apertado = true; }, true);
document.addEventListener('pointerup', () => setTimeout(soltaG, 50), true); // o clique vem logo depois do soltar
document.addEventListener('click', () => { apertado = false; }, true);
document.addEventListener('pointercancel', soltaG, true); addEventListener('blur', soltaG);
document.addEventListener('pointermove', e => { if (apertado && !e.buttons) soltaG(); }, {capture: true, passive: true}); // soltou fora da janela
function pintaG() {
  if (!D || qual() !== 'garimpo' || !$('.gar')) return; if (apertado) { velhoG = true; return; }
  const at = $('#g-atual'), l = filtradosG(), its = D.garimpo.itens, p = G.janela === 'aberta' ? partidasG() : [];
  if (!escreveG(at)) G.mostra = G.atual; // escrevendo a nota, a coluna fica no vídeo dela mesmo que o site passe para o próximo
  $('#g-outro').hidden = !G.mostra || !G.atual || chaveG(G.mostra) === chaveG(G.atual);
  troca($('#g-topo'), `${G.janela === 'aberta' ? `<button class="tq-b g-so" data-g="navegar" data-x="voltar" aria-label="Voltar" title="Voltar">${ti('volta')}</button><button class="tq-b g-so" data-g="navegar" data-x="recarregar" aria-label="Recarregar" title="Recarregar">${ti('recarrega')}</button><button class="tq-b" data-g="abrir" data-x="youtube">${ICONES.youtube}<span>YouTube</span></button><button class="tq-b" data-g="abrir" data-x="facebook">${ICONES.facebook}<span>Facebook</span></button><button class="tq-b" data-g="abrir" data-x="pinterest">${ICONES.pinterest}<span>Pinterest</span></button><button class="tq-b" data-g="abrir" data-x="flow">${ICONES.flow}<span>Flow</span></button>` : ''}${APP || G.janela === 'indisponivel' ? '' : '<button class="tq-b" data-g="guia">Extensão</button>'}<button class="tq-b" data-g="banco">Ver o banco <b>${its.length}</b></button>`);
  $('#g-area').classList.toggle('guia', G.guia); troca($('#g-janela'), janelaG()); troca(at, atualG());
  troca($('#g-partidas'), p.length ? `<div class="cx"><h3>Pontos de partida</h3><div class="g-part">${p.map(partidaG).join('')}</div></div>` : '');
  troca($('#g-conta'), its.length ? `${l.length === its.length ? pl(its.length, 'vídeo guardado', 'vídeos guardados') : `${num(l.length)} de ${num(its.length)}`}. "Não medidas" não quer dizer zero.` : ''); troca($('#g-filtros'), its.length ? filtrosG() : '');
  troca($('#g-aprende'), aprendeG());
  const m = l.slice(0, quantosG), ab = l.find(i => chaveG(i) === G.aberto); if (ab && !m.includes(ab)) m.push(ab);
  troca($('#g-lista'), m.map(cartaoG).join('') + (l.length > m.length ? `<li class="g-mais"><button class="bt" data-g="mais">Mostrar mais (${num(l.length - m.length)})</button></li>` : '') || `<li class="vazio">${its.length ? 'Nenhum vídeo com esse filtro.' : 'Nada guardado ainda. Salve um vídeo ao lado ou cole um link.'}</li>`);
}
function poeG(i) { // resposta de uma ação: vale na hora, e a leitura que já estava no caminho não passa por cima
  feita = ++vez; const l = D.garimpo.itens, n = l.findIndex(x => x.id === i.id); D.garimpo = {...D.garimpo, itens: n < 0 ? [i, ...l] : l.map(x => x.id === i.id ? i : x)}; pintaG(); return i;
}
const naFilaG = f => (filaG = filaG.then(f, f)); // uma gravação por vez, na ordem em que você clicou
async function gravaG(x, campos) {
  const i = itemG(x), c = campos(i || {etiquetas: []}); if (i && !Object.keys(c).length) return i;
  return poeG((await pedir(i ? '/api/garimpo_editar' : '/api/garimpo_salvar', i ? {id: i.id, ...c} : {url: x.url, titulo: x.titulo || '', autor: x.autor || '', ...c})).item);
}
const mudaG = (k, campos) => { const x = alvoG(k); return x ? naFilaG(() => gravaG(x, campos)).catch(falhou) : Promise.resolve(); };
const dizG = (k, t) => document.querySelectorAll('[data-nota-e]').forEach(e => { if (e.dataset.notaE === k) e.textContent = t; });
const sabiaG = n => [n.base, ...n.idas].join('\n');
const lembraG = () => { try { if (notasG.size) sessionStorage.setItem('notas-garimpo', JSON.stringify([...notasG].map(([k, {x, texto, base, idas}]) => [k, {x, texto, base, idas}]))); else sessionStorage.removeItem('notas-garimpo'); } catch { /* sem espaço: a nota segue na tela */ } };
function voltaG() { // F5 com nota por guardar (painel reiniciado, por exemplo): ela volta e é mandada de novo
  let l = []; try { l = JSON.parse(sessionStorage.getItem('notas-garimpo')) || []; } catch { return; }
  for (const [k, n] of l) if (!notasG.has(k)) { notasG.set(k, {...n, estado: 'Guardando…'}); guardaG(k); }
}
function anotaG(k, texto, base) {
  const x = notasG.get(k)?.x || alvoG(k); if (!x) return; const n = notasG.get(k) || {x: {...x}, base, idas: []}; n.texto = texto; n.estado = 'Guardando…'; notasG.set(k, n); lembraG(); dizG(k, n.estado);
  clearTimeout(n.t); n.t = setTimeout(() => guardaG(k), 700);
}
async function guardaG(k) {
  const n = notasG.get(k); if (!n || n.voo) return; clearTimeout(n.t); n.voo = true; const texto = n.texto;
  try { await naFilaG(async () => { const i = itemG(n.x); if (i ? i.nota === texto.trim() : !texto.trim()) return; const antes = sabiaG(n); n.idas = [...n.idas, texto].slice(-4); lembraG(); await gravaG(n.x, () => ({nota: texto, antes})); }); }
  catch (e) { n.voo = false; n.estado = `Ainda não guardei: ${e instanceof TypeError ? 'o painel não respondeu. Vou tentar de novo.' : e.message}${e.status === 403 ? ' A nota volta sozinha.' : ''}`; dizG(k, n.estado); if (e instanceof TypeError) n.t = setTimeout(() => guardaG(k), 5000); return; }
  n.voo = false; n.base = texto; n.idas = []; lembraG(); if (n.texto !== texto) return guardaG(k); // escreveu mais enquanto guardava
  notasG.delete(k); lembraG(); for (const t of tela.querySelectorAll('[data-nota]')) if (t.dataset.nota === k && t.defaultValue !== texto) t.defaultValue = texto; // a próxima mudança parte daqui (gravar à toa levaria o cursor para o começo)
  dizG(k, 'Nota guardada.');
}
const abreFora = url => { const a = Object.assign(document.createElement('a'), {href: url, target: '_blank', rel: 'noopener'}); document.body.append(a); a.click(); a.remove(); };
async function abrirG(url) {
  if (APP && !/^https:\/\/([\w-]+\.)*(youtube|facebook)\.com\//.test(url) && /^https:\/\/([\w-]+\.)*(instagram|tiktok)\.com\//.test(url)) { abreFora(url); return; }
  G.guia = false; G.janela = 'abrindo'; scrollTo(0, 0); pintaG();
  if (APP) { try { mandaG({g: 'abrir', url: (await pedir('/api/garimpo_destino', {url})).url}); encaixeG(true); } catch (e) { G.janela = redeG ? 'aberta' : 'fechada'; pintaG(); falhou(e); } return; }
  try { await pedir('/api/garimpo_abrir', {url}); } catch (e) { falhou(e); } ouvirG();
}
// ---- o que a extensão conta ----
let ouvindo = false;
const recebeG = r => { for (const c of ['atual', 'janela', 'extensao', 'extensao_viva']) G[c] = r[c]; if (APP) { G.janela = redeG ? 'aberta' : 'fechada'; G.extensao = G.extensao_viva = true; } else pagG = G.janela === 'fechada' ? '' : r.rede || ''; };
// ---- no programa do painel, o site fica dentro da própria janela (programa/Painel.cs) ----
const APP = window.chrome?.webview, mandaG = m => APP.postMessage(m); let redeG = '', pagG = '', fichaG = {s: '', t: 0};
APP?.addEventListener('message', async e => {
  const m = e.data; if (m.g === 'erro') { falhou(new Error('A página não abriu aqui dentro. Tente de novo.')); return; } if (m.g !== 'estado') return;
  const pag = m.pagina || m.rede || ''; if (m.rede !== redeG || pag !== pagG) { redeG = m.rede; pagG = pag; // pagG: o site que está mesmo à vista, porque um pin pode levar ao YouTube
    G.janela = redeG ? 'aberta' : 'fechada'; pintaG(); } G.volta = m.volta; const v = $('[data-g=navegar][data-x=voltar]'); if (v) v.disabled = !m.volta;
  if (!m.ficha || !m.vista) return; const s = JSON.stringify(m.ficha), t = Date.now(); if (s === fichaG.s && t - fichaG.t < 6000) return; fichaG = {s, t};
  try { await pedir('/api/garimpo_sinal', m.ficha); ouvirG(); } catch { fichaG.t = 0; }
});
async function ouvirG() {
  if (!D || document.hidden || qual() !== 'garimpo' || ouvindo) return; ouvindo = true;
  try {
    let r = await pedir('/api/garimpo'); if (r.marca !== G.marca) { const n = feita; r = await pedir('/api/garimpo?itens=1'); if (n === feita) { D.garimpo = r.garimpo; G.marca = r.marca; } } // só busca a lista quando ela mudou; se você gravou algo no meio, esta já é velha e a próxima volta relê
    recebeG(r); pintaG(); const p = r.pedido_trello, k = p ? `${p.id}/${p.n}` : '';
    if (!k) G.pedido = ''; else if (k !== G.pedido && !caixa.open && qual() === 'garimpo') { G.pedido = k; const i = D.garimpo.itens.find(i => i.id === p.id); if (i) trelloG(chaveG(i)); }
  } catch { /* o aviso de painel desligado vem da leitura geral */ } finally { ouvindo = false; }
}
setInterval(ouvirG, 1500);
// ---- onde a janela do vídeo fica ----
let desvioG = null, foiG = {ve: false, s: '', t: 0}, vooG = false;
const molduraG = () => `${outerWidth},${outerHeight},${innerWidth},${innerHeight},${devicePixelRatio}`;
function escalaG() { // devicePixelRatio junta a escala do Windows com o zoom da página: aqui eles se separam
  let r = {z: 1, s: devicePixelRatio, d: 1e9};
  for (const s of [1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 3, 3.5]) { const z = devicePixelRatio / s, d = outerWidth - innerWidth * z; if (z > .24 && z < 5.1 && d > -3 && d < r.d) r = {z, s, d}; }
  return r;
}
document.addEventListener('pointermove', e => { // o mouse diz exatamente onde a página começa dentro da janela
  if (!e.isTrusted || !$('#g-area')) return; const {z} = escalaG(); desvioG = {m: molduraG(), x: e.screenX - e.clientX * z - screenX, y: e.screenY - e.clientY * z - screenY};
}, {passive: true});
function medidaG() {
  const {z, s} = escalaG(), r = $('#g-area').getBoundingClientRect(), p = devicePixelRatio, b = Math.max(0, (outerWidth - innerWidth * z) / 2), o = {x: b, y: Math.max(0, outerHeight - innerHeight * z - b)};
  const d = desvioG?.m === molduraG() && Math.abs(desvioG.x - o.x) < 60 && Math.abs(desvioG.y - o.y) < 60 ? desvioG : o;
  return {x: Math.round((screenX + d.x) * s + r.left * p), y: Math.round((screenY + d.y) * s + r.top * p), largura: Math.round(r.width * p), altura: Math.round(r.height * p)};
}
function podeVerG() { // caixa, gaveta ou aviso por cima, área cortada pela rolagem ou painel estreito: a janela some para não cobrir nada
  const a = $('#g-area'); if (!a || qual() !== 'garimpo' || document.hidden || innerWidth < 1000 || G.guia || caixa.open || gaveta.matches(':popover-open')) return false;
  const r = a.getBoundingClientRect(); if (r.top < 0 || r.left < 0 || r.bottom > innerHeight + 1 || r.right > innerWidth + 1) return false;
  return ![...document.querySelectorAll('.rec, #caido')].some(e => { const q = e.getBoundingClientRect(); return q.left < r.right && q.right > r.left && q.top < r.bottom && q.bottom > r.top; });
}
async function encaixeG(forca) {
  if (APP) {
    if (!D) return; const ve = podeVerG(), r = ve && $('#g-area').getBoundingClientRect(), p = devicePixelRatio; G.cabe = true;
    const m = {g: 'onde', x: 0, y: 0, l: 0, a: 0, canto: 0, ve}; if (ve) Object.assign(m, {x: Math.round(r.left * p), y: Math.round(r.top * p), l: Math.round(r.width * p), a: Math.round(r.height * p), canto: Math.round(12 * p)});
    const s = JSON.stringify(m); if (s !== foiG.s || forca === true) { foiG.s = s; mandaG(m); } return;
  }
  if (!D || vooG) return; const ve = podeVerG();
  if (ve ? !['aberta', 'abrindo'].includes(G.janela) : !foiG.ve && G.janela !== 'abrindo') return;
  const c = {...(ve ? medidaG() : {x: 0, y: 0, largura: 0, altura: 0}), visivel: ve}, s = JSON.stringify(c), t = Date.now(); if (s === foiG.s && t - foiG.t < 3000) return;
  vooG = true;
  try { const r = await pedir('/api/garimpo_encaixar', c), mudou = r.janela !== G.janela || ve && r.cabe !== G.cabe; foiG = {ve, s, t}; G.janela = r.janela; if (ve) G.cabe = r.cabe; if (mudou) pintaG(); }
  catch { foiG = {ve: foiG.ve, s, t: t - 2000}; } finally { vooG = false; }
}
setInterval(encaixeG, 200); // no máximo 5 por segundo, e só manda se mudou; parada, um sinal a cada 3 s
document.addEventListener('visibilitychange', encaixeG); if (APP) for (const t of ['resize', 'scroll', 'hashchange', 'click']) addEventListener(t, () => requestAnimationFrame(encaixeG), {passive: true, capture: true});
addEventListener('pagehide', () => {
  if (foiG.ve) { foiG.ve = false; pedir('/api/garimpo_encaixar', {visivel: false}, {keepalive: true}).catch(() => {}); }
  for (const n of notasG.values()) { const i = itemG(n.x); if (i || n.texto.trim()) pedir(i ? '/api/garimpo_editar' : '/api/garimpo_salvar', {...(i ? {id: i.id} : {url: n.x.url, titulo: n.x.titulo || '', autor: n.x.autor || ''}), nota: n.texto, antes: sabiaG(n)}, {keepalive: true}).catch(() => {}); }
});
// ---- cartão do Trello ----
async function trelloG(k) {
  if (caixa.open) return; const i = await mudaG(k, () => ({})); if (!i) return; // o cartão nasce de um item guardado
  if (i.trello_cartao) { if (i.trello_url) abreFora(i.trello_url); else recado('Este vídeo já tem cartão no Trello.'); return; }
  const fim = '<button class="bt leve" value="nao" formnovalidate>Fechar</button>', diz = (t, ir) => { caixa.innerHTML = `<form method="dialog"><h2>Levar para o Trello</h2><p>${h(t)}</p><div class="bts">${ir ? '<button type="button" class="bt forte" data-ir="conexoes" data-abre-guia="trello">Ir para Conexões</button>' : ''}${fim}</div></form>`; };
  diz(D.trello.ligado ? 'Perguntando ao Trello…' : 'O Trello ainda não está conectado.', !D.trello.ligado); caixa.dataset.c = k; caixa.showModal(); if (!D.trello.ligado) return;
  const aqui = () => caixa.open && caixa.dataset.c === k;
  if (D.trello.escreve !== true) { try { const p = (await pedir('/api/trello_escrita', {})).pode; D.trello = {...D.trello, escreve: p}; } catch (e) { if (aqui()) diz(e instanceof TypeError ? 'O painel não respondeu.' : e.message, !(e instanceof TypeError)); return; } }
  if (!aqui()) return;
  if (!D.trello.escreve) return diz('O token do Trello só deixa ler. Para criar cartões, gere em Conexões um token com permissão de escrita.', true);
  if (!D.trello.quadros.length) return diz('Ainda não li nenhum quadro do Trello. Tente de novo em um minuto.');
  const u = D.trello.ultima, onde = u && D.trello.quadros.some(q => q.id === u.quadro) ? u.quadro : D.trello.quadros[0].id, nota = notasG.get(k)?.texto ?? i.nota;
  caixa.innerHTML = `<form method="dialog"><h2>Levar para o Trello</h2><label class="cp">Quadro<select name="quadro">${D.trello.quadros.map(q => `<option value="${h(q.id)}" ${q.id === onde ? 'selected' : ''}>${h(q.nome)}</option>`).join('')}</select></label><label class="cp">Lista<select name="lista" required></select></label>
  <label class="cp">Nome do cartão<input type="text" name="nome" maxlength="500" required value="${h(i.titulo || i.url)}"></label><label class="cp">Descrição<textarea name="descricao" rows="5">\n${h(nota)}</textarea></label><p class="sub peq">O link do vídeo entra no fim da descrição.</p><div class="bts"><button class="bt forte" value="ok">Criar cartão</button>${fim}</div></form>`;
  const f = $('form', caixa), li = f.elements.lista, ok = $('.bt.forte', f);
  const listas = async () => { const id = f.elements.quadro.value, q = D.trello.quadros.find(q => q.id === id); li.innerHTML = '<option value="">Lendo as listas…</option>'; ok.disabled = true;
    try { const d = quadros.get(id)?.selo === q.selo ? quadros.get(id) : await pedir('/api/trello/quadro/' + id); if (!f.isConnected || f.elements.quadro.value !== id) return;
      li.innerHTML = d.listas.map(l => `<option value="${h(l.id)}" ${l.id === u?.lista ? 'selected' : ''}>${h(l.nome)}</option>`).join('') || '<option value="">Este quadro não tem lista aberta</option>'; ok.disabled = !d.listas.length; }
    catch (e) { if (f.isConnected) li.innerHTML = `<option value="">${h(e instanceof TypeError ? 'O painel não respondeu' : e.message)}</option>`; } };
  f.elements.quadro.onchange = listas; listas();
  f.onsubmit = async e => {
    if (e.submitter?.value !== 'ok') return; e.preventDefault(); if (ok.disabled) return; ok.disabled = true; ok.textContent = 'Criando…';
    try { const r = await pedir('/api/trello_cartao', {id: i.id, lista: li.value, nome: f.elements.nome.value, descricao: f.elements.descricao.value}); D.trello = {...D.trello, ultima: {quadro: f.elements.quadro.value, lista: li.value}}; poeG({...(itemG(i) || i), trello_cartao: r.cartao, trello_url: r.url}); if (f.isConnected) caixa.close(); recado(r.recado, ...(r.url ? ['Abrir', () => abreFora(r.url)] : [])); }
    catch (x) { falhou(x); ok.disabled = false; ok.textContent = 'Criar cartão'; }
  };
}
// ---- cliques ----
const surge = (el, e, de) => { if (el && e.detail && anima()) gsap.from(el, {opacity: 0, ...de, duration: .22, ease: 'power2.out', clearProps: 'opacity,transform,transformOrigin'}); }; // e.detail 0 é teclado: sem movimento
const semFiltroG = () => { filtroG = {texto: '', rede: '', etiqueta: '', so: ''}; const b = $('#g-busca'); if (b) b.value = ''; };
const FAZ_G = {
  navegar: d => APP ? mandaG({g: d.x}) : pedir('/api/garimpo_navegar', {o_que: d.x}).catch(falhou),
  buscar: d => abrirG(buscaG[d.x] + encodeURIComponent(d.e).replace(/[!'()*]/g, ' ').replace(/ /g, '%20')), abrir: d => abrirG(d.x), mais: () => { quantosG += 40; pintaG(); }, banco: () => $('#g-banco').scrollIntoView(),
  guia: () => { G.guia = !G.guia; scrollTo(0, 0); pintaG(); },
  extensao: () => pedir('/api/garimpo_extensao', {}).then(r => recado(r.recado), falhou),
  copiar: d => { const x = alvoG(d.x); if (x) navigator.clipboard.writeText(x.url).then(() => recado('Link copiado.'), () => recado('O navegador não deixou copiar.', 'Fechar')); },
  salvar: d => mudaG(d.x, () => ({})).then(i => i && recado('Salvo no garimpo.')),
  favorito: d => mudaG(d.x, i => ({favorito: !i.favorito})), partida: d => mudaG(d.x, i => ({partida: !i.partida})), replicar: d => mudaG(d.x, i => ({replicar: !i.replicar})),
  etq: d => mudaG(d.x, i => ({etiquetas: i.etiquetas.includes(d.e) ? i.etiquetas.filter(e => e !== d.e) : [...i.etiquetas, d.e]})),
  trello: d => trelloG(d.x),
  anotar: (d, e) => { G.anotando = d.x; pintaG(); surge($('#g-atual .g-nota'), e, {scaleY: .5, transformOrigin: 'top'}); $('#g-nota-atual')?.focus(); },
  ficha: (d, e) => { G.aberto = G.aberto === d.x ? '' : d.x; pintaG(); surge($('.g-ficha'), e, {y: -10}); $('.g-c.aberta')?.scrollIntoView({block: 'nearest'}); },
  filtro: d => { filtroG[d.x] = filtroG[d.x] === d.e ? '' : d.e; quantosG = 40; pintaG(); },
  medir: async d => { const i = alvoG(d.x); if (!i) return; try { await pedir('/api/garimpo_medir', {id: i.id}); poeG({...itemG(i), medido: null}); recado('Vou medir de novo por trás. Se o site não deixar ler, fica como não medido.'); } catch (x) { falhou(x); } },
  apagar: async d => {
    const i = alvoG(d.x); if (!i) return; if (notasG.has(d.x)) await guardaG(d.x); // desfazer traz também o que acabou de ser escrito
    const tira = volta => naFilaG(async () => { await pedir('/api/garimpo_apagar', {id: i.id, ...(volta ? {desfazer: true} : {})}); G.marca = 0; if (!volta) { feita = ++vez; D.garimpo = {...D.garimpo, itens: D.garimpo.itens.filter(x => x.id !== i.id)}; pintaG(); } });
    try { await tira(); recado(`Apagado: ${i.titulo || i.url}`, 'Desfazer', () => tira(true).then(() => { recado('Voltou para o banco.'); if (qual() === 'garimpo') ouvirG(); else ler(true); }, falhou)); } catch (x) { falhou(x); }
  },
};
document.addEventListener('click', e => { const b = e.target.closest('[data-g]'); if (b) FAZ_G[b.dataset.g]?.(b.dataset, e); });
tela.addEventListener('submit', async e => {
  const f = e.target;
  if (f.dataset.getq) { const v = f.elements.e.value.trim().replace(/^#+/, '').toLowerCase(), k = f.dataset.getq; if (!v) return; etqsG.delete(k); f.elements.e.value = ''; f.elements.e.blur(); if (await mudaG(k, i => ({etiquetas: [...new Set([...i.etiquetas, v])]}))) [...tela.querySelectorAll('[data-getq]')].find(x => x.dataset.getq === k)?.elements.e.focus({preventScroll: true}); }
  else if (f.id === 'g-link') { const url = f.elements.url.value.trim(); if (!url) return; try { const i = await naFilaG(async () => poeG((await pedir('/api/garimpo_salvar', {url})).item)); f.elements.url.value = ''; semFiltroG(); G.aberto = chaveG(i); pintaG(); $('.g-c.aberta')?.scrollIntoView({block: 'nearest'}); recado('Salvo no garimpo.'); } catch (x) { falhou(x); } }
});
tela.addEventListener('input', e => {
  if (e.target.id === 'g-busca') { filtroG.texto = e.target.value; quantosG = 40; pintaG(); }
  const q = e.target.form?.dataset.getq; if (q) etqsG.set(q, e.target.value);
  const k = e.target.dataset.nota; if (!k) return; anotaG(k, e.target.value, e.target.defaultValue);
  for (const t of tela.querySelectorAll('[data-nota]')) if (t !== e.target && t.dataset.nota === k) t.value = e.target.value; // o mesmo vídeo pode estar aberto na coluna e no banco
});
tela.addEventListener('focusout', e => { const k = e.target.dataset?.nota; if (k) guardaG(k); setTimeout(() => { if (velhoG && !escrevendoG()) { velhoG = false; pintaG(); } }, 300); });
addEventListener('blur', () => { for (const k of notasG.keys()) guardaG(k); }); // clicou no vídeo: guarda já, e a coluna volta a acompanhar o site

// ---------- sino ----------
const gaveta = $('#gaveta'), AVISO = {postado: ['No ar', ''], viral: ['Virais', 'az'], erro: ['Erros', 'nao']}, podeNotificar = () => window.Notification ? Notification.permission : 'denied';
let tipoA = '', novosA = new Set(), conhecidos = null; // novosA = os que eram novos ao abrir a gaveta
function gavetaA() {
  const l = D.avisos.filter(a => !tipoA || a.tipo === tipoA), no = a => D.garimpo.itens.some(i => i.replicar && (i.codigo === a.alvo.split('/')[1] || i.url === a.link)), p = podeNotificar();
  const acao = a => a.tipo === 'erro' ? (a.alvo.startsWith('canal/') ? '<button class="bt" data-ir="conexoes">Entrar de novo</button>' : '<button class="bt" data-ir="publicar">Ver em Publicar</button>')
    : `${a.tipo === 'viral' ? no(a) ? '<button class="bt leve" data-ir="garimpo">Já está no Garimpo</button>' : a.link ? `<button class="bt forte" data-a="replicar" data-id="${a.id}">Replicar esqueleto</button>` : '' : ''}${a.link ? linkado(a.link, 'Abrir vídeo', a.canal) : ''}`;
  gaveta.innerHTML = `<header><h2>Avisos</h2><button class="tq-b" popovertarget="gaveta" popovertargetaction="hide" aria-label="Fechar avisos">${ti('fecha')}</button></header>
  <div class="g-etqs" role="group" aria-label="Tipo de aviso">${[['', 'Tudo'], ...Object.entries(AVISO).map(([k, v]) => [k, v[0]])].map(([k, t]) => `<button data-a="tipo" data-id="${k}" ${ligaG(tipoA === k)}>${t}</button>`).join('')}</div>
  ${l.length ? `<ul>${l.map(a => `<li class="${novosA.has(a.id) ? 'novo' : ''}"><i class="ponto ${AVISO[a.tipo]?.[1] || ''}"></i><div><p>${h(a.texto)}</p><p class="sub peq">${quando(a.em)}${a.views != null ? `, ${num(a.views)} views agora` : ''}${novosA.has(a.id) ? ', novo' : ''}</p><div class="bts">${acao(a)}</div></div></li>`).join('')}</ul>` : '<p class="vazio">Nenhum aviso aqui.</p>'}
  <footer>${p === 'default' ? '<button class="bt" data-a="permitir">Avisar também no Windows</button>' : `<p class="sub peq">${p === 'granted' ? 'Avisos do Windows ligados. O painel precisa estar aberto.' : 'Avisos do Windows desligados neste navegador.'}</p>`}</footer>`;
}
const abreGaveta = () => { if (!gaveta.matches(':popover-open')) gaveta.showPopover(); };
gaveta.addEventListener('beforetoggle', e => {
  if (e.newState !== 'open' || !D) return; const ids = D.avisos.filter(a => !a.visto).map(a => a.id); novosA = new Set(ids); gavetaA(); if (!ids.length) return;
  D.avisos = D.avisos.map(a => a.visto ? a : {...a, visto: agora()}); sinoA(); feita = ++vez; pedir('/api/avisos_vistos', {ids}).catch(falhou);
});
gaveta.addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return; const d = b.dataset; if (d.ir) gaveta.hidePopover();
  if (d.a === 'tipo') { tipoA = d.id; gavetaA(); $(`[data-a=tipo][data-id="${tipoA}"]`, gaveta)?.focus(); }
  else if (d.a === 'permitir') { await Notification.requestPermission(); gavetaA(); }
  else if (d.a === 'replicar') { b.disabled = true; try { const r = await pedir('/api/replicar', {aviso: +d.id}); D.garimpo = (await pedir('/api/garimpo?itens=1')).garimpo; gavetaA(); recado(r.recado, 'Ver', () => { const i = D.garimpo.itens.find(i => i.id === r.id); semFiltroG(); G.aberto = chaveG(i); if (gaveta.matches(':popover-open')) gaveta.hidePopover(); if (qual() === 'garimpo') pintaG(); else { clicou = true; location.hash = 'garimpo'; } setTimeout(() => $('.g-c.aberta')?.scrollIntoView({block: 'center'}), 60); }); } catch (x) { falhou(x); b.disabled = false; } }
});
function sinoA() { const b = $('#menu .sino'), n = D.avisos.filter(a => !a.visto).length; if (!b) return; b.setAttribute('aria-label', n ? `Avisos, ${pl(n, 'novo', 'novos')}` : 'Avisos'); const c = $('b', b); c.hidden = !n; c.textContent = n > 99 ? '99+' : n; }
function tocarSino(l) { // aviso que já estava na primeira leitura só conta no sino; o que chega depois também aparece
  const n = conhecidos ? l.filter(a => !a.visto && !conhecidos.has(a.id)) : []; conhecidos ||= new Set(); l.forEach(a => conhecidos.add(a.id)); if (!n.length) return;
  const t = n.length > 2 ? `${n.length} avisos novos` : n.map(a => a.texto).join('\n');
  if (document.hidden || !document.hasFocus()) { if (podeNotificar() === 'granted') try { const x = new Notification('Painel da operação', {body: t.slice(0, 300), tag: 'painel-' + n[0].id}); x.onclick = () => { focus(); abreGaveta(); x.close(); }; } catch { /* o sino já conta */ } }
  if (!document.hidden) recado(t, 'Ver', abreGaveta);
}
// Painel minimizado: a tela para de ler tudo, mas o sino continua, de minuto em minuto, se você deixou avisar no Windows.
setInterval(async () => { if (!D || !document.hidden || podeNotificar() !== 'granted') return; try { const l = (await pedir('/api/avisos')).avisos; D.avisos = l; tocarSino(l); sinoA(); } catch { /* na volta a leitura geral avisa */ } }, 60000);

// ---------- caixa de montar/editar ----------
function abrirPost({canal: c, titulo = '', descricao = '', comentario = '', quando: q, capa = '', ia = true}, enviar, novo) {
  const yt = canal(c).rede === 'youtube';
  caixa.innerHTML = `<form method="dialog"><h2>${novo ? 'Montar' : 'Editar'} postagem em ${h(canal(c).nome)}</h2>
  ${yt ? `<label class="cp">Título<input type="text" name="titulo" maxlength="100" required value="${h(titulo)}"></label>` : ''}
  <label class="cp">${yt ? 'Descrição' : 'Legenda'}<textarea name="descricao" rows="5" ${yt ? '' : `required placeholder="Texto que o público vai ler, em ${canal(c).lingua === 'ES' ? 'espanhol' : 'português'}"`}>${h(descricao)}</textarea></label>
  <label class="cp">1º comentário (opcional)<input type="text" name="comentario" value="${h(comentario)}"></label>
  ${novo && !yt && !capa ? `<label class="cp">Segundo do vídeo que vira a capa<input type="number" name="quadro" min="0" max="90" step="0.1" value="1"></label>` : ''}
  <label class="cp">${!novo ? 'Trocar a thumb (caminho do .jpg ou .png, opcional)' : yt || capa ? 'Capa (caminho do .jpg ou .png)' : 'Ou caminho de uma imagem (opcional)'}<input type="text" name="capa" ${novo && yt ? 'required' : ''} value="${novo ? h(capa) : ''}"></label>
  <label class="cp">Horário<input type="datetime-local" name="quando" required value="${paraCampo(q)}" ${!novo && !q ? 'disabled' : ''}></label>${novo && !q ? '<p class="sub peq">Este canal não tem horário fixo ou está cheio. Escolha um.</p>' : ''}
  <label><input type="checkbox" name="ja" ${!novo && !q ? 'checked' : ''}> Publicar assim que eu liberar, sem horário</label>
  <label><input type="checkbox" name="ia" ${ia ? 'checked' : ''}> Marcar como conteúdo feito com IA</label>
  <div class="bts"><button class="bt forte" value="ok">Salvar</button><button class="bt leve" value="nao" formnovalidate>Fechar</button></div></form>`;
  caixa.showModal(); $('[name=ja]', caixa).onchange = e => { $('[name=quando]', caixa).disabled = e.target.checked; };
  $('form', caixa).onsubmit = async e => {
    if (e.submitter?.value !== 'ok') return; e.preventDefault();
    const f = new FormData(e.target), corpo = {titulo: f.get('titulo') || '', descricao: f.get('descricao'), comentario: f.get('comentario'), ia: f.has('ia'), quando: f.has('ja') ? null : new Date(f.get('quando')) / 1e3};
    corpo.capa = f.get('capa').trim().replace(/^"|"$/g, '') || (f.get('quadro') ? 'quadro:' + f.get('quadro') : '');
    if (await enviar(corpo)) caixa.close();
  };
}

// Liberar várias: você vê a lista inteira antes, e cada uma passa pelas mesmas travas de sempre.
function liberarVarias(so) {
  const l = porEstado('aguardando').filter(p => podeLiberar(p) && (!so || p.canal === so)).sort((a, b) => (a.quando || 0) - (b.quando || 0)), ja = l.filter(p => !p.quando), item = p => `<li><label><input type="checkbox" name="id" value="${p.id}" checked><span class="txt"><b>${h(nomePost(p))}</b><span class="sub peq">${h(canal(p.canal).nome)}, ${quando(p.quando)}</span></span></label></li>`;
  caixa.innerHTML = `<form method="dialog"><h2>Liberar várias</h2><p class="sub">Confira título, canal e horário. Desmarque o que não deve sair.</p>${ja.length ? `<p class="av">${pl(ja.length, 'postagem sai', 'postagens saem')} na hora, sem horário marcado.</p><ul class="lista varias">${ja.map(item).join('')}</ul>` : ''}
  <ul class="lista varias">${l.filter(p => p.quando).map(item).join('')}</ul><div class="bts"><button class="bt forte" value="ok"></button><button class="bt leve" value="nao">Fechar</button></div></form>`;
  const f = $('form', caixa), b = $('.bt.forte', f), ids = () => new FormData(f).getAll('id').map(Number), conta = () => { const n = ids().length; b.textContent = `Liberar ${pl(n, 'postagem', 'postagens')}`; b.disabled = !n; };
  f.onchange = conta; conta(); caixa.showModal();
  f.onsubmit = async e => {
    if (e.submitter?.value !== 'ok') return; e.preventDefault(); if (mudo) return; mudo = true; const todos = ids(); let feitas = 0, erros = 0;
    f.querySelectorAll('input,button').forEach(x => { x.disabled = true; });
    try { for (let i = 0; i < todos.length; i += 5) { b.textContent = `Liberando ${Math.min(i + 5, todos.length)} de ${todos.length}`; const r = await pedir('/api/lote', {acao: 'liberar', ids: todos.slice(i, i + 5)}); feitas += r.certas.length; erros += r.erros.length; r.certas.forEach(n => recusas.delete(n)); r.erros.forEach(x => recusas.set(x.id, x.erro)); } }
    catch (x) { falhou(x); } finally { mudo = false; }
    caixa.close(); if (feitas) recado(`${pl(feitas, 'liberada', 'liberadas')}. ${feitas === 1 ? 'Vai' : 'Vão'} sair pela API.`); if (erros) recado(`${pl(erros, 'não pôde ser liberada', 'não puderam ser liberadas')}. O motivo está em cada uma.`, 'Fechar'); ler(true);
  };
}
async function montarTodos(so, b) {
  if (mudo) return; mudo = true; b.disabled = true; const l = semPostagem().filter(v => ligado(v.canal) && (!so || v.canal === so)); let feitas = 0, erros = 0; l.forEach(v => recusas.delete(v.chave));
  try { for (let i = 0; i < l.length; i += 4) { b.textContent = `Montando ${Math.min(i + 4, l.length)} de ${l.length}`; const p = l.slice(i, i + 4), r = await pedir('/api/montar', {chaves: p.map(v => v.chave)}); feitas += r.certas.length; erros += r.erros.length; r.erros.forEach(x => { const v = p.find(v => v.nome === x.nome); if (v) recusas.set(v.chave, `Não montei: ${x.erro}.`.replace(/\.\.$/, '.')); }); } }
  catch (x) { falhou(x); } finally { mudo = false; }
  if (feitas) recado(`${pl(feitas, 'montada', 'montadas')}. Confira e libere.`); if (erros) recado(`${pl(erros, 'ficou de fora', 'ficaram de fora')}. O motivo está em cada linha.`, 'Fechar'); ler(true);
}
function jaSaiu(p) {
  caixa.innerHTML = `<form method="dialog"><h2>Já saiu</h2><p>${h(nomePost(p))}, em ${h(canal(p.canal).nome)}.</p><label class="cp">Link do vídeo no canal<input type="text" name="link" placeholder="Cole o endereço do vídeo" ${ligado(p.canal) ? '' : 'disabled'}></label>
  <p class="sub peq">${ligado(p.canal) ? 'Com o link, eu confiro se é deste canal e ainda ponho a capa e o 1º comentário. Sem ele, isso fica por sua conta.' : 'O canal não está conectado, então a capa e o 1º comentário ficam por sua conta.'}</p><div class="bts"><button class="bt forte" value="ok">Confirmar que saiu</button><button class="bt leve" value="nao">Fechar</button></div></form>`;
  caixa.showModal();
  $('form', caixa).onsubmit = async e => { if (e.submitter?.value !== 'ok') return; e.preventDefault(); if (await fazer('/api/resolver', {id: p.id, saiu: true, link: new FormData(e.target).get('link') || ''}, 'Anotado: já saiu.')) caixa.close(); };
}

// ---------- ações ----------
let trocouEm = 0, travado = false, veloz = +localStorage.getItem('veloz') || 1, buscaV = '', clicou = false, fichaVelha = false;
const escreveu = () => voz || rasc.motivos.size || rasc.notas.length || rasc.analise.trim() || rasc.nota.trim();
const digitando = () => { const f = document.activeElement; return !!f?.closest?.('.ficha') && (f.tagName === 'TEXTAREA' || f.tagName === 'INPUT' && f.type === 'text'); };
function trocar(k) { if (k !== atual) { trocouEm = Date.now(); maisP = false; } atual = k; rasc = {motivos: new Set(), notas: [], analise: '', nota: ''}; }
function tocar() { const p = $('#player'); $('.it[aria-current]')?.scrollIntoView({block: 'nearest', inline: 'nearest'}); if (innerWidth <= 520) $('.quadro')?.scrollIntoView({block: 'start'}); p?.play().catch(() => {}); } // o navegador pode recusar: fica parado
async function decidir(acao) {
  const v = porChave.get(atual); if (mudo) return; if (falando()) return;
  if (!v || !tocando) { atualizarAprovar(); return; }
  if (rasc.nota.trim()) { rasc.notas.push({t: Math.floor($('#player')?.currentTime || 0), texto: rasc.nota.trim()}); rasc.nota = ''; } // escreveu e não clicou em adicionar: vai junto
  if (acao !== 'aprovado' && !rasc.motivos.size && !rasc.notas.length && !rasc.analise.trim()) { recado('Marque um motivo ou escreva o que mudar. É isso que o agente vai corrigir.'); const an = $('#analise'); an?.scrollIntoView({block: 'center'}); an?.focus({preventScroll: true}); return; }
  const fila = filaDe(v.grupo), i = fila.findIndex(x => x.chave === atual), prox = i < 0 ? v : fila[i + 1] || fila[i ? 0 : 1]; // revendo um já decidido: fica nele
  mudo = true;
  try {
    const r = await pedir('/api/decidir', {chave: tocando.chave, acao, selo: tocando.selo, motivos: [...rasc.motivos], notas: rasc.notas, analise: rasc.analise});
    D.decisoes_videos[v.arquivo] = {id: r.id, acao}; feita = ++vez; D.v = ''; // leitura que já estava no caminho não vale mais, e a próxima vem inteira
    trocar(prox?.chave); desenhar(); if (prox && prox !== v) tocar();
    recado(`${acao[0].toUpperCase() + acao.slice(1)}: ${rotulo(v)}`, 'Desfazer', () => fazer('/api/desfazer', {id: r.id}, 'Decisão desfeita.'));
    ler(true);
  } catch (e) { falhou(e); await ler(true); } finally { mudo = false; }
}
// Na janela do programa, link de fora abre no Chrome do dono, onde as contas dele já estão.
if (location.search === '?app') document.addEventListener('click', e => {
  const a = e.target.closest('a[target="_blank"]'); if (!a || !a.href.startsWith('https://')) return;
  e.preventDefault(); pedir('/api/link', {url: a.href, canal: a.dataset.c || ''}).catch(falhou);
});
document.addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return; const d = b.dataset;
  if (d.voz) { voz ? pararVoz() : gravar(d.voz); return; }
  if ((d.video || d.grupo || d.assistir) && falando()) return;
  if (d.ir) { if (caixa.open) caixa.close(); if (d.ir === location.hash.slice(1)) desenhar(); else { clicou = true; location.hash = d.ir; } }
  else if (d.grupo) { grupo = d.grupo; trocar(filaDe(grupo)[0]?.chave); desenhar(); }
  else if (d.cartao) abrirCartao(d.cartao);
  else if (d.fechar) caixa.close();
  else if (d.tudo) { abertos.add(d.tudo); desenhar(); }
  else if ('proximos' in d) { tudoP.add(d.proximos); desenhar(); }
  else if (d.video) { trocar(d.video); desenhar(); }
  else if (d.assistir) { trocar(d.assistir); clicou = true; location.hash = 'aprovar'; }
  else if (d.pilha) { abertos.add(d.pilha); trocarPilha(); }
  else if (d.veloz) acelerar();
  else if (d.janela) fazer('/api/janela', {canal: d.janela}).then(r => r?.recado && recado(r.recado));
  else if ('rede' in d) { redeV = d.rede; desenhar(); }
  else if (d.periodo) { periodo = +d.periodo; desenhar(); }
  else if (d.passo) { localStorage.setItem('passo-' + d.passo, d.vai); desenhar(); }
  else if ('varias' in d) liberarVarias(d.varias);
  else if ('montarTodos' in d) montarTodos(d.montarTodos, b);
  else if ('medir' in d) { b.disabled = true; b.textContent = 'Medindo…'; try { recado((await pedir('/api/medir', {canal: d.medir})).recado); } catch (x) { falhou(x); } await ler(true); if (b.isConnected) { b.disabled = false; b.textContent = 'Medir agora'; } }
  else if (d.saiu) jaSaiu(D.postagens.find(x => x.id === +d.saiu));
  else if (d.apagada) fazer('/api/apagada', {id: +d.apagada}, 'Anotado. O vídeo pode ser montado de novo.');
  else if (d.livre) { const p = D.postagens.find(x => x.id === +d.livre), s = await pedir(`/api/horario?canal=${p.canal}`).catch(x => { falhou(x); }); if (!s) return;
    if (s.quando) fazer('/api/editar', {id: p.id, quando: s.quando}, `Novo horário: ${quando(s.quando)}. Agora é só liberar.`); else editarPost(p); }
  else if (d.postar) { if (e.detail) postarJa(d.postar === 'ja' ? null : +d.postar); else recado('Para programar ou postar, clique no botão com o mouse. Tecla não publica.'); }
  else if ('mais' in d) { maisP = !maisP; pintaSai(); }
  else if (d.mudar) mudarPost(porChave.get(d.mudar));
  else if (d.volta) { prev = null; await fazer('/api/postar_cancelar', {id: +d.volta}, 'Desfeito. Nada vai sair.'); }
  else if ('seguinte' in d) { const v = porChave.get(atual), x = v && filaDe(v.grupo).find(x => x.chave !== atual); if (escreveu()) recado('Você marcou ou escreveu algo sobre este vídeo. Decida ou apague antes de trocar.'); else if (x) { trocar(x.chave); desenhar(); tocar(); } else recado('Não tem outro vídeo esperando aqui.'); }
  else if ('programarTodos' in d) programarTodos(d.programarTodos, b);
  else if (d.decidir) decidir(d.decidir);
  else if (d.desfazer) fazer('/api/desfazer', {id: +d.desfazer}, 'Decisão desfeita.');
  else if (d.pular) $('#player').currentTime = +d.pular;
  else if (d.tirar) { rasc.notas.splice(+d.tirar, 1); guardaTempo(); }
  else if (d.liberar) fazer('/api/liberar', {id: +d.liberar}, 'Liberada. Vai sair pela API.');
  else if (d.entrar) fazer('/api/entrar', {conta: d.entrar, canal: d.canal || '', chrome: $(`select[data-chrome="${d.entrar}"]`)?.value || 'janela'}).then(r => r && recado(r.recado));
  else if (d.arquivo) fazer('/api/app_arquivo', {em: +d.arquivo}).then(r => r && (recado(r.recado), desenhar()));
  else if (d.cancelar) fazer('/api/cancelar', {id: +d.cancelar}, 'Cancelada.');
  else if (d.resolver) fazer('/api/resolver', {id: +d.resolver, saiu: false}, 'Anotado: não saiu. Pode liberar de novo.');
  else if (d.editar) editarPost(D.postagens.find(x => x.id === +d.editar));
  else if (d.montar) { const v = porChave.get(d.montar), s = await pedir(`/api/horario?canal=${v.canal}&chave=${v.chave}`).catch(x => (falhou(x), {})); recusas.delete(v.chave);
    abrirPost({canal: v.canal, titulo: v.titulo, descricao: s.descricao || v.descricao || '', comentario: s.comentario || v.comentario, capa: v.capa_arquivo, quando: s.quando}, c => fazer('/api/criar', {canal: v.canal, arquivo: v.arquivo, ...c}, 'Montada. Agora é só liberar.'), true); }
});
const editarPost = p => abrirPost(p, c => fazer('/api/editar', {id: p.id, ...c}, 'Salvo. Confira e libere.').then(r => { if (r) prev = null; return r; }));
function acelerar() { veloz = veloz === 1 ? 1.5 : 1; localStorage.setItem('veloz', veloz); const p = $('#player'), b = $('.veloz'); if (p) p.playbackRate = veloz; if (b) b.textContent = num(veloz) + 'x'; }
tela.addEventListener('loadedmetadata', e => { if (e.target.id === 'player') e.target.playbackRate = veloz; }, true);
function trocarPilha() { const m = document.createElement('template'); m.innerHTML = vAprovar(); $('.pilha', tela).replaceWith($('.pilha', m.content)); }
// Troca só a ficha: o vídeo segue tocando.
function guardaTempo() { const m = document.createElement('template'); m.innerHTML = vAprovar(); $('.ficha', tela).replaceWith($('.ficha', m.content)); }
tela.addEventListener('submit', async e => {
  e.preventDefault(); const f = new FormData(e.target);
  if (e.target.id === 'nota' && falando()) return;
  if (e.target.id === 'nota') { const t = f.get('t').trim(); if (t) { rasc.notas.push({t: Math.floor($('#player').currentTime), texto: t}); rasc.nota = ''; guardaTempo(); $('#nota input').focus(); } }
  else if (e.target.dataset.app) { if (await fazer('/api/app', {qual: e.target.dataset.app, id: f.get('id').trim(), segredo: f.get('segredo').trim(), conta: f.get('conta') || ''}, 'Salvo. Agora é só entrar em cada conta.')) desenhar(); }
  else if (e.target.dataset.trello) { const r = await fazer('/api/trello', {chave: f.get('chave').trim(), token: f.get('token').trim()}); if (r) { recado(r.recado); location.hash = 'trello'; } }
  else if (e.target.dataset.token) { const r = await fazer('/api/paginas', {token: f.get('token').trim()}); if (r) { recado(r.recado); desenhar(); } }
});
// A ficha que esperou você terminar de escrever é renovada depois que o campo fica livre.
tela.addEventListener('focusout', () => setTimeout(() => { if (fichaVelha && !digitando() && !rasc.nota && $('.ficha')) { fichaVelha = false; guardaTempo(); } }, 400));
document.addEventListener('pointerdown', () => { travado = false; }, true); tela.addEventListener('play', () => { travado = false; }, true);
tela.addEventListener('input', e => { if (e.target.id === 'analise') rasc.analise = e.target.value;
  if (e.target.closest('#nota')) rasc.nota = e.target.value; if (e.target.id === 'busca-v') { buscaV = e.target.value; trocarPilha(); }
  if (e.target.id === 'busca-t') { filtroT.texto = e.target.value; filtrar(); }
  if (e.target.name === 'escrita') escritaT = e.target.checked;
  if (['chave', 'escrita'].includes(e.target.name)) { const f = e.target.form, a = $('#gerar'), k = f.elements.chave.value.trim(), ok = /^[A-Za-z0-9]{20,}$/.test(k); a.ariaDisabled = String(!ok);
    if (ok) a.href = `https://trello.com/1/authorize?expiration=never&scope=${f.elements.escrita.checked ? 'read,write' : 'read'}&response_type=token&name=Painel&key=${k}`; else a.removeAttribute('href'); } });
tela.addEventListener('change', e => { if (e.target.name === 'etq') { filtroT.etiquetas[e.target.checked ? 'add' : 'delete'](e.target.value); filtrar(); } else if (e.target.name === 'nomes') nomesEtq(e.target.checked);
  if (e.target.closest('#motivos')) rasc.motivos[e.target.checked ? 'add' : 'delete'](e.target.value); });
document.addEventListener('keydown', e => {
  if (qual() !== 'aprovar' || caixa.open || gaveta.matches(':popover-open') || e.ctrlKey || e.altKey || e.metaKey || e.repeat || /^(TEXTAREA|SELECT)$/.test(e.target.tagName) || (e.target.tagName === 'INPUT' && e.target.type !== 'checkbox')) return;
  const k = e.key.toLowerCase(), a = {a: 'aprovado', j: 'ajuste', r: 'reprovado'}[k], p = $('#player');
  if (a && travado) { e.preventDefault(); recado('O vídeo mudou enquanto você escrevia. Clique na tela para as teclas voltarem.'); }
  else if (a && Date.now() - trocouEm < 1000) e.preventDefault(); // tecla repetida não decide o vídeo que acabou de abrir
  else if (a) { e.preventDefault(); if (a === 'aprovado' && (e.target.type === 'checkbox' || rasc.motivos.size || rasc.notas.length || rasc.analise.trim() || rasc.nota.trim())) recado('Você marcou algo para mudar. Para aprovar assim mesmo, clique em Aprovar.'); else decidir(a); }
  else if (k === ' ' && p && !/^(BUTTON|INPUT|VIDEO|SUMMARY|A)$/.test(e.target.tagName)) { e.preventDefault(); p.paused ? p.play() : p.pause(); }
  else if (k === 'v') acelerar();
  else if (k === 'g') { e.preventDefault(); voz ? pararVoz() : gravar('analise'); }
  else if (k === '/') { e.preventDefault(); $('#busca-v')?.focus(); }
  else if (/^arrow(left|right)$/.test(k) && p && e.target.tagName !== 'VIDEO') { e.preventDefault(); p.currentTime = Math.max(0, p.currentTime + (k === 'arrowright' ? 3 : -3)); }
  else if (/^arrow(up|down)$/.test(k) && !mudo && e.target.tagName !== 'VIDEO') {
    e.preventDefault(); const l = [...tela.querySelectorAll('.it')], prox = l[l.findIndex(x => x.ariaCurrent === 'true') + (k === 'arrowdown' ? 1 : -1)]; if (!prox) return;
    if (escreveu()) recado('Você marcou ou escreveu algo sobre este vídeo. Decida ou apague antes de trocar.'); else { trocar(prox.dataset.video); desenhar(); tocar(); }
  }
});

// ---------- ditado ----------
// A fala é cortada nas pausas e cada trecho vira texto enquanto você continua falando. Tudo neste computador.
let voz = null; // {alvo, r: rascunho do vídeo, t: segundo do vídeo, grava, desde, faltam, ouviu}
const vVozDentro = a => { const m = voz?.alvo === a ? voz : null, fala = a === 'analise';
  return !m ? `${ti('mic')}${fala ? '<span>Falar em vez de escrever</span><kbd>G</kbd>' : ''}` : m.grava ? `<i class="nivel" aria-hidden="true"></i>${fala ? '<span>Parar</span>' : ''}<b data-voz-t>${relogio((Date.now() - m.desde) / 1e3)}</b>` : `<i class="roda" aria-hidden="true"></i>${fala ? '<span>Escrevendo (cancelar)</span>' : ''}`; };
const vVoz = a => `<button type="button" class="bt voz ${voz?.alvo === a ? voz.grava ? 'gravando' : 'escrevendo' : ''}" data-voz="${a}" aria-label="${voz?.alvo === a ? voz.grava ? 'Parar a gravação' : 'Escrevendo o que você falou. Clique para cancelar' : a === 'analise' ? 'Falar em vez de escrever' : 'Falar o comentário deste segundo'}" title="${a === 'analise' ? 'Grava sua fala e escreve na análise (tecla G)' : 'Grava sua fala e marca neste segundo do vídeo'}" ${voz && voz.alvo !== a ? 'disabled' : ''}>${vVozDentro(a)}</button>`;
function pintaVoz() { tela.querySelectorAll('[data-voz]').forEach(b => { const f = b === document.activeElement; b.outerHTML = vVoz(b.dataset.voz); if (f) $(`[data-voz="${b.dataset.voz}"]`, tela)?.focus({preventScroll: true}); }); }
function falando() { if (voz) recado(voz.grava ? 'Você ainda está gravando. Clique em Parar primeiro.' : 'Só um instante: ainda estou escrevendo o que você falou.'); return !!voz; }
function escreveVoz(m, texto) {
  const c = m.alvo; m.r[c] = [m.r[c].trimEnd(), texto].filter(Boolean).join(' ');
  if (m.r !== rasc) return; const e = $(c === 'nota' ? '#nota input' : '#analise', tela); if (e) { e.value = m.r[c]; e.scrollTop = e.scrollHeight; }
}
async function mandaVoz(m, blob) {
  const r = await fetch(`/api/voz?chave=${encodeURIComponent(m.chave || '')}`, {method: 'POST', headers: {'Content-Type': 'application/octet-stream', 'X-Painel': $('meta[name=token]').content}, body: blob, signal: m.corta.signal});
  const j = await r.json().catch(() => ({erro: 'O painel respondeu algo que não entendi.'})); if (!r.ok) throw new Error(j.erro); return j.texto;
}
async function gravar(alvo) {
  if (voz || mudo || !tocando) return;
  const m = voz = {alvo, r: rasc, chave: tocando.chave, t: Math.floor($('#player')?.currentTime || 0), grava: true, desde: Date.now(), fila: Promise.resolve(), ouviu: false, perdidos: [], corta: new AbortController()};
  $('#player')?.pause(); pintaVoz(); pedir('/api/voz_aquecer', {}).catch(() => {});
  try { m.som = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1}}); }
  catch (e) { voz = null; pintaVoz(); recado(e.name === 'NotAllowedError' ? 'O microfone está bloqueado. Libere o microfone para o painel e tente de novo.' : e.name === 'NotFoundError' ? 'Não achei microfone neste computador.' : 'Não consegui abrir o microfone. Veja se outro programa está usando ele.', 'Fechar'); return; }
  if (!m.grava) { m.som.getTracks().forEach(t => t.stop()); return; }
  m.desde = Date.now(); m.som.getAudioTracks()[0].onended = () => { if (voz === m) pararVoz(); }; // tirou o fone no meio
  const novo = () => { const g = new MediaRecorder(m.som, {audioBitsPerSecond: 64000}); m.trecho = Date.now(); m.quieto = 0; m.falou = false;
    g.pronto = new Promise(ok => { g.onstop = ok; }); g.ondataavailable = e => { if (e.data.size) { const b = e.data; g.audio = b; } }; g.start(); return g; };
  const fecha = (g, falou) => { g.stop(); if (falou) m.fila = m.fila.then(() => g.pronto).then(() => { if (m.erro) throw m.erro; return g.audio && mandaVoz(m, g.audio); }).then(t => { if (t && !m.desistiu) { m.ouviu = true; escreveVoz(m, t); } }).catch(e => { m.perdidos.push(g.audio); m.erro = e; }); };
  m.ctx = new AudioContext(); const an = m.ctx.createAnalyser(), d = new Float32Array(an.fftSize = 2048); m.ctx.createMediaStreamSource(m.som).connect(an);
  m.g = novo(); m.fecha = fecha; let fundo = .01;
  m.pulso = setInterval(() => {
    an.getFloatTimeDomainData(d); let s = 0; for (const x of d) s += x * x; s = Math.sqrt(s / d.length);
    fundo = s < fundo ? s : fundo + (s - fundo) * .004; const fala = s > Math.max(.006, fundo * 2.5), agoraMs = Date.now(), dura = agoraMs - m.trecho;
    if (fala) { m.falou = true; m.quieto = 0; } else m.quieto ||= agoraMs;
    $('.voz .nivel', tela)?.style.setProperty('--n', Math.min(1, s * 9).toFixed(2)); const t = $('[data-voz-t]', tela); if (t) t.textContent = relogio((agoraMs - m.desde) / 1e3);
    if (dura > 6000 && m.quieto && agoraMs - m.quieto > 550 || dura > 25000) { const velho = m.g; m.g = novo(); fecha(velho, true); } // o novo começa antes de o velho parar: não perde sílaba
    if (agoraMs - m.desde > 6e5) { pararVoz(); recado('Parei em 10 minutos. Clique de novo para continuar.'); }
  }, 80);
}
async function pararVoz() {
  const m = voz; if (!m) return; if (!m.grava) { desisteVoz(m); return; } m.grava = false; m.parou = Date.now();
  if (!m.g) { voz = null; pintaVoz(); return; } // desistiu antes de o microfone abrir
  clearInterval(m.pulso); m.fecha(m.g, true); pintaVoz(); await m.g.pronto; m.som.getTracks().forEach(t => t.stop()); m.ctx.close(); await m.fila; fimVoz(m);
}
// Segundo clique, enquanto escreve: solta a tela na hora. O que já virou texto fica.
function desisteVoz(m) { m.desistiu = true; m.corta.abort(); voz = null; pintaVoz(); recado('Parei de escrever. O que já tinha virado texto ficou.', 'Fechar'); }
function fimVoz(m) {
  if (m.desistiu) return;
  if (voz === m) voz = null; const aqui = m.r === rasc;
  if (m.alvo === 'nota' && m.r.nota.trim() && !m.perdidos.length) { m.r.notas.push({t: m.t, texto: m.r.nota.trim()}); m.r.nota = ''; if (aqui && $('.ficha', tela)) guardaTempo(); }
  pintaVoz();
  if (m.perdidos.length) recado(m.erro.message, 'Tentar de novo', async () => { const l = m.perdidos; if (voz) { falando(); return; } m.perdidos = []; m.erro = null; voz = m; m.parou = Date.now(); pintaVoz(); for (const b of l) try { if (m.erro) throw m.erro; const t = await mandaVoz(m, b); if (t && !m.desistiu) escreveVoz(m, t); } catch (e) { m.erro = e; m.perdidos.push(b); } fimVoz(m); });
  else if (!m.ouviu) recado('Não ouvi nenhuma fala. Fale mais perto do microfone e tente de novo.', 'Fechar');
  else if (!aqui) recado('O vídeo mudou enquanto você falava. Sua fala ficou guardada, mas não entrou neste vídeo.', 'Fechar');
}

// ---------- luz do reel ----------
// O quadro que está tocando vira um borrão de cor atrás do player e vaza pelo vidro ao lado.
function luz() {
  const p = $('#player'), c = $('#luz'); if (!p || !c) return;
  const pinta = de => c.getContext('2d').drawImage(de, 0, 0, c.width, c.height);
  if (p.readyState > 1) pinta(p); else { const i = new Image(); i.onload = () => { if (p.readyState < 2) pinta(i); }; i.src = p.poster; }
}
for (const e of ['loadeddata', 'seeked', 'pause']) tela.addEventListener(e, luz, true);
setInterval(() => { const p = $('#player'); if (p && !p.paused && !document.hidden) luz(); }, 160);
// Passar o mouse numa barra troca a legenda pelo número daquela hora.
const legenda = (b, t) => { const e = b?.closest('.cl, .av-g')?.querySelector('[data-leg]'); if (e) e.textContent = t ?? e.dataset.leg; };
tela.addEventListener('pointerover', e => { const b = e.target.closest('[data-hb]'); if (b) legenda(b, b.dataset.hb); });
tela.addEventListener('pointerout', e => { const b = e.target.closest('.hb'); if (b && !b.contains(e.relatedTarget)) legenda(b); });
// Quadro que ainda não saiu (vídeo novo, computador ocupado): esconde a falha e tenta de novo.
tela.addEventListener('error', e => {
  const i = e.target, n = +(i.dataset?.tentou || 0); if (i.tagName !== 'IMG') return;
  i.classList.add('falhou'); if (n > 4) return;
  setTimeout(() => { if (!i.isConnected) return; i.dataset.tentou = n + 1; const u = new URL(i.src); u.searchParams.set('de_novo', n + 1); i.loading = 'eager'; i.src = u; }, 3000 * (n + 1));
}, true);
tela.addEventListener('load', e => { if (e.target.tagName === 'IMG') e.target.classList.remove('falhou'); }, true);

// ---------- movimento (GSAP) ----------
// Entrada só quando se troca de tela; a releitura de 15 em 15 s nunca anima.
const calmo = matchMedia('(prefers-reduced-motion: reduce)'), anima = () => window.gsap && !calmo.matches && !document.hidden;
let entrada = null, fimEntrada = 0;
// Computador cheio de render: pula quadros em vez de esticar a animação, e a tela nunca fica apagada esperando.
window.gsap?.ticker.lagSmoothing(0);
function entrar() {
  if (!anima()) return;
  const naTela = s => [...tela.querySelectorAll(s)].filter(e => { const r = e.getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0 && r.width; });
  const pecas = naTela('.kpi, main > .av, main > section > .av, .cx, .casa'), reels = naTela('.reel'), limpa = 'transform,opacity,visibility';
  clearTimeout(fimEntrada); fimEntrada = setTimeout(() => entrada?.progress(1), 1900);
  const t = entrada = gsap.timeline({defaults: {ease: 'expo.out'}});
  t.from(naTela('main > .cab > *'), {y: 18, autoAlpha: 0, duration: .55, clearProps: limpa}, 0)
   .from(pecas, {y: 30, autoAlpha: 0, duration: .7, stagger: {amount: .28}, clearProps: limpa}, .05)
   .fromTo(pecas, {'--mx': '-10%'}, {'--mx': '76%', duration: 1.3, ease: 'power3.inOut', stagger: {amount: .28}, clearProps: '--mx'}, .1);
  const quad = naTela('.tl, .tqm'); if (quad.length) t.from(quad, {y: 22, autoAlpha: 0, duration: .5, stagger: {amount: .22}, clearProps: limpa}, 0);
  if (reels.length) t.from(reels, {x: 150, z: -260, rotateY: -48, autoAlpha: 0, duration: .85, stagger: .055, clearProps: limpa}, .22);
  const bts = naTela('.bt:not(.leve)'); if (bts.length) t.from(bts, {scale: .8, y: 10, autoAlpha: 0, duration: .55, ease: 'back.out(2)', stagger: {amount: .25}, clearProps: limpa}, .34);
  const q = naTela('.quadro'); if (q.length) t.from(q, {scale: .94, autoAlpha: 0, duration: .75, clearProps: limpa}, .12);
  const riscos = naTela('.regua i, .vagas i, .tira .mini'); if (riscos.length) t.from(riscos, {autoAlpha: 0, scaleY: .3, duration: .4, stagger: {amount: .5}, clearProps: limpa}, .35);
  const fios = naTela('.barra i, .fatias i'); if (fios.length) t.from(fios, {scaleX: 0, transformOrigin: 'left', duration: .9, stagger: .05, clearProps: 'transform,transformOrigin'}, .35);
  const col = naTela('.colunas i'); if (col.length) t.from(col, {scaleY: 0, duration: .7, stagger: .04, clearProps: 'transform'}, .35);
  for (const e of naTela('[data-n]')) { const o = {v: 0}, n = +e.dataset.n; t.to(o, {v: n, duration: .9, ease: 'power3.out', onUpdate: () => { e.textContent = num(Math.round(o.v)); }}, .15); }
}
// A luz da borda segue o ponteiro; o cartão de vídeo inclina na direção dele.
let acesos = [], pendente = 0;
const apaga = e => { if (e.isConnected) { for (const p of ['--mx', '--my']) e.style.removeProperty(p); if (e.matches('.reel') && anima()) gsap.to(e, {rotateX: 0, rotateY: 0, y: 0, duration: .7, ease: 'elastic.out(1, .6)', clearProps: 'transform'}); } };
document.addEventListener('pointermove', ev => {
  if (ev.pointerType !== 'mouse' || pendente) return;
  pendente = requestAnimationFrame(() => {
    pendente = 0; const alvo = ev.target.closest ? ev.target : document.body, agoraSim = ['.bt, .reel', '.casa', '.cx, .kpi, dialog, #menu'].map(s => alvo.closest(s)).filter(Boolean);
    for (const e of acesos) if (!agoraSim.includes(e)) apaga(e);
    acesos = agoraSim; if (entrada?.isActive()) return;
    for (const e of acesos) { const r = e.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top; e.style.setProperty('--mx', `${x}px`); e.style.setProperty('--my', `${y}px`);
      if (e.matches('.reel') && anima()) gsap.to(e, {rotateY: (x / r.width - .5) * 20, rotateX: (.5 - y / r.height) * 14, y: -8, duration: .45, ease: 'power2.out', overwrite: 'auto'}); }
  });
});
document.documentElement.addEventListener('pointerleave', () => { acesos.forEach(apaga); acesos = []; });
// Apertar: afunda, solta com mola e espalha uma onda de luz de onde você tocou.
document.addEventListener('pointerdown', ev => {
  const b = ev.target.closest?.('.bt, .kpi, .it, .casa, .tqm, .abas button, #menu button'); if (!b || b.disabled || !anima()) return;
  gsap.to(b, {scale: .95, duration: .12, ease: 'power2.out', overwrite: 'auto'});
  const solta = () => { removeEventListener('pointerup', solta); removeEventListener('pointercancel', solta); if (b.isConnected) gsap.to(b, {scale: 1, duration: .6, ease: 'elastic.out(1, .45)', overwrite: 'auto', clearProps: 'transform'}); };
  addEventListener('pointerup', solta); addEventListener('pointercancel', solta);
  if (b.matches('.bt')) { const r = b.getBoundingClientRect(), o = document.createElement('i'); o.className = 'onda'; o.style.left = `${ev.clientX - r.left}px`; o.style.top = `${ev.clientY - r.top}px`; b.append(o);
    gsap.fromTo(o, {scale: 0, opacity: .9}, {scale: r.width / 8, opacity: 0, duration: .7, ease: 'power2.out', onComplete: () => o.remove()}); }
});

// ---------- laço ----------
const parte = i => location.hash.slice(1).split('/')[i], qual = () => TELAS[parte(0)] && (parte(0) !== 'trello' || D?.trello.ligado) ? parte(0) : 'agora';
function menu() {
  const n = {aprovar: paraAprovar().length, publicar: porEstado('aguardando', 'erro', 'incerta').length, postados: casas().reduce((a, c) => a + situacaoDe(c).n('passou'), 0) + D.agenda_fb.itens.filter(devendo).length, chats: D.chats.filter(c => c.estado === 'pergunta').length};
  const usam = D.trava?.dentro.length, lt = $('#lido-t'); if (lt) lt.textContent = hora(D.trello.lido); tela.querySelectorAll('[data-lido]').forEach(e => { e.textContent = lidoEm(e.dataset.lido); });
  const m = $('#menu');
  if (m.dataset.trello !== String(D.trello.ligado)) { m.dataset.trello = D.trello.ligado; m.innerHTML = `<div class="marca"><span><picture><source media="(prefers-reduced-motion:reduce)" srcset="/web/ninja-parado.webp"><img src="/web/ninja.webp" alt="" width="52" height="61"></picture></span>Operação</div><button class="sino" popovertarget="gaveta" aria-label="Avisos">${ICONES.sino}<b hidden></b></button><div class="itens"><i class="pino" aria-hidden="true"></i>${Object.entries(TELAS).filter(([k]) => k !== 'trello' || D.trello.ligado).map(([k, t]) => `<button data-ir="${k}">${ICONES[k]}<span>${t}</span></button>`).join('')}</div><div class="pe"><p id="chrome"></p></div>`; ondePino = ''; }
  sinoA();
  for (const b of m.querySelectorAll('button[data-ir]')) { const k = b.dataset.ir, s = $('b', b);
    if (k === qual()) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
    if (!n[k]) s?.remove(); else if (s) s.textContent = n[k]; else b.insertAdjacentHTML('beforeend', `<b>${n[k]}</b>`); }
  $('#chrome').innerHTML = D.trava ? `<i class="ponto ${usam ? 'aj' : ''}"></i>&ensp;Chrome ${usam ? `com ${pl(usam, 'chat', 'chats')}` : 'livre'}` : ''; 
  pino();
}
let ondePino = '';
function pino(seco) {
  const p = $('#menu .pino'), b = $('#menu button[aria-current]'); if (!p || !b) return;
  const c = {x: b.offsetLeft, y: b.offsetTop, width: b.offsetWidth, height: b.offsetHeight}, s = JSON.stringify(c); if (s === ondePino) return;
  const primeira = !ondePino; ondePino = s; if (innerWidth < 981) b.scrollIntoView({block: 'nearest', inline: 'center'});
  if (seco || primeira || !anima()) { gsapOuNada(p, c); } else gsap.to(p, {...c, duration: .55, ease: 'expo.out', overwrite: true});
}
function gsapOuNada(p, c) { if (window.gsap) { gsap.killTweensOf(p); gsap.set(p, c); } else Object.assign(p.style, {transform: `translate(${c.x}px,${c.y}px)`, width: `${c.width}px`, height: `${c.height}px`}); }
addEventListener('resize', () => pino(true));
let desenhada = 0;
const alca = f => f.id ? '#' + CSS.escape(f.id) : f.tagName.toLowerCase() + Object.entries(f.dataset).map(([k, v]) => `[data-${k.replace(/[A-Z]/g, c => '-' + c.toLowerCase())}="${CSS.escape(v)}"]`).join(''); // como achar de novo o mesmo botão ou campo
const rolam = () => [...tela.querySelectorAll('.reels,.rola,.colt,.av-s')].map((e, i) => [e.dataset.rol || i, e]); // a coluna guarda a rolagem pelo canal, não pela posição
function desenhar() {
  desenhada = Date.now(); velha = fichaVelha = false; entrada?.kill(); entrada = null; menu(); const p = $('.pilha'), y = p?.scrollTop, x = p?.scrollLeft, onde = `${qual()}/${parte(1) || ''}`;
  // Na mesma tela, a rolagem das fileiras e o foco do teclado voltam para onde estavam.
  const mesma = tela.dataset.onde === onde, f = document.activeElement, rol = Object.fromEntries(rolam().map(([k, e]) => [k, [e.scrollLeft, e.scrollTop]]));
  const sel = mesma && tela.contains(f) && f.matches(':focus-visible') ? alca(f) : '', n = sel ? [...tela.querySelectorAll(sel)].indexOf(f) : -1;
  const abertos = mesma ? Object.fromEntries([...tela.querySelectorAll('details[data-livre]')].map(e => [e.dataset.livre, e.open])) : {}, chr = mesma ? Object.fromEntries([...tela.querySelectorAll('select[data-chrome]')].map(e => [e.dataset.chrome, e.value])) : {};
  tela.innerHTML = {agora: vAgora, aprovar: vAprovar, publicar: vPublicar, postados: vPostados, canais: vCanais, garimpo: vGarimpo, trello: vTrello, chats: vChats, conexoes: vConexoes, diagnostico: vDiagnostico, oficina: vOficina}[qual()](); tela.dataset.onde = onde; pintaG(); pino(true); // o menu encolhe no Garimpo: a marca volta para o lugar
  if (mesma) rolam().forEach(([k, e]) => { [e.scrollLeft, e.scrollTop] = rol[k] || [0, 0]; });
  tela.querySelectorAll('details[data-livre]').forEach(e => { if (e.dataset.livre in abertos) e.open = abertos[e.dataset.livre]; });
  tela.querySelectorAll('select[data-chrome]').forEach(e => { if (chr[e.dataset.chrome]) e.value = chr[e.dataset.chrome]; });
  if (qual() === 'trello') filtrar();
  if (n >= 0) tela.querySelectorAll(sel)[n]?.focus({preventScroll: true});
  if ($('.pilha')) { if (p) { $('.pilha').scrollTop = y; $('.pilha').scrollLeft = x; } else $('.it[aria-current]')?.scrollIntoView({block: 'nearest', inline: 'nearest'}); luz(); }
}
// Aprovar aberto: renova a lista sem mexer no vídeo que está tocando. Só troca o vídeo se ele mudou ou saiu.
function atualizarAprovar(forca) {
  const antes = tocando, m = document.createElement('template');
  if (antes && !D.videos.some(v => v.chave === antes.chave)) {
    const nova = D.videos.find(v => v.chave && v.etapa !== 'decidido' && v.canal === antes.canal && v.nome === antes.nome);
    if (nova) atual = nova.chave; // mesma história em arquivo novo: mantém o que você já escreveu
  }
  m.innerHTML = vAprovar();
  if (antes && tocando && antes.chave === tocando.chave && antes.selo === tocando.selo && $('.pilha')) {
    const {scrollTop: y, scrollLeft: x} = $('.pilha');
    const segura = digitando() || !!rasc.nota; if (forca && segura) fichaVelha = true; // não troca o campo em que você está escrevendo
    for (const s of forca && !segura ? ['.pilha', '.cab', '.ficha'] : ['.pilha', '.cab']) $(s, tela).replaceWith($(s, m.content));
    $('.pilha').scrollTop = y; $('.pilha').scrollLeft = x; pintaSai();
  } else {
    const f = document.activeElement, escrevia = digitando(), id = f?.id, onde = f?.selectionStart, mesma = tocando?.canal === antes?.canal && tocando?.nome === antes?.nome;
    trocouEm = Date.now(); tela.replaceChildren(m.content); luz();
    if (escrevia) { const n = mesma && $(id ? '#' + id : '#nota input'); if (n) { n.focus({preventScroll: true}); n.setSelectionRange(onde, onde); } else travado = true; }
    if (antes && !forca) recado(tocando?.nome === antes.nome ? 'Este vídeo foi trocado por uma versão nova. Assista de novo.' : `${antes.nome} saiu da lista.`); }
}
// Vídeo que acabou de ficar pronto: avisa na tela e conta na aba do navegador.
const vistos = new Set(); // tudo que já apareceu nesta aba: leitura que falhou ou decisão desfeita não vira "vídeo novo"
function chegou() {
  const id = v => v.chave + v.selo, ap = paraAprovar(), n = vistos.size ? ap.filter(v => !vistos.has(id(v))) : [];
  D.videos.forEach(v => v.chave && v.etapa !== 'refazendo' && vistos.add(id(v)));
  document.title = `${ap.length ? `(${ap.length}) ` : ''}Painel da operação`;
  if (n.length) recado(n.length === 1 ? `Vídeo novo para aprovar: ${rotulo(n[0])}, ${canal(n[0].canal).nome}` : `${n.length} vídeos novos para aprovar`, 'Ver', () => { trocar(n[0].chave); if (qual() === 'aprovar') desenhar(); else location.hash = 'aprovar'; });
}
let vez = 0, feita = 0; // leituras em ordem: uma resposta atrasada nunca passa por cima da mais nova
function caido(t) { let a = $('#caido'); if (!t) { a?.remove(); return; }
  if (!a) { a = document.createElement('p'); a.id = 'caido'; a.className = 'av erro'; a.setAttribute('role', 'alert'); document.body.append(a); } a.textContent = t; }
// O que cada tela usa: mudança que não aparece nela não redesenha nada.
const perguntas = d => JSON.stringify(d.chats.filter(c => c.estado === 'pergunta').map(c => [c.titulo, c.pergunta]));
function importa(k, antes) {
  const t = qual();
  if (['garimpo_agora', 'avisos'].includes(k)) return false; // o garimpo pergunta sozinho; o sino é do menu
  if (t === 'garimpo') return ['garimpo', 'trello'].includes(k); if (k === 'garimpo') return false;
  if (k === 'chats') return t === 'chats' || t === 'agora' && perguntas(antes) !== perguntas(D);
  if (['trava', 'uso_chrome', 'rotinas', 'decisoes', 'alertas'].includes(k)) return t === 'agora' || t === 'diagnostico' && ['trava', 'decisoes'].includes(k);
  if (k === 'aovivo') return ['canais', 'agora'].includes(t);
  if (k === 'trello') return ['trello', 'conexoes', 'agora'].includes(t);
  if (['conexoes', 'limites'].includes(k)) return !['trello', 'chats', 'oficina'].includes(t) && (t !== 'aprovar' || k === 'conexoes');
  return !['trello', 'chats', 'conexoes', 'oficina'].includes(t);
}
let velha = false; // chegou novidade enquanto você digitava: a tela espera
async function ler(forca) {
  try {
    const n = ++vez, base = D, r = await pedir('/api/tudo' + (D ? `?v=${D.v}` : '')); if (n < feita || r.parcial && base !== D) return; feita = n;
    const {parcial, trello_lido, aovivo_lido, lendo, ...novo} = r, antes = D, primeira = !D, mudou = Object.keys(novo).filter(k => !['v', 'lido'].includes(k));
    D = parcial ? {...D, ...novo} : novo; D.trello = {...D.trello, lido: trello_lido}; D.lidos = aovivo_lido; if (lendo && (forca || agora() - r.lido > 60)) setTimeout(ler, 3000); // a leitura das pastas ainda não terminou: busca o resto
    if (!parcial || mudou.length) indice(); caido(''); chegou(); tocarSino(D.avisos); if (primeira) { recebeG(D.garimpo_agora); voltaG(); }
    const nova = primeira || mudou.some(k => importa(k, antes)) || velha || !['aprovar', 'conexoes', 'trello', 'oficina'].includes(qual()) && Date.now() - desenhada > 6e4; // "há 5 min" também envelhece
    // Não redesenha por cima de quem está assistindo ou digitando.
    const sujo = [...tela.querySelectorAll('form input, form select')].some(i => i.tagName === 'SELECT' ? i.selectedIndex !== Math.max(0, [...i.options].findIndex(o => o.defaultSelected)) : i.type !== 'checkbox' && i.value !== i.defaultValue);
    const foco = document.activeElement, ocupado = sujo || tela.contains(foco) && /^(INPUT|TEXTAREA|SELECT)$/.test(foco.tagName) && foco.type !== 'checkbox' || $('details[open]:not([data-livre])', tela);
    if (primeira) { desenhar(); const chega = () => { entrar(); if (anima()) gsap.from('#menu', {x: -36, autoAlpha: 0, duration: .8, ease: 'expo.out', clearProps: 'transform,opacity,visibility'}); }; if (window.abertura) abertura.pronto(chega); else chega(); }
    else if (qual() === 'garimpo' && $('.gar')) { menu(); if (forca || nova) pintaG(); } // pinta por pedaço e não mexe no que você escreve
    else if (qual() === 'chats' && $('#ch-c')) { menu(); if (forca || nova) atualizaCh(); } // a conversa aberta não pisca nem perde o ponto da leitura
    else if (forca && qual() === 'aprovar' && $('#player')) { menu(); atualizarAprovar(true); }
    else if (forca) desenhar();
    else if (nova && qual() === 'aprovar') { menu(); atualizarAprovar(); }
    else if (nova && ocupado) { menu(); velha = true; } // redesenha quando você terminar
    else if (nova) desenhar(); else menu();
  } catch (e) { caido(e instanceof TypeError ? 'Painel desligado. Abra de novo pelo atalho.' : e.message); if (!D) tela.innerHTML = ''; }
}
// Voltar e avançar devolvem a rolagem de onde você saiu; clique no menu começa do topo.
history.scrollRestoration = 'manual'; const alturas = new Map(); let endereco = location.hash;
addEventListener('hashchange', () => { if (!D) return; alturas.set(endereco, scrollY); endereco = location.hash; const y = clicou ? 0 : alturas.get(endereco) || 0; clicou = false; desenhar(); scrollTo(0, y); entrar(); });
document.addEventListener('visibilitychange', () => { if (D && !document.hidden && !mudo && !caixa.open) ler(); }); // voltou para a aba: lê na hora
ler(true); setInterval(() => { if (!document.hidden && !mudo && !caixa.open) ler(); }, 15000);

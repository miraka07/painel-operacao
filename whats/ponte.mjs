// Ponte com o WhatsApp. O painel conversa com ela por linhas JSON (entrada e saída); ela não abre porta nenhuma.
// Só manda mensagem para um número: o que o dono escolheu no painel. Mensagem que chega não é lida, guardada nem repassada.
// O login fica cifrado em disco; a chave vem do painel, que a guarda no Windows.
import { createCipheriv, createDecipheriv, randomBytes } from 'node:crypto';
import { mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import makeWASocket, { Browsers, BufferJSON, DisconnectReason, initAuthCreds, makeCacheableSignalKeyStore, proto } from '@whiskeysockets/baileys';
import pino from 'pino';

const pasta = process.argv[2], chave = Buffer.from(process.env.PAINEL_PONTE_CHAVE || '', 'hex');
delete process.env.PAINEL_PONTE_CHAVE;
if (!pasta || chave.length !== 32) { console.log(JSON.stringify({ fim: 'sem chave' })); process.exit(2); }
const diz = o => process.stdout.write(JSON.stringify(o) + '\n');
const mudo = pino({ level: 'silent' }); // o registro da biblioteca pode conter dados da conta

const arquivo = nome => join(pasta, Buffer.from(nome).toString('hex') + '.bin');
let gravando = Promise.resolve();
const naFila = f => (gravando = gravando.then(f, f));
async function guarda(nome, valor) {
  const iv = randomBytes(12), c = createCipheriv('aes-256-gcm', chave, iv);
  const corpo = Buffer.concat([c.update(JSON.stringify(valor, BufferJSON.replacer), 'utf8'), c.final()]);
  const f = arquivo(nome);
  await writeFile(f + '.tmp', Buffer.concat([iv, c.getAuthTag(), corpo]));
  await rename(f + '.tmp', f);
}
async function abre(nome) {
  let b;
  try { b = await readFile(arquivo(nome)); } catch (e) { if (e.code === 'ENOENT') return null; throw e; }
  const d = createDecipheriv('aes-256-gcm', chave, b.subarray(0, 12));
  d.setAuthTag(b.subarray(12, 28));
  return JSON.parse(Buffer.concat([d.update(b.subarray(28)), d.final()]).toString('utf8'), BufferJSON.reviver);
}

await mkdir(pasta, { recursive: true });
const creds = (await abre('creds')) || initAuthCreds();
const keys = {
  get: async (tipo, ids) => {
    const r = {};
    for (const id of ids) {
      const v = await abre(`${tipo}/${id}`);
      if (v != null) r[id] = tipo === 'app-state-sync-key' ? proto.Message.AppStateSyncKeyData.fromObject(v) : v;
    }
    return r;
  },
  set: dados => naFila(async () => {
    for (const tipo in dados) for (const id in dados[tipo]) {
      const v = dados[tipo][id], n = `${tipo}/${id}`;
      if (v) await guarda(n, v); else await rm(arquivo(n), { force: true });
    }
  }),
};

const so = jid => (jid || '').split('@')[0].split(':')[0];
const mandadas = new Map(); // o celular pode pedir a mensagem de novo
let sock, aberta = false, saindo = false, tentativas = 0;

function liga() {
  aberta = false;
  sock = makeWASocket({
    auth: { creds, keys: makeCacheableSignalKeyStore(keys, mudo) }, logger: mudo, browser: Browsers.windows('Painel da Operacao'),
    markOnlineOnConnect: false, syncFullHistory: false, shouldSyncHistoryMessage: () => false, countryCode: 'BR',
    shouldIgnoreJid: j => /@(g\.us|broadcast|newsletter)$/.test(j || ''), // grupos, status e canais nem entram
    getMessage: async k => mandadas.get(k.id),
  });
  sock.ev.on('creds.update', m => { Object.assign(creds, m); naFila(() => guarda('creds', creds)); });
  sock.ev.on('connection.update', u => {
    if (u.qr) diz({ qr: u.qr });
    if (u.connection === 'open') { aberta = true; tentativas = 0; diz({ ligado: so(sock.user?.id) }); }
    if (u.connection !== 'close' || saindo) return;
    aberta = false;
    const c = u.lastDisconnect?.error?.output?.statusCode;
    if (c === DisconnectReason.restartRequired) return liga(); // normal logo depois de ler o QR
    if ([DisconnectReason.loggedOut, DisconnectReason.forbidden, DisconnectReason.badSession, DisconnectReason.multideviceMismatch].includes(c)) return fim(c === DisconnectReason.forbidden ? 'bloqueado' : 'saiu');
    if (c === DisconnectReason.connectionReplaced) return fim('trocado');
    if (!creds.registered && !creds.me && c === DisconnectReason.timedOut) return fim('qr venceu');
    diz({ caiu: c || 0 });
    setTimeout(liga, Math.min(300, 5 * 2 ** tentativas++) * 1000); // espera cada vez mais, para não insistir com o WhatsApp
  });
}
async function fim(motivo) { saindo = true; await gravando.catch(() => {}); diz({ fim: motivo }); setTimeout(() => process.exit(0), 100); }

async function manda({ id, texto, para }) {
  try {
    if (!aberta) throw new Error('desligado');
    let jid = `${so(sock.user.id)}@s.whatsapp.net`;
    if (para) {
      const [r] = (await sock.onWhatsApp(para)) || [];
      if (!r?.exists) throw new Error('numero');
      jid = r.jid;
    }
    const m = await sock.sendMessage(jid, { text: texto }, { linkPreview: null });
    if (m?.message) { mandadas.set(m.key.id, m.message); if (mandadas.size > 50) mandadas.delete(mandadas.keys().next().value); }
    diz({ enviada: id });
  } catch (e) { diz({ falhou: id, erro: ['desligado', 'numero'].includes(e.message) ? e.message : 'envio' }); }
}

let vez = Promise.resolve();
createInterface({ input: process.stdin }).on('line', l => {
  let p; try { p = JSON.parse(l); } catch { return; }
  if (p.sair) { saindo = true; vez = vez.then(() => sock.logout()).catch(() => {}).then(() => fim('saiu')); } else vez = vez.then(() => manda(p));
}).on('close', () => fim('painel fechou')); // o painel fechou: a ponte vai junto
liga();

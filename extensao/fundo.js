// Leva o recado da página até o painel, neste computador. Nada sai para a internet.
const PAINEL = 'http://127.0.0.1:8765';
const ROTAS = new Set(['sinal', 'salvar', 'nota']);

chrome.runtime.onMessage.addListener((m, de, responder) => {
  if (de.id !== chrome.runtime.id || !de.tab || !m || !ROTAS.has(m.rota)) return;
  fetch(`${PAINEL}/ext/${m.rota}`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Garimpo': '1'},
    body: JSON.stringify(m.dados),
    signal: AbortSignal.timeout(5000),
  }).then(r => r.json().then(j => responder(r.ok ? j : {erro: j.erro || 'O painel recusou.'})))
    .catch(() => responder({erro: 'O painel está desligado.', fora: true}));
  return true; // a resposta vem depois
});

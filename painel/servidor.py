"""Servidor local do painel. Só atende este computador (127.0.0.1)."""
import hashlib
import html
import json
import mimetypes
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import agendafb, aovivo, avisos, carteiro, chaves, facebook, fila, fontes, garimpo, janela, leitura, oficina, postados, postar, trello, voz, youtube, zap
from .base import CONFIG, CONTAS, RAIZ, anotar, banco
from .rede import Falha

PORTA = int(os.environ.get('PAINEL_PORTA') or CONFIG['porta'])
TOKEN = secrets.token_urlsafe(32)
_trava, _guardado = threading.Lock(), [0, None]

PASSOS = {
    'google': [
        'Abra <a href="https://console.cloud.google.com/projectcreate" target="_blank" rel="noopener">console.cloud.google.com</a> com uma das suas contas Google e crie um projeto. Um só serve para todos os canais.',
        'Nesse projeto, ative <a href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" target="_blank" rel="noopener">YouTube Data API v3</a> e <a href="https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com" target="_blank" rel="noopener">YouTube Analytics API</a>.',
        'Em <a href="https://console.cloud.google.com/auth/overview" target="_blank" rel="noopener">Google Auth Platform</a>, escolha público <b>Externo</b> e depois clique em <b>Publicar app</b>. Se ele ficar em Teste, o login vence a cada 7 dias.',
        'Em <b>Clientes</b>, crie um do tipo <b>App para computador</b>. Clique em <b>Baixar JSON</b>: o painel acha o arquivo e mostra um botão aqui. Se preferir, copie os dois códigos, cole abaixo e salve.',
        'Clique em <b>Entrar</b> em cada canal, escolha a conta e o canal certos e marque todas as permissões. O Google avisa que o app não foi verificado: ele é seu, então abra <b>Avançado</b> e continue. Se vier o canal errado, o painel recusa e nada é salvo.',
        'Se aparecer <b>"Este app está bloqueado"</b>, volte o projeto para <b>Teste</b> e ponha as duas contas como usuários de teste.'],
    'meta': [
        'Abra <a href="https://developers.facebook.com/apps/" target="_blank" rel="noopener">developers.facebook.com/apps</a> com um dos seus perfis e crie um app com o uso <b>Gerenciar tudo na sua Página</b>. Um só serve para todos os perfis.',
        'No caso de uso, adicione: pages_show_list, pages_read_engagement, pages_manage_posts, pages_manage_engagement, pages_read_user_content e read_insights.',
        'Em <b>Funções do app</b>, convide os outros perfis como desenvolvedores e aceite o convite em cada um. Perfil sem função no app não consegue entrar.',
        'Em "Configurações, Básico", copie o ID e a chave secreta do app, cole abaixo e salve.',
        'Clique em <b>Entrar</b> em cada perfil e marque as páginas dele. Faça isso com o app ainda <b>em desenvolvimento</b>: é assim que o Facebook aceita voltar para este computador.',
        'Com todos os perfis ligados, preencha ícone, categoria e política de privacidade (uma página pública) e <b>publique o app</b>. Antes disso, só quem tem função no app enxerga os posts.'],
    'trello': [
        'Entre no Trello e abra <a href="https://trello.com/apps/admin" target="_blank" rel="noopener">trello.com/apps/admin</a>. Clique em <b>New</b>, escolha a área de trabalho dos quadros e marque que o app não usa recursos de Power-Up. Na primeira vez o Trello pede para aceitar o acordo de desenvolvedor.',
        'No app criado, abra <b>Trello Auth</b> e clique em <b>Generate a new API Key</b>.',
        'Cole a chave abaixo e clique em <b>Gerar token</b>: o Trello abre, você clica em Permitir e ele mostra o token. Só com leitura, o painel mostra os quadros; para criar cartões a partir do Garimpo, o token precisa também da permissão de escrita.',
        'Cole o token e clique em Conectar. Seus quadros aparecem na tela Trello.'],
}


def _arquivo_google():
    """O arquivo de chave que o Google baixa ao criar o "App para computador". Só o mais novo, e só se for desse tipo."""
    achados = []
    for a in Path(CONFIG['downloads']).glob('client_secret*.json'):
        try:
            if a.is_file() and a.stat().st_size < 20000:
                achados.append((a.stat().st_mtime, a))
        except OSError:
            pass
    for em, a in sorted(achados, reverse=True)[:1]:
        try:
            k = json.loads(a.read_text(encoding='utf-8'))['installed']
            if k['client_id'].endswith('.apps.googleusercontent.com') and k['client_secret']:
                return {'arquivo': a, 'em': em, 'id': k['client_id'], 'segredo': k['client_secret']}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass


def _usar_arquivo(c):
    """O dono clicou: guarda a chave no Windows e apaga o arquivo, para ela não ficar em texto no disco."""
    a = _arquivo_google()
    if not a or a['em'] != c['em']:
        raise fila.Recusa('O arquivo da chave mudou ou sumiu. Confira de novo.')
    _app({'qual': 'google', 'id': a['id'], 'segredo': a['segredo'], 'conta': c.get('conta')})
    fim = '_' + CONTAS[c['conta']]['canais'][0].upper() if c.get('conta') else ''
    if (chaves.ler('PAINEL_GOOGLE_ID' + fim), chaves.ler('PAINEL_GOOGLE_SEGREDO' + fim)) != (a['id'], a['segredo']):
        raise fila.Recusa('A chave não ficou guardada. O arquivo continua em Downloads.')
    try:
        a['arquivo'].unlink()
    except OSError:
        return {'recado': f'Chave salva, mas não consegui apagar {a["arquivo"].name} da pasta Downloads. Apague você.'}
    return {'recado': 'Chave salva e arquivo apagado. Agora é só entrar em cada canal.'}


def conexoes():
    c = {}
    for i, k in carteiro.CANAIS.items():
        lig = carteiro.rede(i).ligado(i)
        c[i] = {'ligado': lig, 'app': k['rede'] == 'youtube' and all(youtube.app(i)), 'nota': facebook.nota(i) if k['rede'] == 'facebook' and lig else '',
                'perfil': facebook.perfil(i) if k['rede'] == 'facebook' and lig else '', 'vence': carteiro.rede(i).vence(i) if lig else 0, 'login': youtube.login(i) if k['rede'] == 'youtube' else None}
    arq = _arquivo_google()
    return {'arquivo_google': arq and arq['em'], 'google': any(x['app'] for x in c.values()), 'meta': bool(all(facebook.app())), 'trello': trello.ligado(), 'whats': zap.tela(), 'canais': c, 'passos': PASSOS,
            'contas': [{**x, 'janela': janela.usada(x['id'])} for x in CONFIG['contas']], 'chromes': CONFIG['chromes']}


def limites():
    """Envios das últimas 24 horas perto do que a Meta e o Google permitem, e os canais em espera."""
    n = fila.enviadas_no_dia()
    yt = sum(q for c, q in n.items() if carteiro.CANAIS[c]['rede'] == 'youtube')
    return {'youtube': yt, 'canais': {c: q for c, q in n.items() if carteiro.CANAIS[c]['rede'] == 'facebook'}, 'max': fila.POR_DIA, 'pausas': carteiro.pausas()}


_mexeu, _falhou = [0], [None]  # a última leitura das pastas deu errado: a tela avisa em vez de mostrar dado velho como novo


def _ler_fontes():
    inicio = time.time()
    d = fontes.tudo()
    postados.das_notas(d['videos'])
    _guardado[:] = [0 if _mexeu[0] > inicio else time.time(), d]  # mexeram no meio da leitura: a próxima pergunta lê de novo
    _falhou[0] = None


def _por_tras():
    try:
        _ler_fontes()
    except Exception as e:
        if not _falhou[0]:
            anotar('servidor', f'Leitura das pastas: {type(e).__name__}: {str(e)[:200]}')
        _falhou[0], _guardado[0] = e, time.time()
    finally:
        _trava.release()


def tudo():
    # As pastas são lidas por trás: a tela recebe na hora a última leitura pronta. Só a primeira vez espera.
    if not _guardado[1]:
        with _trava:
            if not _guardado[1]:
                _ler_fontes()
    elif time.time() - _guardado[0] > 5 and _trava.acquire(blocking=False):
        threading.Thread(target=_por_tras, daemon=True).start()
    if _falhou[0]:
        raise _falhou[0]
    d = dict(_guardado[1], lendo=_trava.locked())
    post = postar.juntar(fila.postagens())
    arquivos = {v['arquivo'] for v in d['videos'] if v.get('arquivo')} | {p['arquivo'] for p in post}
    d.update(canais=CONFIG['canais'], decisoes_videos=enxuto(fila.decisoes_vivas(arquivos)), historico=[_so_tela(x) for x in fila.historico()], postagens=post,
             usados=fila.usados(), limites=limites(), conexoes=conexoes(), perfis=CONFIG['perfis'], grupos=CONFIG['grupos'], postados=postados.lista(), trello=trello.tela(), agenda_fb=agendafb.tela(), aovivo=aovivo.tela(), avisos=avisos.lista())
    d.update(garimpo=garimpo.tela(), garimpo_agora=garimpo.agora())
    d.pop('tarefas', None)  # a tela não usa
    return d


def _so_tela(x):
    return {k: v for k, v in x.items() if k not in ('sha256', 'tamanho', 'mtime_ns', 'desfeita')}


def enxuto(d):
    return {k: _so_tela(dict(v)) for k, v in d.items()}


_versoes = {}  # versão enviada -> marca de cada pedaço


def novidade(versao):
    """A tela pergunta a cada poucos segundos e diz a versão que já tem: só vai o pedaço que mudou desde ela."""
    d = tudo()
    fim = {'lido': d.pop('lido'), 'lendo': d.pop('lendo', False)}
    if d.get('trello'):  # hora da leitura não é novidade
        d['trello'] = dict(d['trello'])
        fim['trello_lido'] = d['trello'].pop('lido', 0)
    if d.get('aovivo'):
        d['aovivo'] = dict(d['aovivo'], lugares={c: dict(x) for c, x in d['aovivo']['lugares'].items()})
        fim['aovivo_lido'] = {c: x.pop('lido', 0) for c, x in d['aovivo']['lugares'].items()}
    marcas = {k: hashlib.sha1(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] for k, x in d.items()}
    fim['v'] = nova = hashlib.sha1(json.dumps(marcas, sort_keys=True).encode()).hexdigest()[:16]
    antes = _versoes.get(versao)
    _versoes.pop(nova, None)
    _versoes[nova] = marcas
    while len(_versoes) > 40:
        _versoes.pop(next(iter(_versoes)), None)
    return {**d, **fim} if antes is None else {**{k: x for k, x in d.items() if antes.get(k) != marcas[k]}, **fim, 'parcial': True}


def _app(c):
    conta = c.get('conta') or ''
    if conta and (c['qual'] != 'google' or CONTAS.get(conta, {}).get('rede') != 'youtube'):
        raise fila.Recusa('Conta desconhecida.')
    nomes = {'google': ('PAINEL_GOOGLE_ID', 'PAINEL_GOOGLE_SEGREDO'), 'meta': ('PAINEL_META_ID', 'PAINEL_META_SEGREDO')}[c['qual']]
    if not c['id'].strip() or not c['segredo'].strip():
        raise fila.Recusa('Preencha os dois campos.')
    for fim in ['_' + i.upper() for i in CONTAS[conta]['canais']] if conta else ['']:
        chaves.guardar(nomes[0] + fim, c['id'].strip())
        chaves.guardar(nomes[1] + fim, c['segredo'].strip())
    carteiro.retomar()


def _paginas(c):
    r = facebook.conectar(c['token'])
    carteiro.retomar()
    return {'recado': r}


def _entrar(c):
    """Abre a tela de login na janela própria da conta ou no Chrome em que ela já está. Quem entra e autoriza é o dono."""
    conta, pasta = CONTAS[c['conta']], c['chrome']
    if pasta != 'janela' and pasta not in CONFIG['chromes']:
        raise fila.Recusa('Escolha a janela própria ou um Chrome da lista.')
    if conta['rede'] == 'facebook':
        if not all(facebook.app()):
            raise fila.Recusa('Salve primeiro o ID e a chave do app da Meta.')
        url = f'http://localhost:{PORTA}/conectar/facebook/{conta["id"]}'
    else:
        if c['canal'] not in conta['canais']:
            raise fila.Recusa('Este canal é de outra conta.')
        if not all(youtube.app(c['canal'])):
            raise fila.Recusa('Salve primeiro o ID e a chave do app do Google.')
        url = f'http://127.0.0.1:{PORTA}/conectar/google/{c["canal"]}'
    if chaves.TESTE:
        return {'url': url, 'onde': pasta}
    if pasta == 'janela':
        return _na_janela(conta, url)
    try:
        subprocess.Popen([CONFIG['chrome_exe'], f'--profile-directory={pasta}', url], close_fds=True)
    except OSError:
        raise fila.Recusa(f'Não achei o Chrome em {CONFIG["chrome_exe"]}.') from None
    return {'recado': f'Abri a tela de login no Chrome {CONFIG["chromes"][pasta]}.'}


def _na_janela(conta, url):
    nova = not janela.usada(conta['id'])
    if not janela.abrir_conta(conta['id'], url):
        raise fila.Recusa('Não achei o Edge neste computador para abrir a janela da conta.')
    return {'recado': f'Abri a janela de {conta["nome"]}.' + (' Na primeira vez, entre com a sua senha; depois ela lembra.' if nova else '')}


def _conta_de(canal):
    c = next((x for x in CONTAS.values() if canal in x['canais']), None)
    if not c:
        raise fila.Recusa('Esta página ainda não existe: por enquanto o canal serve só para avaliar os vídeos.')
    return c


def _janela(c):
    """Abre o Studio do canal ou a página do Facebook na janela da conta que cuida dele."""
    if c['canal'] not in carteiro.CANAIS:
        raise fila.Recusa('Canal desconhecido.')
    k = carteiro.CANAIS[c['canal']]
    url = f'https://studio.youtube.com/channel/{k["youtube_id"]}' if k['rede'] == 'youtube' else facebook.link(k['id'])
    if chaves.TESTE:
        return {'url': url}
    return _na_janela(_conta_de(k['id']), url)


def _link(c):
    """A janela do programa não tem as contas do dono: link de fora abre no Chrome dele."""
    url = str(c['url'])
    if len(url) > 2000 or not re.fullmatch(r'https://[A-Za-z0-9.-]+(:\d+)?([/?#][!-~]*)?', url):
        raise fila.Recusa('Este link não pode ser aberto.')
    if chaves.TESTE:
        return {'url': url}
    # Vídeo de um canal nosso abre na janela da conta dele, se ela já foi usada.
    if c.get('canal') in carteiro.CANAIS and not carteiro.CANAIS[c['canal']].get('provisorio') and janela.usada(_conta_de(c['canal'])['id']) and janela.abrir_conta(_conta_de(c['canal'])['id'], url):
        return None
    try:
        subprocess.Popen([CONFIG['chrome_exe'], url], close_fds=True)
    except OSError:
        raise fila.Recusa(f'Não achei o Chrome em {CONFIG["chrome_exe"]}.') from None


def _medir(c):
    ok, erros = carteiro.medir([c['canal']] if c.get('canal') else None)
    return {'recado': ' '.join(erros) or (f'Métricas lidas de {len(ok)} {"canal" if len(ok) == 1 else "canais"}.' if ok else 'Nenhum canal conectado ainda.')}


_cartao_vez = threading.Lock()


def _cartao(c):
    """Leva um item do garimpo para o Trello, uma vez só: o cartão fica guardado no item."""
    with _cartao_vez:
        with banco() as b:
            i = b.execute('SELECT * FROM garimpo WHERE id=? AND apagado IS NULL', (int(c['id']),)).fetchone()
        if not i:
            raise fila.Recusa('Não achei este vídeo no garimpo.')
        if i['trello_cartao']:
            return {'cartao': i['trello_cartao'], 'url': i['trello_url'], 'recado': 'Este vídeo já tem cartão no Trello.', 'ja': True}
        r = trello.criar_cartao(str(c['lista']), str(c.get('nome') or i['titulo'] or i['url']), str(c.get('descricao') or i['nota'] or ''), i['url'])
        with banco() as b:
            b.execute('UPDATE garimpo SET trello_cartao=?, trello_url=?, mexido=? WHERE id=?', (r['id'], r['url'], time.time(), i['id']))
    return {'cartao': r['id'], 'url': r['url'], 'recado': 'Cartão criado no Trello.', 'ja': False}


def _garimpo_abrir(c):
    if chaves.TESTE:  # teste não abre janela
        return {'url': garimpo.destino(c['url'])}
    return garimpo.abrir(c['url'])


def _garimpo_extensao(c):
    if not chaves.TESTE:
        garimpo.preparar()
    return {'recado': 'Abri a pasta da extensão e uma janela do garimpo.'}


ACOES = {
    '/api/garimpo_salvar': lambda c: {'item': garimpo.salvar(c['url'], **{k: c[k] for k in ('titulo', 'autor', 'nota', 'etiquetas', 'favorito', 'partida', 'antes') if k in c})},
    '/api/garimpo_editar': lambda c: {'item': garimpo.editar(c.pop('id'), **c)},
    '/api/garimpo_apagar': lambda c: garimpo.apagar(c['id'], c.get('desfazer') is True),
    '/api/garimpo_medir': lambda c: garimpo.medir_de_novo(c['id']),
    '/api/garimpo_abrir': _garimpo_abrir,
    '/api/garimpo_destino': lambda c: {'url': garimpo.destino(c['url'])},
    '/api/garimpo_sinal': garimpo.do_programa,
    '/api/garimpo_navegar': lambda c: garimpo.navegar(c['o_que']),
    '/api/garimpo_encaixar': lambda c: garimpo.encaixar(**c),
    '/api/garimpo_extensao': _garimpo_extensao,
    '/api/decidir': lambda c: {'id': fila.decidir(c['chave'], c['acao'], c['selo'], c.get('motivos', []), c.get('notas', []), c.get('analise', ''))},
    '/api/desfazer': lambda c: fila.desfazer(int(c['id'])),
    '/api/criar': lambda c: {'id': fila.criar(c['canal'], c['arquivo'], c['titulo'], c['descricao'], c['capa'], c['comentario'], ia=c['ia'],
                                              quando=c['quando'], origem='dono')},
    '/api/editar': lambda c: fila.editar(int(c.pop('id')), **c),
    '/api/liberar': lambda c: fila.liberar(int(c['id'])),
    '/api/cancelar': lambda c: fila.cancelar(int(c['id'])),
    '/api/resolver': lambda c: carteiro.resolver(int(c['id']), bool(c['saiu']), c.get('link') or ''),
    '/api/apagada': lambda c: fila.apagada(int(c['id'])),
    '/api/postar': lambda c: postar.postar(c['chave'], c['selo'], c['marca'], c['quando']),
    '/api/postar_lote': lambda c: postar.postar_lote(c['itens'][:200]),
    '/api/postar_cancelar': lambda c: postar.cancelar(int(c['id'])),
    '/api/voz_aquecer': voz.aquecer,
    '/api/previas': lambda c: postar.previas(c['chaves'][:200]),
    '/api/lote': lambda c: fila.lote(c['acao'], c['ids'][:500]),
    '/api/montar': lambda c: fila.montar(c['chaves'][:500]),
    '/api/app': _app,
    '/api/app_arquivo': _usar_arquivo,
    '/api/paginas': _paginas,
    '/api/medir': _medir,
    '/api/entrar': _entrar,
    '/api/link': _link,
    '/api/janela': _janela,
    '/api/trello': lambda c: {'recado': trello.conectar(c['chave'], c['token'])},
    '/api/trello_escrita': lambda c: {'pode': trello.pode_escrever()},
    '/api/trello_cartao': _cartao,
    '/api/whats_ligar': zap.ligar,
    '/api/whats_desligar': zap.desligar,
    '/api/whats_testar': zap.testar,
    '/api/whats_ajustar': lambda c: zap.ajustar(c['tipos'], c.get('para') or ''),
    '/api/avisos_vistos': lambda c: {'vistos': avisos.vistos(None if c.get('todos') is True else c['ids'])},
    '/api/replicar': lambda c: {'id': avisos.replicar(c.get('aviso'), c.get('canal') or '', c.get('video') or ''), 'recado': 'Guardado no garimpo para replicar.'},
}


WEB = {'/web/app.js': 'text/javascript; charset=utf-8', '/web/partes.js': 'text/javascript; charset=utf-8', '/web/gsap.min.js': 'text/javascript; charset=utf-8',
       '/web/estilo.css': 'text/css; charset=utf-8', '/web/fundo.webp': 'image/webp', '/web/ninja.webp': 'image/webp', '/web/ninja-parado.webp': 'image/webp', '/web/ninja.webm': 'video/webm', '/web/abertura.js': 'text/javascript; charset=utf-8',
       '/web/opensans-latin.woff2': 'font/woff2', '/web/opensans-latin-ext.woff2': 'font/woff2'}


class Pedido(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version, sys_version = 'Painel', ''
    timeout = 60

    def log_message(self, *a):
        pass  # a linha do pedido pode conter o código de autorização

    def _casa(self):
        # Corpo que não vamos ler ficaria na conexão e seria lido como um segundo pedido: fecha ao responder.
        if 'Transfer-Encoding' in self.headers or (self.command != 'POST' and self.headers.get('Content-Length', '0') != '0'):
            self.close_connection = True
        # Site aberto no navegador não pode se passar por este computador (DNS rebinding).
        if self.headers.get('Host') in (f'127.0.0.1:{PORTA}', f'localhost:{PORTA}'):
            return True
        self.close_connection = True
        self._texto('Endereço não aceito.', 403)
        return False

    def _bytes(self, b, tipo, status=200, extra=None):
        self.send_response(status)
        for k, v in {'Content-Type': tipo, 'Content-Length': str(len(b)), 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                     'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer',
                     'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
                     **({'Connection': 'close'} if self.close_connection else {}), **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(b)

    def _json(self, o, status=200):
        self._bytes(json.dumps(o, ensure_ascii=False).encode(), 'application/json; charset=utf-8', status)

    def _volta_google(self, canal, erro='', repetido=''):
        """Fim do login na janela do Google: diz o que houve e dá um botão só. Não abre o painel dentro dessa janela."""
        nome = lambda c: html.escape(carteiro.CANAIS[c]['nome'])
        botao = lambda c, t: f'<a class="bt forte" href="/conectar/google/{c}">{t}</a>'
        if erro:
            corpo = f'<h1>{nome(canal) + " não ligou" if canal else "Não ligou"}</h1><p>{html.escape(erro)}</p>' + (botao(canal, 'Tentar de novo') if canal else '<p>Feche esta janela e clique em Ligar no painel.</p>')
        elif repetido:
            corpo = f'<h1>{nome(canal)} já estava ligado</h1><p>O Google devolveu o mesmo canal. Clique abaixo e, na lista do Google, escolha <b>{nome(repetido)}</b>.</p>{botao(repetido, "Ligar " + nome(repetido))}'
        else:
            falta = [c for c in _conta_de(canal)['canais'] if not youtube.ligado(c)]
            corpo = f'<h1>{nome(canal)} ligado</h1>' + (f'<p>Agora o próximo canal desta mesma conta.</p>{botao(falta[0], "Ligar " + nome(falta[0]))}' if falta else '<p>Esta conta está completa. Feche esta janela e volte ao painel.</p>')
        self._bytes(('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Painel</title><link rel="stylesheet" href="/web/estilo.css"><body style="display:block"><main><div class="cx volta-g">' + corpo + '</div></main></html>').encode(),
                    'text/html; charset=utf-8', 400 if erro else 200)

    def _texto(self, t, status=200):
        self._bytes(f'<!doctype html><meta charset="utf-8"><title>Painel</title><link rel="stylesheet" href="/web/estilo.css"><body style="display:block"><main><div class="cx"><p>{html.escape(t)}</p>'
                    '<a class="bt" href="/#conexoes">Voltar ao painel</a></div></main>'.encode(), 'text/html; charset=utf-8', status)

    def do_GET(self):
        if not self._casa():
            return
        u = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == '/' and 'state' in q:
                canal = pediu = youtube.do_estado(q['state'])
                tinha = {c for c, k in carteiro.CANAIS.items() if k['rede'] == 'youtube' and youtube.ligado(c)}
                if 'code' not in q:
                    youtube.cancelou(q['state'])
                    return self._volta_google(canal, 'O Google voltou sem a autorização.')
                try:
                    canal = youtube.terminar(q['state'], q['code'])
                except Falha as e:
                    anotar('dono', f'Login do YouTube não ligou {canal or "nenhum canal"}: {e}')
                    return self._volta_google(canal, str(e))
                carteiro.retomar()
                anotar('dono', f'Canal {canal} conectado')
                if not chaves.TESTE:  # as métricas aparecem logo, sem esperar a próxima rodada
                    threading.Thread(target=carteiro.medir, args=([canal],), daemon=True).start()
                return self._volta_google(canal, repetido=pediu if canal != pediu and canal in tinha else '')
            if u.path == '/':
                return self._bytes((RAIZ / 'web' / 'index.html').read_text(encoding='utf-8').replace('{{TOKEN}}', TOKEN).encode(), 'text/html; charset=utf-8')
            if u.path in WEB:
                return self._bytes((RAIZ / u.path[1:]).read_bytes(), WEB[u.path])
            if u.path == '/api/vivo':
                return self._json({'painel': 'operacao'})
            if u.path == '/api/tudo':
                return self._json(novidade(q.get('v')))
            if u.path == '/api/garimpo':  # leve: a tela Garimpo pergunta toda hora, e pede a lista só quando `marca` muda
                r = garimpo.agora()
                return self._json({**r, 'garimpo': garimpo.tela()} if q.get('itens') else r)
            if u.path == '/api/whats':
                return self._json(zap.qr())
            if u.path == '/api/avisos':  # o painel minimizado pergunta só pelo sino
                return self._json({'avisos': avisos.lista()})
            if u.path == '/api/oficina':
                return self._json({'itens': oficina.lista()})
            if u.path == '/api/notas':
                return self._json(leitura.notas())
            if u.path.startswith(('/api/chat/', '/api/nota/')):
                r = (leitura.conversa if '/chat/' in u.path else leitura.nota)(u.path.rsplit('/', 1)[1])
                return self._json(r) if r else self._json({'erro': 'Não achei. Pode ter saído da lista dos recentes.'}, 404)
            if u.path.startswith('/oficina/'):
                return self._arquivo(oficina.caminho(u.path[9:]), oficina.abrir)
            if u.path.startswith('/oficina_quadro/'):
                f = fila.miniatura(oficina.caminho(u.path[16:]))
                return self._bytes(f.read_bytes(), 'image/jpeg', extra={'Cache-Control': 'private, max-age=604800'}) if f else self._texto('Sem quadro.', 404)
            if u.path == '/api/previa':
                return self._json(postar.tela(postar.previa(q.get('chave', ''))))
            if u.path.startswith('/previa_capa/'):
                return self._arquivo(postar.capa_da_previa(u.path[13:], q.get('t')))
            if u.path == '/api/horario':
                arq = fontes.caminho_de(q.get('chave')) or ''
                texto = arq and agendafb.para_montar(q.get('canal', ''), arq) or {}
                return self._json({**texto, 'quando': fila.proximo_horario(q.get('canal', ''), arquivo=arq)})
            if u.path == '/facebook' and 'state' in q:
                if 'code' not in q:
                    return self._texto('O login foi cancelado. Nada mudou.')
                r = facebook.terminar(q['state'], q['code'])
                carteiro.retomar()
                anotar('dono', f'Facebook: {r}')
                if not chaves.TESTE:
                    threading.Thread(target=carteiro.medir, daemon=True).start()
                return self._texto(r + ' Pode fechar esta aba.')
            if u.path.startswith(('/conectar/google/', '/conectar/facebook/')):
                quem = u.path.rsplit('/', 1)[1]
                self.send_response(302)
                self.send_header('Location', youtube.comecar(quem, f'http://127.0.0.1:{PORTA}') if '/google/' in u.path else facebook.comecar(quem, f'http://localhost:{PORTA}/facebook'))
                self.send_header('Content-Length', '0')
                return self.end_headers()
            if u.path.startswith('/midia/'):
                return self._arquivo(fontes.caminho_de(u.path[7:]))
            if u.path.startswith('/quadro/'):
                f = fila.miniatura(fontes.caminho_de(u.path[8:]))
                if not f:
                    return self._texto('Sem quadro.', 404)
                return self._bytes(f.read_bytes(), 'image/jpeg', extra={'Cache-Control': 'private, max-age=604800'})
            if u.path.startswith('/foto/'):
                f = postados.foto(u.path[6:])
                return self._bytes(f.read_bytes(), 'image/jpeg', extra={'Cache-Control': 'private, max-age=604800'}) if f else self._texto('Sem capa.', 404)
            if u.path.startswith('/avatar/'):
                f = aovivo.foto(u.path[8:])
                return self._bytes(f.read_bytes(), 'image/jpeg', extra={'Cache-Control': 'private, max-age=86400'}) if f else self._texto('Sem foto.', 404)
            if u.path.startswith('/trello/img/'):
                f = trello.imagem(u.path[12:])
                return self._bytes(*f, extra={'Cache-Control': 'private, max-age=604800'}) if f else self._texto('Sem imagem.', 404)
            if u.path.startswith(('/api/trello/quadro/', '/api/trello/cartao/')):
                r = (trello.quadro if '/quadro/' in u.path else trello.cartao)(u.path.rsplit('/', 1)[1])
                return self._json(r) if r else self._json({'erro': 'Não achei no Trello. Pode ter sido arquivado.'}, 404)
            if u.path.startswith('/capa/'):
                return self._arquivo(fila.capa_de(int(u.path[6:])) if u.path[6:].isdigit() else None)
            self._texto('Página não encontrada.', 404)
        except Falha as e:
            self._texto(str(e), 400)
        except fila.Recusa as e:
            self._json({'erro': str(e)}, 400)
        except KeyError:
            self._json({'erro': 'Canal desconhecido.'}, 400)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:  # só o caminho: a consulta pode trazer o código de autorização
            anotar('servidor', f'{u.path}: {type(e).__name__}: {str(e)[:200]}')
            self.close_connection = True
            if not u.path.startswith(('/midia/', '/capa/', '/quadro/', '/previa_capa/', '/oficina/', '/oficina_quadro/')):  # ali a resposta já pode ter começado
                self._json({'erro': f'O painel tropeçou ao ler os dados ({type(e).__name__}). Vou tentar de novo.'}, 500)

    do_HEAD = do_GET

    def _arquivo(self, p, abrir=lambda p: open(p, 'rb')):
        """Só arquivos da lista lida das fontes; aceita pedaços, para o vídeo avançar e voltar."""
        try:
            f = abrir(p) if p else None
        except OSError:
            f = None
        if not f:
            return self._texto('Arquivo não encontrado.', 404)
        with f:
            tam, ini = f.tam if isinstance(f, oficina.abrir) else os.fstat(f.fileno()).st_size, 0
            fim, faixa = tam - 1, self.headers.get('Range', '')
            if faixa.startswith('bytes=') and ',' not in faixa:
                a, _, b = faixa[6:].partition('-')
                try:
                    ini, fim = (int(a), min(int(b or fim), fim)) if a else (max(0, tam - int(b)), fim)
                except ValueError:
                    ini = tam
                if ini > fim:
                    return self._bytes(b'', 'text/plain', 416, {'Content-Range': f'bytes */{tam}'})
            else:
                faixa = ''
            self.send_response(206 if faixa else 200)
            self.send_header('Content-Type', mimetypes.guess_type(str(p))[0] or 'application/octet-stream')
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(fim - ini + 1))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Cache-Control', 'no-cache')
            if faixa:
                self.send_header('Content-Range', f'bytes {ini}-{fim}/{tam}')
            self.end_headers()
            if self.command == 'HEAD':
                return
            f.seek(ini)
            falta = fim - ini + 1
            while falta > 0 and (b := f.read(min(1 << 18, falta))):
                self.wfile.write(b)
                falta -= len(b)
            if falta > 0:  # o arquivo encolheu no meio: não deixa o player esperando
                self.close_connection = True

    def _da_extensao(self, rota):
        return rota in garimpo.EXT and self.headers.get('Origin') == garimpo.ORIGEM

    def _ext(self):
        """Porta da extensão, separada da tela: ela não tem a senha da página e só alcança garimpo.EXT, nunca ACOES."""
        rota, tam = urlsplit(self.path).path, self.headers.get('Content-Length') or ''
        self.close_connection = True
        if not self._da_extensao(rota) or self.headers.get('X-Garimpo') != '1':
            return self._json({'erro': 'Pedido não aceito.'}, 403)
        if not re.fullmatch(r'[0-9]{1,9}', tam) or int(tam) > 20_000:
            return self._json({'erro': 'Texto grande demais.'}, 413)
        try:
            r, status = garimpo.EXT[rota](json.loads(self.rfile.read(int(tam)))), 200
        except fila.Recusa as e:
            r, status = {'erro': str(e)}, 400
        except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
            r, status = {'erro': 'Pedido incompleto.'}, 400
        except Exception as e:
            anotar('servidor', f'{rota}: {type(e).__name__}: {str(e)[:200]}')
            r, status = {'erro': 'Não consegui guardar.'}, 500
        self._bytes(json.dumps(r, ensure_ascii=False).encode(), 'application/json; charset=utf-8', status, {'Access-Control-Allow-Origin': garimpo.ORIGEM, 'Vary': 'Origin'})

    def do_OPTIONS(self):
        """A pergunta que o navegador faz antes do POST. Só a extensão recebe um sim."""
        if not self._casa():
            return
        self.close_connection = True
        if not self._da_extensao(urlsplit(self.path).path):
            return self._json({'erro': 'Pedido não aceito.'}, 403)
        rede = {'Access-Control-Allow-Private-Network': 'true'} if self.headers.get('Access-Control-Request-Private-Network') == 'true' else {}
        self._bytes(b'', 'text/plain', 200, {'Access-Control-Allow-Origin': garimpo.ORIGEM, 'Access-Control-Allow-Methods': 'POST', 'Access-Control-Allow-Headers': 'content-type, x-garimpo', 'Vary': 'Origin', **rede})

    def _voz(self, tam):
        """Trecho de fala da revisão. O corpo é o áudio, por isso não passa pelo limite de texto."""
        self.close_connection = True
        if self.headers.get('Origin') not in (f'http://127.0.0.1:{PORTA}', f'http://localhost:{PORTA}') \
                or not secrets.compare_digest(self.headers.get('X-Painel', ''), TOKEN):
            return self._json({'erro': 'O painel foi reiniciado. Recarregue a página (F5).'}, 403)
        if not 0 < tam <= voz.LIMITE:
            return self._json({'erro': 'Áudio grande demais.'}, 413)
        try:
            self._json(voz.transcrever(self.rfile.read(tam), parse_qs(urlsplit(self.path).query).get('chave', [''])[0]))
        except fila.Recusa as e:
            self._json({'erro': str(e)}, 400)
        except Exception as e:
            anotar('servidor', f'/api/voz: {type(e).__name__}: {str(e)[:200]}')
            self._json({'erro': 'Não consegui passar a fala para texto. Tente de novo.'}, 500)

    def do_POST(self):
        if not self._casa():
            return
        if urlsplit(self.path).path.startswith('/ext/'):
            return self._ext()
        tam = int(self.headers.get('Content-Length') or 0)
        if urlsplit(self.path).path == '/api/voz':
            return self._voz(tam)
        if tam > 200_000:
            self.close_connection = True
            return self._json({'erro': 'Texto grande demais.'}, 413)
        corpo = self.rfile.read(tam)
        if self.headers.get('Origin') not in (f'http://127.0.0.1:{PORTA}', f'http://localhost:{PORTA}') \
                or not secrets.compare_digest(self.headers.get('X-Painel', ''), TOKEN):
            return self._json({'erro': 'O painel foi reiniciado. Recarregue a página (F5).'}, 403)
        rota = urlsplit(self.path).path
        acao = ACOES.get(rota)
        if not acao:
            return self._json({'erro': 'Ação desconhecida.'}, 404)
        try:
            r = acao(json.loads(corpo)) or {}
            if not rota.startswith(('/api/garimpo_', '/api/previas', '/api/avisos_vistos', '/api/replicar', '/api/trello_', '/api/voz_', '/api/whats_')):  # o garimpo, o sino e o Trello não mudam as pastas: não faz reler tudo
                _guardado[0], _mexeu[0] = 0, time.time()
            self._json(r if isinstance(r, dict) else {})
        except (fila.Recusa, Falha) as e:
            self._json({'erro': str(e)}, 400)
        except (KeyError, ValueError, TypeError, AttributeError) as e:
            self._json({'erro': f'Pedido incompleto ({type(e).__name__}).'}, 400)
        except Exception as e:
            anotar('servidor', f'{self.path}: {type(e).__name__}: {str(e)[:200]}')
            self._json({'erro': f'Não consegui: {type(e).__name__}. Ficou anotado no registro.'}, 500)


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # no Windows, reusar deixaria dois painéis postando ao mesmo tempo

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, *a):
        pass


def _adianta_quadros():
    """Tira os quadros das telas antes de alguém pedir, um por vez, para a lista abrir pronta."""
    while True:
        for v in list(fontes.ultimos):
            if v.get('chave'):
                fila.miniatura(fontes.caminho_de(v['chave']))
        time.sleep(20)


def servir():
    s = Servidor(('127.0.0.1', PORTA), Pedido)  # falha se já houver painel aberto, antes de ligar o carteiro
    carteiro.ligar()
    garimpo.religar()
    zap.religar()
    threading.Thread(target=_adianta_quadros, daemon=True).start()
    s.serve_forever()

"""Espelho dos canais e páginas: nome, foto, inscritos e números de cada um, lidos sozinhos de tempos em tempos.

YouTube conectado: os números pela API a cada 2 minutos. Sem conexão: a página pública do canal, a cada 30 minutos.
Facebook conectado: uma página por vez, cada uma a cada 10 minutos, porque a Meta dá pouco uso a página pequena.
Sem conexão com o Facebook não há número: a tela mostra só o que a agenda sabe."""
import hashlib
import html
import json
import re
import time
from urllib.parse import urlsplit

from . import carteiro, facebook, postados, youtube
from .base import CANAIS, DADOS, banco
from .rede import Falha

ESQUEMA = 'CREATE TABLE IF NOT EXISTS lugares(canal TEXT PRIMARY KEY, lido REAL NOT NULL, dados TEXT NOT NULL);'
CANAL_YT = 'https://www.youtube.com/channel/'
CADA_PUBLICA, CADA_ENVIOS, CADA_PAGINA = 1800, 600, 600
FOTOS = ('.googleusercontent.com', '.ggpht.com', '.fbcdn.net', '.fbsbx.com')  # de onde vem foto de canal e de página
_vez, _espera = {}, {}  # (o quê, canal) -> hora da última tentativa; app do Google, 'facebook' ou uma página -> até quando dar folga


def _da_rede(rede):
    return [i for i, c in CANAIS.items() if c['rede'] == rede]


def _livres(rede):
    return [c for c in carteiro._livres() if CANAIS[c]['rede'] == rede]


def lugares():
    with banco() as b:
        b.executescript(ESQUEMA)
        return {l['canal']: {**json.loads(l['dados']), 'lido': l['lido']} for l in b.execute('SELECT * FROM lugares')}


def _guardar(canal, novo, fonte):
    """Campo que não veio nesta leitura não apaga o que já se sabia."""
    com = {k: v for k, v in novo.items() if v is not None}
    antes = lugares().get(canal, {})
    antes.pop('lido', None)
    with banco() as b:
        b.execute('INSERT OR REPLACE INTO lugares VALUES(?,?,?)', (canal, time.time(), json.dumps({**antes, **com, 'fonte': fonte}, ensure_ascii=False)))


def _venceu(chave, cada):
    if _vez.get(chave, 0) > time.time() - cada:
        return False
    _vez[chave] = time.time()
    return True


def _tropeco(canal, e):
    """Login caído avisa o dono; limite de uso só faz a leitura esperar, sem segurar os envios.

    A folga vale só para quem bateu no limite: no YouTube, os canais do mesmo app; no Facebook, a página, a não ser que o limite seja do app inteiro (4)."""
    if e.login:
        carteiro._pausar(canal, e)
    elif e.passageira:
        yt = CANAIS[canal]['rede'] == 'youtube'
        geral = yt or not e.codigo or e.motivo == 4
        _espera[youtube.app(canal)[0] if yt else 'facebook' if geral else canal] = time.time() + (120 if not e.codigo else 900 if geral or e.codigo >= 500 else 3600)
    return e


# ---------- YouTube ----------

def ler_youtube():
    """Todos os canais do YouTube de uma vez: 2 unidades da cota por leitura. A lista de envios de cada canal, com os agendados, a cada 10 minutos."""
    erro, fora = None, set()
    com = lambda: [c for c in _livres('youtube') if c not in fora and _espera.get(youtube.app(c)[0], 0) <= time.time()]
    for c in com():
        if _espera.get(youtube.app(c)[0], 0) <= time.time() and _venceu(('envios', c), CADA_ENVIOS):
            try:
                linhas = youtube.envios(c)
            except Falha as e:  # um canal com problema não segura os outros
                erro = _tropeco(c, e)
                fora.add(c)
                continue
            postados.da_api(c, linhas)
            _guardar(c, {'envios_em': time.time(), 'agendados': sorted(({'id': x['id'], 'titulo': x['titulo'], 'quando': x['agendado'], 'link': x['url']} for x in linhas if x.get('agendado')), key=lambda x: x['quando'])}, 'api')
    while com():
        c = com()[0]
        try:
            canais, videos = youtube.ao_vivo(c, _da_rede('youtube'), [i for _, i in postados.recentes(_da_rede('youtube'), 50)])
        except Falha as e:  # a chave de outro canal lê os mesmos números
            erro = _tropeco(c, e)
            fora.add(c)
            continue
        for c, x in canais.items():
            _guardar(c, x, 'api')
            postados.da_api(c, [v for v in videos if v['canal'] == c])
        break
    if erro:
        raise erro


def _numero(t):
    """"1,23 mil" vira 1230: a página pública arredonda."""
    m = re.fullmatch(r'([\d.,]+)\s*(mil|mi|bi)?', t.replace('\xa0', ' ').strip())
    return round(float(m[1].replace('.', '').replace(',', '.')) * {'mil': 1e3, 'mi': 1e6, 'bi': 1e9}.get(m[2], 1)) if m else None


def _da_pagina(t):
    def pega(rx):
        m = re.search(rx, t)
        return html.unescape(m[1]) if m else None
    ins = pega(r'"([\d.,]+(?:\s(?:mil|mi|bi))?)(?:\sde)?\sinscritos?[",]')
    # A página também cita outros canais: a contagem de vídeos só vale ao lado dos inscritos deste.
    vid = ins and pega(r'"' + re.escape(ins) + r'(?:\sde)?\sinscritos?, ([\d.,]+(?:\s(?:mil|mi))?|Um)\sv[ií]deos?"')
    vid = '1' if vid == 'Um' else vid
    return {'nome': pega(r'<meta property="og:title" content="([^"]*)"'), 'foto': pega(r'<meta property="og:image" content="(https://[^"]*)"'),
            'arroba': pega(r'"vanityChannelUrl":"https?://www\.youtube\.com/(@[^"]+)"'), 'inscritos': ins and _numero(ins), 'videos': vid and _numero(vid)}


def ler_publica():
    """Um canal do YouTube sem conexão por vez, pela página que qualquer pessoa vê."""
    lidos = lugares()
    for c in _da_rede('youtube'):
        x = lidos.get(c, {})
        fresca = x.get('fonte') == 'api' and x['lido'] > time.time() - 3600
        if not fresca and x.get('lido', 0) < time.time() - CADA_PUBLICA and _venceu(('publica', c), CADA_PUBLICA):
            novo = _da_pagina(postados._baixar(CANAL_YT + CANAIS[c]['youtube_id'] + '?hl=pt-BR').decode('utf-8', 'replace'))
            if novo['nome']:
                _guardar(c, novo, 'publica')
            return


def ler_feed():
    """A lista pública atrasa até 15 minutos: não passa por cima do canal que teve os envios lidos agora pela API.
    Canal não conectado continua aqui, mesmo com os números vindos da chave de outro: é a lista pública que descobre vídeo novo dele."""
    postados.ler_publico({c for c, x in lugares().items() if x.get('envios_em', 0) > time.time() - 1200})


# ---------- Facebook ----------

def ler_facebook():
    if _espera.get('facebook', 0) > time.time():
        return
    for c in sorted(_livres('facebook'), key=lambda c: _vez.get(('pagina', c), 0)):  # quem espera há mais tempo vai primeiro
        if _espera.get(c, 0) < time.time() and _venceu(('pagina', c), CADA_PAGINA):
            try:
                pagina, videos, uso = facebook.ao_vivo(c)
            except Falha as e:
                raise _tropeco(c, e)
            _guardar(c, pagina, 'api')
            postados.da_api(c, videos)
            if uso >= 60:  # a Meta já contou mais da metade do que esta página pode gastar
                _espera[c] = time.time() + 3600
            return


# ---------- para a tela ----------

def _marca(url):
    """A foto mudou? Sem a parte depois do ?, que a Meta troca toda hora na mesma foto."""
    return hashlib.sha1(url.split('?')[0].encode()).hexdigest()[:12]


def foto(canal):
    """Foto do canal guardada no computador. Só baixa dos servidores de imagem do Google e da Meta."""
    url = lugares().get(canal, {}).get('foto') if canal in CANAIS else None
    u = urlsplit(url or '')
    if u.scheme != 'https' or not (u.hostname or '').endswith(FOTOS):
        return None
    f = DADOS / 'fotos' / f'canal-{canal}-{_marca(url)}.jpg'
    if not f.is_file():
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            b = postados._baixar(re.sub(r'=s\d+', '=s176', url) if 'google' in u.hostname else url)
        except OSError:
            return None
        for velha in f.parent.glob(f'canal-{canal}-*.jpg'):
            velha.unlink(missing_ok=True)
        f.write_bytes(b)
    return f


def tela():
    r = {}
    for c, x in lugares().items():
        if c in CANAIS:
            url = x.pop('foto', None)
            x.pop('envios_em', None)  # hora de leitura não é novidade para a tela
            r[c] = {**x, 'foto': _marca(url) if url else ''}
    return {'lugares': r, **postados.ritmo()}


def ligar():
    return [(ler_youtube, 120), (ler_facebook, 20)]


def ligar_publico():
    return [(ler_feed, 300), (ler_publica, 40)]

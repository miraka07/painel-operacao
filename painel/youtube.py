"""YouTube pela API oficial: conectar canal, postar, capa, comentário e métricas."""
import base64
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import time
import urllib.parse
from pathlib import Path

from . import chaves
from .base import CANAIS, DADOS, gravar
from .rede import Falha, pedir

AUTH = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN = 'https://oauth2.googleapis.com/token'
API = 'https://youtube.googleapis.com/youtube/v3'
ENVIO = 'https://www.googleapis.com/upload/youtube/v3'
CAPA = 'https://youtube.googleapis.com/upload/youtube/v3/thumbnails/set'
ANALISE = 'https://youtubeanalytics.googleapis.com/v2/reports'
ESCOPOS = ['youtube.force-ssl', 'youtube.readonly', 'yt-analytics.readonly']
_acesso, _pendentes = {}, {}
_login = {}  # canal: como está o login agora, para a tela contar a mesma história que a janela do Google
VALE = 900


def app(canal):
    """App do Google deste canal ou, se não houver, o geral. No modo Pessoal cada conta Google tem o seu."""
    for fim in ('_' + canal.upper(), ''):
        par = chaves.ler('PAINEL_GOOGLE_ID' + fim), chaves.ler('PAINEL_GOOGLE_SEGREDO' + fim)
        if all(par):
            return par
    return '', ''


def _chave(canal):
    """A autorização só vale com o app que a pediu: trocou o app, o canal volta a aparecer desconectado."""
    dono, _, chave = chaves.ler(f'PAINEL_YT_{canal.upper()}').partition('|')
    return chave if dono and dono == app(canal)[0] else ''


def ligado(canal):
    return bool(_chave(canal))


def _validades():
    try:
        d = json.loads((DADOS / 'logins-google.json').read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def vence(canal):
    """Quando o login deste canal vence, se o Google disse. App em teste vence em 7 dias. 0: sem data."""
    v = _validades().get(canal)
    return v if isinstance(v, (int, float)) else 0


def login(canal):
    """O login que está em curso: aberto, venceu ou erro, com o motivo. Vazio quando não há nenhum."""
    x = _login.get(canal)
    if not x:
        return None
    return {**x, 'estado': 'venceu'} if x['estado'] == 'aberto' and time.time() - x['em'] > VALE else dict(x)


def _marcar(canal, estado, texto=''):
    _login[canal] = {'estado': estado, 'texto': texto, 'em': time.time()}


def cancelou(estado):
    """A pessoa fechou a porta na tela do Google. Devolve o canal, para oferecer de novo."""
    canal = _pendentes.pop(estado, (None,))[0]
    if canal:
        _marcar(canal, 'erro', 'O Google voltou sem a autorização.')
    return canal


def do_estado(estado):
    return _pendentes.get(estado, (None,))[0]


def terminar(estado, codigo):
    canal = do_estado(estado)
    try:
        r = _terminar(estado, codigo)
    except Falha as e:
        if canal:
            _marcar(canal, 'erro', str(e))
        raise
    except (OSError, ValueError, KeyError):
        if canal:
            _marcar(canal, 'erro', 'A internet falhou na volta do Google. Tente de novo.')
        raise Falha('A internet falhou na volta do Google. Tente de novo.') from None
    _login.pop(canal, None)
    return r


def comecar(canal, volta):
    if CANAIS.get(canal, {}).get('rede') != 'youtube' or not all(app(canal)):
        raise Falha('Salve primeiro o ID e a chave do app do Google em Conexões.')
    verif, estado = secrets.token_urlsafe(64), secrets.token_urlsafe(24)
    _pendentes[estado] = (canal, verif, volta, time.time())
    _marcar(canal, 'aberto')
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verif.encode()).digest()).rstrip(b'=').decode()
    return AUTH + '?' + urllib.parse.urlencode({
        'client_id': app(canal)[0], 'redirect_uri': volta, 'response_type': 'code', 'state': estado, 'access_type': 'offline',
        'scope': ' '.join('https://www.googleapis.com/auth/' + e for e in ESCOPOS),
        'code_challenge': desafio, 'code_challenge_method': 'S256', 'prompt': 'select_account consent'})  # sem login_hint: com ele o Google pode pular a lista de canais


def _terminar(estado, codigo):
    canal, verif, volta, em = _pendentes.pop(estado, (None, None, None, 0))
    if not canal or time.time() - em > VALE:
        raise Falha('Esta autorização venceu. Volte ao painel e clique em Conectar de novo.')
    cid, seg = app(canal)
    _, _, t = pedir('POST', TOKEN, form={'client_id': cid, 'client_secret': seg, 'code': codigo, 'code_verifier': verif,
                                       'grant_type': 'authorization_code', 'redirect_uri': volta})
    faltam = [e for e in ESCOPOS if e not in t.get('scope', '')]
    if faltam or not t.get('refresh_token'):
        raise Falha('Faltou marcar todas as permissões na tela do Google. Conecte de novo e marque todas.')
    _, _, r = pedir('GET', API + '/channels', {'part': 'id,snippet', 'mine': 'true'}, headers={'Authorization': 'Bearer ' + t['access_token']})
    veio = (r.get('items') or [{}])[0]
    # O canal que a pessoa escolheu no Google é o que vale: o painel reconhece pelo ID e grava no lugar certo.
    pediu, canal = canal, next((i for i, k in CANAIS.items() if k['rede'] == 'youtube' and veio.get('id') and k.get('youtube_id') == veio['id']), None)
    if not canal or app(canal)[0] != cid:
        nome = veio.get('snippet', {}).get('title', 'nenhum canal')
        raise Falha(f'O Google devolveu "{nome}", que não está na lista de canais do painel. Nada foi salvo. Tente de novo e escolha outro canal.')
    _login.pop(pediu, None)
    chaves.guardar(f'PAINEL_YT_{canal.upper()}', f'{cid}|{t["refresh_token"]}')
    _acesso.pop(canal, None)
    dura = t.get('refresh_token_expires_in')
    try:  # só a data, nunca a chave; sem ela o login vale do mesmo jeito
        gravar(DADOS / 'logins-google.json', json.dumps({**_validades(), canal: time.time() + dura if isinstance(dura, (int, float)) and dura > 0 else 0}))
    except OSError:
        pass
    return canal


def _cab(canal):
    v = _acesso.get(canal)
    if not v or v[1] < time.time() + 120:
        cid, seg = app(canal)
        try:
            _, _, t = pedir('POST', TOKEN, form={'client_id': cid, 'client_secret': seg, 'grant_type': 'refresh_token',
                                               'refresh_token': _chave(canal)})
        except Falha as e:
            if e.dados.get('error') == 'invalid_grant':
                raise Falha(f'A autorização de {CANAIS[canal]["nome"]} venceu. Reconecte em Conexões.', dados=e.dados) from None
            raise e.com(True) from None  # ainda não enviamos nada
        v = _acesso[canal] = (t['access_token'], time.time() + t.get('expires_in', 3000))
    return {'Authorization': 'Bearer ' + v[0]}


def _iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def enviar(p):
    """Sobe o vídeo. Com horário, o próprio YouTube publica na hora marcada, mesmo com o PC desligado."""
    c = CANAIS[p['canal']]
    try:  # antes de cada envio, confere de novo se a chave é mesmo deste canal
        _, _, r = pedir('GET', API + '/channels', {'part': 'id', 'mine': 'true'}, headers=_cab(p['canal']))
    except Falha as e:
        raise e.com(True) from None
    if (r.get('items') or [{}])[0].get('id') != c['youtube_id']:
        raise Falha(f'A chave salva não é do canal {c["nome"]}. Reconecte em Conexões.')
    tam = os.path.getsize(p['arquivo'])
    status = {'privacyStatus': 'private' if p['quando'] else 'public', 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': bool(p['ia'])}
    if p['quando']:
        status['publishAt'] = _iso(p['quando'])
    meta = {'snippet': {'title': p['titulo'], 'description': p['descricao'], 'tags': json.loads(p['tags']), 'categoryId': c.get('categoria', '24'),
                        'defaultLanguage': 'es' if c['lingua'] == 'ES' else 'pt-BR'}, 'status': status}
    try:
        _, hs, _ = pedir('POST', ENVIO + '/videos', {'uploadType': 'resumable', 'part': 'snippet,status'}, corpo=meta,
                         headers={**_cab(p['canal']), 'X-Upload-Content-Length': str(tam), 'X-Upload-Content-Type': 'video/mp4'})
    except Falha as e:
        raise e.com(True) from None  # abrir a sessão não cria vídeo
    sessao, inicio, video, duvida = hs['Location'], 0, None, False
    for tentativa in range(7):
        try:
            with open(p['arquivo'], 'rb') as f:
                f.seek(inicio)
                h = {**_cab(p['canal']), 'Content-Type': 'video/mp4', 'Content-Length': str(tam - inicio)}
                if inicio:
                    h['Content-Range'] = f'bytes {inicio}-{tam - 1}/{tam}'
                _, _, video = pedir('PUT', sessao, dados=f, headers=h, tempo=120)
            break
        except Falha as e:
            if e.certeza:  # recusa clara só vale se nenhuma tentativa anterior pode ter terminado
                raise e.com(not duvida) from None
            duvida = True
            time.sleep(min(60, 2 ** tentativa))
            try:  # pergunta ao YouTube quanto chegou; 200/201 = já tinha terminado, não sobe de novo
                cod, hs, j = pedir('PUT', sessao, dados=b'', headers={**_cab(p['canal']), 'Content-Length': '0', 'Content-Range': f'bytes */{tam}'}, aceita=(308,))
                if cod != 308:
                    video = j
                    break
                inicio, duvida = int(hs['Range'].rsplit('-', 1)[1]) + 1 if hs.get('Range') else 0, False
                duvida = inicio >= tam  # chegou tudo e ele não confirmou: não dá para dizer que não saiu
            except Falha as e2:
                if e2.codigo == 404:
                    raise Falha('O envio caiu e o YouTube não diz se terminou.', certeza=False) from None
    if not video and not duvida:  # o próprio YouTube disse que o envio está pela metade: nenhum vídeo foi criado
        raise Falha('O envio caiu várias vezes no meio.', passageira=True)
    if not video or not video.get('id'):
        raise Falha('O envio caiu várias vezes e não sei se o vídeo chegou.', certeza=False)
    st = video.get('status') or {}
    aviso = 'O YouTube recebeu o vídeo, mas não confirmou o horário marcado. Confira no Studio.' if p['quando'] and st and not st.get('publishAt') else ''
    return {'remoto': video['id'], 'url': f'https://youtube.com/shorts/{video["id"]}', 'estado': 'agendada' if p['quando'] else 'publicada', 'aviso': aviso}


def achar(canal, link):
    """O id do vídeo no link (do YouTube ou do Studio), conferido: tem de ser deste canal."""
    m = re.search(r'(?:shorts/|video/|youtu\.be/|[?&]v=)([\w-]{11})(?![\w-])', link)
    if not m:
        raise Falha('Não reconheci esse link. Cole o endereço do vídeo no YouTube ou no Studio.')
    _, _, r = pedir('GET', API + '/videos', {'part': 'snippet', 'id': m[1]}, headers=_cab(canal))
    if (r.get('items') or [{}])[0].get('snippet', {}).get('channelId') != CANAIS[canal]['youtube_id']:
        raise Falha(f'Esse vídeo não é do canal {CANAIS[canal]["nome"]}.')
    return m[1], f'https://youtube.com/shorts/{m[1]}'


def conferir(p):
    """Olha como o vídeo está lá. Devolve estado, se já dá para pôr a capa e um aviso, se houver."""
    _, _, r = pedir('GET', API + '/videos', {'part': 'status,processingDetails', 'id': p['remoto']}, headers=_cab(p['canal']))
    if not r.get('items'):
        return {'estado': p['estado'], 'pronto': False, 'aviso': 'O vídeo não aparece mais no canal. Confira no YouTube.'}
    s, proc = r['items'][0]['status'], r['items'][0].get('processingDetails', {}).get('processingStatus')
    publico, aviso = s.get('privacyStatus') == 'public', ''
    # "terminated" não é recusa: o YouTube só não guarda mais os dados do processamento.
    if not publico and (s.get('uploadStatus') in ('rejected', 'failed') or proc == 'failed'):
        return {'estado': 'erro', 'pronto': False, 'aviso': '', 'erro': f'O YouTube recusou o vídeo: {s.get("rejectionReason") or s.get("failureReason") or proc}'}
    if not publico and p['quando'] and p['quando'] < time.time() - 900:
        aviso = f'Passou do horário e o vídeo continua "{s.get("privacyStatus")}". Confira no Studio.'
    if not publico and not p['quando']:
        aviso = f'O YouTube deixou o vídeo como "{s.get("privacyStatus")}". Confira no Studio.'
    return {'estado': 'publicada' if publico else 'agendada', 'pronto': proc in ('succeeded', 'terminated') or s.get('uploadStatus') == 'processed', 'publico': publico, 'aviso': aviso}


def por_capa(p):
    tipo = 'image/png' if p['capa'].lower().endswith('.png') else 'image/jpeg'
    pedir('POST', CAPA, {'videoId': p['remoto'], 'uploadType': 'media'}, dados=Path(p['capa']).read_bytes(),
          headers={**_cab(p['canal']), 'Content-Type': tipo}, tempo=180)


def comentar(p):
    pedir('POST', API + '/commentThreads', {'part': 'snippet'}, headers=_cab(p['canal']),
          corpo={'snippet': {'videoId': p['remoto'], 'topLevelComment': {'snippet': {'textOriginal': p['comentario']}}}})


def _linha(v):
    e, s = v.get('statistics', {}), v.get('status', {})
    n = lambda k: int(e[k]) if k in e else None
    return {'id': v['id'], 'titulo': v['snippet']['title'], 'url': f'https://youtube.com/shorts/{v["id"]}', 'publicado': v['snippet']['publishedAt'],
            'privacidade': s.get('privacyStatus', 'public'), 'views': n('viewCount'), 'curtidas': n('likeCount'), 'comentarios': n('commentCount'),
            'agendado': dt.datetime.fromisoformat(s['publishAt'].replace('Z', '+00:00')).timestamp() if s.get('publishAt') and s.get('privacyStatus') == 'private' else None}


def _envios(canal, h, quantos=50):
    _, _, lista = pedir('GET', API + '/playlistItems', {'part': 'contentDetails', 'playlistId': 'UU' + CANAIS[canal]['youtube_id'][2:], 'maxResults': quantos}, headers=h)
    return [i['contentDetails']['videoId'] for i in lista.get('items', [])]


def envios(canal):
    """Os 50 envios mais novos, com os que estão agendados: só o dono do canal enxerga esses. 2 unidades da cota."""
    h = _cab(canal)
    ids = _envios(canal, h)
    if not ids:
        return []
    _, _, vs = pedir('GET', API + '/videos', {'part': 'snippet,statistics,status', 'id': ','.join(ids)}, headers=h)
    return [_linha(v) for v in vs.get('items', [])]


def ao_vivo(com, canais, ids):
    """Números de agora de todos os canais e de até 50 vídeos, com a chave de um deles. 2 unidades da cota."""
    h, donos = _cab(com), {CANAIS[c]['youtube_id']: c for c in canais}
    _, _, r = pedir('GET', API + '/channels', {'part': 'snippet,statistics', 'id': ','.join(donos), 'maxResults': 50}, headers=h)
    vs = pedir('GET', API + '/videos', {'part': 'snippet,statistics', 'id': ','.join(ids[:50])}, headers=h)[2] if ids else {}
    lidos = {}
    for x in r.get('items', []):
        s, e = x.get('snippet', {}), x.get('statistics', {})
        if x['id'] in donos:
            lidos[donos[x['id']]] = {'nome': s.get('title'), 'foto': (s.get('thumbnails', {}).get('medium') or s.get('thumbnails', {}).get('default') or {}).get('url'), 'arroba': s.get('customUrl'),
                                     'inscritos': int(e['subscriberCount']) if 'subscriberCount' in e and not e.get('hiddenSubscriberCount') else None,
                                     'views': int(e['viewCount']) if 'viewCount' in e else None, 'videos': int(e['videoCount']) if 'videoCount' in e else None}
    return lidos, [{**_linha(v), 'canal': donos[v['snippet']['channelId']]} for v in vs.get('items', []) if v['snippet'].get('channelId') in donos]


def metricas(canal, dias=90):
    """Contagem atual (Data API) somada à retenção (Analytics, que atrasa de 2 a 3 dias)."""
    h = _cab(canal)
    ids = _envios(canal, h)
    if not ids:
        return []
    _, _, vs = pedir('GET', API + '/videos', {'part': 'snippet,statistics,status', 'id': ','.join(ids)}, headers=h)
    hoje = dt.date.today()
    nomes = ['engagedViews', 'averageViewDuration', 'averageViewPercentage', 'subscribersGained', 'shares']
    pergunta = {'ids': 'channel==MINE', 'startDate': str(hoje - dt.timedelta(days=dias)), 'endDate': str(hoje), 'dimensions': 'video',
                'metrics': 'views,' + ','.join(nomes), 'sort': '-views', 'maxResults': 200}
    try:
        _, _, a = pedir('GET', ANALISE, {**pergunta, 'filters': 'video==' + ','.join(ids)}, headers=h)
    except Falha as e:
        if e.codigo != 400:
            raise
        _, _, a = pedir('GET', ANALISE, pergunta, headers=h)  # combinação recusada: pega os 200 mais vistos
    fundo = {l[0]: dict(zip([c['name'] for c in a['columnHeaders']], l)) for l in a.get('rows') or []}
    saida = []
    for v in vs.get('items', []):
        x = fundo.get(v['id'], {})
        saida.append({**_linha(v), 'engajadas': x.get('engagedViews'), 'tempo_medio': x.get('averageViewDuration'), 'retencao': x.get('averageViewPercentage'),
                      'seguidores': x.get('subscribersGained'), 'compartilhadas': x.get('shares')})
    return saida


def retencao(canal, video):
    """Curva de retenção: 100 pontos, de 1% a 100% do vídeo."""
    hoje = dt.date.today()
    _, _, a = pedir('GET', ANALISE, {'ids': 'channel==MINE', 'startDate': str(hoje - dt.timedelta(days=365)), 'endDate': str(hoje),
                                    'dimensions': 'elapsedVideoTimeRatio', 'filters': f'video=={video}', 'metrics': 'audienceWatchRatio,relativeRetentionPerformance'}, headers=_cab(canal))
    return [{'ponto': l[0], 'assistindo': l[1], 'comparado': l[2]} for l in a.get('rows', [])]

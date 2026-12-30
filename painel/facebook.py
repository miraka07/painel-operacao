"""Facebook pela API oficial (Graph): achar as páginas, postar reel, capa, comentário e métricas."""
import json
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.parse
from pathlib import Path

from . import chaves
from .base import CANAIS, CONTAS, DADOS, gravar
from .rede import Falha, pedir

G = 'https://graph.facebook.com/v27.0'
ENTRAR = 'https://www.facebook.com/v27.0/dialog/oauth'
PRECISA = {'pages_show_list', 'pages_read_engagement', 'pages_manage_posts', 'pages_manage_engagement', 'pages_read_user_content', 'read_insights'}
METRICAS = ['fb_reels_total_plays', 'blue_reels_play_count', 'post_video_avg_time_watched', 'post_video_followers', 'post_video_social_actions']

_pendentes, _trava = {}, threading.Lock()


def app():
    return chaves.ler('PAINEL_META_ID'), chaves.ler('PAINEL_META_SEGREDO')


def _paginas():
    try:
        return json.loads((DADOS / 'paginas.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def ligado(canal):
    return bool(_paginas().get(canal) and chaves.ler(f'PAINEL_FB_{canal.upper()}'))


def nota(canal):
    p = _paginas().get(canal)
    if not p:
        return ''
    if p.get('vence') and p['vence'] < time.time() + 10 * 86400:
        return f'A autorização vence em {time.strftime("%d/%m", time.localtime(p["vence"]))}. Entre de novo antes disso.'
    return ''


def vence(canal):
    return _paginas().get(canal, {}).get('vence') or 0


def _norma(t):
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', t).encode('ascii', 'ignore').decode().lower())


def perfil(canal):
    """Nome do perfil do Facebook que ligou esta página."""
    return _paginas().get(canal, {}).get('perfil', '')


def comecar(conta, volta):
    """Endereço da tela de login do Facebook para um dos perfis. Cada perfil entra uma vez e só mexe nas próprias páginas."""
    if CONTAS.get(conta, {}).get('rede') != 'facebook' or not all(app()):
        raise Falha('Salve primeiro o ID e a chave do app da Meta em Conexões.')
    estado = secrets.token_urlsafe(24)
    _pendentes[estado] = (conta, volta, time.time())
    return ENTRAR + '?' + urllib.parse.urlencode({'client_id': app()[0], 'redirect_uri': volta, 'state': estado, 'response_type': 'code',
                                                 'scope': ','.join(sorted(PRECISA)), 'auth_type': 'rerequest'})


def terminar(estado, codigo):
    conta, volta, em = _pendentes.pop(estado, (None, None, 0))
    if not conta or time.time() - em > 900:
        raise Falha('Este login venceu. Volte ao painel e clique em Entrar de novo.')
    cid, seg = app()
    _, _, t = pedir('GET', G + '/oauth/access_token', {'client_id': cid, 'client_secret': seg, 'redirect_uri': volta, 'code': codigo})
    return conectar(t['access_token'], conta)


def _da_operacao(paginas):
    """Casa cada canal com a página certa. Nome igual ganha de nome parecido; na dúvida, não liga nenhuma."""
    certas, duvidas = [], []
    for c in (c for c in CANAIS.values() if c['rede'] == 'facebook'):
        iguais = [p for p in paginas if _norma(p['name']) == _norma(c['nome'])]
        achou = iguais or [p for p in paginas if _norma(p['name']).startswith(_norma(c['nome']))]
        if len(achou) > 1:
            duvidas.append(f'{c["nome"]}: este perfil tem {len(achou)} páginas com esse nome')
        elif achou:
            certas.append((c, achou[0]))
    return certas, duvidas


def conectar(token, conta=''):
    """Troca o token curto do dono pelos tokens de cada página e guarda só os das páginas da operação. Não toca nas páginas dos outros perfis."""
    cid, seg = app()
    if not (cid and seg):
        raise Falha('Salve primeiro o ID e a chave do app da Meta.')
    _, _, longo = pedir('GET', G + '/oauth/access_token', {'grant_type': 'fb_exchange_token', 'client_id': cid, 'client_secret': seg, 'fb_exchange_token': token})
    paginas, depois = [], None
    while True:
        _, _, r = pedir('GET', G + '/me/accounts', {'fields': 'id,name,access_token,tasks', 'limit': 100, **({'after': depois} if depois else {})},
                        headers={'Authorization': 'Bearer ' + longo['access_token']})
        paginas += r.get('data', [])
        depois = r.get('paging', {}).get('cursors', {}).get('after') if r.get('paging', {}).get('next') else None
        if not depois:
            break
    _, _, eu = pedir('GET', G + '/me', {'fields': 'name'}, headers={'Authorization': 'Bearer ' + longo['access_token']})
    certas, problemas = _da_operacao(paginas)
    salvas, fracas, antes, novas = [], [], _paginas(), {}
    for canal, pg in certas:
        if antes.get(canal['id'], {}).get('id', pg['id']) != pg['id']:
            problemas.append(f'{pg["name"]}: já existe outra página ligada com esse nome')
            continue
        _, _, d = pedir('GET', G + '/debug_token', {'input_token': pg['access_token'], 'access_token': f'{cid}|{seg}'})
        d = d.get('data', {})
        faltam = PRECISA - set(d.get('scopes', []))
        if faltam or 'CREATE_CONTENT' not in pg.get('tasks', []):
            problemas.append(f'{pg["name"]}: faltou {", ".join(sorted(faltam)) or "poder de criar conteúdo na página"}')
            continue
        chaves.guardar(f'PAINEL_FB_{canal["id"].upper()}', pg['access_token'])
        novas[canal['id']] = {'id': pg['id'], 'nome': pg['name'], 'vence': d.get('expires_at') or 0, 'perfil': eu.get('name', '')}
        salvas.append(pg['name'])
        if falta := [n for t, n in (('MODERATE', 'comentar'), ('ANALYZE', 'ler métricas')) if t not in pg['tasks']]:
            fracas.append(f'{pg["name"]} (não vai {" nem ".join(falta)})')
    with _trava:  # dois perfis entrando juntos não apagam um ao outro
        DADOS.mkdir(parents=True, exist_ok=True)
        gravar(DADOS / 'paginas.json', json.dumps({**_paginas(), **novas}, ensure_ascii=False, indent=1))
    quem = f' ({eu["name"]})' if eu.get('name') else ''
    if not salvas and not problemas:
        raise Falha(f'Este perfil{quem} não administra nenhuma página da operação, ou as páginas não foram marcadas ao gerar o token.')
    vieram = {c['id'] for c, _ in certas}
    faltou = [CANAIS[i]['nome'] for i in CONTAS.get(conta, {}).get('canais', []) if i not in vieram]
    return ' '.join(([f'Conectadas: {", ".join(salvas)}{quem}.'] if salvas else [])
                    + ([f'Não vieram deste perfil: {", ".join(faltou)}. Entre de novo e marque essas páginas, ou use o perfil que cuida delas.'] if faltou else []) + ([f'Com problema: {"; ".join(problemas)}.'] if problemas else [])
                    + ([f'Perfil com pouco poder em: {"; ".join(fracas)}. Dê acesso total à página.'] if fracas else []))


def _acesso(canal):
    return _paginas()[canal]['id'], {'Authorization': 'Bearer ' + chaves.ler(f'PAINEL_FB_{canal.upper()}')}


def enviar(p, anotar_id=lambda i: None):
    """Três passos: abrir, subir o arquivo, publicar. Até o terceiro passo nada fica visível."""
    pagina, h = _acesso(p['canal'])
    try:
        _, _, r = pedir('POST', f'{G}/{pagina}/video_reels', form={'upload_phase': 'start'}, headers=h)
        vid, destino, tam = r['video_id'], r['upload_url'], os.path.getsize(p['arquivo'])
        inicio = 0
        for tentativa in range(6):
            try:
                with open(p['arquivo'], 'rb') as f:
                    f.seek(inicio)
                    pedir('POST', destino, dados=f, tempo=120, headers={
                        'Authorization': 'OAuth ' + h['Authorization'][7:], 'offset': str(inicio), 'file_size': str(tam),
                        'Content-Length': str(tam - inicio), 'Content-Type': 'application/octet-stream'})
                break
            except Falha as e:
                if e.certeza or tentativa == 5:
                    raise
                time.sleep(2 ** tentativa)
                fase = _situacao(vid, h).get('uploading_phase', {})
                if str(fase.get('status')).startswith('complete'):
                    break
                inicio = int(fase.get('bytes_transfered') or fase.get('bytes_transferred') or 0)
        aviso, capa_em = '', None
        if p['capa']:
            try:
                por_capa({**p, 'remoto': vid})
                capa_em = time.time()
            except (Falha, OSError) as e:  # passageira: o carteiro põe a capa depois
                aviso = '' if getattr(e, 'passageira', False) else f'A capa não entrou: {e}'
    except Falha as e:
        raise e.com(True) from None  # sem o passo 3 nada foi publicado
    except OSError as e:
        raise Falha(str(e)) from None
    anotar_id(vid)
    corpo = {'upload_phase': 'finish', 'video_id': vid, 'video_state': 'SCHEDULED' if p['quando'] else 'PUBLISHED',
             'description': p['descricao'], 'is_ai_generated': 'true' if p['ia'] else 'false'}
    if p['titulo']:
        corpo['title'] = p['titulo']
    if p['quando']:
        corpo['scheduled_publish_time'] = int(p['quando'])
    try:
        pedir('POST', f'{G}/{pagina}/video_reels', form=corpo, headers=h, tempo=120)
    except Falha as e:  # códigos 1 e 2 são "erro desconhecido" e "serviço fora": o reel pode ter saído
        raise e.com(e.certeza and e.motivo not in (1, 2)) from None
    return {'remoto': vid, 'url': f'https://www.facebook.com/reel/{vid}', 'estado': 'agendada', 'aviso': aviso, 'capa_em': capa_em}


def _situacao(vid, h):
    _, _, r = pedir('GET', f'{G}/{vid}', {'fields': 'status'}, headers=h)
    return r.get('status', {})


def conferir(p):
    _, h = _acesso(p['canal'])
    s = _situacao(p['remoto'], h)
    pub, geral = s.get('publishing_phase', {}), s.get('video_status')
    if geral in ('error', 'expired', 'upload_failed') or 'error' in (pub.get('status'), pub.get('publish_status')):
        motivo = next((x['errors'][0].get('message') for x in s.values() if isinstance(x, dict) and x.get('errors')), geral)
        return {'estado': 'erro', 'pronto': False, 'aviso': '', 'erro': f'O Facebook recusou o vídeo: {motivo}'}
    publico = pub.get('publish_status') == 'published'
    atrasou = not publico and (p['quando'] or p['liberado'] or p['criado']) < time.time() - 1800
    return {'estado': 'publicada' if publico else 'agendada', 'pronto': True, 'publico': publico, 'achou': pub.get('publish_status') in ('published', 'scheduled'),
            'aviso': f'Passou da hora e o Facebook ainda diz "{pub.get("publish_status") or geral}". Confira na página.' if atrasou else ''}


def por_capa(p):
    _, h = _acesso(p['canal'])
    img, marca = Path(p['capa']), secrets.token_hex(16)
    tipo = 'image/png' if img.suffix.lower() == '.png' else 'image/jpeg'
    corpo = (f'--{marca}\r\nContent-Disposition: form-data; name="is_preferred"\r\n\r\ntrue\r\n--{marca}\r\n'
             f'Content-Disposition: form-data; name="source"; filename="capa{img.suffix}"\r\nContent-Type: {tipo}\r\n\r\n').encode() + img.read_bytes() + f'\r\n--{marca}--\r\n'.encode()
    pedir('POST', f'{G}/{p["remoto"]}/thumbnails', dados=corpo, headers={**h, 'Content-Type': f'multipart/form-data; boundary={marca}'}, tempo=120)


def comentar(p):
    _, h = _acesso(p['canal'])
    pedir('POST', f'{G}/{p["remoto"]}/comments', form={'message': p['comentario']}, headers=h)


_aposentadas = {}  # métrica que a Meta não aceita mais: fica um dia sem ser pedida


def _pede_insights(vid, h, nomes):
    _, _, r = pedir('GET', f'{G}/{vid}/video_insights', {'metric': ','.join(nomes)}, headers=h)
    return {d['name']: (d.get('values') or [{}])[0].get('value') for d in r.get('data', [])}


def _insights(vid, h, nomes):
    nomes = [n for n in nomes if _aposentadas.get(n, 0) < time.time() - 86400]
    if not nomes:
        return {}
    try:
        return _pede_insights(vid, h, nomes)
    except Falha as e:
        if e.motivo != 100:
            raise
    certas, recusadas = {}, []  # uma métrica aposentada derruba o pedido inteiro: tenta uma a uma
    for n in nomes:
        try:
            certas.update(_pede_insights(vid, h, [n]))
        except Falha as e:
            if e.motivo != 100:
                raise
            recusadas.append(n)
    if certas:  # se nenhuma respondeu, o problema é o vídeo, não a métrica
        _aposentadas.update(dict.fromkeys(recusadas, time.time()))
    return certas


def achar(canal, link):
    """O id do reel no link, conferido: tem de ser desta página."""
    m = re.search(r'(?:reel|reels|videos)/(?:[^/?#]+/)?(\d{5,})|[?&]v=(\d{5,})', link)
    if not m:
        raise Falha('Não reconheci esse link. Cole o endereço do reel, com facebook.com/reel/ e o número.')
    pagina, h = _acesso(canal)
    vid = m[1] or m[2]
    _, _, r = pedir('GET', f'{G}/{vid}', {'fields': 'from'}, headers=h)
    if (r.get('from') or {}).get('id') != pagina:
        raise Falha(f'Esse reel não é da página {CANAIS[canal]["nome"]}.')
    return vid, f'https://www.facebook.com/reel/{vid}'


def _uso(cabecalhos):
    """Quanto do limite desta página a Meta diz que já foi gasto, em %."""
    try:
        return max((v for l in json.loads(cabecalhos.get('X-Business-Use-Case-Usage') or '{}').values() for x in l for k, v in x.items() if k in ('call_count', 'total_cputime', 'total_time')), default=0)
    except (ValueError, TypeError, AttributeError):
        return 0


def ao_vivo(canal, quantos=5):
    """Situação da página e números dos reels mais novos. Poucos pedidos por vez: o limite de página pequena é baixo."""
    pagina, h = _acesso(canal)
    _, _, p = pedir('GET', f'{G}/{pagina}', {'fields': 'name,link,followers_count,is_published,picture.type(large){url}'}, headers=h)
    campos, conta_tudo = 'id,description,created_time,status', ',likes.limit(0).summary(true),comments.limit(0).summary(true)'
    try:
        _, hs, r = pedir('GET', f'{G}/{pagina}/video_reels', {'fields': campos + conta_tudo, 'limit': 25}, headers=h)
    except Falha as e:
        if e.motivo != 100:
            raise
        _, hs, r = pedir('GET', f'{G}/{pagina}/video_reels', {'fields': campos, 'limit': 25}, headers=h)  # sem as contagens, mas com a lista
    uso, saida, lidos = _uso(hs), [], 0
    for v in r.get('data', []):
        x, no_ar = {}, ((v.get('status') or {}).get('publishing_phase') or {}).get('publish_status') not in ('draft', 'scheduled', 'error')
        if no_ar and lidos < quantos and uso < 60:  # agendado não tem número: não gasta pedido
            lidos += 1
            try:
                x = _insights(v['id'], h, METRICAS[:1])
            except Falha as e:
                if e.login:
                    raise
                if e.passageira:  # a Meta pediu calma: fica com o que já leu e dá folga à página
                    uso = 100
        conta = lambda k: ((v.get(k) or {}).get('summary') or {}).get('total_count')
        saida.append({'id': v['id'], 'titulo': (v.get('description') or '').split('\n')[0][:90], 'url': f'https://www.facebook.com/reel/{v["id"]}', 'publicado': v.get('created_time'),
                      'privacidade': 'public' if no_ar else 'private',
                      'views': x.get(METRICAS[0]), 'curtidas': conta('likes'), 'comentarios': conta('comments')})
    return {'nome': p.get('name'), 'link': p.get('link'), 'inscritos': p.get('followers_count'), 'no_ar': p.get('is_published'),
            'foto': ((p.get('picture') or {}).get('data') or {}).get('url')}, saida, uso


def link(canal):
    """Endereço da página quando ela já foi ligada ou o config.json diz o número dela; sem isso, a lista de páginas do perfil."""
    p = _paginas().get(canal, {}).get('id') or CANAIS[canal].get('facebook_id')
    return f'https://www.facebook.com/{p}' if p else 'https://www.facebook.com/pages/?category=your_pages'


def metricas(canal, quantos=30):
    pagina, h = _acesso(canal)
    _, _, r = pedir('GET', f'{G}/{pagina}/video_reels', {'fields': 'id,description,created_time,length', 'limit': quantos}, headers=h)
    saida = []
    for v in r.get('data', []):
        try:
            x = _insights(v['id'], h, METRICAS)
        except Falha as e:
            if e.passageira and saida:  # bateu no limite no meio: fica com o que já leu
                break
            raise
        medio = x['post_video_avg_time_watched'] / 1000 if x.get('post_video_avg_time_watched') is not None else None
        saida.append({'id': v['id'], 'titulo': (v.get('description') or '').split('\n')[0][:90], 'url': f'https://www.facebook.com/reel/{v["id"]}', 'publicado': v.get('created_time'),
                      'views': x.get('fb_reels_total_plays'), 'engajadas': x.get('blue_reels_play_count'), 'tempo_medio': medio,
                      'retencao': round(100 * medio / v['length'], 1) if medio is not None and v.get('length') else None,
                      'seguidores': x.get('post_video_followers'), 'social': x.get('post_video_social_actions')})
    return saida

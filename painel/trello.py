"""Quadros do Trello dentro do painel. A leitura basta para tudo; a única escrita é criar cartão, quando o dono clica e o token permite."""
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import chaves, rede
from .base import DADOS, gravar
from .rede import Falha, pedir

API = 'https://api.trello.com/1'
LIMITE = 15 << 20  # tamanho máximo de uma imagem
_guardado = {'lido': 0, 'quadros': [], 'erro': '', 'inteiro': 0}
_quadros, _imagens, _falas, _lendo = {}, {}, {}, threading.Lock()
_escrita, _criando = {'par': None, 'pode': None}, threading.Lock()
SEM_ESCRITA = 'O token do Trello é só de leitura. Para criar cartões, gere em Conexões um token com permissão de escrita.'


def app():
    return chaves.ler('PAINEL_TRELLO_CHAVE'), chaves.ler('PAINEL_TRELLO_TOKEN')


def ligado():
    return all(app())


def link_token(chave, escrever=False):
    return f'https://trello.com/1/authorize?expiration=never&scope={"read,write" if escrever else "read"}&response_type=token&name=Painel&key={chave}'


def _cab(par):
    # No cabeçalho, nunca no endereço: endereço aparece em mensagem de erro.
    return {'Authorization': f'OAuth oauth_consumer_key="{par[0]}", oauth_token="{par[1]}"', 'Accept': 'application/json'}


def _pegar(caminho, par, **q):
    return pedir('GET', API + caminho, q, headers=_cab(par), tempo=30)[2]


def conectar(chave, token):
    par = chave.strip(), token.strip()
    if not all(re.fullmatch(r'[A-Za-z0-9]{20,100}', x) for x in par):
        raise Falha('A chave ou o token do Trello está incompleto. Copie de novo, sem espaço.')
    try:
        eu = _pegar('/members/me', par, fields='fullName')
    except Falha as e:
        raise Falha('O Trello não aceitou esses códigos. Confira se a chave e o token são do mesmo app.' if e.codigo in (400, 401) else str(e)) from None
    chaves.guardar('PAINEL_TRELLO_CHAVE', par[0])
    chaves.guardar('PAINEL_TRELLO_TOKEN', par[1])
    ler_quadros()
    return f'Trello conectado ({eu.get("fullName") or "sua conta"}). {len(_guardado["quadros"])} quadros lidos.'


def _hora(t):
    return dt.datetime.fromisoformat(t.replace('Z', '+00:00')).timestamp() if t else None


# ---------- imagens ----------
# A tela não busca nada na internet: fundo, capa e foto passam por aqui e ficam guardados no computador.
def _da_casa(url):
    """A autorização só vai para o próprio Trello, nunca para o depósito de arquivos aonde ele manda."""
    u = urllib.parse.urlsplit(url)
    return u.scheme == 'https' and u.netloc in ('trello.com', 'api.trello.com')


def _aceita(url):
    u = urllib.parse.urlsplit(url)
    return _da_casa(url) or (u.scheme == 'https' and bool(re.fullmatch(r'(trello-[a-z-]+\.s3(\.[a-z0-9-]+)?\.amazonaws\.com|[a-z0-9]+\.cloudfront\.net)', u.netloc)))


def _img(url):
    """Troca o endereço por um nome curto. Só o que veio de uma leitura do Trello ganha nome."""
    if not url or not _aceita(url):
        return ''
    i = hashlib.sha256(url.encode()).hexdigest()[:24]
    _imagens[i] = url
    return f'/trello/img/{i}'


def _tipo(b):
    for ini, t in ((b'\xff\xd8\xff', 'image/jpeg'), (b'\x89PNG', 'image/png'), (b'GIF8', 'image/gif')):
        if b.startswith(ini):
            return t
    if b[:4] == b'RIFF' and b[8:12] == b'WEBP':
        return 'image/webp'
    return 'image/svg+xml' if b'<svg' in b[:400] else None


def _baixar(url):
    par = app()
    for _ in range(4):
        if not _aceita(url):
            return None
        h = {'User-Agent': 'Painel'}
        if _da_casa(url):
            h['Authorization'] = f'OAuth oauth_consumer_key="{par[0]}", oauth_token="{par[1]}"'
        try:
            with rede._abrir(urllib.request.Request(url, headers=h), timeout=30) as r:
                b = r.read(LIMITE + 1)
                return b if len(b) <= LIMITE else None
        except urllib.error.HTTPError as e:
            if e.code not in (301, 302, 303, 307, 308):
                return None
            url = urllib.parse.urljoin(url, e.headers.get('Location') or '')
        except OSError:
            return None
    return None


def imagem(i):
    """(bytes, tipo) ou None."""
    url = _imagens.get(i)
    if not url or not ligado():
        return None
    f = DADOS / 'trello' / i
    b = f.read_bytes() if f.is_file() else _baixar(url)
    t = _tipo(b) if b else None
    if not t:
        return None
    if not f.is_file():
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f'.{threading.get_ident()}')
        tmp.write_bytes(b)
        os.replace(tmp, f)
    return b, t


def _perto(imgs, largura):
    """A menor versão que ainda cobre a largura pedida."""
    boas = sorted((x for x in imgs or [] if x.get('width')), key=lambda x: x['width'])
    return next((x for x in boas if x['width'] >= largura), boas[-1] if boas else None)


# ---------- quadros ----------
def _fundo(p):
    g, m = _perto(p.get('backgroundImageScaled'), 1920), _perto(p.get('backgroundImageScaled'), 480)
    inteira = p.get('backgroundImage')
    return {'cor': p.get('backgroundColor') or p.get('backgroundTopColor') or '#0079bf', 'imagem': _img(g['url'] if g else inteira), 'mini': _img(m['url'] if m else inteira),
            'lado': bool(p.get('backgroundTile'))}


def _pessoa(m):
    return {'nome': m.get('fullName') or '', 'letras': m.get('initials') or '', 'foto': _img(m['avatarUrl'] + '/50.png') if m.get('avatarUrl') else ''}


def _capa(c, anexos):
    k = c.get('cover') or {}
    a = next((a for a in anexos if a['id'] == k.get('idAttachment')), None) if k.get('idAttachment') else None
    v = _perto((a or {}).get('previews') or k.get('scaled'), 500)
    r = {'cheia': k.get('size') == 'full', 'clara': k.get('brightness') == 'light'}
    if v:
        return {**r, 'imagem': _img(v['url']), 'l': v['width'], 'a': v['height'], 'cor': (a or k).get('edgeColor') or ''}
    return {**r, 'cor': k['color']} if k.get('color') else None


def _cartao(c, gente):
    b, anexos = c.get('badges') or {}, c.get('attachments') or []
    return {'id': c['id'], 'nome': c['name'], 'link': c['shortUrl'], 'pos': c.get('pos') or 0, 'mexido': _hora(c.get('dateLastActivity')),
            'inicio': _hora(c.get('start')), 'prazo': _hora(c.get('due')), 'feito': bool(c.get('dueComplete')),
            'etiquetas': [{'cor': e.get('color') or '', 'nome': e.get('name') or ''} for e in c.get('labels') or []],
            'capa': _capa(c, anexos), 'texto': bool(c.get('desc')), 'comentarios': b.get('comments') or 0, 'anexos': len(anexos) or b.get('attachments') or 0,
            'itens': b.get('checkItems') or 0, 'itens_feitos': b.get('checkItemsChecked') or 0, 'membros': [gente[i] for i in c.get('idMembers') or [] if i in gente]}


def _dentro(c):
    """O que só aparece ao abrir o cartão. Fica na memória, para a releitura da tela continuar leve."""
    return {'descricao': c.get('desc') or '', 'mexido': c.get('dateLastActivity') or '', 'comentarios': (c.get('badges') or {}).get('comments') or 0,
            'anexos': [{'nome': a.get('name') or a['url'], 'link': a['url'], 'data': _hora(a.get('date')), 'imagem': _img((_perto(a.get('previews'), 250) or {}).get('url'))} for a in c.get('attachments') or []],
            'checklists': [{'nome': k['name'], 'itens': [{'nome': i['name'], 'feito': i.get('state') == 'complete'} for i in sorted(k.get('checkItems') or [], key=lambda i: i.get('pos') or 0)]}
                           for k in sorted(c.get('checklists') or [], key=lambda k: k.get('pos') or 0)]}


def _quadro(q, par):
    d = _pegar(f'/boards/{q["id"]}', par, fields='name', cards='open', card_fields='name,desc,shortUrl,due,dueComplete,start,idList,dateLastActivity,pos,labels,cover,badges,idMembers',
               card_attachments='true', card_attachment_fields='name,url,previews,date,edgeColor', card_checklists='all', lists='open', list_fields='name,pos,color', members='all',
               member_fields='fullName,initials,avatarUrl')
    gente, por_lista = {m['id']: _pessoa(m) for m in d.get('members') or []}, {}
    for c in d.get('cards') or []:
        por_lista.setdefault(c['idList'], []).append(c)
    listas = [{'id': l['id'], 'nome': l['name'], 'cor': l.get('color') or '', 'cartoes': sorted((_cartao(c, gente) for c in por_lista.get(l['id'], [])), key=lambda c: c['pos'])}
              for l in sorted(d.get('lists') or [], key=lambda l: l.get('pos') or 0)]
    r = {'id': q['id'], 'nome': q['name'].strip(), 'link': q['url'], 'fundo': _fundo(q.get('prefs') or {}), 'membros': list(gente.values()), 'listas': listas}
    dentro = {c['id']: _dentro(c) for l in listas for c in por_lista.get(l['id'], [])}
    return r, dentro


def ler_quadros():
    """Pergunta a lista de quadros e relê só os que mudaram (e todos a cada 10 minutos, por garantia)."""
    par = app()
    if not all(par):
        return
    with _lendo:
        try:
            abertos = [q for q in _pegar('/members/me/boards', par, fields='name,url,closed,dateLastActivity,prefs,starred') if not q.get('closed')]
            geral = time.time() - _guardado['inteiro'] > 600
            marca = {q['id']: json.dumps([q['name'], q['url'], q.get('dateLastActivity'), q.get('prefs')], sort_keys=True) for q in abertos}
            mudou = [q for q in abertos if geral or q['id'] not in _quadros or _quadros[q['id']]['marca'] != marca[q['id']]]
            with ThreadPoolExecutor(4) as ex:
                for q, (r, dentro) in zip(mudou, ex.map(lambda q: _quadro(q, par), mudou)):
                    selo = hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()[:12]
                    _quadros[q['id']] = {'marca': marca[q['id']], 'selo': selo, 'quadro': r, 'dentro': dentro}
            for i in set(_quadros) - set(marca):
                _quadros.pop(i)
            lista = [{'id': q['id'], 'nome': r['nome'], 'link': r['link'], 'fundo': r['fundo'], 'mexido': _hora(q.get('dateLastActivity')) or 0, 'favorito': bool(q.get('starred')),
                      'listas': len(r['listas']), 'cartoes': sum(len(l['cartoes']) for l in r['listas']), 'selo': _quadros[q['id']]['selo']}
                     for q in abertos for r in [_quadros[q['id']]['quadro']]]
            _guardado.update(lido=time.time(), quadros=sorted(lista, key=lambda q: (not q['favorito'], -q['mexido'])), erro='', **({'inteiro': time.time()} if geral else {}))
        except Falha as e:  # fica a última leitura boa na tela, com o aviso
            _guardado['erro'] = 'O Trello recusou a autorização. Gere um token novo em Conexões.' if e.codigo == 401 else f'Não consegui ler o Trello: {e}'


# ---------- criar cartão ----------
def pode_escrever():
    """Pergunta ao Trello o que este token deixa fazer. A permissão de um token não muda: a resposta vale até trocarem de token."""
    par = app()
    if not all(par):
        raise Falha('O Trello ainda não está conectado. Entre em Conexões.')
    if _escrita['par'] != par:
        try:  # a API só responde isto com o token no caminho; por isso a mensagem de erro é nossa
            r = _pegar(f'/tokens/{par[1]}', par, fields='permissions')
        except Falha as e:
            raise Falha('O Trello recusou a autorização. Gere um token novo em Conexões.' if e.codigo in (400, 401, 404) else 'O Trello não respondeu agora. Tente de novo.', e.codigo) from None
        _escrita.update(par=par, pode=any(p.get('write') and p.get('modelType') == 'Board' for p in r.get('permissions') or []))
    return _escrita['pode']


def sondar():
    """Descobre sozinho se o token cria cartões, para a tela Conexões dizer a verdade. Depois da resposta, não pergunta mais."""
    with contextlib.suppress(Falha):  # sem Trello ou sem internet: tenta na próxima volta
        pode_escrever()


def ultima_lista():
    """A última lista usada, se ela ainda existe."""
    try:
        i = (DADOS / 'trello-lista.txt').read_text(encoding='utf-8')
    except OSError:
        return None
    return next(({'quadro': q['quadro']['id'], 'lista': i} for q in list(_quadros.values()) if any(l['id'] == i for l in q['quadro']['listas'])), None)


def criar_cartao(lista, nome, descricao='', url=''):
    """Só por clique do dono. Se a lista já tem um cartão com este link, devolve o que existe: depois de uma queda de internet, clicar de novo não repete."""
    par = app()
    if not pode_escrever():
        raise Falha(SEM_ESCRITA)
    if not any(l['id'] == lista for q in list(_quadros.values()) for l in q['quadro']['listas']):
        raise Falha('Não achei essa lista no Trello. Ela pode ter sido arquivada.')
    nome, descricao = ' '.join(nome.split())[:500] or url, descricao.strip()[:15000]
    if not nome:
        raise Falha('O cartão precisa de um nome.')
    if url and url not in descricao.split():
        descricao = f'{descricao}\n\n{url}'.strip()
    with _criando:
        c = url and next((c for c in _pegar(f'/lists/{lista}/cards', par, fields='desc,shortUrl') if url in (c.get('desc') or '').split()), None)
        if not c:
            try:
                c = pedir('POST', API + '/cards', form={'idList': lista, 'name': nome, 'desc': descricao, 'pos': 'top'}, headers=_cab(par), tempo=30)[2]
            except Falha as e:
                if e.codigo == 401:
                    _escrita['par'] = None
                    raise Falha('O Trello não deixou criar o cartão nesse quadro. Confira a permissão do token em Conexões.', 401) from None
                raise Falha(str(e) if e.certeza else 'O Trello não confirmou o cartão. Clique de novo: se ele já existir, não será repetido.', e.codigo, e.certeza) from None
            if not c.get('id'):
                raise Falha('O Trello não confirmou o cartão. Clique de novo: se ele já existir, não será repetido.', certeza=False)
    gravar(DADOS / 'trello-lista.txt', lista)
    return {'id': c['id'], 'url': c.get('shortUrl') or ''}


def tela():
    """escreve: None enquanto ninguém perguntou ao Trello."""
    return {**{k: _guardado[k] for k in ('lido', 'quadros', 'erro')}, 'ligado': ligado(), 'escreve': _escrita['pode'] if _escrita['par'] == app() else None, 'ultima': ultima_lista()}


def quadro(i):
    q = _quadros.get(i) if ligado() else None
    return {**q['quadro'], 'selo': q['selo']} if q else None


def cartao(i):
    """Tudo de um cartão. Os comentários são buscados só quando ele é aberto."""
    d = next((q['dentro'][i] for q in list(_quadros.values()) if i in q['dentro']), None) if ligado() else None
    if not d:
        return None
    falas, erro = _falas.get((i, d['mexido'])), ''
    if falas is None and d['comentarios']:
        try:
            falas = [{'texto': a['data'].get('text') or '', 'em': _hora(a['date']), 'quem': _pessoa(a.get('memberCreator') or {})}
                     for a in _pegar(f'/cards/{i}/actions', app(), filter='commentCard,copyCommentCard', limit=200, fields='data,date', memberCreator_fields='fullName,initials,avatarUrl')]
            _falas[(i, d['mexido'])] = falas
        except Falha:
            erro = 'Não consegui ler os comentários agora. Feche e abra o cartão de novo.'
    return {**d, 'comentarios': falas or [], 'erro': erro}

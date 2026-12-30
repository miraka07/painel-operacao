"""O que já foi ao ar em cada canal e página, com a data da leitura de cada número.

Três origens: a lista inicial (tirada das notas), a página pública do YouTube e a API, quando o canal está conectado."""
import datetime as dt
import gzip
import html
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

from .base import CANAIS, DADOS, RAIZ, banco

FEED, PAGINA, FOTO = 'https://www.youtube.com/feeds/videos.xml?channel_id=', 'https://www.youtube.com/watch?v=', 'https://i.ytimg.com/vi/'
SEMENTE = RAIZ / 'iniciais' / 'postados.json'
CAMPOS = ('titulo', 'quando', 'so_dia', 'link', 'views', 'curtidas', 'seguidores', 'comentarios', 'retencao', 'lido', 'codigo', 'situacao', 'obs', 'origem')
ESQUEMA = """
CREATE TABLE IF NOT EXISTS postados(
  canal TEXT NOT NULL, id TEXT NOT NULL, titulo TEXT NOT NULL DEFAULT '', quando REAL, so_dia INTEGER NOT NULL DEFAULT 0,
  link TEXT NOT NULL DEFAULT '', views INTEGER, curtidas INTEGER, seguidores INTEGER, comentarios INTEGER, retencao REAL,
  lido REAL, codigo TEXT NOT NULL DEFAULT '', situacao TEXT NOT NULL DEFAULT 'postado', obs TEXT NOT NULL DEFAULT '', origem TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(canal, id));
CREATE TABLE IF NOT EXISTS iniciais(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS marcos(
  canal TEXT NOT NULL, id TEXT NOT NULL, horas INTEGER NOT NULL, lido REAL NOT NULL, views INTEGER, retencao REAL, seguidores INTEGER,
  PRIMARY KEY(canal, id, horas));
CREATE TABLE IF NOT EXISTS pulsos(
  canal TEXT NOT NULL, id TEXT NOT NULL, hora INTEGER NOT NULL, views INTEGER NOT NULL, PRIMARY KEY(canal, id, hora));
CREATE INDEX IF NOT EXISTS i_pulso ON pulsos(hora);
"""
MARCOS, FOLGA = (24, 48), 8  # a leitura de 24 h vale se foi feita entre 24 e 32 h depois do post


def _hora(t):
    """Texto de data vira (segundos, só o dia?). Sem fuso no texto, é a hora de Brasília deste computador."""
    if not t:
        return None, 0
    t = re.sub(r'([+-]\d\d)(\d\d)$', r'\1:\2', t.replace('Z', '+00:00'))  # a Meta escreve +0000
    return dt.datetime.fromisoformat(t).timestamp(), int(len(t) == 10)


def guardar(canal, x, origem):
    """Junta com o que já se sabia: número novo entra, campo vazio nunca apaga o antigo."""
    with banco() as b:
        b.executescript(ESQUEMA)
        _guardar(b, canal, x, origem)


def _guardar(b, canal, x, origem):
    q, so_dia = x['quando'] if isinstance(x.get('quando'), tuple) else _hora(x.get('quando'))
    novo = {**{k: x.get(k) for k in CAMPOS}, 'quando': q, 'so_dia': so_dia if q else None, 'origem': origem}
    tem = b.execute('SELECT id FROM postados WHERE canal=? AND id=?', (canal, x['id'])).fetchone()
    if not tem and origem != 'notas' and q and not so_dia:  # as notas não tinham o link: é o mesmo post se saiu no mesmo canal e na mesma hora
        tem = b.execute("SELECT id FROM postados WHERE canal=? AND link='' AND so_dia=0 AND abs(quando-?)<=600 ORDER BY abs(quando-?) LIMIT 1", (canal, q, q)).fetchone()
        if tem:
            b.execute('UPDATE postados SET id=? WHERE canal=? AND id=?', (x['id'], canal, tem['id']))
    if not tem:
        b.execute('INSERT INTO postados(canal, id) VALUES(?,?)', (canal, x['id']))
    com = {k: v for k, v in novo.items() if v not in (None, '')}
    b.execute(f"UPDATE postados SET {','.join(k + '=?' for k in com)} WHERE canal=? AND id=?", (*com.values(), canal, x['id']))


def _marcos(b, canal, x):
    """Guarda a primeira leitura depois de 24 h e de 48 h: é ela que compara um vídeo com outro sem distorcer."""
    q, so_dia = x['quando'] if isinstance(x.get('quando'), tuple) else _hora(x.get('quando'))
    if x.get('views') is None:
        return
    # A última contagem de cada hora: é dela que sai o "quanto cresceu".
    b.execute('INSERT OR REPLACE INTO pulsos VALUES(?,?,?,?)', (canal, x['id'], int(x['lido'] // 3600), x['views']))
    b.execute('DELETE FROM pulsos WHERE hora<?', (int(x['lido'] // 3600) - 24 * 8,))
    if not q or so_dia:
        return
    for h in MARCOS:
        if h * 3600 <= x['lido'] - q < (h + FOLGA) * 3600:
            b.execute('INSERT INTO marcos VALUES(?,?,?,?,?,?,?) ON CONFLICT(canal, id, horas) DO UPDATE SET retencao=COALESCE(retencao, excluded.retencao), '
                      'seguidores=COALESCE(seguidores, excluded.seguidores)', (canal, x['id'], h, x['lido'], x['views'], x.get('retencao'), x.get('seguidores')))


def carregar_iniciais():
    """Cada linha da lista entra uma vez só: depois disso quem manda é a leitura nova."""
    try:
        linhas = json.loads(SEMENTE.read_text(encoding='utf-8'))
    except OSError:
        return
    with banco() as b:
        b.executescript(ESQUEMA)
        ja = {r['id'] for r in b.execute('SELECT id FROM iniciais')}
        for x in linhas:
            k = f'{x["canal"]}/{x["id"]}'
            if k not in ja:
                _guardar(b, x['canal'], x, x.get('origem', 'notas'))
                b.execute('INSERT INTO iniciais VALUES(?)', (k,))


def das_notas(videos):
    """Vídeo que as notas dizem que saiu entra no registro na hora, sem esperar a página do YouTube."""
    with banco() as b:
        b.executescript(ESQUEMA)
        for v in videos:
            i = v.get('link', '').rstrip('/').split('/')[-1]
            if v['etapa'] == 'postado' and CANAIS[v['canal']]['rede'] == 'youtube' and re.fullmatch(r'[\w-]{11}', i) \
                    and not b.execute('SELECT 1 FROM postados WHERE canal=? AND id=?', (v['canal'], i)).fetchone():
                q = v.get('publicado')
                _guardar(b, v['canal'], {'id': i, 'titulo': v['titulo'], 'link': f'https://www.youtube.com/shorts/{i}',
                                         'quando': (q, 0) if q and q > 1e9 else None}, 'youtube')


def da_api(canal, linhas):
    with banco() as b:
        b.executescript(ESQUEMA)
        for x in linhas:
            if x.get('privacidade', 'public') == 'public' and x.get('publicado'):
                x = {**x, 'quando': x['publicado'], 'link': x['url'], 'lido': time.time(), 'situacao': 'postado'}
                _guardar(b, canal, x, 'api')
                _marcos(b, canal, x)


def _baixar(url):
    r = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'pt-BR', 'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(r, timeout=25) as h:
        b = h.read()
    return gzip.decompress(b) if b[:2] == b'\x1f\x8b' else b


def _do_feed(b):
    a, m = '{http://www.w3.org/2005/Atom}', '{http://search.yahoo.com/mrss/}'
    for e in ET.fromstring(b).iter(a + 'entry'):
        v, n = e.find(f'.//{m}statistics'), e.find(f'.//{m}starRating')
        i = e.findtext('{http://www.youtube.com/xml/schemas/2015}videoId')
        yield {'id': i, 'titulo': e.findtext(a + 'title'), 'quando': e.findtext(a + 'published'), 'link': f'https://www.youtube.com/shorts/{i}',
               'views': int(v.get('views')) if v is not None else None, 'curtidas': int(n.get('count')) if n is not None else None,
               'lido': time.time(), 'situacao': 'postado'}


def ler_publico(pula=()):
    """Os 15 vídeos mais novos de cada canal do YouTube, pela página pública: sem chave e sem Chrome."""
    erro = None
    for c in CANAIS.values():
        if c['rede'] != 'youtube' or c['id'] in pula:
            continue
        try:
            linhas = list(_do_feed(_baixar(FEED + c['youtube_id'])))
        except (OSError, ET.ParseError) as e:
            if getattr(e, 'code', 0) != 404:  # 404: canal sem nenhum vídeo público
                erro = e
            continue
        with banco() as b:
            b.executescript(ESQUEMA)
            for x in linhas:
                _guardar(b, c['id'], x, 'youtube')
                _marcos(b, c['id'], x)
    if erro:
        raise erro


_pulados = {}  # vídeo que não mostra a contagem (privado, apagado): tenta de novo em 2 dias e não segura os outros
_folga = [0]  # o YouTube pediu para ir mais devagar: até quando esperar
_recusas = [0]  # vídeos seguidos sem contagem: um é o vídeo, três é o YouTube pedindo login a este computador


def reler_antigo():
    """Um vídeo fora dos 15 novos por vez, no máximo a cada 2 dias, para a contagem dele não envelhecer."""
    if time.time() < _folga[0]:
        return
    with banco() as b:
        b.executescript(ESQUEMA)
        nossos = [c['id'] for c in CANAIS.values() if c['rede'] == 'youtube']
        p = b.execute(f"SELECT canal, id FROM postados WHERE canal IN ({','.join('?' * len(nossos))}) AND situacao='postado' AND coalesce(lido,0)<? ORDER BY coalesce(lido,0)",
                      (*nossos, time.time() - 2 * 86400)).fetchall()
    p = next((x for x in p if _pulados.get(x['id'], 0) < time.time()), None)
    if not p:
        return
    try:
        t = _baixar(PAGINA + p['id']).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            _pulados[p['id']] = time.time() + 2 * 86400
            return
        _folga[0] = time.time() + 6 * 3600
        raise OSError(f'o YouTube pediu uma pausa ({e.code})') from None

    def pega(rx):
        m = re.search(rx, t)
        return m[1] if m else None
    v, l = pega(r'"viewCount":"(\d+)"'), pega(r'"likeCount":"(\d+)"')
    if v is None and '"playabilityStatus":{"status":"ERROR"' not in t:
        _pulados[p['id']] = time.time() + 2 * 86400
        _recusas[0] += 1
        if _recusas[0] >= 3:
            _recusas[0], _folga[0] = 0, time.time() + 6 * 3600
            raise OSError('o YouTube não mostrou a contagem de 3 vídeos seguidos: espero 6 horas')
        raise OSError('o YouTube não mostrou a contagem')
    _recusas[0] = 0
    x = {'id': p['id'], 'lido': time.time()}
    x.update({'views': int(v), 'curtidas': int(l) if l else None, 'quando': pega(r'itemprop="datePublished" content="([^"]+)"'),
              'titulo': html.unescape(pega(r'<meta name="title" content="([^"]*)"') or '')} if v is not None else {'situacao': 'fora do ar'})
    guardar(p['canal'], x, 'youtube')


def lista():
    with banco() as b:
        b.executescript(ESQUEMA)
        r, m = {}, {}
        for l in b.execute('SELECT * FROM marcos'):
            m.setdefault((l['canal'], l['id']), {})[f'h{l["horas"]}'] = {k: l[k] for k in ('views', 'retencao') if l[k] is not None}
        for l in b.execute('SELECT * FROM postados ORDER BY coalesce(quando,0) DESC'):
            r.setdefault(l['canal'], []).append({k: l[k] for k in l.keys() if k != 'canal' and l[k] not in (None, '', 0)} | {'views': l['views']} | m.get((l['canal'], l['id']), {}))
    return r


def recentes(canais, quantos):
    """Os vídeos mais novos no ar, repartidos por igual entre os canais: (canal, id)."""
    with banco() as b:
        b.executescript(ESQUEMA)
        cada = max(1, quantos // max(1, len(canais)))
        return [(c, l['id']) for c in canais for l in b.execute("SELECT id FROM postados WHERE canal=? AND situacao='postado' AND length(id)=11 ORDER BY coalesce(quando,0) DESC LIMIT ?", (c, cada))]


def ritmo(agora=None):
    """Quanto cada canal e cada vídeo cresceu nas últimas 24 horas, hora por hora.

    horas: 24 números, do mais antigo para agora; None = antes da primeira leitura. estimadas: horas em que o painel não leu
    (computador desligado), em que o crescimento do intervalo foi repartido por igual. videos: quantos vídeos entraram na conta;
    os antigos, que o painel relê só a cada 2 dias, ficam de fora."""
    fim = int((agora or time.time()) // 3600)
    ini, series, canais, ganhos = fim - 23, {}, {}, {}
    with banco() as b:
        b.executescript(ESQUEMA)
        for l in b.execute('SELECT p.*, x.quando, x.so_dia FROM pulsos p LEFT JOIN postados x ON x.canal=p.canal AND x.id=p.id WHERE p.hora>=? AND p.hora<=? ORDER BY p.hora', (ini - 48, fim)):
            series.setdefault((l['canal'], l['id']), []).append(l)
    for (canal, i), ls in series.items():
        k = canais.setdefault(canal, {'horas': [0] * 24, 'estimadas': set(), 'desde': fim, 'videos': 0})
        k['desde'] = min(k['desde'], ls[0]['hora'])
        k['videos'] += ls[-1]['hora'] >= ini
    for (canal, i), ls in series.items():
        k = canais[canal]
        nasceu = int(ls[0]['quando'] // 3600) if ls[0]['quando'] and not ls[0]['so_dia'] else None
        # Vídeo que nasceu depois da primeira leitura do canal começa do zero; o que já existia só conta da segunda leitura em diante.
        pontos = ([(nasceu - 1, 0)] if nasceu is not None and min(ini, k['desde']) <= nasceu <= ls[0]['hora'] else []) + [(l['hora'], l['views']) for l in ls]
        # A página pública atrasa e às vezes mostra menos que a API: contagem que recua e volta não é view nova.
        topo = 0
        for n, (h, v) in enumerate(pontos):
            topo = max(topo, v)
            pontos[n] = (h, topo)
        for (h1, v1), (h2, v2) in zip(pontos, pontos[1:]):
            for h in range(max(h1 + 1, ini), h2 + 1):
                parte = (v2 - v1) / (h2 - h1)
                k['horas'][h - ini] += parte
                ganhos.setdefault(canal, {})[i] = ganhos.get(canal, {}).get(i, 0) + parte
                if h2 - h1 > 1 and parte:
                    k['estimadas'].add(h - ini)
    for k in canais.values():
        k['total'] = round(sum(k['horas']))  # antes de arredondar cada hora: 24 arredondamentos somados dariam outro número
        k['horas'] = [round(v) if v or n + ini >= k['desde'] else None for n, v in enumerate(k['horas'])]
        k['estimadas'], k['desde'] = sorted(k['estimadas']), k['desde'] * 3600
    return {'fim': fim * 3600, 'ritmo': canais, 'ganhos': {c: {i: round(v) for i, v in x.items() if round(v)} for c, x in ganhos.items()}}


def foto(i):
    """Capa do Short, guardada no computador: a tela não busca nada na internet."""
    if not re.fullmatch(r'[\w-]{11}', i):
        return None
    d = DADOS / 'fotos' / f'{i}.jpg'
    if d.is_file():
        if d.stat().st_size:
            return d
        if d.stat().st_mtime > time.time() - 3600:  # sem capa agora: vídeo que era privado pode ter ido ao ar depois
            return None
    d.parent.mkdir(parents=True, exist_ok=True)
    for nome in ('oar2.jpg', 'hqdefault.jpg'):
        try:
            b = _baixar(f'{FOTO}{i}/{nome}')
        except urllib.error.HTTPError:
            continue
        except OSError:
            return None  # sem internet agora: tenta de novo na próxima
        d.write_bytes(b)
        return d
    d.write_bytes(b'')
    return None

"""O garimpo aprende: junta o que o dono guarda com o que rende nos nossos canais e diz o que buscar.

É conta, não adivinhação: cada frase mostra em quantos vídeos se apoia. Com pouco vídeo, diz que ainda não sabe."""
import datetime as dt
import re
import statistics
import time
import unicodedata

from .base import CANAIS, banco

GUARDADOS, REPETE, CANAL, FORTE = 5, 3, 8, 1.3  # mínimos: vídeos guardados, vídeos com o mesmo trecho, vídeos no canal, vezes a mediana do canal
MADURO = 2 * 86400  # antes de dois dias as views ainda dizem pouco
VAZIAS = set("""a o as os um uma uns umas de do da dos das em no na nos nas por pelo pela para pra pro com sem sob que e ou mas se nao sim ja so mais menos muito
ele ela eles elas eu voce voces nos meu minha seu sua seus suas dele dela isso isto esse essa este esta aquele aquela quem qual quando onde como porque cada essas esses estas estes estar dizia foi ser ter era ia vai vao esta estava ao aos ate
el la los las un una unos unas del al y en con sin su sus lo le les se es no si mas pero yo tu mi ella ellos este esta ese esa cuando donde quien por para
the of to in on and is it you this that for with shorts short viral fyp reels video videos""".split())


def _limpo(t):
    t = re.sub(r'#\w+|https?://\S+', ' ', t or '')
    return re.findall(r'[a-z0-9]+', unicodedata.normalize('NFD', t.lower()).encode('ascii', 'ignore').decode())


def _temas(t):
    return {p for p in _limpo(t) if len(p) > 2 and p not in VAZIAS and not p.isdigit()}


def _trechos(t):
    """Palavras com conteúdo e trechos de 2 a 5 palavras seguidas que tenham pelo menos uma delas."""
    p, temas = _limpo(t), _temas(t)
    return temas | {' '.join(p[i:i + n]) for n in range(2, 6) for i in range(len(p) - n + 1) if temas & set(p[i:i + n]) and (n > 2 or not {p[i], p[i + n - 1]} & VAZIAS)}


def rende(linhas, agora=None):
    """Trechos de título que, no mesmo canal, passam da mediana dele. Canal nunca é comparado com outro."""
    agora, por = agora or time.time(), {}
    for l in linhas:
        if l['views'] is not None and l['titulo'] and l['quando'] and l['quando'] < agora - MADURO:
            por.setdefault(l['canal'], []).append(l)
    saida = []
    for canal, vs in por.items():
        meio = statistics.median(v['views'] for v in vs)
        if len(vs) < CANAL or not meio:
            continue
        grupos = {}
        for n, v in enumerate(vs):
            for t in _trechos(v['titulo']):
                grupos.setdefault(t, set()).add(n)
        melhor = {}
        for t, g in grupos.items():
            if REPETE <= len(g) <= len(vs) * .6:  # trecho que está em quase tudo não distingue nada
                k = frozenset(g)
                if len(t) > len(melhor.get(k, '')):  # os mesmos vídeos: fica o trecho mais completo
                    melhor[k] = t
        achados = sorted(((statistics.median(vs[n]['views'] for n in g) / meio, len(g), t, g) for g, t in melhor.items()), key=lambda x: (-x[0], -x[1], x[2]))
        usados = []
        for vezes, n, t, g in achados:
            if vezes < FORTE or len(usados) == 3:
                break
            if any(len(g & u) > len(g) / 2 for u in usados):  # quase os mesmos vídeos de um trecho já mostrado
                continue
            usados.append(g)
            topo = max((vs[i] for i in g), key=lambda v: v['views'])
            saida.append({'canal': canal, 'trecho': _escrito(_busca(t), topo['titulo']), 'videos': n, 'vezes': round(vezes, 1), 'exemplo': topo['titulo'], 'link': topo['link'] or ''})
    return sorted(saida, key=lambda x: (-x['vezes'], -x['videos'], x['trecho']))


def _busca(t):
    p = t.split()
    while p and p[0] in VAZIAS:  # tira só as sobras das pontas: o miolo continua frase
        p.pop(0)
    while p and p[-1] in VAZIAS:
        p.pop()
    return ' '.join(p) or t


def _escrito(t, titulo):
    """O trecho com os acentos do título de onde saiu."""
    ps, alvo = re.findall(r'\w+', titulo), t.split()
    for n in range(len(ps) - len(alvo) + 1):
        if [''.join(_limpo(p)) for p in ps[n:n + len(alvo)]] == alvo:
            return ' '.join(ps[n:n + len(alvo)]).lower()
    return t


def _peso(i):
    return 1 + 2 * bool(i['favorito']) + 2 * bool(i['replicar']) + bool(i['nota']) + bool(i['trello_cartao'])


def gosto(itens):
    """O que se repete no que ele guardou. Favorito, para replicar, nota e cartão pesam mais que só guardar."""
    itens = [i for i in itens if i['origem'] != 'nosso']
    r = {'guardados': len(itens), 'faltam': max(0, GUARDADOS - len(itens)), 'etiquetas': [], 'autores': [], 'temas': []}
    if r['faltam']:
        return r
    soma = {'etiquetas': {}, 'autores': {}, 'temas': {}}
    for i in itens:
        for onde, nomes in (('etiquetas', i['etiquetas']), ('autores', [i['autor']] if i['autor'] else []), ('temas', _temas(i['titulo']) | _temas(i['nota']))):
            for x in nomes:
                n, p = soma[onde].get(x, (0, 0))
                soma[onde][x] = n + 1, p + _peso(i)
    for onde, d in soma.items():
        r[onde] = [{'nome': x, 'videos': n} for x, (n, p) in sorted(d.items(), key=lambda k: (-k[1][1], k[0])) if n > 1][:6]
    return r


def buscas(g, r):
    """O que pesquisar agora, com o motivo. Primeiro o gosto dele, depois o que já rende."""
    l = [{'termo': x['nome'], 'por': f'aparece em {x["videos"]} vídeos que você guardou'} for x in g['temas'][:3]]
    l += [{'termo': x['nome'], 'por': f'você guardou {x["videos"]} vídeos deste perfil'} for x in g['autores'][:2]]
    l += [{'termo': x['trecho'], 'por': f'rende {x["vezes"]:g} vezes o normal em {CANAIS[x["canal"]]["nome"]}'.replace('.', ',')} for x in r]
    vistos = set()
    return [x for x in l if not (x['termo'].lower() in vistos or vistos.add(x['termo'].lower()))][:8]


def _vale(l):
    """Canal que mudou de assunto (aprende_desde, no config.json) só aprende com o que saiu depois da mudança."""
    desde = CANAIS[l['canal']].get('aprende_desde')
    return not desde or (l['quando'] or 0) >= dt.datetime.fromisoformat(desde).timestamp()


def tela(itens):
    with banco() as b:
        linhas = [dict(l) for l in b.execute("SELECT canal, titulo, quando, views, link FROM postados WHERE situacao='postado'") if l['canal'] in CANAIS and _vale(l)]
    g, r = gosto(itens), rende(linhas)
    return {'gosto': g, 'rende': r[:10], 'buscas': buscas(g, r), 'medidos': sum(l['views'] is not None for l in linhas)}

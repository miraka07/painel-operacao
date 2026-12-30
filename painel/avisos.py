"""O sino: vídeo novo no ar, vídeo que passou uma marca de views e o que deu errado. Cada coisa avisa uma vez só.

Não pergunta nada à internet: olha o que as leituras e a fila já gravaram. O que já existia quando o sino
começou a olhar um canal entra como visto, sem barulho."""
import hashlib
import time

from . import postados
from .base import CANAIS, CONFIG, banco
from .fila import Recusa

MARCAS = sorted(CONFIG['marcas_views'])


def _numero(n):
    for corte, um, mais in ((10**6, '1 milhão de', 'milhões de'), (1000, 'mil', 'mil')):
        if n >= corte:
            return um if n == corte else f'{n / corte:g} {mais}'.replace('.', ',')
    return str(n)


def _login(canal):
    """Muda quando o dono entra de novo: assim uma queda avisa uma vez, mesmo religando o painel, e a próxima queda avisa outra."""
    from . import chaves
    nome = f'PAINEL_{"YT" if CANAIS[canal]["rede"] == "youtube" else "FB"}_{canal.upper()}'
    return hashlib.sha256(chaves.ler(nome).encode()).hexdigest()[:12]


def varrer():
    """Compara o que está gravado com o que já foi avisado."""
    from . import carteiro  # ele usa este arquivo
    caidos = {c: p['motivo'] for c, p in carteiro.pausas().items() if not p['ate']}
    with banco() as b:
        b.executescript(postados.ESQUEMA)
        b.execute('BEGIN IMMEDIATE')  # duas varreduras ao mesmo tempo não avisam duas vezes
        agora, inicio, ja, topo = time.time(), {}, set(), {}
        for l in b.execute('SELECT tipo, alvo, marca, em FROM avisos'):
            if l['tipo'] == 'inicio':
                inicio[l['alvo']] = l['em']
            elif l['tipo'] == 'viral':
                topo[l['alvo']] = max(topo.get(l['alvo'], 0), int(l['marca']))
            else:
                ja.add((l['tipo'], l['alvo'], l['marca']))

        def por(tipo, canal, alvo, marca, texto, calado, em=None):
            b.execute('INSERT OR IGNORE INTO avisos(em, tipo, canal, alvo, marca, texto, visto) VALUES(?,?,?,?,?,?,?)',
                      (em if calado and em else agora, tipo, canal, alvo, marca, texto, agora if calado else None))
            ja.add((tipo, alvo, marca))

        primeira = '*' not in inicio
        if primeira:
            por('inicio', '', '*', '', '', True)

        # A fila primeiro: ela sabe a hora certa em que o vídeo dela foi ao ar.
        esperando = set()
        for p in b.execute('SELECT * FROM postagens'):
            c, alvo = p['canal'], f'{p["canal"]}/{p["remoto"]}'
            if c not in CANAIS:
                continue
            nome, titulo = CANAIS[c]['nome'], ' '.join((p['titulo'] or p['descricao']).split())[:90]
            if p['estado'] in ('erro', 'incerta'):
                k = 'erro', f'postagem/{p["id"]}', str(int(p['liberado'] or p['criado']))  # um aviso por tentativa
                if k not in ja:
                    por(k[0], c, k[1], k[2], f'{nome}: {"não sei se saiu" if p["estado"] == "incerta" else "não saiu"} "{titulo}". {p["erro"]}'.strip(), primeira, p['mexido'])
            if p['remoto'] and p['estado'] == 'publicada':
                if ('postado', alvo, '') not in ja:
                    por('postado', c, alvo, '', f'{nome} postou "{titulo}"', primeira, p['saiu'])
            elif p['remoto'] and p['estado'] != 'cancelada':
                esperando.add(alvo)

        for c, motivo in caidos.items():
            k = 'erro', f'canal/{c}', _login(c)
            if k not in ja:
                por(k[0], c, k[1], k[2], f'{CANAIS[c]["nome"]} está desligado: entre de novo em Conexões. {motivo}', False)

        linhas = [l for l in b.execute('SELECT canal, id, titulo, quando, views, origem FROM postados WHERE situacao=?', ('postado',)) if l['canal'] in CANAIS]
        for c in {l['canal'] for l in linhas if l['origem'] in ('api', 'youtube')} - set(inicio):  # primeira leitura deste canal
            por('inicio', c, c, '', '', True)
            inicio[c] = agora
        for l in linhas:
            c, alvo = l['canal'], f'{l["canal"]}/{l["id"]}'
            if c not in inicio:
                continue  # só as notas falam dele: ainda não há leitura
            nome, velho = CANAIS[c]['nome'], not l['quando'] or l['quando'] < inicio[c]
            if l['quando'] and alvo not in esperando and ('postado', alvo, '') not in ja:
                por('postado', c, alvo, '', f'{nome} postou "{l["titulo"]}"', velho, l['quando'])
            if l['views'] is None:
                continue  # não medido não é zero
            m = max((x for x in MARCAS if x <= l['views']), default=0)
            if alvo not in topo and velho:  # primeira medida de vídeo antigo: só guarda de onde ele parte (0 não aparece na tela)
                por('viral', c, alvo, str(m), f'{nome}: "{l["titulo"]}" passou de {_numero(m)} views', True, l['quando'])
            elif m > topo.get(alvo, 0):
                por('viral', c, alvo, str(m), f'{nome}: "{l["titulo"]}" passou de {_numero(m)} views', False)


def lista(quantos=60):
    """Os que faltam ver têm lugar garantido; na ordem, o mais novo primeiro."""
    with banco() as b:
        b.executescript(postados.ESQUEMA)
        r = b.execute("""SELECT a.*, coalesce(nullif(p.titulo,''), q.titulo, '') titulo, coalesce(nullif(p.link,''), q.url, '') link, p.views
            FROM (SELECT * FROM avisos WHERE tipo<>'inicio' AND NOT (tipo='viral' AND marca='0') ORDER BY visto IS NOT NULL, em DESC, id DESC LIMIT ?) a
            LEFT JOIN postados p ON a.tipo<>'erro' AND p.canal=a.canal AND a.alvo=p.canal||'/'||p.id
            LEFT JOIN postagens q ON q.id=(SELECT max(id) FROM postagens WHERE a.tipo<>'erro' AND canal=a.canal AND remoto<>'' AND a.alvo=canal||'/'||remoto)
            ORDER BY a.em DESC, a.id DESC""", (quantos,))
        return [dict(l) for l in r]


def vistos(ids=None):
    """Sem lista, marca todos."""
    onde, v = ('', []) if ids is None else (f' AND id IN ({",".join("?" * len(ids[:500]))})', [int(i) for i in ids[:500]])
    with banco() as b:
        return b.execute('UPDATE avisos SET visto=? WHERE visto IS NULL' + onde, (time.time(), *v)).rowcount


def replicar(aviso=None, canal='', video=''):
    """Leva um vídeo nosso para o garimpo, marcado para replicar o esqueleto. Pelo aviso do sino ou pelo canal e id do vídeo."""
    from . import garimpo
    with banco() as b:
        b.executescript(postados.ESQUEMA)
        if aviso is not None:
            a = b.execute("SELECT canal, alvo FROM avisos WHERE id=? AND tipo IN ('postado','viral')", (int(aviso),)).fetchone()
            if not a:
                raise Recusa('Este aviso não tem vídeo para replicar.')
            canal, video = a['canal'], a['alvo'].split('/', 1)[1]
        if canal not in CANAIS:
            raise Recusa('Canal desconhecido.')
        p = b.execute('SELECT titulo, link FROM postados WHERE canal=? AND id=?', (canal, video)).fetchone()
        q = b.execute("SELECT titulo, url link FROM postagens WHERE canal=? AND remoto=? AND remoto<>'' ORDER BY id DESC", (canal, video)).fetchone()
    x = next((x for x in (p, q) if x and x['link']), None)
    if not x:
        raise Recusa('Não tenho o link deste vídeo. Sem ele não dá para guardar no garimpo.')
    n = garimpo.salvar(x['link'], titulo=x['titulo'], autor=CANAIS[canal]['nome'], replicar=True)['id']
    with banco() as b:  # se a pessoa já o tinha guardado navegando, passa a constar como nosso
        b.execute("UPDATE garimpo SET origem='nosso' WHERE id=?", (n,))
    if aviso is not None:
        vistos([aviso])
    return n

"""Lê as fontes reais da operação. Só leitura: nada aqui escreve em pasta de produção ou no cofre."""
import datetime as dt
import glob
import hashlib
import json
import os
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

from . import postados
from .base import CANAIS, COFRE, CONFIG, banco, sha256

FB = Path(CONFIG['fb_engine']) / 'prontos'
PC = Path(CONFIG['painel_canais'])
PROJETOS = '\\\\?\\' + str(Path.home() / '.claude' / 'projects')  # há caminho com mais de 260 letras
PREFIXOS = {c['prefixo']: c['id'] for c in CANAIS.values() if c.get('prefixo')}  # as páginas em que o código do vídeo já diz de quem ele é
_cache = {}
ultimos, ultima_agenda = [], []  # última leitura, usada para conferir pedidos


def ler(caminho):
    p = Path(caminho)
    st = p.stat()
    k = str(p)
    if _cache.get(k, (None,))[0] != (st.st_size, st.st_mtime_ns):
        _cache[k] = ((st.st_size, st.st_mtime_ns), p.read_text(encoding='utf-8-sig', errors='replace'))
    return _cache[k][1]


def chave(caminho):
    return hashlib.sha1(str(caminho).replace('\\', '/').lower().encode()).hexdigest()[:16]


def selo(st):
    """Identidade do arquivo que está na tela, em texto: o navegador arredonda números deste tamanho."""
    return f'{st.st_size}-{st.st_mtime_ns}'


def mesmo(nome, arquivo):
    """O nome escrito na Agenda é deste arquivo? Aceita -v2, -leve e parecidos."""
    stem = Path(arquivo).stem
    return bool(nome) and nome in (stem, _raiz(stem))


def ler_se(p):
    """Nota de apoio: se faltar, o resto da lista continua de pé."""
    try:
        return ler(p)
    except OSError:
        return ''


def limpa(t):
    t = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]+)\]\]', r'\1', t or '')
    return re.sub(r'\*\*|`', '', t).strip()


# ---------- Facebook ----------

def _tabela(texto):
    d = {}
    for linha in texto.splitlines():
        m = re.match(r'\| ([A-Z]{2}\d\d) \| (.*?)\s*\|?\s*$', linha)
        if m:
            d[m[1]] = m[2]
    return d


def _historias():
    """Título e gancho de cada código, da lista dos 40."""
    r = {}
    for linha in ler_se(COFRE / '09-Operacoes' / 'FACEBOOK-Lista-40-Videos.md').splitlines():
        c = [x.strip() for x in linha.strip().strip('|').split('|')]
        if len(c) == 3 and re.fullmatch(r'[A-Z]{2}\d\d', c[0]):
            # Linhas antigas: história | gancho. As outras: esqueleto | história.
            cod, a, b = c
            r[cod] = (a, b) if cod <= 'EP10' else (b, '' if a == 'idem' else a)
    return r


_IGUAIS = {'esta': 'ta', 'estou': 'to', 'estao': 'tao', 'para': 'pra', 'voce': 'ce', 'olhe': 'olha', 'vambora': 'vamos embora', 'para a': 'pra', 'nao e': 'ne'}


def _ouvir(laudo):
    """Onde o laudo ouviu uma palavra diferente do roteiro. Ficam de fora número e jeito de falar, que são só o transcritor."""
    r = []
    for s, era, veio in re.findall(r'^- Fala em ([\d.]+) s: roteiro "(.*?)", ouvido "(.*?)"', laudo, re.M):
        if len(era) < 3 or re.search(r'\d', era + veio) or _IGUAIS.get(era, era) == _IGUAIS.get(veio, veio):
            continue
        # Grafia quase igual é o transcritor; palavra que some ou para no meio pode ser corte.
        if veio == '-' or era.startswith(veio) or SequenceMatcher(None, era, veio).ratio() < .75:
            r.append({'t': float(s), 'era': era, 'veio': '' if veio == '-' else veio})
    return sorted(r, key=lambda x: x['t'])


def _laudo(pasta):
    try:
        t, feito = ler(pasta / 'LAUDO.md'), (pasta / 'LAUDO.md').stat().st_mtime
    except OSError:
        return None
    v = re.search(r'^\*\*(.+?)\*\*', t, re.M)
    avisos = re.search(r'^## Avisos.*?\n(.*?)(?=^## |\Z)', t, re.M | re.S)
    return {'veredito': v[1] if v else '?', 'feito': feito, 'ouvir': _ouvir(t), 'vermelhos': re.findall(r'VERMELHO: ([^|]+?)\s*\|', t),
            'avisos': [limpa(x[2:]) for x in (avisos[1].splitlines() if avisos else []) if x.startswith('- ')][:8]}


def _pronto(estado):
    """Número da versão entregue. Depois do ok do dono, a fila troca "PRONTO v5" por "APROVADO pelo dono no painel 25/12: v5"."""
    m = re.match(r'PRONTO v(\d+)|(?:APROVADO|OK DO DONO)\b[^|]*?\bv(\d+)', estado)
    return int(m[1] or m[2]) if m else None


def _passo(estado):
    """Em que pé está a história que ainda não virou vídeo pronto."""
    for nome, rx in (('trocada', r'descartad|trocad[ao] pel[oa]'), ('em conserto', r'conserto|refazer'), ('montando', r'fila de montagem|montando'), ('falta gerar', r'falta gerar')):
        if re.search(rx, estado, re.I):
            return nome
    return 'em andamento'


def _outras_versoes(item, pasta, cod, versao, alertas):
    """Liga a versão anterior, para comparar, e avisa se a pasta já tem uma mais nova que a da fila."""
    outras = [int(x[1]) for f in os.listdir(pasta) if (x := re.fullmatch(cod + r'-v(\d+)\.mp4', f))]
    antes = [v for v in outras if v < versao]
    if antes:
        item['anterior'] = chave(pasta / f'{cod}-v{max(antes)}.mp4')
        _mapa[item['anterior']] = pasta / f'{cod}-v{max(antes)}.mp4'
    if max(outras, default=0) > versao:
        alertas.append(('aviso', f'{cod}: a fila diz v{versao}, mas já existe v{max(outras)} na pasta.'))


def _da_fila(cod, versao, nota):
    """Vídeo que a fila acabou de dar como pronto e o videos.json ainda não tem: monta a ficha com o que está na pasta dele."""
    p = FB.parent / 'flow' / cod
    try:
        pagina = json.loads(ler_se(p / 'contrato.json') or '{}').get('pagina')
    except (ValueError, AttributeError):
        pagina = None
    falas = [x.strip() for x in ler_se(p / 'falas.txt').splitlines() if x.strip()]
    return {'codigo': cod, 'pagina': 'Shopee', 'pagina_facebook': pagina, 'primeira_fala': falas[0] if falas else None, 'falas': falas, 'versao': versao, 'estado': 'passou',
            'original_para_postar': str(p / f'{cod}-v{versao}.mp4'), 'nota': nota, 'laudo': str(p / 'portao' / 'LAUDO.md')}


def _ultimas():
    """A última decisão que vale de cada arquivo, numa consulta só."""
    with banco() as b:
        return {d['arquivo']: d for d in b.execute('SELECT arquivo, acao, tamanho, mtime_ns, sha256 FROM decisoes WHERE desfeita IS NULL ORDER BY id')}


def _decidido(arq, ultimas):
    """O que o dono decidiu sobre este arquivo, do jeito que ele está agora. Regravado, volta a ser vídeo novo."""
    try:
        st = arq.stat()
    except OSError:
        return None
    d = ultimas.get(str(arq))
    try:  # só a data mudou e o conteúdo é o mesmo: a decisão continua valendo, igual em fila._decisao
        return d['acao'] if d and ((st.st_size, st.st_mtime_ns) == (d['tamanho'], d['mtime_ns']) or st.st_size == d['tamanho'] and sha256(arq) == d['sha256']) else None
    except (OSError, RuntimeError):
        return None


def com_setas(arq):
    """A versão com setas deste arquivo, se ela existir."""
    s = arq.with_name(arq.stem + '-setas.mp4') if arq.name else arq
    return s if s != arq and s.is_file() else None


def _final(arq, ultimas):
    """O reel de afiliado que vai ao ar é o que tem as setas (dono, 26/12). O aprovado sem elas volta para ele ver com setas; o que ele mandou ajustar ou reprovou espera o conserto."""
    setas = com_setas(arq)
    return setas if setas and setas.stat().st_mtime_ns >= arq.stat().st_mtime_ns and _decidido(arq, ultimas) not in ('ajuste', 'reprovado') else arq


def videos_shopee(alertas):
    """Reels de afiliado prontos. O código não diz a página (SC02 é do Sobrado, SC07 é do Baú): quem diz é o videos.json."""
    todos = {x['codigo']: x for x in json.loads(ler(FB / 'videos.json'))['videos'] if x.get('pagina') == 'Shopee'}
    for cod, estado in _tabela(ler_se(FB / 'FILA.md')).items():  # a fila é escrita antes do videos.json: vídeo novo entra na hora
        v, x = _pronto(estado), todos.get(cod)
        if v and cod[:2] not in PREFIXOS and not (x and x.get('estado') == 'passou' and int(x.get('versao') or 0) >= v):
            todos[cod] = {**(x or {}), **_da_fila(cod, v, estado), **({'titulo': x['titulo']} if x and x.get('titulo') else {})}
    todos = list(todos.values())
    paginas = {c['nome']: c['id'] for c in CANAIS.values() if c['rede'] == 'facebook'}
    saida, sem_pagina, sem_arquivo, sem_explicar, ultimas = [], [], [], [], _ultimas()
    for x in todos:
        if x.get('estado') != 'passou':
            continue
        cod, canal, nota = x['codigo'], paginas.get(x.get('pagina_facebook')), x.get('nota') or ''
        if not canal:
            sem_pagina.append(f'{cod} ({x.get("pagina_facebook") or "sem página"})')
            continue
        sem_setas = Path(x.get('original_para_postar') or '')
        arq = _final(sem_setas, ultimas)  # o campo "arquivo" é a cópia comprimida: nunca vale para aprovar
        if not arq.is_file():
            sem_arquivo.append(cod)
            continue
        refaz = arq == sem_setas and com_setas(arq) and not _decidido(arq, ultimas)  # remontado depois das setas: espera as novas, não mostra as velhas
        item = {'canal': canal, 'nome': cod, 'titulo': x.get('titulo') or x.get('primeira_fala') or '', 'gancho': '', 'nota': limpa(nota), 'falas': x.get('falas') or [],
                'versao': f'v{x["versao"]}' + (' com setas' if arq != sem_setas else ''), 'ok_sem_setas': arq != sem_setas and _decidido(sem_setas, ultimas) == 'aprovado', 'etapa': 'postado' if x.get('postado') else 'refazendo' if 'OLHAR' in nota or refaz else 'pronto',
                'laudo': _laudo(Path(x['laudo']).parent) if x.get('laudo') else None}
        _arquivo(item, arq)
        if l := item['laudo']:
            if l['feito'] < item['feito'] - 60:
                l['velho'] = True
            elif re.search(r'alarmes? fals|em falso|por engano', nota, re.I):  # "conferido" sozinho não basta: toda nota daqui diz isso
                l['conferido'] = True
            elif l['veredito'].startswith('REPROVADO') and item['etapa'] == 'pronto' and not item['ok_sem_setas'] and not _decidido(arq, ultimas):
                sem_explicar.append(cod)
        _outras_versoes(item, arq.parent, cod, int(x['versao']), alertas)
        saida.append(item)
    for nivel, cods, texto in (('erro', sem_pagina, 'está pronto, mas o painel não conhece a página dele. Não aparece em Aprovar'),
                               ('erro', sem_arquivo, 'está pronto na lista, mas não achei o arquivo original. Não aparece em Aprovar'),
                               ('aviso', sem_explicar, 'a trava reprovou e a nota não explica por quê. Veja o laudo antes de aprovar')):
        if cods:
            alertas.append((nivel, f'Shopee, {", ".join(cods)}: {texto}.'))
    return saida


def videos_facebook(alertas):
    texto = ler(FB / 'FILA.md')
    cima, _, ativa = texto.partition('## ATIVO')
    cima, ativa = _tabela(cima), _tabela(ativa)
    hist = _historias()
    saida, divergem = [], []
    for cod, estado in {**{k: v for k, v in cima.items() if k not in ativa}, **ativa}.items():
        canal = next((c for c in CANAIS.values() if c.get('prefixo') == cod[:2]), None)
        if not canal:
            continue
        if cod in ativa and cod in cima and _pronto(cima[cod]) != _pronto(estado):
            divergem.append(cod)
        if '| ideia' in estado:
            saida.append({'canal': canal['id'], 'nome': cod, 'titulo': estado.split('|')[0].strip(), 'etapa': 'ideia'})
            continue
        titulo, gancho = hist.get(cod, ('', ''))
        item = {'canal': canal['id'], 'nome': cod, 'titulo': titulo, 'gancho': gancho, 'nota': limpa(estado),
                'falas': [x.strip() for x in ler_se(FB.parent / 'flow' / cod / 'falas.txt').splitlines() if x.strip()]}
        n = _pronto(estado)
        if not n:
            item.update(etapa='producao', passo=_passo(estado))
            saida.append(item)
            continue
        pasta = FB / canal['pasta'] / cod
        arq = pasta / f'{cod}-v{n}.mp4'
        item.update(versao=f'v{n}', etapa='refazendo' if 'OLHAR' in estado else 'pronto', laudo=_laudo(pasta))
        if 'OLHAR' in estado:
            item['nota'] = limpa(estado.split('OLHAR', 1)[1]).lstrip(' (')
        if arq.exists():
            original = FB.parent / 'flow' / cod / arq.name
            dif = original.stat().st_size - arq.stat().st_size if original.exists() else 0
            if dif > 0:  # em prontos ficou uma cópia comprimida: assistir, aprovar e postar é sempre o original
                arq = original
            elif dif < 0:
                alertas.append(('aviso', f'{cod} v{n}: o arquivo de prontos e o de flow são diferentes, e o de flow é menor. O painel usa o de prontos.'))
            _arquivo(item, arq)
            if item['laudo'] and item['laudo']['feito'] < item['feito'] - 60:
                item['laudo']['velho'] = True
            if item['laudo'] and re.search(r'alarmes? fals|(?<!não )conferid|em falso|por engano', estado, re.I):
                item['laudo']['conferido'] = True  # a trava acusou e o chat escreveu que olhou e é alarme falso
            _outras_versoes(item, pasta, cod, n, alertas)
        else:
            item.update(etapa='producao', passo='arquivo sumido')
            alertas.append(('erro', f'{cod}: a fila diz PRONTO v{n}, mas o vídeo não está em {pasta}.'))
        saida.append(item)
    brigam = [i['nome'] for i in saida if i['etapa'] == 'pronto' and 'APROVADO pelo dono' not in i['nota'] and (i.get('laudo') or {}).get('veredito', '').startswith('REPROVADO')
              and not i['laudo'].get('velho') and not i['laudo'].get('conferido')]
    if brigam:
        alertas.append(('aviso', f'FILA.md diz PRONTO, mas o LAUDO da mesma versão diz REPROVADO em {", ".join(brigam)}, e a nota não explica. Veja o laudo antes de aprovar.'))
    if divergem:
        alertas.append(('aviso', f'FILA.md se contradiz em {", ".join(divergem)}: a tabela de cima diz uma coisa, '
                                 'a "ATIVO" diz outra. O painel usa a "ATIVO".'))
    return saida


# ---------- YouTube ----------

_mapa = {}  # chave -> caminho: só o que está aqui pode ser servido


def _arquivo(item, arq):
    st = arq.stat()
    item.update(chave=chave(arq), arquivo=str(arq), tamanho=st.st_size, mtime_ns=st.st_mtime_ns, feito=st.st_mtime, selo=selo(st))
    _mapa[item['chave']] = arq


def _quando(dia, mes, hora, minuto):
    """As notas não escrevem o ano: é o mais perto de hoje."""
    hoje = dt.date.today()
    ano = min((hoje.year - 1, hoje.year, hoje.year + 1), key=lambda a: abs((dt.date(a, int(mes), min(int(dia), 28)) - hoje).days))
    try:
        return dt.datetime(ano, int(mes), int(dia), int(hora), int(minuto or 0)).timestamp()
    except ValueError:
        return None


def agenda_registro():
    """Agendamentos anotados em dois lugares: a tabela do Registro e a lista na nota da tarefa (`agenda_registro`, no config.json)."""
    c = CONFIG.get('agenda_registro')
    if not c:
        return []
    r = {}
    for linha in ler(COFRE / '06-Aprendizados' / 'Registro-Experimentos.md').splitlines():
        if m := re.match(r'\| (\d\d)/(\d\d) (\d\d?)h(\d\d)? (https://\S+) \| (t\d+\w*)[^|]*\| ([^|]+)', linha):
            r[m[5]] = {'quando': _quando(*m.groups()[:4]), 'arquivo': m[6], 'titulo': limpa(m[7])}
    for linha in ler(COFRE / '08-Tarefas' / c['nota']).splitlines():
        if m := re.match(r'\s*- (\d\d)/(\d\d) (\d\d?)h(\d\d)?: ([^,]+), (https://\S+)', linha):
            r[m[6]] = {'quando': _quando(*m.groups()[:4]), 'arquivo': '', 'fim': re.sub(r'\s+', '-', m[5].strip().lower()), 'titulo': limpa(m[5])}
    return [{'canal': c['canal'], 'link': k, **v} for k, v in r.items() if v['quando']]


def agenda():
    """Linhas '| dd/mm hh:mm | título | formato | arquivo | link |' da Agenda, do canal em `agenda_canal`, no config.json."""
    canal = CONFIG.get('agenda_canal')
    if not canal:
        return []
    r = []
    for linha in ler(COFRE / '05-Producao' / 'Agenda-Postagens.md').splitlines():
        c = [x.strip() for x in linha.strip().strip('|').split('|')]
        m = re.fullmatch(r'(\d\d)/(\d\d) (\d\d?):(\d\d)', c[0]) if linha.startswith('|') else None
        if not m or len(c) < 4:
            continue
        q = _quando(*m.groups())
        if not q:
            continue
        link = re.search(r'https://\S+', c[-1])
        r.append({'canal': canal, 'quando': q, 'titulo': limpa(c[1]), 'arquivo': limpa(c[3]), 'link': link[0] if link else ''})
    return r


def _entregues():
    """Vídeos que alguém entregou de verdade: a nota da tarefa tem a linha "Final:", "Vídeo:" ou "Arquivos:", ou o dono já decidiu sobre o arquivo."""
    r = set()
    for f in (COFRE / '08-Tarefas').glob('*.md'):
        for linha in ler_se(f).splitlines():
            if re.match(r'\s*- \**(Final|Vídeos?|Arquivos?)\**:', linha):
                r |= {Path(x).stem for x in re.findall(r'`([^`]+\.mp4)`', linha)}
    with banco() as b:
        return r | {Path(d['arquivo']).stem for d in b.execute('SELECT arquivo FROM decisoes WHERE desfeita IS NULL')}


def _ja_no_ar():
    """{nome do arquivo: (id, hora)}: a nota cita o vídeo e, até 3 linhas depois, diz PUBLICADO com o link do YouTube."""
    r = {}
    for f in (COFRE / '08-Tarefas').glob('*.md'):
        stem, onde = '', -9
        for i, linha in enumerate(ler_se(f).splitlines()):
            if linha.startswith('#'):
                stem = ''
            if '.mp4`' in linha and (m := re.findall(r'([^`\\/]+)\.mp4`', linha)):
                stem, onde = m[-1], i
            m = 'PUBLICADO' in linha and re.search(r'PUBLICADO.*?(?:shorts/|youtu\.be/|watch\?v=)([\w-]{11})', linha)
            if m and stem and i - onde <= 3:
                h = re.search(r'PUBLICADO em (\d\d)/(\d\d)\D*?(\d\d?)h(\d\d)?', linha)
                r[stem] = (m[1], _quando(h[1], h[2], h[3], h[4] or 0) if h else None)
    return r


def _mesmo_titulo(t):
    return re.sub(r'\W+', '', re.sub(r'#\w+', '', t or '')).lower()


def _ficha_solta(pasta, nome):
    """Ficha guardada longe do vídeo: a 1ª linha diz de qual história ela é. A thumb tem o mesmo número."""
    for f in sorted(Path(pasta).glob('ficha-*.txt')):
        if nome.replace('-', ' ') in ler(f).split('\n', 1)[0].lower():
            return f, f.with_name(f.name.replace('ficha-', 'thumb-')).with_suffix('.jpg')
    return None, None


def _textos(caminho):
    """Arquivo com o título e a descrição de vários vídeos (há canal que usa um só). Vídeo citado ali foi entregue."""
    return {re.sub(r'^subir-', '', Path(x['arquivo']).stem): x for x in json.loads(ler(caminho)) if isinstance(x, dict) and x.get('arquivo')} if caminho else {}


PEDACO = re.compile(r'([-_]antes_do_volume|-leve|-completo|-previa|-v\d+|-\d-(?:gancho|transformacao|camera-e-nome))$')


def _raiz(stem):
    while (n := PEDACO.sub('', stem)) != stem:
        stem = n
    return stem


def _ficha(t):
    """Lê o .txt que acompanha o Short: título, descrição, comentário e situação."""
    def bloco(nome):
        m = re.search(rf'^{nome}[^\n]*\n(.*?)(?=\n\n[A-ZÇÃÉÍÓÚÊ ]{{4,}}(?: \(.*\))?\n|\Z)', t, re.M | re.S)
        return m[1].strip() if m else ''
    f = {'titulo': bloco('TÍTULO').split('\n')[0], 'descricao': bloco('DESCRIÇÃO'), 'comentario': bloco('COMENTÁRIO FIXADO')}
    if m := re.search(r'AGENDADO para (\d\d)/(\d\d)/(\d{4}),? (\d\d?)h(\d\d)?', t):
        f['agendado'] = dt.datetime(int(m[3]), int(m[2]), int(m[1]), int(m[4]), int(m[5] or 0)).timestamp()
    elif m := re.search(r'agendar para (\d\d)/(\d\d)/(\d{4}),? às (\d\d?)h(\d\d)?.*?AGENDADO: (https://\S+)', t):
        f['agendado'], f['link'] = dt.datetime(int(m[3]), int(m[2]), int(m[1]), int(m[4]), int(m[5] or 0)).timestamp(), m[6]
    f['aprovado_fora'] = bool(re.search(r'Aprovado pelo dono|^APROVADO PELO DONO', t, re.M))
    f['publicado'] = bool(re.search(r'PUBLICADO|NO AR', t))
    if m := re.search(r'PUBLICADO em (\d\d)/(\d\d)/(\d{4}),? ~?(\d\d?)h(\d\d)?', t):
        f['publicado'] = dt.datetime(int(m[3]), int(m[2]), int(m[1]), int(m[4]), int(m[5] or 0)).timestamp()
    return f


def _nao_esquecer(ag, posts):
    """Vídeo antigo só continua na lista se alguém ainda espera por ele."""
    nomes = {a['arquivo'] for a in ag if not a['link']} | {Path(p['arquivo']).stem for p in posts}
    for linha in ler_se(COFRE / '05-Producao' / 'Agenda-Postagens.md').splitlines():
        if 'aguardando aprovação' in linha.lower():
            nomes |= set(re.findall(r'`([^`]+)`', linha))
    with banco() as b:
        return nomes | {Path(d['arquivo']).stem for d in b.execute("SELECT arquivo FROM decisoes WHERE acao='aprovado' AND desfeita IS NULL")}


def videos_youtube(ag, alertas, posts=()):
    corte = time.time() - CONFIG['dias_youtube'] * 86400
    desde = min(corte, dt.datetime.fromisoformat(CONFIG['pendentes_desde']).timestamp())  # sem decisão, espera o dono pelo tempo que for
    manter = set(_nao_esquecer(ag, posts)) - {None, ''}
    nomes_de = lambda stem: {stem, _raiz(stem)}  # o nome escrito na Agenda pode vir sem o -v2 ou o -leve
    esperados, entregues, no_ar = set(manter), _entregues(), _ja_no_ar()
    titulos = {(c, _mesmo_titulo(x.get('titulo'))): x for c, l in postados.lista().items() for x in l if x['situacao'] == 'postado' and x.get('quando')}
    saida = []
    for fonte in CONFIG['pastas_youtube']:
        pasta = Path(fonte['pasta'])
        try:
            nomes = list(os.scandir(pasta))
        except OSError as e:
            alertas.append(('erro', f'Não abriu {pasta}: {e.strerror}'))
            continue
        grupos, textos = {}, tentar(alertas, f'Títulos em {fonte.get("textos")}', _textos, fonte.get('textos'), vazio={})
        imagens = {f.name for f in nomes if f.name.lower().endswith(('.jpg', '.png'))}
        for f in nomes:
            if f.name.endswith('.mp4') and (f.stat().st_mtime > desde or manter & nomes_de(f.name[:-4])):
                grupos.setdefault(_raiz(f.name[:-4]), []).append(f)
        for raiz, fs in grupos.items():
            def ordem(f):
                s = f.name[:-4]
                v = re.findall(r'-v(\d+)', s)
                parte = bool(re.search(r'-\d-(gancho|transformacao|camera)|antes_do_volume', s))
                return (not parte, '-previa' not in s, int(v[-1]) if v else 1, '-leve' not in s, f.stat().st_mtime)
            melhor = max(fs, key=ordem)
            stem = melhor.name[:-4]
            if re.search(r'-previa|antes_do_volume|-\d-(gancho|transformacao|camera)', stem):
                continue  # só existe pedaço ou prévia: ainda não é vídeo
            canal = next(c for rx, c in fonte['regras'] if re.search(rx, stem))
            item = {'canal': canal, 'nome': re.sub(r'^teste-(\d{4}-\d\d-\d\d-)?', '', raiz), 'gancho': '', 'nota': '',
                    'teste': stem.startswith('teste-'), 'titulo': '', 'grupo': _grupo(canal, stem)}
            _arquivo(item, Path(melhor.path))
            versao = re.findall(r'-v\d+', stem)
            item['versao'] = versao[-1][1:] if versao else ''
            leve = [f for f in fs if f.name[:-4] == stem + '-leve' or f.name[:-4] == stem.replace('-completo', '') + '-leve']
            if leve and leve[0].stat().st_mtime >= item['feito']:  # versão leve só para assistir; a decisão vale para o arquivo principal
                item['ver'] = chave(leve[0].path)
                _mapa[item['ver']] = Path(leve[0].path)
            for base in (stem, raiz):
                for sufixo in ('-thumb.jpg', '-capa.jpg', '-thumb.png', '-capa.png'):
                    if base + sufixo in imagens and 'capa' not in item:
                        item['capa'] = chave(pasta / (base + sufixo))
                        item['capa_arquivo'] = str(pasta / (base + sufixo))
                        _mapa[item['capa']] = pasta / (base + sufixo)
            for base in (stem, raiz):
                if (pasta / (base + '.txt')).exists():
                    item.update({k: v for k, v in _ficha(ler(pasta / (base + '.txt'))).items() if v})
                    break
            if not item['titulo'] and (t := textos.get(re.sub(r'^teste-', '', stem)) or textos.get(re.sub(r'^teste-', '', raiz))):
                item.update(titulo=t.get('titulo') or '', descricao=t.get('descricao') or '')
            com_ficha = bool(item['titulo'])
            item['titulo'] = item['titulo'] or CONFIG['titulos'].get(item['nome'], '')  # vídeo entregue sem ficha
            if not com_ficha and fonte.get('fichas'):
                f, thumb = _ficha_solta(fonte['fichas'], item['nome'])
                if f:
                    item.update({k: v for k, v in _ficha(ler(f)).items() if v})
                    if 'capa' not in item and thumb.is_file():
                        item.update(capa=chave(thumb), capa_arquivo=str(thumb))
                        _mapa[item['capa']] = thumb
            for a in ag:
                if a.get('fim') and a['canal'] == canal and re.search(r'(^|-\d+-)' + re.escape(a['fim']) + '$', raiz):  # "navio" é o mar-4-navio, não o mar-8-trabalhar-navio
                    a['arquivo'] = stem
            na_agenda = [a for a in ag if a['canal'] == canal and a['arquivo'] in (stem, raiz)]
            if na_agenda:
                a = na_agenda[-1]
                item['titulo'] = item['titulo'] or a['titulo']
                if a['link']:
                    item['link'] = a['link']
                    item['publicado' if a['quando'] < time.time() else 'agendado'] = a['quando']
                else:
                    item['perdeu'] = a['quando']
            visto = titulos.get((canal, _mesmo_titulo(item['titulo']))) if item['titulo'] else None
            if not item.get('publicado') and stem in no_ar:  # a nota já diz que saiu: nunca oferecer de novo
                item['link'], q = no_ar[stem]
                item['publicado'] = q or item['feito']
            elif not item.get('publicado') and visto and visto['quando'] > item['feito'] - 86400:  # o mesmo título já está no ar neste canal
                item['publicado'], item['link'] = visto['quando'], visto['id']
            if item.get('publicado') or (item.get('agendado') or 1e18) < time.time():
                item['etapa'] = 'postado'
            elif item.get('agendado'):
                item['etapa'] = 'agendado'
            elif com_ficha or na_agenda or 'capa' in item or entregues & {stem, raiz} or esperados & nomes_de(stem):
                item['etapa'] = 'pronto'
            else:
                continue  # prova ou demonstração: ninguém entregou este arquivo, então o dono não precisa vê-lo
            if item['etapa'] == 'postado' and item['feito'] <= corte and not manter & nomes_de(stem):
                continue  # já saiu faz dias: está no registro de postados
            saida.append(item)
    return saida


def _grupo(canal, stem=''):
    """História de IA, 3D ou meme. O canal diz o normal; o nome do arquivo diz qual vídeo dele é meme antigo."""
    c = CANAIS[canal]
    return 'shorts' if c.get('nome_meme') and re.search(c['nome_meme'], stem) else c['grupo']


# ---------- Cofre ----------

def decisoes_pendentes():
    """A nota tem decisão aberta em várias seções, não só em "Pendentes"."""
    t = ler(COFRE / '01-Dashboard' / 'Aprovacoes.md')
    r = []
    for m in re.finditer(r'^- ⏳ ((\d\d)/(\d\d).*)', t, re.M):  # avisos soltos: depois de uma semana já venceram
        q = _quando(m[2], m[3], 0, 0)
        if q and q > time.time() - 7 * 86400:
            r.append({'titulo': limpa(m[1].partition(':')[0]).partition('· ')[2] or limpa(m[1])[:90], 'peso': '', 'data': f'{m[2]}/{m[3]}', 'decisao': '', 'corpo': limpa(m[1])[:4000]})
    for b in re.findall(r'^### (.*?)(?=^##|\Z)', t, re.M | re.S):
        titulo, _, corpo = b.partition('\n')
        p = re.search(r'ALTA|MÉDIA|BAIXA', titulo)
        if not p or '✅' in titulo or 'DECIDIDO' in titulo:
            continue
        d = re.search(r'(\d\d/\d\d)', titulo)
        dec = re.search(r'\*\*Decisão:\*\*(.*?)(?=\n- \*\*|\Z)', corpo, re.S)
        r.append({'titulo': limpa(re.sub(r'^[\w.]*\.?\s*(NOVO \S+,\s*)?(ALTA|MÉDIA|BAIXA)?[^:]*:\s*', '', titulo) or titulo),
                  'peso': p[0], 'data': d[1] if d else '',
                  'decisao': limpa(re.sub(r'\s+', ' ', dec[1])) if dec else '', 'corpo': corpo.strip()[:4000]})
    return sorted(r, key=lambda x: {'ALTA': 0, 'MÉDIA': 1, 'BAIXA': 2}.get(x['peso'], 3))


def tarefas():
    r = []
    for f in (COFRE / '08-Tarefas').glob('*.md'):
        m = re.match(r'---\s*\n(.*?)\n---', ler(f), re.S)
        fm = dict(re.findall(r'^([A-Za-z_]+):[ \t]*(.*?)[ \t]*$', m[1], re.M)) if m else {}
        fm = {k: v.strip('"\'') for k, v in fm.items()}
        if fm.get('status') in (None, 'arquivado', 'concluido'):
            continue
        r.append({'nome': f.stem, 'status': fm['status'], 'operacao': fm.get('operacao', ''), 'prioridade': fm.get('prioridade', ''),
                  'acao': limpa(fm.get('proxima_acao', '')), 'mexida': f.stat().st_mtime})
    return sorted(r, key=lambda x: -x['mexida'])


def ultima_leitura(canal):
    """Última seção de métrica do canal nas notas (usada enquanto a API não está conectada)."""
    fb = canal['rede'] == 'facebook'
    rel = '01-Dashboard/Facebook-Metricas.md' if fb else '06-Aprendizados/Painel-Metricas.md'
    t = ler(COFRE / rel)
    rx = re.compile(re.escape(canal['nome']) if fb else canal.get('metrica', '$^'), re.I)
    r = []
    for p in re.split(r'^## ', t, flags=re.M)[1:]:
        titulo, _, corpo = p.partition('\n')
        if fb and not re.search(r'leitura|métrica', titulo, re.I):  # agenda e estudo não são medição
            continue
        if rx.search(p if fb else titulo):
            r.append((_dia(titulo), titulo.strip(), corpo.strip()))
    if fb:  # leitura avulsa, numa linha só
        for m in re.finditer(r'^- (\d\d/\d\d \d\d?:\d\d) · (.+)', t, re.M):
            if rx.search(m[2]) and re.search(r'[\d.]+\*{0,2} views', m[2]):
                r.append((_dia(m[1]), f'Leitura {m[1]}', m[2].strip()))
    if not r:
        return None
    r = sorted(enumerate(r), key=lambda x: (x[1][0], x[0]))[-1][1]
    return {'titulo': r[1], 'texto': r[2][:9000], 'lida': r[0] or None}


def _dia(t):
    m = re.search(r'(\d\d)/(\d\d)(?:/\d{4})?(?:\D{1,4}(\d\d?)[:h](\d\d)?)?', t)
    return (_quando(m[1], m[2], m[3] or 0, m[4] or 0) or 0) if m else 0


# ---------- Chrome, rotinas e chats ----------

CHROMES = CONFIG['chromes']


def trava():
    t = json.loads(ler(PC / 'trava.json'))
    ts, ja = lambda s: dt.datetime.fromisoformat(s).timestamp(), time.time()
    dentro = []
    for v in t.get('dentro') or [x for x in [t.get('vez')] if x]:  # até 27/12 o Chrome era de um chat por vez
        fazendo = v.get('fazendo') or ''
        m = re.search(r'~(\d+) min', fazendo)
        dentro.append({'sessao': v['sessao'], 'perfil': CHROMES.get(v.get('perfil'), v.get('perfil') or ''), 'lugar': v.get('lugar') or '', 'fazendo': fazendo, 'desde': ts(v['desde']),
                       'previsto': int(m[1]) if m else None, 'vencida': ja - ts(v.get('renovado') or v['desde']) > 1800})
    # Pedido de fila com mais de 12 horas foi esquecido por quem pediu.
    fila = [{'sessao': q['sessao'], 'desde': ts(q['desde'])} for q in t.get('fila') or [] if ja - ts(q['desde']) < 43200]
    avisos = [{'sessao': a['sessao'], 'em': ts(a['quando']), 'texto': a['texto']} for a in t.get('avisos') or [] if ja - ts(a['quando']) < 86400]
    return {'dentro': sorted(dentro, key=lambda x: x['desde']), 'fila': fila, 'avisos': avisos[-3:][::-1]}


TIPOS = [('gerar no Flow', r'flow|muse|omni|gerar|clipe|imagem|imagens|nano'), ('Trello', r'trello|cart|esteira'),
         ('postar, comentar e medir', r'coment|insight|m[ée]tric|reten|leitura|analytics|studio|agendar|public|postar|thumb|short|reel|planner|business|facebook|fb ')]


def uso_chrome(dias=3):
    """No que o Chrome foi gasto, pelo diário da trava. O tipo sai do texto que cada sessão escreveu."""
    horas, abertas, ano, agora = {}, {}, dt.date.today().year, dt.datetime.now()
    for linha in ler(PC / 'trava.log').splitlines():
        m = re.match(r'(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d) (PEGOU|ENTROU|SOLTOU|VENCIDA) (.*)', linha)
        if not m:
            continue
        t = dt.datetime(ano, int(m[2]), int(m[1]), int(m[3]), int(m[4]), int(m[5]))
        if t > agora + dt.timedelta(days=2):
            t = t.replace(year=ano - 1)
        quem = re.split(r' (?:Profile \d+|Default)\b| \(', m[7])[0].strip()
        entrou = m[6] in ('PEGOU', 'ENTROU')
        # Diário antigo: o perfil vinha com o nome da pessoa e ficava grudado no nome da sessão.
        chave_ = quem if entrou or quem in abertas else next((k for k in reversed(abertas) if k.startswith(quem + ' ')), quem)
        vez = abertas.pop(chave_, None)
        if entrou:  # entrar de novo sem sair é trocar de lugar
            abertas[quem] = (t, m[7].lower())
        if vez:
            ini = max(vez[0], agora - dt.timedelta(days=dias))
            # Vez abandonada só é registrada quando outro chat olha, às vezes dias depois: conta os 30 min da regra.
            fim = min(t, vez[0] + dt.timedelta(minutes=30)) if m[6] == 'VENCIDA' else t
            if fim > ini:
                tipo = next((n for n, rx in TIPOS if re.search(rx, vez[1])), 'outros')
                horas[tipo] = horas.get(tipo, 0) + (fim - ini).total_seconds() / 3600
    total = sum(horas.values())
    if not total:
        return 'sem registro.'
    return f'{total:.0f} h somando todos os chats. ' + ', '.join(f'{100 * h / total:.0f}% {n}' for n, h in sorted(horas.items(), key=lambda x: -x[1])) + '.'


def _campo_cron(campo, valor, ini, fim):
    for p in campo.split(','):
        faixa, _, passo = p.partition('/')
        a, b = (ini, fim) if faixa == '*' else ((int(x) for x in faixa.split('-')) if '-' in faixa else (int(faixa), fim if passo else int(faixa)))
        if a <= valor <= b and (valor - a) % int(passo or 1) == 0:
            return True
    return False


def proxima(cron, agora=None):
    m, h, d, mes, s = cron.split()
    t = (agora or dt.datetime.now()).replace(second=0, microsecond=0)
    for dia in range(0, 370):
        x = t + dt.timedelta(days=dia)
        dia_ok, sem_ok = _campo_cron(d, x.day, 1, 31), _campo_cron(s, x.isoweekday() % 7, 0, 6)
        # Regra do cron: com dia do mês E dia da semana marcados, basta um dos dois.
        if not _campo_cron(mes, x.month, 1, 12) or not ((dia_ok or sem_ok) if d != '*' and s != '*' else (dia_ok and sem_ok)):
            continue
        for hora in range(24):
            if not _campo_cron(h, hora, 0, 23):
                continue
            for minuto in range(60):
                y = x.replace(hour=hora, minute=minuto)
                if y > t and _campo_cron(m, minuto, 0, 59):
                    return y.timestamp()
    return None


def rotinas():
    achados = glob.glob(CONFIG['rotinas_json'] + '/*/*/scheduled-tasks.json')
    if not achados:
        return []
    r = []
    for t in json.loads(ler(max(achados, key=os.path.getmtime))).get('scheduledTasks', []):
        if not t.get('enabled') or not t.get('cronExpression'):
            continue
        u = t.get('lastRunAt')
        r.append({'nome': t.get('displayName') or t['id'], 'proxima': proxima(t['cronExpression']),
                  'ultima': dt.datetime.fromisoformat(u.replace('Z', '+00:00')).timestamp() if u else None})
    return sorted(r, key=lambda x: x['proxima'] or 9e18)


_chat = {}
FIM = 400_000


def _ler_fim(caminho, tamanho):
    """Só o fim do arquivo: há conversa com quase 1 GB."""
    with open(caminho, 'rb') as h:
        h.seek(max(0, tamanho - FIM))
        linhas = h.read().split(b'\n')
    r = {'titulo': '', 'rotina': False, 'recado': '', 'pergunta': '', 'fechou': False}
    for bruto in linhas[1:] if tamanho > FIM else linhas:
        try:
            d = json.loads(bruto)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        tipo = d.get('type')
        if tipo in ('custom-title', 'ai-title'):
            r['titulo'] = d.get('customTitle') or d.get('aiTitle') or r['titulo']
        if tipo not in ('user', 'assistant') or d.get('isSidechain'):
            continue
        msg = d.get('message') or {}
        c = msg.get('content')
        if tipo == 'user':
            r['fechou'] = False
            if isinstance(c, str) or not any(isinstance(x, dict) and x.get('type') == 'tool_result' for x in c or []):
                r['pergunta'] = ''  # o dono (ou a rotina) falou: a pergunta antiga já foi respondida
            continue
        r['fechou'] = msg.get('stop_reason') == 'end_turn'
        for x in c if isinstance(c, list) else []:
            if x.get('type') == 'text' and x['text'].strip():
                r['recado'] = limpa(x['text'])[:400]
            elif x.get('type') == 'tool_use' and x.get('name', '').endswith('wrap_up') and isinstance(x.get('input'), dict):
                r['resumo'], r['pergunta'] = x['input'].get('recap', ''), x['input'].get('ask', '')
            elif x.get('type') == 'tool_use' and x.get('name') == 'AskUserQuestion':
                q = (x.get('input') or {}).get('questions') or [{}]
                r['pergunta'] = q[0].get('question', '') if isinstance(q[0], dict) else ''
    return r


def _recentes(horas=48):
    corte = time.time() - horas * 3600
    fs = []
    for d in os.scandir(PROJETOS):
        if d.is_dir():
            fs += [(f.stat(), f.path) for f in os.scandir(d.path) if f.name.endswith('.jsonl')]
    return sorted((x for x in fs if x[0].st_mtime > corte), key=lambda x: -x[0].st_mtime)[:60]


def arquivos_chat():
    return [p for _, p in _recentes()]


def chats(horas=48):
    from .leitura import esconder, id_chat
    fs = _recentes(horas)
    try:
        vigia = json.loads(ler(PC / 'vigia_tokens_estado.json'))
    except (OSError, ValueError):
        vigia = {}
    ctx, gasto, dia = {}, {}, time.time() - 86400
    for ts, arq, custo, tam in vigia.get('msgs', {}).values():
        if ts > ctx.get(arq, (0, 0))[0]:
            ctx[arq] = (ts, tam)
        if ts > dia:
            gasto[arq] = gasto.get(arq, 0) + custo
    total = sum(gasto.values()) or 1
    r = []
    for st, p in fs:
        k = (st.st_size, st.st_mtime_ns)
        if _chat.get(p, (None,))[0] != k:
            try:
                _chat[p] = (k, _ler_fim(p, st.st_size))
            except OSError:
                continue
        c = _chat[p][1]
        rel = os.path.relpath(p, PROJETOS)
        v = vigia.get('arquivos', {}).get(rel, {})
        quieto = time.time() - st.st_mtime
        estado = 'pergunta' if c['pergunta'] and c['fechou'] else 'terminou' if c['fechou'] else 'ativo' if quieto < 300 else 'parado'
        r.append({'id': id_chat(p), 'titulo': esconder(c['titulo'] or v.get('titulo') or 'Sem título'), 'rotina': bool(v.get('rotina')), 'ultimo': st.st_mtime,
                  'estado': estado, 'recado': esconder(c.get('resumo') or c['recado']), 'pergunta': esconder(c['pergunta']),
                  'contexto': ctx.get(rel, (0, 0))[1], 'gasto': round(100 * gasto.get(rel, 0) / total, 1)})
    return r


# ---------- Tudo junto ----------

def tentar(alertas, nome, f, *a, vazio=None):
    """Fonte que falha vira alerta na tela, nunca zero em silêncio."""
    try:
        return f(*a)
    except FileNotFoundError if CONFIG.get('instalacao_nova') else ():  # instalação sem as notas e pastas do dono: vazio não é erro
        return vazio
    except Exception as e:  # uma nota mal formada não pode derrubar o painel inteiro
        alertas.append(('erro', f'{nome}: não consegui ler ({type(e).__name__}: {str(e)[:140]})'))
        return vazio


def _fila_do_painel(estados):
    with banco() as b:
        return [dict(p) for p in b.execute(f"SELECT canal, arquivo, titulo, quando, estado FROM postagens WHERE estado IN ({','.join('?' * len(estados))})", estados)]


def _so_na_fila(videos, posts):
    """Vídeo que um agente pôs na fila e nenhuma nota cita: sem isto o dono não teria onde assistir e aprovar."""
    tem = {v.get('chave') for v in videos}
    for p in posts:
        arq = Path(p['arquivo'])
        if chave(arq) not in tem and arq.is_file() and not com_setas(arq):
            tem.add(chave(arq))
            item = {'canal': p['canal'], 'nome': arq.stem, 'titulo': p['titulo'], 'gancho': '', 'nota': 'Veio pela fila de postagem.', 'etapa': 'pronto'}
            _arquivo(item, arq)
            videos.append(item)


def _decididos(videos):
    """O que o dono já decidiu continua abrindo, mesmo depois que a lista andou para outra versão ou que ele desfez a decisão."""
    tem, titulos = {v.get('chave') for v in videos}, {}
    for x in videos:
        if x.get('titulo'):
            titulos.setdefault((x['canal'], x['nome']), x['titulo'])
    with banco() as b:
        for d in b.execute('SELECT chave, canal, nome, arquivo FROM decisoes ORDER BY id DESC').fetchall():
            arq = Path(d['arquivo'])
            if d['chave'] in tem or d['canal'] not in CANAIS or not arq.is_file():
                continue
            tem.add(d['chave'])
            v = re.findall(r'-(v\d+)', arq.stem)
            sem = ' sem setas' if com_setas(arq) else ''
            item = {'canal': d['canal'], 'nome': d['nome'], 'titulo': titulos.get((d['canal'], d['nome']), ''),
                    'gancho': '', 'nota': '', 'etapa': 'decidido', 'versao': v[-1] + sem if v else '', 'sem_setas': bool(sem)}
            _arquivo(item, arq)
            videos.append(item)


def tudo():
    alertas = []
    ag = tentar(alertas, 'Agenda', agenda, vazio=[]) + tentar(alertas, 'Agenda do Registro', agenda_registro, vazio=[])
    esperando = _fila_do_painel(('aguardando', 'liberada', 'enviando', 'erro', 'incerta'))
    shopee = tentar(alertas, 'Vídeos da Shopee', videos_shopee, alertas, vazio=[])
    com_video = {v['nome'] for v in shopee}  # a história que era ideia na fila e já virou vídeo aparece uma vez só
    videos = [v for v in tentar(alertas, 'Fila do Facebook', videos_facebook, alertas, vazio=[]) if v['nome'] not in com_video] + shopee \
        + tentar(alertas, 'Vídeos do YouTube', videos_youtube, ag, alertas, esperando, vazio=[])
    tentar(alertas, 'Fila do painel', _so_na_fila, videos, esperando)
    tentar(alertas, 'Vídeos decididos', _decididos, videos)
    for v in videos:
        v.setdefault('grupo', _grupo(v['canal'], Path(v.get('arquivo', '')).stem))
    ultimos[:], ultima_agenda[:] = videos, ag
    agora = time.time()
    sairam = _fila_do_painel(('liberada', 'enviando', 'agendada', 'publicada'))
    # Vídeo que o dono reprovou não saiu porque ele não quis: não é horário perdido.
    reprovados = [arq for arq, d in _ultimas().items() if d['acao'] == 'reprovado']
    perdidos = [a for a in ag if not a['link'] and agora - 2 * 86400 < a['quando'] < agora
                and not any(p['canal'] == a['canal'] and mesmo(a['arquivo'], p['arquivo']) for p in sairam)
                and not any(mesmo(a['arquivo'], arq) for arq in reprovados)]
    if perdidos:
        alertas.append(('erro', f'{CANAIS[perdidos[0]["canal"]]["nome"]}: {len(perdidos)} {"horário da agenda passou" if len(perdidos) == 1 else "horários da agenda passaram"} sem link de postagem '
                                f'({", ".join(time.strftime("%d/%m %H:%M", time.localtime(a["quando"])) for a in perdidos)}).'))
    return {'lido': agora, 'videos': videos, 'agenda': [a for a in ag if agora - 2 * 86400 < a['quando'] < agora + 14 * 86400],
            'decisoes': tentar(alertas, 'Aprovações', decisoes_pendentes, vazio=[]),
            'tarefas': tentar(alertas, 'Tarefas', tarefas, vazio=[]), 'trava': tentar(alertas, 'Trava do Chrome', trava),
            'uso_chrome': tentar(alertas, 'Diário da trava', uso_chrome, vazio='não medido.'),
            'rotinas': tentar(alertas, 'Rotinas', rotinas, vazio=[]), 'chats': tentar(alertas, 'Chats', chats, vazio=[]),
            'leituras': {i: tentar(alertas, f'Métrica {c["nome"]}', ultima_leitura, c) for i, c in CANAIS.items()},
            'alertas': [{'nivel': n, 'texto': t} for n, t in alertas]}


def caminho_de(k):
    return _mapa.get(k)

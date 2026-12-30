"""Garimpo: a pessoa navega de verdade no YouTube e no Facebook, numa janela do Edge encaixada na tela, e guarda aqui o que achou.

O painel não curte, não comenta e não rola: isso é feito por ela, no próprio site. A extensão (pasta `extensao`) só conta qual vídeo está aberto."""
import base64
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

from . import aprende, encaixe, janela
from .base import DADOS, RAIZ, anotar, banco, gravar
from .fila import Recusa

CONTA = 'garimpo'  # pasta própria do Edge, separada das contas da operação
INICIO = {'youtube': 'https://www.youtube.com/shorts', 'facebook': 'https://www.facebook.com/reel/',
          'pinterest': 'https://br.pinterest.com/', 'flow': 'https://labs.google/fx/tools/flow'}
_busca = r'https://www\.(youtube\.com/results\?search_query=|facebook\.com/search/videos\?q=)[\w%.~-]{1,600}'  # a busca que a tela monta
CAMPOS = {'titulo', 'nota', 'etiquetas', 'favorito', 'partida', 'replicar'}  # o que a tela pode mudar
MINIMO = 500, 200  # o Edge não fica mais estreito do que isto
VENCE, SEM_POSICAO, ABRINDO, ATRASADA = 20, 6, 40, 180  # segundos; ATRASADA: até quando uma janela lenta ainda é adotada

# O id da extensão sai da chave pública do manifest: é sempre o mesmo, em qualquer computador.
_chave = json.loads((RAIZ / 'extensao' / 'manifest.json').read_text(encoding='utf-8'))['key']
ID_EXTENSAO = ''.join(chr(97 + int(c, 16)) for c in hashlib.sha256(base64.b64decode(_chave)).hexdigest()[:32])
ORIGEM = f'chrome-extension://{ID_EXTENSAO}'


# ---------- links ----------

def limpar(url):
    """(rede, codigo, link sem rastreio). Só https, só estes sites; o resto é recusado."""
    url = url.strip() if isinstance(url, str) else ''
    if len(url) > 2000 or not re.fullmatch(r'https://[!-~]+', url, re.I) or '\\' in url:
        raise Recusa('Este link não serve. Use um link https do YouTube, Facebook, Instagram ou TikTok.')
    try:
        u = urlsplit(url)
    except ValueError:
        raise Recusa('Este link está quebrado.') from None
    casa, p = re.sub(r'^(www|m)\.', '', u.netloc.lower()), u.path  # netloc com porta ou usuário não bate com nenhum site
    v = parse_qs(u.query).get('v', [''])[0]

    def acha(rx, texto=p):
        m = re.fullmatch(rx, texto, re.A)
        return m and m[m.lastindex]
    yt, num = r'([\w-]{11})', r'(\d{5,25})'
    if casa == 'youtu.be' and (i := acha(rf'/{yt}/?')) or casa == 'youtube.com' and p.rstrip('/') == '/watch' and (i := acha(yt, v)):
        return 'youtube', i, f'https://www.youtube.com/watch?v={i}'
    if casa == 'youtube.com' and (i := acha(rf'/shorts/{yt}/?')):
        return 'youtube', i, f'https://www.youtube.com/shorts/{i}'
    if casa == 'facebook.com':
        if i := acha(rf'/reels?/{num}/?'):
            return 'facebook', i, f'https://www.facebook.com/reel/{i}'
        if p.rstrip('/') == '/watch' and (i := acha(num, v)) or (i := acha(rf'/[\w.%-]+/videos/(?:[\w.%-]+/)?{num}/?')):
            return 'facebook', i, f'https://www.facebook.com/watch/?v={i}'
    if casa == 'instagram.com' and (i := acha(r'/(?:[\w.]+/)?reels?/([\w-]{5,40})/?')):
        return 'instagram', i, f'https://www.instagram.com/reel/{i}/'
    if casa == 'tiktok.com' and (i := acha(rf'/@[\w.]+/video/{num}/?')):
        return 'tiktok', i, f'https://www.tiktok.com{p.rstrip("/")}'
    raise Recusa('Não achei um vídeo neste link. Abra o vídeo e copie o link dele.')


def _texto(t, n, linhas=False):
    """O que vem da extensão é texto de fora: sem caractere de controle e com tamanho certo. Quem mostra na tela escapa."""
    t = t if isinstance(t, str) else ''
    t = re.sub(r'[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]', '', t.replace('\r\n', '\n'))
    return (t if linhas else ' '.join(t.split())).strip()[:n]


def _etiquetas(e):
    e = e if isinstance(e, (list, tuple, set)) else ()
    return list(dict.fromkeys(x for x in (_texto(i, 40).lstrip('#').lower() for i in e) if x))[:20]


# ---------- banco ----------

def _item(l):
    return {**{k: l[k] for k in l.keys() if k != 'apagado'}, 'etiquetas': json.loads(l['etiquetas']), **{k: bool(l[k]) for k in ('favorito', 'partida', 'replicar')}}


def pegar(i):
    with banco() as b:
        l = b.execute('SELECT * FROM garimpo WHERE id=? AND apagado IS NULL', (int(i),)).fetchone()
    if not l:
        raise Recusa('Este item não está mais no garimpo.')
    return _item(l)


def _achar(url):
    rede, codigo, _ = limpar(url)
    with banco() as b:
        l = b.execute('SELECT * FROM garimpo WHERE rede=? AND codigo=? AND apagado IS NULL', (rede, codigo)).fetchone()
    return _item(l) if l else None


def lista(etiqueta='', favoritos=False):
    with banco() as b:
        r = [_item(l) for l in b.execute('SELECT * FROM garimpo WHERE apagado IS NULL ORDER BY criado DESC, id DESC')]
    etiqueta = etiqueta.strip().lstrip('#').lower()
    return [i for i in r if (not etiqueta or etiqueta in i['etiquetas']) and (not favoritos or i['favorito'])]


def _juntar(atual, nova, antes):
    """Grava `nova` sem perder o que entrou na nota depois que a pessoa leu. `antes` é o que quem escreve já tinha visto."""
    linhas, sabia = [x for x in atual.split('\n') if x.strip()], {x.strip() for x in antes.split('\n')}
    sobra = [x for x in linhas if x.strip() not in sabia]
    if not sobra:
        return nova
    if len(sobra) == len(linhas):  # escreveu sem ver nada do que havia: entra embaixo, sem repetir
        if f'\n{nova}\n' in f'\n{atual}\n':
            return atual
        r = nova if f'\n{atual}\n' in f'\n{nova}\n' else f'{atual}\n{nova}'.strip()
    else:
        tem = {x.strip() for x in nova.split('\n')}
        r = '\n'.join([nova, *(x for x in sobra if x.strip() not in tem)]).strip()
    if len(r) > 5000:
        raise Recusa('A nota passou de 5000 letras, somada à que já estava guardada. Encurte.')
    return r


def salvar(url, titulo='', autor='', nota='', etiquetas=(), favorito=None, partida=None, origem='garimpo', replicar=None, antes=''):
    """Cria ou completa. O vazio nunca apaga o que já estava; o que foi apagado volta com a nota antiga. Devolve o item.
    Nota nova só toma o lugar das linhas que vieram em `antes`; o resto do que estava guardado fica."""
    rede, codigo, limpa = limpar(url)
    titulo, autor, nota, agora_ = _texto(titulo, 300), _texto(autor, 120), _texto(nota, 5000, True), time.time()
    with banco() as b:
        b.execute('BEGIN IMMEDIATE')  # dois cliques, ou a tela e um agente, ao mesmo tempo
        l = b.execute('SELECT * FROM garimpo WHERE rede=? AND codigo=?', (rede, codigo)).fetchone()
        if not l:
            b.execute('INSERT INTO garimpo(criado, mexido, rede, codigo, url, origem) VALUES(?,?,?,?,?,?)', (agora_, agora_, rede, codigo, limpa, origem))
            l = b.execute('SELECT * FROM garimpo WHERE rede=? AND codigo=?', (rede, codigo)).fetchone()
        sinais = [int(l[k] if v is None else bool(v)) for k, v in (('favorito', favorito), ('partida', partida), ('replicar', replicar))]
        b.execute('UPDATE garimpo SET titulo=?, autor=?, nota=?, etiquetas=?, favorito=?, partida=?, replicar=?, mexido=?, apagado=NULL WHERE id=?',
                  (l['titulo'] or titulo, l['autor'] or autor, _juntar(l['nota'], nota, _texto(antes, 30000, True)) if nota else l['nota'], json.dumps(_etiquetas([*json.loads(l['etiquetas']), *_etiquetas(etiquetas)]), ensure_ascii=False), *sinais, agora_, l['id']))
    return pegar(l['id'])


def somar(url, nota='', etiquetas=()):
    """Para os agentes: a nota nova entra embaixo da que o dono escreveu, sem trocar o texto dele."""
    if len(nota) > 5000:
        raise Recusa('A nota passou de 5000 letras. Encurte.')
    return salvar(url, nota=nota, etiquetas=etiquetas)


def editar(i, antes=None, **m):
    """Muda só o que veio. Aqui o vazio vale: é a pessoa limpando o campo na tela. Com `antes` (o que ela via), a linha que um agente somou nesse meio tempo fica."""
    if not m or set(m) - CAMPOS:
        raise Recusa('Não sei mudar este campo.')
    como = {'titulo': lambda v: _texto(v, 300), 'nota': lambda v: _texto(v, 5000, True), 'etiquetas': lambda v: json.dumps(_etiquetas(v), ensure_ascii=False)}
    m = {k: como.get(k, lambda v: int(bool(v)))(v) for k, v in m.items()}
    with banco() as b:
        b.execute('BEGIN IMMEDIATE')
        l = b.execute('SELECT nota FROM garimpo WHERE id=? AND apagado IS NULL', (int(i),)).fetchone()
        if not l:
            raise Recusa('Este item não está mais no garimpo.')
        if antes is not None and 'nota' in m:
            m['nota'] = _juntar(l['nota'], m['nota'], _texto(antes, 30000, True))
        b.execute(f'UPDATE garimpo SET {", ".join(k + "=?" for k in m)}, mexido=? WHERE id=?', (*m.values(), time.time(), int(i)))
    return pegar(i)


def apagar(i, desfazer=False):
    """Só marca. Com desfazer=True o item volta inteiro."""
    with banco() as b:
        if not b.execute('UPDATE garimpo SET apagado=?, mexido=? WHERE id=?', (None if desfazer else time.time(), time.time(), int(i))).rowcount:
            raise Recusa('Este item não está mais no garimpo.')


# ---------- números, por trás ----------

def _perguntar(url):
    """O que o yt-dlp lê na página pública: sem cookies, sem a configuração do computador e sem baixar o vídeo. Falhou: {}."""
    with tempfile.TemporaryFile() as f:
        p = subprocess.Popen([shutil.which('yt-dlp'), '--ignore-config', '--no-cookies', '--no-cookies-from-browser', '--no-playlist', '--skip-download', '--no-warnings', '--socket-timeout', '15',
                              '--print', '%(.{title,uploader,channel,view_count,timestamp,upload_date,language})j', '--', url],
                             stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            p.wait(40)
        except subprocess.TimeoutExpired:
            if encaixe.WINDOWS:  # o yt-dlp abre um segundo processo: para os dois
                subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                p.kill()
            p.wait(10)
            return {}
        f.seek(0)
        try:
            d = json.loads(f.read(200_000).splitlines()[0])
        except (ValueError, IndexError):
            return {}
        return d if isinstance(d, dict) else {}


def _data(d):
    if isinstance(d.get('timestamp'), (int, float)) and d['timestamp'] > 0:
        return float(d['timestamp'])
    try:
        return dt.datetime.strptime(d.get('upload_date') or '', '%Y%m%d').timestamp()
    except (ValueError, TypeError):
        return None


def medir_um():
    """Um vídeo por vez, do mais novo para o mais velho. True se havia algo a medir. Sem número, fica vazio, nunca 0."""
    if not shutil.which('yt-dlp'):
        return False
    with banco() as b:
        l = b.execute('SELECT id, url FROM garimpo WHERE medido IS NULL AND apagado IS NULL ORDER BY id DESC LIMIT 1').fetchone()
    if not l:
        return False
    d, idioma = {}, ''
    try:
        d = _perguntar(l['url'])
        idioma = d.get('language') if re.fullmatch(r'[A-Za-z]{2,3}([_-]\w{2,8})?', str(d.get('language') or '')) else ''
    finally:  # mesmo com tropeço, este não trava a fila
        v = d.get('view_count')
        v = v if type(v) is int and v >= 0 else None
        with banco() as b:
            b.execute("UPDATE garimpo SET medido=?, views=COALESCE(?, views), publicado=COALESCE(?, publicado), idioma=CASE WHEN ?='' THEN idioma ELSE ? END, "
                      "titulo=CASE WHEN titulo='' THEN ? ELSE titulo END, autor=CASE WHEN autor='' THEN ? ELSE autor END WHERE id=?",
                      (time.time(), v, _data(d), idioma, idioma, _texto(d.get('title'), 300), _texto(d.get('channel') or d.get('uploader'), 120), l['id']))
    return True


def medir_de_novo(i):
    pegar(i)
    with banco() as b:
        b.execute('UPDATE garimpo SET medido=NULL WHERE id=?', (int(i),))


# ---------- o que a extensão conta ----------

_tr = threading.RLock()
_vivo = {'aberta': '', 'em': 0, 'atual': None, 'pedido': None, 'n': 0}


def _guardado():
    try:
        d = json.loads((DADOS / 'garimpo.json').read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _guardar(**m):
    DADOS.mkdir(parents=True, exist_ok=True)
    gravar(DADOS / 'garimpo.json', json.dumps({**_guardado(), **m}))


def atual():
    a = _vivo['atual']
    return {k: v for k, v in a.items() if k != 'em'} if a and a['em'] > time.time() - VENCE else None


def do_programa(d):
    """O programa do painel lê a página sozinho: não conta como extensão instalada."""
    return sinal(d, extensao=False)


def sinal(d, extensao=True):
    """A extensão diz o que está aberto; a resposta diz se a janela está à vista e o que já foi guardado deste vídeo."""
    try:
        rede, codigo, url = limpar(d.get('url'))
    except Recusa:  # página inicial, busca, perfil
        rede = codigo = url = None
    item = _achar(url) if url else None
    with _tr:
        if extensao and not _vivo['em'] and not _guardado().get('extensao'):
            _guardar(extensao=time.time())
        agora_, a = time.time(), _vivo['atual']
        if extensao:
            _vivo['em'] = agora_
        mesmo = a and (a['rede'], a['codigo']) == (rede, codigo)
        if mesmo or not d.get('oculto'):  # aba escondida não troca o vídeo atual
            _vivo['atual'] = url and {'rede': rede, 'codigo': codigo, 'url': url, 'titulo': _texto(d.get('titulo'), 300) or (a['titulo'] if mesmo else ''),
                                      'autor': _texto(d.get('autor'), 120) or (a['autor'] if mesmo else ''), 'em': agora_}
        return {'visivel': visivel(), 'url': url or '', 'salvo': bool(item), 'favorito': bool(item and item['favorito']), 'nota': item['nota'] if item else ''}


def _da_barra(d):
    i = salvar(d['url'], d.get('titulo'), d.get('autor'), favorito=True if d.get('favorito') is True else None)
    if d.get('trello') is True:  # a lista é escolhida no painel: daqui não sai cartão
        with _tr:
            _vivo['n'] += 1
            _vivo['pedido'] = {'id': i['id'], 'n': _vivo['n'], 'em': time.time()}
    return {'salvo': True, 'id': i['id'], 'nota': i['nota']}


def _nota_da_barra(d):
    i = salvar(d['url'], d.get('titulo'), d.get('autor'), d.get('nota'), antes=d.get('antes'))
    return {'salvo': True, 'id': i['id'], 'nota': i['nota']}


EXT = {'/ext/sinal': sinal, '/ext/salvar': _da_barra, '/ext/nota': _nota_da_barra}  # tudo o que a extensão alcança


# ---------- a janela encaixada ----------

_j = {'janela': None, 'area': None, 'troca': None, 'prazo': 0, 'topo': None, 'tentou': 0, 'vigia': False, 'lida': False}


def _pasta():
    return janela._pasta(CONTA)


def _edge():
    return next((n for n in janela.NAVEGADORES if n.is_file()), None) if encaixe.WINDOWS else None


def _pode():
    if not encaixe.WINDOWS:
        raise Recusa('A janela do garimpo só funciona no Windows.')
    exe = _edge()
    if not exe:
        raise Recusa('Não achei o Microsoft Edge neste computador. Sem ele não dá para abrir a janela do garimpo.')
    return exe


def _viva():
    """A janela que o painel abriu, se ainda existe. O número fica guardado: painel reiniciado acha a mesma janela."""
    if not _j['lida']:
        _j['lida'], _j['janela'] = True, _guardado().get('janela')
    if _j['janela'] and _j['janela'] not in encaixe.janelas(_pasta()):
        _j['janela'] = _j['topo'] = None
    return _j['janela']


def _na_area():
    a = _j['area']
    return bool(a and a['visivel'] and a['cabe'] and a['em'] > time.time() - SEM_POSICAO)


def visivel():
    """Vale para a extensão: falso manda pausar. Janela recém-aberta ganha um tempo até a tela dizer onde ela fica."""
    return _na_area() or not _j['area'] and _j['prazo'] > time.time()


def _abrindo():
    return bool(_j['troca'] and _j['troca']['ate'] > time.time())


def _trocar():
    """Achou a janela nova que o painel pediu: passa a ser ela, e a anterior fecha."""
    t = _j['troca']
    if not t:
        return
    nova = next((j for j in encaixe.janelas(_pasta()) if j not in t['antes'] and encaixe.aparece(j)), None)
    if nova:
        velha, falta = _viva(), t['falta'] - 1  # pediu de novo enquanto a primeira demorava: vêm duas, e fica a última
        _j.update(janela=nova, troca={**t, 'antes': t['antes'] | {nova}, 'falta': falta} if falta else None, topo=None, tentou=0, prazo=time.time() + 15)
        _guardar(janela=nova)
        if velha:
            encaixe.fechar(velha)
    elif t['em'] < time.time() - ATRASADA:  # passou de `ate`, a tela já diz fechada, mas o Edge lento ainda pode aparecer
        _j['troca'] = None


def ajustar():
    """Deixa a janela como a tela pediu por último. Só mexe no que está diferente."""
    with _tr:
        _trocar()
        j, a = _viva(), _j['area']
        if not j or not a and not _j['prazo']:  # sem prazo, ela já foi solta: a pessoa mexe nela como quiser
            return
        if a['em'] <= time.time() - SEM_POSICAO if a else _j['prazo'] <= time.time():  # o painel fechou, travou ou reiniciou: tira da frente e solta
            _j.update(area=None, topo=None, prazo=0)
            if encaixe.aparece(j):
                encaixe.minimizar(j)
            return
        if not a:
            return
        if not _na_area():
            _j['topo'] = None
            if encaixe.aparece(j):
                encaixe.esconder(j)
            return
        if not encaixe.aparece(j) or encaixe.cheia(j):
            encaixe.mostrar(j)
        if all(abs(x - y) <= 2 for x, y in zip(encaixe.moldura(j), a['onde'])) and encaixe.recortada(j):
            _j['tentou'] = 0
        elif _j['tentou'] < 4:  # o Edge pode recusar a medida: não fica brigando
            _j['tentou'] += 1
            encaixe.colocar(j, *a['onde'])
        # Acima do painel enquanto a pessoa está nele ou na própria janela; outro programa na frente cobre as duas.
        frente, painel = encaixe.na_frente()
        if painel or frente == j:
            if _j['topo'] is not True:
                encaixe.ordem(j, encaixe.ACIMA_DE_TUDO)
                _j['topo'] = True
        elif frente and _j['topo'] is not False:
            encaixe.ordem(j, frente)
            _j['topo'] = False


def _vigia():
    avisou = False
    while True:
        try:
            ajustar()
        except Exception as e:  # o vigia não pode morrer; o motivo fica no registro uma vez
            if not avisou:
                anotar('garimpo', f'Janela: {type(e).__name__}: {str(e)[:200]}')
            avisou = True
        time.sleep(.1 if _abrindo() else .25 if _j['area'] else 1)  # recém-aberta: recorta antes de a pessoa ver a barra do Edge


def _ligar_vigia():
    with _tr:
        if not _j['vigia']:
            _j['vigia'] = True
            threading.Thread(target=_vigia, daemon=True).start()


def religar():
    """O painel ligou e a janela do garimpo ficou aberta de antes, acima de tudo: se nenhuma tela disser onde ela fica, sai da frente."""
    if encaixe.WINDOWS and _guardado().get('janela'):
        with _tr:
            _j['prazo'] = time.time() + SEM_POSICAO
            _ligar_vigia()


def encaixar(x=0, y=0, largura=0, altura=0, visivel=True):
    """A tela manda, em pixels físicos, onde a janela fica. visivel=False esconde sem fechar."""
    _pode()
    onde = [float(v or 0) for v in (x, y, largura, altura)]
    if not all(abs(v) < 60000 for v in onde):  # NaN e infinito também param aqui
        raise Recusa('Medida da janela fora do normal.')
    onde = tuple(round(v) for v in onde)
    with _tr:
        velha = _j['area']
        if not velha or velha['onde'] != onde:
            _j['tentou'] = 0
        _j['area'] = {'onde': onde, 'visivel': visivel is True, 'cabe': onde[2] >= MINIMO[0] and onde[3] >= MINIMO[1], 'em': time.time()}
        ajustar()
        _ligar_vigia()
        return {'janela': _estado(), 'visivel': _na_area(), 'cabe': _j['area']['cabe']}


def destino(url):
    """Os nomes de INICIO são as páginas de começo; o resto precisa ser link de vídeo."""
    return INICIO.get(url) or (url if isinstance(url, str) and re.fullmatch(_busca, url) else limpar(url)[2])


def abrir(url):
    """Põe a janela do garimpo neste endereço. O Edge abre uma nova na mesma pasta e a anterior fecha."""
    url, exe = destino(url), _pode()
    with _tr:
        t = _j['troca']
        if t and t['em'] > time.time() - 4:
            raise Recusa('Já estou abrindo. Espere um instante.')
        _pasta().mkdir(parents=True, exist_ok=True)
        agora_ = time.time()
        _j.update(troca={'antes': t['antes'] if t else set(encaixe.janelas(_pasta())), 'em': agora_, 'ate': agora_ + ABRINDO, 'falta': t['falta'] + 1 if t else 1}, prazo=agora_ + 15)
        try:
            subprocess.Popen([str(exe), f'--app={url}', f'--user-data-dir={_pasta()}', *janela.SEM_CONTA], close_fds=True)
        except OSError:
            _j['troca'] = t
            raise Recusa('O Edge não abriu. Tente de novo.') from None
        _vivo.update(atual=None, aberta=next((k for k in ('pinterest', 'flow') if INICIO[k] == url), ''))  # o vídeo da página anterior não vale para a nova
        _ligar_vigia()
    return {'url': url}


def navegar(o_que):
    """Os botões da barra do painel, no lugar dos que o Edge mostraria."""
    _pode()
    if o_que not in ('voltar', 'avancar', 'recarregar'):
        raise Recusa('Não conheço esse botão.')
    with _tr:
        j = _viva()
        if not j:
            raise Recusa('A janela do vídeo está fechada. Abra o YouTube ou o Facebook.')
        encaixe.navegar(j, o_que)


def preparar():
    """Para instalar a extensão: abre a pasta dela e uma janela comum do garimpo, onde se digita edge://extensions."""
    _pode()
    with _tr:
        if not _abrindo():  # a janela comum que abre agora não é a do vídeo
            _j['troca'] = None
    os.startfile(RAIZ / 'extensao')
    janela.abrir_conta(CONTA, 'about:blank')


# ---------- para a tela ----------

def _estado():
    if not _edge():
        return 'indisponivel'
    return 'abrindo' if _abrindo() else 'aberta' if _viva() else 'fechada'


def agora():
    """O que muda toda hora, leve para perguntar sempre."""
    with banco() as b:
        marca = b.execute('SELECT coalesce(max(max(mexido, coalesce(medido, 0))), 0) FROM garimpo').fetchone()[0]
    with _tr:
        p = _vivo['pedido']
        return {'atual': atual(), 'rede': _vivo['aberta'], 'janela': _estado(), 'visivel': _na_area(), 'extensao': bool(_vivo['em'] or _guardado().get('extensao')), 'extensao_viva': _vivo['em'] > time.time() - VENCE, 'marca': marca,
                'pedido_trello': {'id': p['id'], 'n': p['n']} if p and p['em'] > time.time() - VENCE else None}


def tela():
    itens = lista()
    return {'itens': itens, 'aprende': aprende.tela(itens), 'inicio': list(INICIO), 'pasta_extensao': str(RAIZ / 'extensao'), 'medidor': bool(shutil.which('yt-dlp'))}

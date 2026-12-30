"""Decisões do dono e fila de postagem. Aqui mora a regra: nada sai sem aprovação e liberação dele."""
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

from . import agendafb, fontes
from .base import CANAIS, COFRE, DADOS, ESCREVE_COFRE, anotar, banco, gravar, sha256

VIVOS = ('aguardando', 'liberada', 'enviando', 'agendada', 'publicada', 'incerta')
LIMITES = {'youtube': {'titulo': 100, 'descricao': 5000}, 'facebook': {'titulo': 255, 'descricao': 5000}}
# Envios em 24 horas: 30 reels por página (Meta) e 100 vídeos por projeto (Google, somando todos os canais).
POR_DIA = {'facebook': 30, 'youtube': 100}


class Recusa(Exception):
    """Pedido que não pode ser atendido; a mensagem vai para a tela ou para o agente."""


class Tomado(Recusa):
    """O horário que a tela mostrou foi ocupado por outra postagem."""


QUADRO = re.compile(r'quadro:(\d{1,4}(?:\.\d+)?)')


# ---------- Decisões ----------

def _decisao(b, arquivo):
    """Última decisão que ainda vale: se o vídeo mudou depois do ok, o ok cai."""
    d = b.execute('SELECT * FROM decisoes WHERE arquivo=? AND desfeita IS NULL ORDER BY id DESC LIMIT 1', (str(arquivo),)).fetchone()
    if not d:
        return None
    try:
        st = Path(arquivo).stat()
        if (st.st_size, st.st_mtime_ns) != (d['tamanho'], d['mtime_ns']) and sha256(arquivo) != d['sha256']:
            return None
    except (OSError, RuntimeError):  # sumiu ou está sendo regravado: sem ok
        return None
    return {**dict(d), 'motivos': json.loads(d['motivos']), 'notas': json.loads(d['notas'])}


def decisoes_vivas(arquivos):
    with banco() as b:
        return {a: d for a in arquivos if (d := _decisao(b, a))}


def decidir(chave, acao, selo, motivos=(), notas=(), analise=''):
    """`selo` é o do arquivo que a tela tocou: aprovar vale para o que o dono viu, não para o que está lá agora."""
    arq = fontes.caminho_de(chave)
    item = next((v for v in fontes.ultimos if v.get('chave') == chave), None)
    if not arq or not item:
        raise Recusa('Este vídeo saiu da lista. Atualize a tela.')
    if acao not in ('aprovado', 'ajuste', 'reprovado'):
        raise Recusa('Decisão desconhecida.')
    if acao != 'aprovado' and not (motivos or notas or analise.strip()):
        raise Recusa('Diga o motivo: é ele que o agente vai corrigir.')
    st = arq.stat()
    if selo != fontes.selo(st):
        raise Recusa('O vídeo mudou desde que a tela abriu. Atualize e assista de novo.')
    h = sha256(arq)
    with banco() as b:
        if acao != 'aprovado' and b.execute(
                "SELECT 1 FROM postagens WHERE sha256=? AND estado IN ('enviando','agendada','publicada')", (h,)).fetchone():
            raise Recusa('Este vídeo já foi enviado. Cancele no YouTube ou no Facebook antes de mudar a decisão.')
        n = b.execute('INSERT INTO decisoes(em,chave,canal,nome,arquivo,sha256,tamanho,mtime_ns,acao,motivos,notas,analise) '
                      'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                      (time.time(), chave, item['canal'], item['nome'], str(arq), h, st.st_size, st.st_mtime_ns, acao,
                       json.dumps(list(motivos), ensure_ascii=False), json.dumps(list(notas), ensure_ascii=False), analise.strip())).lastrowid
        if acao != 'aprovado':  # perdeu o ok: o que estava liberado volta a esperar
            b.execute("UPDATE postagens SET estado='aguardando', liberado=NULL, mexido=? WHERE sha256=? AND estado='liberada'", (time.time(), h))
    espelhar()
    return n


def desfazer(n):
    with banco() as b:
        d = b.execute('SELECT * FROM decisoes WHERE id=? AND desfeita IS NULL', (n,)).fetchone()
        if not d:
            raise Recusa('Essa decisão já foi desfeita.')
        if b.execute("SELECT 1 FROM postagens WHERE sha256=? AND estado IN ('enviando','agendada','publicada')", (d['sha256'],)).fetchone():
            raise Recusa('O vídeo já foi enviado; não dá para desfazer a aprovação aqui.')
        b.execute('UPDATE decisoes SET desfeita=? WHERE id=?', (time.time(), n))
        b.execute("UPDATE postagens SET estado='aguardando', liberado=NULL, mexido=? WHERE sha256=? AND estado='liberada'", (time.time(), d['sha256']))
    espelhar()


def historico(limite=-1):
    """A última decisão de cada vídeo, da mais nova para a mais velha."""
    with banco() as b:
        return [{**dict(r), 'motivos': json.loads(r['motivos']), 'notas': json.loads(r['notas'])}
                for r in b.execute('SELECT * FROM decisoes WHERE id IN (SELECT MAX(id) FROM decisoes WHERE desfeita IS NULL GROUP BY arquivo) ORDER BY id DESC LIMIT ?', (limite,))]


def repetidos(dias=30):
    """O que o dono mais recusa em cada canal, e as histórias que voltaram a ele mais de uma vez."""
    motivos, voltas, desde = {}, {}, time.time() - dias * 86400
    for d in historico():
        if d['acao'] == 'aprovado' or d['em'] < desde:
            continue
        for m in d['motivos']:
            c = motivos.setdefault(d['canal'], {})
            c[m] = c.get(m, 0) + 1
        if cod := codigo(d['canal'], d['arquivo']):
            voltas.setdefault((d['canal'], cod), []).append(d)
    return ({c: sorted(m.items(), key=lambda x: -x[1]) for c, m in motivos.items()},
            {k: v[::-1] for k, v in voltas.items() if len({re.sub(r'-setas$', '', Path(d['arquivo']).stem) for d in v}) > 1})


def espelhar():
    """Nota do cofre que os outros chats leem. É gerada inteira a cada decisão."""
    if not ESCREVE_COFRE:
        return
    nomes = {'aprovado': '✅ APROVADO', 'ajuste': '✏️ AJUSTE', 'reprovado': '❌ REPROVADO'}
    certo = {v['arquivo']: v['canal'] for v in fontes.ultimos if v.get('arquivo')}  # o vídeo pode ter mudado de canal depois da decisão
    l = ['# Decisões do painel', '', 'Gerado pelo painel da operação. Não editar à mão.',
         'Aprovado aqui vale só para o arquivo com este código. Se o vídeo mudar, precisa de nova aprovação.',
         'Aprovado não é liberado para postar: a liberação fica na tela Publicar.', '']
    motivos, voltas = repetidos()
    if motivos:
        l += ['**O que o dono mais recusa em cada canal (30 dias). Conferir isto antes de entregar vídeo novo:**', '']
        l += [f'- {CANAIS[c]["nome"]}: ' + ', '.join(f'{m} ({n})' for m, n in ms[:4]) for c, ms in sorted(motivos.items(), key=lambda x: -sum(n for _, n in x[1])) if c in CANAIS] + ['']
    if voltas:
        l += ['**Histórias recusadas em mais de uma versão. Reler todos os pedidos abaixo antes da próxima:**', '']
        l += [f'- {CANAIS[c]["nome"]}, {cod}: {len(ds)} pedidos' for (c, cod), ds in voltas.items() if c in CANAIS] + ['']
    for d in historico(80):
        l.append(f'## {time.strftime("%d/%m %H:%M", time.localtime(d["em"]))} · {CANAIS[certo.get(d["arquivo"], d["canal"])]["nome"]} · {d["nome"]} · {nomes[d["acao"]]}')
        l.append(f'- Arquivo: `{d["arquivo"]}` (código `{d["sha256"][:12]}`)')
        if d['motivos']:
            l.append(f'- Motivos: {", ".join(d["motivos"])}')
        l += [f'- Aos {int(x["t"] // 60)}:{int(x["t"] % 60):02d}: {x["texto"]}' for x in d['notas']]
        if d['analise']:
            l.append('- Dono: ' + d['analise'].replace('\n', ' '))
        l.append('')
    gravar(COFRE / '01-Dashboard' / 'Decisoes-do-Painel.md', '\n'.join(l))


# ---------- Postagens ----------

def codigo(canal, arquivo):
    """A história, sem a versão: EP01-v16 e EP01-v17 são o mesmo vídeo para quem assiste."""
    stem = Path(arquivo).stem
    if CANAIS[canal]['rede'] == 'facebook':
        m = re.match(r'([A-Za-z]{2}\d+)(?![A-Za-z0-9])', stem)
        return m[1].upper() if m else ''
    r = fontes._raiz(re.sub(r'^teste-\d{4}-\d\d-\d\d-', '', stem)).lower()
    return r if len(r) > 5 else ''


def _outra_versao(b, canal, arquivo, estados, menos=0):
    """Postagem da mesma história neste canal, mesmo que o arquivo seja outro."""
    c = codigo(canal, arquivo)
    if c:
        for r in b.execute(f"SELECT id, estado, arquivo FROM postagens WHERE canal=? AND id<>? AND estado IN ({','.join('?' * len(estados))})", (canal, menos, *estados)):
            if codigo(canal, r['arquivo']) == c:
                return r
    return None


def _linha(b, n):
    r = b.execute('SELECT * FROM postagens WHERE id=?', (n,)).fetchone()
    if not r:
        raise Recusa(f'Não existe a postagem {n}.')
    return dict(r)


def ocupados(canal):
    """Horários já tomados: pela fila do painel, pela agenda do cofre e pelos .txt dos vídeos."""
    with banco() as b:
        r = [x['quando'] for x in b.execute("SELECT quando FROM postagens WHERE canal=? AND quando IS NOT NULL AND estado NOT IN ('erro','cancelada')", (canal,))]
    r += [a['quando'] for a in fontes.ultima_agenda if a['canal'] == canal]
    if CANAIS[canal]['rede'] == 'facebook':
        t = agendafb.tela()
        if t['erro'] and not t['itens']:  # sem saber o que já está marcado, não dá para dizer que está vago
            raise Recusa(t['erro'])
        r += [a['quando'] for a in t['itens'] if a['canal'] == canal and a['quando']]
    return r + [v['agendado'] for v in fontes.ultimos if v['canal'] == canal and v.get('agendado')]


def _reserva(canal, arquivo):
    """A hora que a agenda já guardou para este vídeo."""
    if arquivo and CANAIS[canal]['rede'] == 'facebook' and (x := agendafb.para_montar(canal, arquivo)) and (x['quando'] or 0) > time.time() + 1800:
        return x['quando']
    return next((a['quando'] for a in fontes.ultima_agenda
                 if arquivo and a['canal'] == canal and not a['link'] and a['quando'] > time.time() + 1800 and fontes.mesmo(a['arquivo'], arquivo)), None)


def _confere_vago(canal, quando, arquivo):
    if quando != _reserva(canal, arquivo) and any(abs(quando - x) < 1800 for x in ocupados(canal)):
        raise Tomado('Esse horário acabou de ser ocupado.')


def proximo_horario(canal, depois=None, arquivo='', tomados=()):
    if q := _reserva(canal, arquivo):
        return q
    cheio = [*ocupados(canal), *tomados]
    inicio = dt.datetime.fromtimestamp(depois or time.time() + 1800)
    for dia in range(29):
        for h in CANAIS[canal].get('horarios', []):
            hora, minuto = map(int, h.split(':'))
            q = (inicio + dt.timedelta(days=dia)).replace(hour=hora, minute=minuto, second=0, microsecond=0).timestamp()
            if q > inicio.timestamp() and not any(abs(q - x) < 1800 for x in cheio):
                return q
    return None


def _validar(canal, titulo, descricao, comentario, quando, capa):
    lim = LIMITES[CANAIS[canal]['rede']]
    if CANAIS[canal]['rede'] == 'youtube' and not titulo.strip():
        raise Recusa('Falta o título.')
    if CANAIS[canal]['rede'] == 'facebook' and not descricao.strip():
        raise Recusa('Falta a legenda (descrição).')
    if len(titulo) > lim['titulo'] or len(descricao.encode()) > lim['descricao']:
        raise Recusa(f'Texto grande demais: título até {lim["titulo"]} letras, descrição até {lim["descricao"]} bytes.')
    if CANAIS[canal]['rede'] == 'youtube' and re.search('[<>]', titulo + descricao):
        raise Recusa('O YouTube não aceita os sinais < e > no título ou na descrição.')
    if quando is not None and not time.time() + 900 < quando < time.time() + 28 * 86400:
        raise Recusa('O horário precisa ser entre 15 minutos e 28 dias a partir de agora.')
    if not capa:
        raise Recusa('Falta a capa. Regra da casa: vídeo sem thumb não é postado.')
    if CANAIS[canal].get('dinheiro') == 'monetização' and re.search(r'https?://|www\.', comentario):
        raise Recusa(f'{CANAIS[canal]["nome"]} é página de monetização: nunca leva comentário com link.')


def _duracao(arquivo):
    try:
        r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(arquivo)],
                           capture_output=True, text=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return float(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _quadro(video, segundo):
    """Capa de reel tirada do próprio vídeo aprovado."""
    destino = DADOS / 'capas' / f'{sha256(video)[:16]}-{segundo:g}.jpg'
    if not destino.is_file():
        destino.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{segundo:g}', '-i', str(video), '-frames:v', '1', '-q:v', '2', str(destino)],
                       capture_output=True, timeout=60, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if not destino.is_file():
        raise Recusa('Não consegui tirar a capa desse segundo. O vídeo pode ser mais curto que isso.')
    return destino


_vez = threading.Semaphore(2)  # o computador também renderiza vídeo: no máximo dois quadros por vez
_sem_quadro = {}  # quadro que não saiu: espera 10 min antes de tentar de novo


def miniatura(video):
    """Primeiro quadro do vídeo, pequeno, para as telas. Só ele é decodificado, para sair rápido com o PC ocupado. Fica guardado; arquivo novo ganha quadro novo."""
    if not video:
        return None
    try:
        d = DADOS / 'quadros' / f'{fontes.chave(video)}-{fontes.selo(Path(video).stat())}.jpg'
    except OSError:
        return None
    if d.is_file():
        return d
    with _vez:
        if d.is_file():
            return d
        if time.time() - _sem_quadro.get(d.name, 0) < 600:
            return None
        meio = d.with_suffix(f'.{threading.get_ident()}.jpg')
        try:
            d.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-threads', '1', '-i', str(video), '-an', '-frames:v', '1', '-vf', 'scale=300:-2', '-q:v', '4', str(meio)],
                           capture_output=True, timeout=60, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            os.replace(meio, d)
            return d
        except (OSError, subprocess.TimeoutExpired):
            meio.unlink(missing_ok=True)
            if d.is_file():  # o quadro já estava pronto e o Windows não deixou trocar
                return d
            _sem_quadro[d.name] = time.time()
            return None


def _achar_capa(canal, video, capa):
    m = QUADRO.fullmatch(str(capa))
    if m and CANAIS[canal]['rede'] != 'facebook':
        raise Recusa('No YouTube a thumb é própria. Quadro do vídeo só serve de capa no Facebook.')
    c = _quadro(video, float(m[1])) if m else Path(capa).resolve() if capa else None
    if c and (not c.is_file() or c.suffix.lower() not in ('.jpg', '.jpeg', '.png')):
        raise Recusa(f'Não achei a capa .jpg ou .png: {c}')
    return c


def _guardar_capa(c):
    """Cópia: ninguém troca a capa depois da liberação."""
    hc = sha256(c)
    guardada = DADOS / 'capas' / f'{hc}{c.suffix.lower()}'
    if not guardada.is_file():
        guardada.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(c, guardada)
    return guardada, hc


def criar(canal, arquivo, titulo='', descricao='', capa='', comentario='', tags=(), ia=True, quando=None, origem='agente', sessao='', proximo=False, vago=False):
    """Com proximo=True a hora é escolhida na mesma trava que grava: duas sessões juntas nunca pegam a mesma."""
    if canal not in CANAIS:
        raise Recusa(f'Canal desconhecido: {canal}. Use um destes: {", ".join(CANAIS)}.')
    p = Path(arquivo).resolve()
    if not p.is_file() or p.suffix.lower() != '.mp4':
        raise Recusa(f'Não achei o vídeo .mp4: {p}')
    if s := fontes.com_setas(p):
        raise Recusa(f'O dono escolheu a versão com setas: use {s}.')
    c = _achar_capa(canal, p, capa)
    _validar(canal, titulo, descricao, comentario, quando, c)
    if CANAIS[canal]['rede'] == 'youtube' and sum(len(t) + 1 + 2 * (' ' in t) for t in tags) > 500:
        raise Recusa('Tags demais: o YouTube aceita 500 letras somando todas.')
    for v in fontes.ultimos:
        if v.get('arquivo') and Path(v['arquivo']) == p and v['etapa'] in ('agendado', 'postado'):
            raise Recusa(f'{v["nome"]} já está {v["etapa"]} segundo as notas da operação. Não vou postar de novo.')
    if motivo := agendafb.ja_foi(canal, p):
        raise Recusa(motivo)
    seg = _duracao(p)
    if CANAIS[canal]['rede'] == 'facebook' and seg and not 3 <= seg <= 90:
        raise Recusa(f'O Facebook só aceita reel de 3 a 90 segundos pela API; este tem {seg:.0f}.')
    if proximo:
        proximo_horario(canal, arquivo=p)  # lê a agenda antes da trava, para não segurar as outras sessões
    h, (guardada, hc), agora = sha256(p), _guardar_capa(c), time.time()
    with banco() as b:
        b.execute('BEGIN IMMEDIATE')
        r = b.execute(f"SELECT id, estado FROM postagens WHERE canal=? AND sha256=? AND estado IN ({','.join('?' * len(VIVOS))})", (canal, h, *VIVOS)).fetchone()
        if r:
            raise Recusa(f'Este vídeo já está na fila deste canal: postagem {r["id"]} ({r["estado"]}).')
        if r := _outra_versao(b, canal, p, VIVOS):
            raise Recusa(f'Outra versão desta história já está neste canal: postagem {r["id"]} ({r["estado"]}, {Path(r["arquivo"]).name}).')
        if vago and quando is not None:
            _confere_vago(canal, quando, p)
        if proximo:
            quando = proximo_horario(canal, arquivo=p)
            if not quando:
                raise Recusa('Este canal não tem horário livre ou definido no config.json. Use --quando.')
            _validar(canal, titulo, descricao, comentario, quando, c)
        n = b.execute('INSERT INTO postagens(criado,origem,canal,arquivo,sha256,titulo,descricao,capa,capa_sha,comentario,tags,ia,quando,estado,sessao,mexido) '
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'aguardando',?,?)",
                      (agora, origem, canal, str(p), h, titulo.strip(), descricao.strip(), str(guardada), hc, comentario.strip(),
                       json.dumps(list(tags), ensure_ascii=False), int(ia), quando, sessao, agora)).lastrowid
    anotar(origem, f'Postagem {n} criada para {canal}: {p.name}')
    return n


def editar(n, vago=False, capa='', **campos):
    """Só pela tela. Mexeu no texto, na capa ou no horário, precisa liberar de novo."""
    campos = {k: v for k, v in campos.items() if k in ('titulo', 'descricao', 'comentario', 'quando', 'ia')}
    if capa:
        with banco() as b:
            p = _linha(b, n)
        guardada, campos['capa_sha'] = _guardar_capa(_achar_capa(p['canal'], Path(p['arquivo']), capa))
        campos['capa'] = str(guardada)
    with banco() as b:
        b.execute('BEGIN IMMEDIATE')
        p = _linha(b, n)
        if p['estado'] not in ('aguardando', 'liberada', 'erro'):
            raise Recusa(f'Não dá para editar: a postagem está {p["estado"]}.')
        p.update(campos)
        if vago and p['quando'] is not None:
            _confere_vago(p['canal'], p['quando'], p['arquivo'])
        _validar(p['canal'], p['titulo'], p['descricao'], p['comentario'], p['quando'], p['capa'])
        b.execute("UPDATE postagens SET titulo=?,descricao=?,comentario=?,quando=?,ia=?,capa=?,capa_sha=?,estado='aguardando',liberado=NULL,erro='',mexido=? WHERE id=?",
                  (p['titulo'], p['descricao'], p['comentario'], p['quando'], int(p['ia']), p['capa'], p['capa_sha'], time.time(), n))


def _aquece(p):
    """Lê o vídeo e a capa antes da trava do banco: a conferência de dentro já acha o código guardado."""
    for a in (p['arquivo'], p['capa']):
        try:
            sha256(a)
        except (OSError, RuntimeError):
            pass


def liberar(n):
    with banco() as b:
        _aquece(_linha(b, n))
        b.execute('BEGIN IMMEDIATE')
        p = _linha(b, n)
        if p['estado'] not in ('aguardando', 'erro'):
            raise Recusa(f'A postagem está {p["estado"]}.')
        _validar(p['canal'], p['titulo'], p['descricao'], p['comentario'], p['quando'], p['capa'])
        motivo = _trocado(b, p)
        if motivo:
            raise Recusa(motivo)
        outra = b.execute("SELECT id, estado FROM postagens WHERE canal=? AND sha256=? AND id<>? AND estado IN ('liberada','enviando','agendada','publicada','incerta')",
                          (p['canal'], p['sha256'], n)).fetchone() or _outra_versao(b, p['canal'], p['arquivo'], ('liberada', 'enviando', 'agendada', 'publicada', 'incerta'), n)
        if outra:
            raise Recusa(f'Este vídeo já saiu ou está saindo neste canal pela postagem {outra["id"]} ({outra["estado"]}). Cancele esta.')
        # Nova tentativa começa do zero: não herda o vídeo, a capa e o comentário da anterior.
        b.execute("UPDATE postagens SET estado='liberada', liberado=?, erro='', remoto='', url='', aviso='', capa_em=NULL, comentario_em=NULL, saiu=NULL, mexido=? "
                  'WHERE id=?', (time.time(), time.time(), n))
    anotar('dono', f'Postagem {n} liberada')


def _trocado(b, p):
    """Confere, lendo os arquivos, se o que vai sair é o que o dono viu."""
    try:
        if sha256(p['arquivo']) != p['sha256']:
            return 'O vídeo mudou depois que entrou na fila. Cancele e monte a postagem de novo.'
        if p['capa'] and sha256(p['capa']) != p['capa_sha']:
            return 'A capa mudou depois que entrou na fila. Cancele e monte a postagem de novo.'
    except OSError as e:
        return f'Não consegui abrir o vídeo ou a capa: {e.strerror}'
    except RuntimeError as e:
        return str(e)
    if fontes.com_setas(Path(p['arquivo'])):
        return 'Já existe a versão com setas deste vídeo. Cancele e monte a postagem com ela.'
    d = _decisao(b, p['arquivo'])
    if not d or d['acao'] != 'aprovado':
        return 'O vídeo ainda não está aprovado. Aprove primeiro na tela Aprovar.'
    return agendafb.ja_foi(p['canal'], p['arquivo'])


def lote(acao, ids):
    """A mesma liberação de sempre, uma a uma, com um clique só. O que não puder sair fica onde está, com o motivo."""
    f, certas, erros = {'liberar': liberar, 'cancelar': cancelar}[acao], [], []
    for n in dict.fromkeys(int(i) for i in ids):
        try:
            f(n)
            certas.append(n)
        except Recusa as e:
            erros.append({'id': n, 'erro': str(e)})
    return {'certas': certas, 'erros': erros}


def campos(v):
    """O que as notas e a agenda já têm para montar a postagem deste vídeo, e a lista do que falta."""
    if CANAIS[v['canal']]['rede'] == 'facebook':
        x = agendafb.para_montar(v['canal'], v['arquivo']) or {}
        d = {'descricao': x.get('descricao') or v.get('descricao') or '', 'comentario': x.get('comentario', ''), 'capa': v.get('capa_arquivo') or 'quadro:1'}
        return d, [] if d['descricao'].strip() else ['legenda']
    d = {'titulo': v.get('titulo') or '', 'descricao': v.get('descricao') or '', 'comentario': v.get('comentario') or '', 'capa': v.get('capa_arquivo') or ''}
    return d, [n for n, k in (('título', 'titulo'), ('thumb', 'capa')) if not d[k].strip()]


def _dados_do_video(v):
    if motivo := agendafb.ja_foi(v['canal'], v['arquivo']):  # antes de reclamar da legenda: este nem é para montar
        raise Recusa(motivo)
    d, falta = campos(v)
    if falta:
        raise Recusa(f'falta {" e ".join(falta)}')
    d['quando'] = proximo_horario(v['canal'], arquivo=v['arquivo'])
    if not d['quando']:
        raise Recusa('não achei horário vago nos próximos dias')
    return d


def montar(chaves):
    """Monta várias postagens com o texto, a capa e o horário que as notas e a agenda já têm. Nada é liberado aqui."""
    certas, erros, pedidas = [], [], set(chaves)
    with banco() as b:
        for v in [v for v in fontes.ultimos if v.get('chave') in pedidas]:
            d = _decisao(b, v['arquivo'])
            if not d or d['acao'] != 'aprovado':
                erros.append({'nome': v['nome'], 'erro': 'ainda não está aprovado'})
                pedidas.discard(v['chave'])
    for v in [v for v in fontes.ultimos if v.get('chave') in pedidas]:
        try:
            certas.append(criar(v['canal'], v['arquivo'], origem='dono', proximo=True, **_dados_do_video(v)))
        except (Recusa, OSError, RuntimeError) as e:
            erros.append({'nome': v['nome'], 'erro': str(e)})
    return {'certas': certas, 'erros': erros}


def cancelar(n, quem='dono'):
    with banco() as b:
        b.execute('BEGIN IMMEDIATE')
        p = _linha(b, n)
        if p['estado'] not in ('aguardando', 'liberada', 'erro'):
            raise Recusa(f'A postagem está {p["estado"]}. O que já foi para o site se cancela lá.')
        b.execute("UPDATE postagens SET estado='cancelada', mexido=? WHERE id=?", (time.time(), n))
    anotar(quem, f'Postagem {n} cancelada')


def segurar(n, antes):
    """Desfaz a liberação sem apagar a postagem: volta ao estado e ao horário que tinha."""
    with banco() as b:
        if not b.execute("UPDATE postagens SET estado=?, quando=?, erro=?, liberado=NULL, mexido=? WHERE id=? AND estado IN ('aguardando','liberada','erro')",
                         (antes['estado'], antes['quando'], antes['erro'], time.time(), n)).rowcount:
            raise Recusa('O envio já começou. Cancele no próprio canal.')


def apagada(n):
    """O dono apagou o vídeo no site: a história fica livre para sair de novo."""
    with banco() as b:
        if _linha(b, n)['estado'] not in ('publicada', 'agendada'):
            raise Recusa('Só vale para o que já foi para o site.')
        b.execute("UPDATE postagens SET estado='cancelada', aviso='Apagada do canal pelo dono.', mexido=? WHERE id=?", (time.time(), n))
    anotar('dono', f'Postagem {n} apagada do canal')


def resolver(n, saiu, remoto='', url=''):
    """Envio que caiu no meio: o dono olha o canal e diz se saiu ou não. Nunca repetimos sozinhos.
    Com o id do vídeo, o carteiro ainda põe a capa e o 1º comentário."""
    with banco() as b:
        p = _linha(b, n)
        if p['estado'] != 'incerta':
            raise Recusa('Esta postagem não está em dúvida.')
        agora, remoto = time.time(), remoto or p['remoto']
        depois = saiu and remoto and p['quando'] and p['quando'] > agora
        aviso = '' if not saiu or remoto else 'Sem o link, a capa e o 1º comentário ficam por sua conta.'
        b.execute('UPDATE postagens SET estado=?, remoto=?, url=?, erro=?, aviso=?, saiu=?, mexido=? WHERE id=?',
                  ('erro' if not saiu else 'agendada' if depois else 'publicada', remoto, url or p['url'], '' if saiu else 'O dono conferiu: não saiu. Pode liberar de novo.',
                   aviso, (p['quando'] or agora) if saiu and not depois else None, agora, n))


def enviadas_no_dia():
    """Envios das últimas 24 horas por canal, do jeito que os limites da Meta e do Google contam."""
    with banco() as b:
        return {r['canal']: r['n'] for r in b.execute('SELECT canal, COUNT(*) n FROM envios WHERE em>? GROUP BY canal', (time.time() - 86400,))}


def cheios():
    """Canais que já bateram o limite de envios em 24 horas."""
    n = enviadas_no_dia()
    yt = sum(q for c, q in n.items() if CANAIS[c]['rede'] == 'youtube') >= POR_DIA['youtube']
    return {i for i, c in CANAIS.items() if (yt if c['rede'] == 'youtube' else n.get(i, 0) >= POR_DIA['facebook'])}


def pegar_para_enviar(conectados):
    """Tira UMA postagem liberada da fila. Canais diferentes saem ao mesmo tempo; no mesmo canal, só uma por vez."""
    livres = [c for c in conectados if c not in cheios()]
    if not livres:
        return None
    um_por_canal = "canal NOT IN (SELECT canal FROM postagens WHERE estado='enviando')"
    with banco() as b:
        for r in b.execute(f"SELECT * FROM postagens WHERE estado='liberada' AND canal IN ({','.join('?' * len(livres))}) AND {um_por_canal} "
                           'ORDER BY COALESCE(quando, 0), id LIMIT 50', tuple(livres)).fetchall():
            p, agora = dict(r), time.time()
            motivo = _trocado(b, p)  # lê o vídeo inteiro: fora da trava, para não segurar o resto do painel
            if not motivo.startswith(agendafb.ILEGIVEL):
                break  # com a agenda ilegível, esta espera a próxima volta e as outras seguem
        else:
            return None
        if not motivo and p['quando'] and p['quando'] < agora + 900:
            motivo = 'O horário marcado já passou ou está perto demais. Escolha outro e libere de novo.'
        b.execute('BEGIN IMMEDIATE')  # só vale se ninguém mexeu nela enquanto conferíamos
        if motivo:
            b.execute("UPDATE postagens SET estado='erro', erro=?, liberado=NULL, mexido=? WHERE id=? AND estado='liberada' AND mexido=?", (motivo, agora, p['id'], p['mexido']))
            return None
        if not b.execute(f"UPDATE postagens SET estado='enviando', erro='', aviso='', mexido=? WHERE id=? AND estado='liberada' AND mexido=? AND {um_por_canal}",
                         (agora, p['id'], p['mexido'])).rowcount:
            return None
        b.execute('INSERT INTO envios(em, canal, postagem) VALUES(?,?,?)', (agora, p['canal'], p['id']))
    return p


def abertas():
    """Tudo que ainda precisa de acompanhamento, por mais antiga que seja a postagem."""
    with banco() as b:
        return [{**dict(r), 'tags': json.loads(r['tags'])} for r in b.execute(
            "SELECT * FROM postagens WHERE remoto<>'' AND (estado IN ('agendada','incerta') OR (estado='publicada' AND saiu>?)) ORDER BY COALESCE(quando, 0), id", (time.time() - 3 * 86400,))]


def marcar(n, **campos):
    """Grava o que aconteceu. O banco pode estar ocupado por alguns segundos: insiste antes de desistir."""
    for tentativa in range(5):
        try:
            return _marcar(n, **campos)
        except sqlite3.OperationalError:
            if tentativa == 4:
                raise
            time.sleep(1 + tentativa)


def _marcar(n, **campos):
    ks = [k for k in campos if k in ('estado', 'remoto', 'url', 'erro', 'aviso', 'capa_em', 'comentario_em', 'quando')]
    with banco() as b:
        b.execute(f'UPDATE postagens SET {", ".join(k + "=?" for k in ks)}, mexido=? WHERE id=?', (*(campos[k] for k in ks), time.time(), n))
        if campos.get('estado') == 'publicada':
            b.execute('UPDATE postagens SET saiu=COALESCE(saiu, quando, ?) WHERE id=?', (time.time(), n))


def postagens(limite=300):
    """Tudo que ainda está vivo e as últimas já encerradas. A tela não carrega a vida inteira da operação."""
    with banco() as b:
        return [{**dict(r), 'tags': json.loads(r['tags'])} for r in b.execute(
            "SELECT * FROM postagens WHERE estado NOT IN ('publicada','cancelada') OR id IN (SELECT id FROM postagens WHERE estado IN ('publicada','cancelada') ORDER BY mexido DESC LIMIT ?) ORDER BY id DESC", (limite,))]


def usados():
    """Vídeos que já têm postagem, inclusive as antigas que a tela não recebe."""
    with banco() as b:
        return [r[0] for r in b.execute("SELECT DISTINCT arquivo FROM postagens WHERE estado<>'cancelada'")]


def capa_de(n):
    with banco() as b:
        r = b.execute('SELECT capa FROM postagens WHERE id=?', (n,)).fetchone()
    return Path(r['capa']) if r and r['capa'] else None

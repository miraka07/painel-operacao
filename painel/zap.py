"""Os avisos do sino no WhatsApp do dono. A conversa com o WhatsApp fica num programa à parte (whats/ponte.mjs).

Só sai mensagem para um número: o mesmo que leu o QR ou o que o dono escreveu na tela. Nada que chega é lido."""
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time

from . import chaves
from .base import DADOS, RAIZ, anotar, banco, gravar
from .fila import Recusa

PASTA, AJUSTES = DADOS / 'whats', DADOS / 'whats.json'
TIPOS = {'erro': '⚠️', 'viral': '🔥', 'postado': '✅'}
JUNTA, POR_VEZ, PRAZO = 60, 8, 90  # segundos entre duas mensagens; avisos por mensagem; espera pela confirmação
FIM = {'saiu': 'O WhatsApp desconectou este computador. Leia o QR de novo.', 'bloqueado': 'O WhatsApp recusou este número. Não insista: abra o WhatsApp no celular e veja o que ele diz.',
       'trocado': 'O WhatsApp foi aberto por outra cópia do painel com este login.', 'qr venceu': 'O QR venceu. Clique em Ligar para gerar outro.'}
_tr = threading.RLock()
_z = {'p': None, 'estado': 'desligado', 'qr': '', 'numero': '', 'motivo': '', 'espera': None, 'ultima': 0}


def _ler():
    try:
        d = json.loads(AJUSTES.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        d = {}
    return {'ultimo': d.get('ultimo', 0), 'tipos': d.get('tipos', list(TIPOS)), 'para': d.get('para', ''), 'em': d.get('em', 0)}


def _gravar(**m):
    DADOS.mkdir(parents=True, exist_ok=True)
    gravar(AJUSTES, json.dumps({**_ler(), **m}, ensure_ascii=False))


def _comando():
    node = shutil.which('node')
    if not node or not (RAIZ / 'whats' / 'node_modules').is_dir():
        raise Recusa('Falta instalar a ponte do WhatsApp neste computador. O passo está no LEIA-ME, em "Avisos no WhatsApp".')
    return [node, str(RAIZ / 'whats' / 'ponte.mjs'), str(PASTA)]


def _entrou():
    return PASTA.is_dir() and any(PASTA.glob('*.bin'))


def _vivo():
    return _z['p'] and _z['p'].poll() is None


def ligar(_=None):
    """Abre a ponte. Sem login guardado, ela devolve o QR para o dono ler."""
    with _tr:
        if _vivo():
            return
        cmd = _comando()
        if not (chave := chaves.ler('PAINEL_WHATS_CHAVE')):
            _apagar_login()  # login cifrado com uma chave que não existe mais não abre
            chaves.guardar('PAINEL_WHATS_CHAVE', chave := secrets.token_hex(32))
        if not _entrou():  # número novo: o que já aconteceu não é novidade
            with banco() as b:
                _gravar(ultimo=b.execute('SELECT coalesce(max(id), 0) FROM avisos').fetchone()[0])
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8',
                             env={**os.environ, 'PAINEL_PONTE_CHAVE': chave}, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        _z.update(p=p, estado='abrindo', qr='', numero='', motivo='', espera=None)
    threading.Thread(target=_ouvir, args=(p,), daemon=True, name='whats').start()


def _apagar_login():
    shutil.rmtree(PASTA, ignore_errors=True)  # pasta só da ponte, criada por ela


def _ouvir(p):
    fim = 'parou'
    for linha in p.stdout:
        try:
            m = json.loads(linha)
        except ValueError:
            continue
        with _tr:
            if _z['p'] is not p:
                return
            if 'qr' in m:
                _z.update(estado='qr', qr=m['qr'])
            elif 'ligado' in m:
                if _z['estado'] == 'qr':
                    anotar('dono', 'WhatsApp ligado para os avisos')
                _z.update(estado='ligado', qr='', numero=m['ligado'] or '', motivo='')
            elif 'caiu' in m:
                _z.update(estado='caiu', qr='')
            elif 'enviada' in m or 'falhou' in m:
                _resposta(m)
            elif 'fim' in m:
                fim = m['fim']
    p.wait()
    with _tr:
        if _z['p'] is not p:
            return
        if fim in ('saiu', 'bloqueado'):
            _apagar_login()
        _z.update(p=None, estado='desligado' if fim in FIM else 'caiu', qr='', numero='', motivo=FIM.get(fim, ''), espera=None)
        if fim in FIM:
            anotar('whats', FIM[fim])


def _resposta(m):
    e = _z['espera']
    if not e or e['id'] != m.get('enviada', m.get('falhou')):
        return
    _z['espera'] = None
    if 'enviada' in m:
        _z.update(motivo='', ultima=time.time())
        if e['ate']:
            _gravar(ultimo=e['ate'], em=time.time())
    else:
        _z.update(ultima=time.time() + 240)  # tenta de novo em 5 minutos
        _z['motivo'] = 'O número para avisar não tem WhatsApp. Confira o DDD.' if m.get('erro') == 'numero' else 'A última mensagem não saiu. Vou tentar de novo.'


def desligar(_=None):
    """Tira este computador dos aparelhos conectados e apaga o login."""
    with _tr:
        p = _z['p']
        if _vivo():
            try:
                p.stdin.write('{"sair":true}\n')
                p.stdin.flush()
            except OSError:
                pass
        elif not _entrou():
            return
    if p:
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    with _tr:
        _apagar_login()
        _z.update(p=None, estado='desligado', qr='', numero='', motivo='', espera=None)


def ajustar(tipos, para=''):
    para = re.sub(r'\D', '', para or '')
    if para and len(para) in (10, 11):
        para = '55' + para
    if para and not 12 <= len(para) <= 15:
        raise Recusa('Escreva o número com DDD, como 11 91234-5678.')
    if not set(tipos) <= set(TIPOS):
        raise Recusa('Não conheço esse tipo de aviso.')
    _gravar(tipos=[t for t in TIPOS if t in tipos], para=para)


def _mandar(texto, ate=0):
    with _tr:
        if _z['estado'] != 'ligado' or not _vivo():
            raise Recusa('O WhatsApp não está ligado.')
        i = secrets.token_hex(4)
        _z['espera'] = {'id': i, 'ate': ate, 'em': time.time()}
        try:
            _z['p'].stdin.write(json.dumps({'id': i, 'texto': texto, 'para': _ler()['para']}) + '\n')
            _z['p'].stdin.flush()
        except OSError:
            _z['espera'] = None
            raise Recusa('O WhatsApp não está ligado.') from None


def testar(_=None):
    with _tr:
        if _z['espera']:
            raise Recusa('Espere a mensagem anterior sair.')
        _mandar('Teste do Painel da Operação. Os avisos vão chegar aqui.')
    return {'recado': 'Mandei. Olhe o WhatsApp.'}


def passar():
    """Junta os avisos novos numa mensagem só. O que o dono já viu no painel não vai."""
    with _tr:
        agora = time.time()
        if _z['espera'] and agora - _z['espera']['em'] > PRAZO:  # sem resposta: não dá para saber se saiu. Repetir é melhor que perder um erro
            _z['espera'] = None
        if _z['estado'] == 'caiu' and not _vivo() and _entrou():  # a ponte parou sozinha
            return ligar()
        if _z['estado'] != 'ligado' or _z['espera'] or agora - _z['ultima'] < JUNTA:
            return
        a = _ler()
        with banco() as b:
            l = b.execute("SELECT id, tipo, texto FROM avisos WHERE id>? AND visto IS NULL AND tipo<>'inicio' ORDER BY id", (a['ultimo'],)).fetchall()
        l, ate = [x for x in l if x['tipo'] in a['tipos']], l[-1]['id'] if l else 0
        if not l:
            return
        l.sort(key=lambda x: list(TIPOS).index(x['tipo']))  # erro primeiro
        texto = '\n\n'.join(f'{TIPOS[x["tipo"]]} {x["texto"]}' for x in l[:POR_VEZ])
        _mandar(texto + (f'\n\nE mais {len(l) - POR_VEZ} no sino do painel.' if len(l) > POR_VEZ else ''), ate)


def religar():
    """Quando o painel abre: volta sozinho se o dono já tinha ligado."""
    if not chaves.TESTE and _entrou():
        try:
            ligar()
        except Recusa as e:
            _z['motivo'] = str(e)


def tela():
    """Sem o QR: ele só vai para quem está com a tela dele aberta."""
    a = _ler()
    return {'estado': _z['estado'], 'numero': _z['numero'], 'motivo': _z['motivo'], 'tipos': a['tipos'], 'para': a['para'], 'em': a['em']}


def qr():
    if not _z['qr']:
        return {**tela(), 'qr': ''}
    import segno
    return {**tela(), 'qr': segno.make(_z['qr'], error='l').svg_data_uri(scale=6, border=3, dark='#000', light='#fff')}

"""Ditado da revisão: a fala do dono vira texto neste computador. O áudio não sai daqui."""
import json
import queue
import subprocess
import sys
import threading
import time
import uuid

from .base import DADOS, RAIZ, anotar
from .fila import Recusa

LIMITE = 6_000_000  # um trecho tem no máximo uns 25 segundos
_vez, _ouvinte = threading.Lock(), [None, None]


def _ligar():
    """O ouvinte é outro processo: se ele cair, o painel continua. Ele sai sozinho quando o painel fecha."""
    p, _ = _ouvinte
    if p and p.poll() is None:
        return
    p = subprocess.Popen([sys.executable, '-P', '-X', 'utf8', str(RAIZ / 'painel' / 'ouvinte.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         text=True, encoding='utf-8', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    respostas = queue.Queue()

    def ler():
        for linha in p.stdout:
            respostas.put(linha)
        respostas.put('')
    threading.Thread(target=ler, daemon=True, name='ouvinte').start()
    _ouvinte[:] = [p, respostas]


def aquecer(_=None):
    """Chamado quando a gravação começa: o modelo abre enquanto o dono fala."""
    if _vez.acquire(blocking=False):
        try:
            _ligar()
        finally:
            _vez.release()


def _perguntar(caminho, prazo=60):
    with _vez:
        try:
            _ligar()
            p, respostas = _ouvinte
            p.stdin.write(json.dumps(str(caminho)) + '\n')
            p.stdin.flush()
            r = json.loads(respostas.get(timeout=prazo))
        except (OSError, ValueError, queue.Empty) as e:
            if _ouvinte[0]:
                _ouvinte[0].kill()
            _ouvinte[:] = [None, None]
            r = {'erro': type(e).__name__}
    if 'erro' in r:
        anotar('voz', f'não transcreveu {caminho.name}: {r["erro"]}')
        raise Recusa('Não consegui passar a fala para texto. O áudio ficou guardado: tente de novo.')
    return r['texto']


def transcrever(audio, chave=''):
    if len(audio) < 200:
        return {'texto': ''}
    pasta = DADOS / 'voz'
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / f'{time.strftime("%Y%m%d-%H%M%S")}-{uuid.uuid4().hex[:6]}.webm'
    arq.write_bytes(audio)
    texto = _perguntar(arq)
    arq.with_suffix('.json').write_text(json.dumps({'em': time.time(), 'video': str(chave)[:80], 'texto': texto}, ensure_ascii=False), encoding='utf-8')
    return {'texto': texto}

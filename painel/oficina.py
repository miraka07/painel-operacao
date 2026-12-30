"""Oficina: o que está nascendo agora nas pastas de vídeo (cenas, voz, trilha, montagem). Só lê; nunca mexe em arquivo."""
import hashlib
import os
import re
import threading
import time
from pathlib import Path

from .base import CONFIG

RAIZES = [Path(p) for p in CONFIG.get('oficina') or []]
FORA = {'node_modules', '.git', '__pycache__', '.venv', 'venv', 'site-packages', '.cache', 'refs', 'referencias'}
# Pasta de serviço: o vídeo é o nome da pasta de cima.
SERVICO = {'tmp', 'temp', 'out', 'saida', 'portao', 'chave', 'quadros', 'frames', 'pares', 'clipes', 'cenas', 'voz', 'audio', 'render', 'renders', 'img', 'imagens', 'assets', 'thumb', 'thumbs', 'prova', 'provas', 'conferencia'}
VIDEO, IMAGEM, SOM = {'.mp4', '.webm', '.mov'}, {'.png', '.jpg', '.jpeg', '.webp'}, {'.wav', '.mp3', '.m4a'}
JANELA = 24 * 3600
PASSOS = ('cenas', 'voz', 'som', 'montagem', 'conferencia')
_mapa, _tr = {}, threading.Lock()
_ultimo = {'em': 0, 'itens': []}


def _passo(arq, final):
    n, pasta, ext = arq.stem.lower(), arq.parent.name.lower(), arq.suffix.lower()
    if pasta in ('portao', 'pares', 'conferencia', 'quadros', 'frames') or ext in IMAGEM and re.match(r'(f_v\d|folha|s\d|quadro)', n):
        return 'conferencia'
    if ext in SOM:
        return 'voz' if re.match(r'(voz|a\d+$|fala)', n) else 'som'
    return 'montagem' if final or n in ('video', 'final') else 'cenas'


def _projeto(raiz, pasta):
    """(chave, nome) do vídeo a que a pasta pertence."""
    p = list(pasta.relative_to(raiz).parts)
    while len(p) > 1 and p[-1].lower() in SERVICO:
        p.pop()
    if not p:
        return raiz, raiz.name
    cod = next((x for x in reversed(p) if re.fullmatch(r'[A-Z]{2}\d{2,3}', x)), None)
    if cod:
        return raiz.joinpath(*p[:len(p) - p[::-1].index(cod)]), cod
    return raiz.joinpath(*p), ' / '.join(p[-2:])


TUDO = VIDEO | IMAGEM | SOM


class abrir:
    """Lê um pedaço por vez e solta o arquivo entre eles: quem está montando pode trocar ou apagar enquanto o vídeo toca aqui."""

    def __init__(self, p):
        st = os.stat(p)
        self.p, self.onde, self.tam, self.selo = p, 0, st.st_size, (st.st_size, st.st_mtime_ns)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def seek(self, n):
        self.onde = n

    def read(self, n):
        try:
            with open(self.p, 'rb') as f:
                st = os.fstat(f.fileno())
                if (st.st_size, st.st_mtime_ns) != self.selo:
                    return b''  # trocaram o arquivo: não mistura duas versões
                f.seek(self.onde)
                b = f.read(n)
        except OSError:
            return b''
        self.onde += len(b)
        return b


def _varrer():
    corte, pilha, r = time.time() - JANELA, [(x, x) for x in RAIZES], {}
    while pilha:
        raiz, d = pilha.pop()
        try:
            for e in os.scandir(d):
                if e.is_dir(follow_symlinks=False):
                    if e.name.lower() not in FORA and not e.name.startswith(('z_', '.')):
                        pilha.append((raiz, Path(e.path)))
                elif (ext := os.path.splitext(e.name)[1].lower()) in TUDO:
                    st = e.stat()
                    if st.st_mtime > corte and st.st_size:
                        k, nome = _projeto(raiz, Path(d))
                        if k == raiz:
                            continue  # quadro solto na raiz não diz de que vídeo é
                        r.setdefault(k, (nome, []))[1].append((st.st_mtime, st.st_size, Path(e.path), ext))
        except OSError:
            continue  # pasta apagada no meio da leitura
    return r


def _ficha(arq, st_m, tam):
    k = hashlib.sha1(str(arq).lower().encode()).hexdigest()[:16]
    _mapa[k] = arq
    return {'id': k, 'nome': arq.name, 'em': st_m, 'selo': f'{int(st_m)}-{tam}', 'tipo': 'video' if arq.suffix.lower() in VIDEO else 'imagem'}


def lista(forca=False):
    with _tr:
        if not forca and time.time() - _ultimo['em'] < 8:
            return _ultimo['itens']
        r = []
        for k, (nome, arqs) in _varrer().items():
            arqs.sort(key=lambda x: x[0], reverse=True)
            cod = nome if re.fullmatch(r'[A-Z]{2}\d{2,3}', nome) else None
            passos, vistas = {}, []
            for m, tam, arq, ext in arqs:
                final = ext in VIDEO and bool(re.match(rf'{cod}-v\d+', arq.stem) if cod else re.search(r'(^|[-_])(final|v\d+)$', arq.stem, re.I) and arq.parent == k)
                p = _passo(arq, final)
                passos[p] = max(passos.get(p, 0), m)
                if ext not in SOM and time.time() - m > 3 and len(vistas) < 12:  # arquivo ainda sendo escrito não abre
                    vistas.append({**_ficha(arq, m, tam), 'passo': p, 'final': final})
            if vistas:
                r.append({'nome': nome, 'pasta': str(k), 'em': arqs[0][0], 'passos': passos, 'vistas': vistas, 'total': len(arqs)})
        r.sort(key=lambda x: x['em'], reverse=True)
        _ultimo.update(em=time.time(), itens=r[:24])
        return _ultimo['itens']


def caminho(k):
    """Só o que a própria varredura achou."""
    return _mapa.get(k)

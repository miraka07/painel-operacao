"""Caminhos, configuração e banco. Tudo relativo à pasta do painel, que pode mudar de lugar."""
import contextlib
import hashlib
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DADOS = Path(os.environ.get('PAINEL_DADOS') or RAIZ / 'dados')
if not (RAIZ / 'config.json').exists():  # primeira vez em outro computador
    shutil.copyfile(RAIZ / 'config.exemplo.json', RAIZ / 'config.json')
CONFIG = json.loads((RAIZ / 'config.json').read_text(encoding='utf-8'))
COFRE = Path(CONFIG['cofre'])
CANAIS = {c['id']: c for c in CONFIG['canais']}
CONTAS = {c['id']: c for c in CONFIG['contas']}
# Teste nunca escreve no cofre.
ESCREVE_COFRE = 'PAINEL_DADOS' not in os.environ

ESQUEMA = """
CREATE TABLE IF NOT EXISTS decisoes(
  id INTEGER PRIMARY KEY, em REAL NOT NULL, chave TEXT NOT NULL, canal TEXT NOT NULL, nome TEXT NOT NULL,
  arquivo TEXT NOT NULL, sha256 TEXT NOT NULL, tamanho INTEGER NOT NULL, mtime_ns INTEGER NOT NULL,
  acao TEXT NOT NULL CHECK(acao IN ('aprovado','ajuste','reprovado')),
  motivos TEXT NOT NULL DEFAULT '[]', notas TEXT NOT NULL DEFAULT '[]', analise TEXT NOT NULL DEFAULT '',
  desfeita REAL);
CREATE INDEX IF NOT EXISTS i_dec ON decisoes(arquivo, desfeita);
CREATE TABLE IF NOT EXISTS postagens(
  id INTEGER PRIMARY KEY, criado REAL NOT NULL, origem TEXT NOT NULL, canal TEXT NOT NULL, arquivo TEXT NOT NULL,
  sha256 TEXT NOT NULL, titulo TEXT NOT NULL DEFAULT '', descricao TEXT NOT NULL DEFAULT '', capa TEXT NOT NULL DEFAULT '',
  capa_sha TEXT NOT NULL DEFAULT '', comentario TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]', ia INTEGER NOT NULL DEFAULT 1,
  quando REAL, liberado REAL, estado TEXT NOT NULL, remoto TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
  erro TEXT NOT NULL DEFAULT '', aviso TEXT NOT NULL DEFAULT '', sessao TEXT NOT NULL DEFAULT '',
  capa_em REAL, comentario_em REAL, saiu REAL, mexido REAL NOT NULL);
CREATE TABLE IF NOT EXISTS metricas(
  canal TEXT NOT NULL, remoto TEXT NOT NULL, lido REAL NOT NULL, dados TEXT NOT NULL,
  PRIMARY KEY(canal, remoto, lido));
CREATE INDEX IF NOT EXISTS i_metr ON metricas(canal, lido);
CREATE INDEX IF NOT EXISTS i_post ON postagens(estado, canal);
CREATE TABLE IF NOT EXISTS envios(id INTEGER PRIMARY KEY, em REAL NOT NULL, canal TEXT NOT NULL, postagem INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS i_env ON envios(em);
CREATE TABLE IF NOT EXISTS garimpo(
  id INTEGER PRIMARY KEY, criado REAL NOT NULL, mexido REAL NOT NULL, rede TEXT NOT NULL, codigo TEXT NOT NULL, url TEXT NOT NULL,
  titulo TEXT NOT NULL DEFAULT '', autor TEXT NOT NULL DEFAULT '', views INTEGER, publicado REAL, idioma TEXT NOT NULL DEFAULT '', medido REAL,
  nota TEXT NOT NULL DEFAULT '', etiquetas TEXT NOT NULL DEFAULT '[]', favorito INTEGER NOT NULL DEFAULT 0, partida INTEGER NOT NULL DEFAULT 0,
  trello_cartao TEXT NOT NULL DEFAULT '', trello_url TEXT NOT NULL DEFAULT '', origem TEXT NOT NULL DEFAULT 'garimpo' CHECK(origem IN ('garimpo','nosso')),
  replicar INTEGER NOT NULL DEFAULT 0, apagado REAL, UNIQUE(rede, codigo));
CREATE TABLE IF NOT EXISTS registro(id INTEGER PRIMARY KEY, em REAL NOT NULL, quem TEXT NOT NULL, texto TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS avisos(
  id INTEGER PRIMARY KEY, em REAL NOT NULL, tipo TEXT NOT NULL, canal TEXT NOT NULL, alvo TEXT NOT NULL, marca TEXT NOT NULL,
  texto TEXT NOT NULL, visto REAL, UNIQUE(tipo, alvo, marca));
"""


@contextlib.contextmanager
def banco():
    """Uma conexão por operação: o servidor e o comando dos agentes usam o mesmo arquivo."""
    DADOS.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DADOS / 'painel.db', timeout=15)
    c.row_factory = sqlite3.Row
    try:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript(ESQUEMA)
        with c:
            yield c
    finally:
        c.close()


def anotar(quem, texto):
    with banco() as b:
        b.execute('INSERT INTO registro(em, quem, texto) VALUES(?,?,?)', (time.time(), quem, texto))


_hash = {}


def sha256(caminho):
    """Hash do conteúdo, guardado enquanto tamanho e data não mudam."""
    p = Path(caminho)
    st = p.stat()
    k = (str(p), st.st_size, st.st_mtime_ns)
    if k not in _hash:
        h = hashlib.sha256()
        with p.open('rb') as f:
            while bloco := f.read(1 << 20):
                h.update(bloco)
        depois = p.stat()
        if (depois.st_size, depois.st_mtime_ns) != k[1:]:
            raise RuntimeError('O vídeo mudou enquanto era lido. Tente de novo.')
        _hash[k] = h.hexdigest()
    return _hash[k]


def gravar(caminho, texto):
    p = Path(caminho)
    tmp = p.with_name(p.name + '.tmp-painel')
    tmp.write_text(texto, encoding='utf-8')
    os.replace(tmp, p)

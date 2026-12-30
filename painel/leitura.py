"""Leitura dentro do painel: a conversa dos chats do Claude e as notas de pesquisa do cofre. Nada aqui escreve."""
import datetime as dt
import hashlib
import json
import os
import re
import threading
from pathlib import Path

from . import fontes
from .base import CONFIG

COFRE = Path(CONFIG['cofre'])
PASTAS = {'Pesquisas': '03-Conhecimento', 'Aprendizados': '06-Aprendizados', 'Painéis': '01-Dashboard'}
FIM = 3_000_000
_notas, _tr = {}, threading.Lock()

# Conversa pode ter chave colada: na dúvida, esconde. Texto a mais escondido incomoda; senha à mostra não tem volta.
_C = r'[\w\-./+=]'
_SEGREDO = re.compile(
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)'
    r'|(?<![A-Za-z0-9])(?:sk-|[srp]k_|ghp_|gho_|github_pat_|glpat-|xox[a-z]-|AIza|EAA|GOCSPX-|ya29\.|1//0|ATTA|eyJ|AKIA|ASIA)'
    rf'(?:{_C}{{12,}}|{_C}*(?=[ \t]*\r?\n))(?:[ \t]*\r?\n[ \t]*(?={_C}*\d){_C}{{16,}})*'  # a chave colada pode vir quebrada em linhas
    r'|(?<=://)[^\s/:@]+:[^\s/@]+(?=@)'
    r'|(?i:(?<=bearer )|(?<=basic ))(?=\S*\d)[\w\-./+=]{12,}'
    r'|(?<![\w/+\\.:-])(?=[\w/+]*[a-z])(?=[\w/+]*[A-Z])(?=[\w/+]*\d)[A-Za-z0-9/+]{40}(?![\w/+\\.])'
    r'|(?<![\w/\\.-])(?![\w-]*(?:[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}|\d{4}-\d\d-\d\d))(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[A-Za-z0-9_-]{32,}(?![\w/\\-])', re.S)
_INI = r'(?i)((?:(?<![^\W\d_])|(?-i:(?<=[a-z])(?=[A-Z])))'
_SENHA = r'(?:senhas?|passwords?|passwd|pwd|passphrase)(?![^\W\d_])'
_FICHA = r'(?:token|secret|segredo|api[ _-]?key|(?:access|private|secret)[ _-]?key|chave)(?![^\W\d_])'
_MEIO = r'(?:[ \t]+\w+){0,4}?["\'*`\\ \t]{0,6}'
_SENHA_DITA = re.compile(_INI + _SENHA + _MEIO + r'([:=])[* \t]*(?:\r?\n[ \t>*-]*(?=\S+[ \t]*(?:\r?\n|\Z)))?)(?:(["\'`])[^\n]+?\3|[^\s][^\n]*)')
_FRASE = re.compile(_INI + r'(?:(' + _SENHA + r')|' + _FICHA + r')' + _MEIO + r'([:=]|\b(?:é|eh|era|is|foi)\b)["\'*\\ \t]*)(?:(`)([^`\n]+)`|([^\s"\'`(][^\s"\'`]*))')
_SOLTA = re.compile(_INI + r'(?:' + _SENHA + r'|' + _FICHA + r')[ \t]+)(?=\S*\d)(?=\S*[^\W\d_])([^\s\\/]{8,})')


def _frase(m):
    v = (m[5] or m[6]).rstrip('.,;:!?)*')
    duro = len(v) >= 6 and (bool(re.search(r'[\d#@$%&!+=]', v)) or len(v) >= 24) or m[3] == '=' and len(v) >= 6 or bool(m[2] and m[4])
    return f'{m[1]}[escondido]' if duro and not re.match(r'https?://[^=]*$', v) else m[0]


def esconder(t):
    t = (t if isinstance(t, str) else '' if t is None else str(t)).encode('utf-8', 'replace').decode()  # meio emoji cortado derrubaria a resposta
    t = _SEGREDO.sub('[escondido]', t)
    t = _SENHA_DITA.sub(lambda m: f'{m[1]}[escondido]', t)
    return _SOLTA.sub(lambda m: f'{m[1]}[escondido]', _FRASE.sub(_frase, t))


def id_chat(p):
    return hashlib.sha1(os.path.basename(p).encode()).hexdigest()[:16]


def _hora(d):
    try:
        return dt.datetime.fromisoformat(d.get('timestamp', '').replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError, AttributeError):
        return None


def _dono(t):
    """O que a pessoa escreveu, sem os avisos que o programa junta à mensagem."""
    t = re.sub(r'<(system-reminder|command-\w+|local-command-\w+|task-notification|ci-monitor-event|side-sessions-event|cross-session-message)\b[^>]*>.*?</\1>', '', t, flags=re.S)
    t = re.sub(r'</?pasted_content[^>]*>', '', t).strip()
    return '' if t.startswith(('This session is being continued', 'Caveat:', '[Request interrupted')) else t


def conversa(k, quantas=60):
    p = next((x for x in fontes.arquivos_chat() if id_chat(x) == k), None)
    if not p:
        return None
    tam, fim = os.path.getsize(p), FIM
    while True:  # resposta de ferramenta com imagem passa de 3 MB numa linha só: recua até achar fala
        with open(p, 'rb') as a:
            a.seek(max(0, tam - fim))
            linhas = a.read(fim).split(b'\n')
        r = _falas(linhas[1:] if tam > fim else linhas)
        if r or fim >= min(tam, FIM * 16):
            return {'id': k, 'falas': r[-quantas:], 'antes': len(r) > quantas or tam > fim}
        fim *= 4


def _falas(linhas):
    r = []
    for bruto in linhas:
        try:
            _somar(r, json.loads(bruto))
        except (ValueError, TypeError, AttributeError):
            continue  # linha fora do padrão não derruba a conversa
    return r


def _somar(r, d):
    if not isinstance(d, dict) or d.get('type') not in ('user', 'assistant') or d.get('isSidechain') or d.get('isMeta') or d.get('isCompactSummary'):
        return
    c, eu = (d.get('message') or {}).get('content'), d['type'] == 'user'
    partes = [{'type': 'text', 'text': c}] if isinstance(c, str) else [x for x in c or [] if isinstance(x, dict)]
    if eu and any(x.get('type') == 'tool_result' for x in partes):
        return
    em = _hora(d)
    for x in partes:
        if x.get('type') == 'text':
            t = str(x.get('text') or '')
            t = _dono(t) if eu else t.strip()
            if t:
                r.append({'quem': 'dono' if eu else 'claude', 'texto': esconder(t)[:6000], 'em': em})
        elif x.get('type') == 'tool_use' and not eu:
            i = x.get('input') if isinstance(x.get('input'), dict) else {}
            nome = esconder(i.get('description') or i.get('intro') or str(x.get('name') or 'ação').split('__')[-1].replace('_', ' '))[:140]
            if r and r[-1]['quem'] == 'acao':
                r[-1].update(feitas=(r[-1]['feitas'] + [nome])[-30:], n=r[-1]['n'] + 1, em=em)
            else:
                r.append({'quem': 'acao', 'feitas': [nome], 'n': 1, 'em': em, 'ini': em})


def notas():
    """As notas mexidas por último em cada pasta do cofre, com a primeira frase de verdade."""
    r = []
    for grupo, pasta in PASTAS.items():
        l = []
        try:
            for e in os.scandir(COFRE / pasta):
                if e.is_file() and e.name.endswith('.md'):
                    l.append((e.stat().st_mtime, e.path))
        except OSError:
            continue
        for m, p in sorted(l, reverse=True)[:12]:
            try:
                t = fontes.ler(p)
            except OSError:
                continue
            k = hashlib.sha1(p.encode()).hexdigest()[:16]
            with _tr:
                _notas[k] = p
            corpo = re.sub(r'\A---\n.*?\n---\n', '', t, flags=re.S)
            frase = next((x for x in (fontes.limpa(y).strip(' >-*') for y in corpo.split('\n')) if len(x) > 40 and not x.startswith(('#', '|', '```'))), '')
            r.append({'id': k, 'titulo': Path(p).stem.replace('-', ' '), 'grupo': grupo, 'em': m, 'resumo': esconder(frase)[:220]})
    return {'notas': r}


def nota(k):
    p = _notas.get(k)
    if not p:
        notas()
        p = _notas.get(k)
    if not p:
        return None
    t = re.sub(r'\A---\n.*?\n---\n', '', fontes.ler(p), flags=re.S)
    return {'titulo': Path(p).stem.replace('-', ' '), 'texto': esconder(t)[:120_000], 'em': os.path.getmtime(p)}

"""Agenda única dos reels do Facebook: o que foi ao ar, o que foi comentado e o que falta.

A agenda é a mesma para quem programa pelo Chrome e para o painel, e só o registro.py dela escreve. O painel lê e,
quando ele mesmo envia pela API, registra pelo registro.py, para o vídeo nunca sair duas vezes.
Regra: só é "postado" com prova, isto é, situação "postado" e link.
Fixar não é cobrado: o Facebook já destaca o comentário do dono do post (dono, 26/12/2026)."""
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from .base import CANAIS, CONFIG, ESCREVE_COFRE

PASTA = Path(CONFIG['fb_engine'])
AGENDA, FILA = PASTA / 'agenda-postagem' / 'agenda.json', PASTA / 'comentarios' / 'FILA.md'
_ultimo = {'itens': [], 'lido': 0}  # se o arquivo estiver sendo gravado, a tela fica com a última leitura boa


def canal_da(pagina):
    """O nome na agenda pode ser mais comprido que o do painel: "Nome Completo da Página" é o canal "Nome"."""
    for c in CANAIS.values():
        if c['rede'] == 'facebook' and (pagina == c['nome'] or pagina.startswith(c['nome'] + ' ')):
            return c['id']
    return ''


def _quando(t, ano=None):
    try:
        return dt.datetime.strptime(t if ano is None else f'{t[:5]}/{ano}{t[5:]}', '%d/%m/%Y %H:%M').timestamp()
    except ValueError:
        return None


def _comentario(texto, leva=True):
    """Texto livre do registro vira (comentário, motivo)."""
    t = (texto or '').strip()
    if not leva:
        return 'nao_leva', ''
    b = t.lower()
    if b.startswith('feito'):
        return 'feito', ''
    if b.startswith('erro'):
        return ('feito', '') if 'falta fixar' in b else ('erro', t[5:].strip())  # o comentário está lá
    return 'fazendo' if b.startswith('em andamento') else 'falta', ''


def _fila():
    """Linhas da FILA.md por (página, código)."""
    r = {}
    for l in FILA.read_text(encoding='utf-8-sig').splitlines():
        c = [x.strip() for x in l.strip().strip('|').split('|')]
        if l.startswith('|') and len(c) == 6 and c[0] != 'Página' and '---' not in c[0]:
            r[(c[0].split(' (ID')[0], c[1])] = c
    return r


def _ler():
    agora, itens = time.time(), []
    fila = _fila()
    for x in json.loads(AGENDA.read_text(encoding='utf-8')):
        linha, q, link = fila.pop((x['pagina'], x['codigo']), None), _quando(x['quando']), x.get('link') or ''
        if x['status'] == 'postado' and re.match(r'https?://', link):
            sit = 'postado'
        elif x['status'] == 'postado' or q is None or q < agora:
            sit = 'conferir'  # a hora passou e ninguém provou que saiu
        else:
            sit = 'programado' if x['status'] == 'programado' else 'a programar'
        # A FILA manda: o registro.py grava nela e na agenda, mas quem comenta pode gravar só nela.
        na_fila = linha[5] if linha and not linha[5].startswith('cancelado') else ''
        com, motivo = _comentario(na_fila or x.get('comentario_status'), bool(x.get('comentario')))
        itens.append({'canal': canal_da(x['pagina']), 'pagina': x['pagina'], 'codigo': x['codigo'], 'quando': q, 'situacao': sit, 'marcado': x['status'] != 'a programar', 'link': link if link.startswith('http') else '',
                      'titulo': (x.get('legenda') or x['codigo']).split('\n')[0], 'comentario': com, 'motivo': motivo, 'arquivo': str(Path(x.get('arquivo') or ''))})
    # Vídeo comentado antes de existir a agenda: a FILA diz o horário e a situação do comentário. O link do reel não está em lugar nenhum.
    for (pagina, cod), c in fila.items():
        if c[5].startswith('cancelado'):
            continue
        ano = dt.date.today().year
        q = _quando(c[2], ano)
        if q and q > agora + 200 * 86400:
            q = _quando(c[2], ano - 1)
        com, motivo = _comentario(c[5])
        itens.append({'canal': canal_da(pagina), 'pagina': pagina, 'codigo': cod, 'quando': q, 'situacao': 'postado' if com == 'feito' else 'conferir', 'link': '',
                      'titulo': c[3], 'comentario': com, 'motivo': motivo})
    return sorted(itens, key=lambda x: x['quando'] or 0)


def tela():
    try:
        _ultimo.update(itens=_ler(), lido=time.time())
        return {'itens': _ultimo['itens'], 'erro': ''}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        velho = f' Mostrando a leitura das {time.strftime("%H:%M", time.localtime(_ultimo["lido"]))}.' if _ultimo['lido'] else ''
        return {'itens': _ultimo['itens'], 'erro': f'Não consegui ler a agenda do Facebook ({type(e).__name__}).{velho}'}


# ---------- ligação com a fila do painel ----------

def _igual(a, b):
    return str(Path(a)).lower() == str(Path(b)).lower()


ILEGIVEL = 'Não consegui ler a agenda do Facebook'


def item_de(canal, arquivo, em_outra=False):
    """Linha da agenda deste vídeo nesta página (ou em outra). Vale a cópia de envio e outra versão do mesmo código. Sem agenda, None."""
    if CANAIS[canal]['rede'] != 'facebook' or not AGENDA.is_file():
        return None
    nome = Path(arquivo).stem
    for x in json.loads(AGENDA.read_text(encoding='utf-8')):
        if (canal_da(x['pagina']) != canal) == em_outra and (any(x.get(k) and _igual(x[k], arquivo) for k in ('arquivo', 'envio'))
                                               or re.match(re.escape(x['codigo']) + r'(?![A-Za-z0-9])', nome, re.I)):
            return x
    return None


def ja_foi(canal, arquivo):
    """Motivo para não enviar: outra sessão já programou ou postou este vídeo. Agenda ilegível também segura o envio."""
    try:
        x = item_de(canal, arquivo)
        if not x and (y := item_de(canal, arquivo, em_outra=True)):  # a lista de vídeos e a agenda discordam: vale a agenda
            return f'Na agenda, {y["codigo"]} é da página {y["pagina"]}, em {y["quando"]}. Nada foi enviado.'
    except (OSError, ValueError, KeyError, TypeError) as e:
        return f'{ILEGIVEL} ({type(e).__name__}) para saber se este vídeo já foi programado. Nada foi enviado.'
    if x and x['status'] != 'a programar':  # "a programar" não garante: quem usa o Chrome só anota depois de agendar
        return f'{x["codigo"]} já está {x["status"]} nesta página, em {x["quando"]}, segundo a agenda. Cancele esta postagem.'
    return ''


def para_montar(canal, arquivo):
    """Legenda, comentário e horário que a agenda já tem para este vídeo."""
    x = item_de(canal, arquivo)
    if not x or x['status'] != 'a programar':
        return None
    com = Path(x['comentario']).read_text(encoding='utf-8-sig').strip() if x.get('comentario') else ''
    return {'descricao': x.get('legenda') or '', 'comentario': com, 'quando': _quando(x['quando'])}


def registrar(canal, arquivo, *comando):
    """Anota na agenda única, pelo mesmo registro.py das outras sessões. Devolve o motivo se não conseguir."""
    if not ESCREVE_COFRE and not REGISTRO_TESTE:
        return ''
    try:
        x = item_de(canal, arquivo)
        if not x:
            return ''
        if sum(k['codigo'] == x['codigo'] for k in json.loads(AGENDA.read_text(encoding='utf-8'))) > 1:
            return f'o código {x["codigo"]} aparece em mais de uma linha da agenda'
        acao, *resto = comando
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', str(REGISTRO_TESTE or AGENDA.with_name('registro.py')), acao, x['codigo'], *resto],
                           capture_output=True, text=True, encoding='utf-8', timeout=40, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return '' if r.returncode == 0 else (r.stderr.strip().splitlines() or ['sem motivo'])[-1][:200]
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
        return type(e).__name__


def anotar_envio(p, publico):
    """Programado ou no ar pela API: a agenda fica sabendo na hora. Só escreve o que ainda falta."""
    try:
        x = item_de(p['canal'], p['arquivo'])
    except (OSError, ValueError, KeyError, TypeError) as e:
        return type(e).__name__
    if not x:
        return ''
    erro = ''
    if x['status'] == 'a programar':
        hora = dt.datetime.fromtimestamp(p['quando'] or p.get('saiu') or time.time()).strftime('%d/%m/%Y %H:%M')
        erro = registrar(p['canal'], p['arquivo'], 'programado', hora, '--id', p['remoto'])
    if publico and not erro and x['status'] != 'postado' and p['url']:
        erro = registrar(p['canal'], p['arquivo'], 'postado', '--link', p['url'])
    return erro


REGISTRO_TESTE = None

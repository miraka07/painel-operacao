"""O único que posta. Tira da fila o que o dono liberou, um por canal de cada vez, e acompanha até sair."""
import contextlib
import json
import shutil
import sqlite3
import threading
import time

from . import agendafb, avisos, facebook, fila, postados, trello, youtube
from .base import CANAIS, DADOS, ESCREVE_COFRE, anotar, banco, sha256
from .rede import Falha

REDES = {'youtube': youtube, 'facebook': facebook}
_lendo = threading.Lock()


def rede(canal):
    return REDES[CANAIS[canal]['rede']]


def conectados():
    return [c for c in CANAIS if rede(c).ligado(c)]


def recuperar():
    """Se o painel caiu no meio de um envio, não repete: marca dúvida e deixa conferir."""
    with banco() as b:
        b.execute("UPDATE postagens SET estado='incerta', erro='O painel fechou no meio do envio. Olhe o canal e diga se saiu.', mexido=? WHERE estado='enviando'", (time.time(),))


_pausa = {}  # canal -> (até quando, tentativas, motivo): limite de uso ou internet fora
_faltou = {}  # resultado de envio que o banco não aceitou gravar: vai de novo antes do próximo envio
_visto = {}
ESPERA = 'O 1º comentário ainda não saiu.'


def pausas():
    agora = time.time()
    return {c: {'ate': p[0] if p[0] < agora + 30 * 86400 else None, 'motivo': p[2]} for c, p in list(_pausa.items()) if p[0] > agora}


def retomar():
    """Entrou de novo em alguma conta: tenta todos na hora."""
    _pausa.clear()


def _pausar(canal, e):
    """Diz até quando esperar. A cota do Google é do app inteiro e zera à meia-noite do Pacífico (8 h em UTC)."""
    agora, n, quais = time.time(), _pausa.get(canal, (0, 0, ''))[1] + 1, [canal]
    if e.login:
        ate = agora + 3650 * 86400
    elif e.motivo in ('quotaExceeded', 'dailyLimitExceeded'):
        ate = (int((agora - 8 * 3600) // 86400) + 1) * 86400 + 8 * 3600
        quais = [c for c in CANAIS if CANAIS[c]['rede'] == 'youtube' and youtube.app(c)[0] == youtube.app(canal)[0]]
    elif e.motivo == 'uploadLimitExceeded':
        ate = agora + 6 * 3600
    else:
        ate = agora + (300, 900, 3600)[min(n, 3) - 1]
    for c in quais:
        _pausa[c] = (ate, n, str(e))
    return 'Entre de novo em Conexões e ela sai sozinha' if e.login else f'Tento de novo {time.strftime("%d/%m às %H:%M", time.localtime(ate))}'


def _livres():
    parados = pausas()
    return [c for c in conectados() if c not in parados]


def _gravar(n, **campos):
    try:
        fila.marcar(n, **campos)
    except sqlite3.Error:  # não perde o resultado: vale mais que qualquer outra coisa aqui
        _faltou[n] = campos


def _registrar(p, publico=False, comentario=''):
    """Conta para a agenda única do Facebook. Se ela não aceitar, a postagem fica com o aviso."""
    if CANAIS[p['canal']]['rede'] != 'facebook':
        return ''
    erro = agendafb.anotar_envio(p, publico)
    if comentario and not erro:
        erro = agendafb.registrar(p['canal'], p['arquivo'], 'comentario', comentario)
    if erro:
        anotar('carteiro', f'Agenda, postagem {p["id"]}: {erro}')
    return f'Não consegui anotar na agenda do Facebook: {erro}' if erro else ''


def enviar_uma():
    for n, campos in list(_faltou.items()):
        fila.marcar(n, **campos)
        _faltou.pop(n, None)
    p = fila.pegar_para_enviar(_livres())
    if not p:
        return False
    n, original, copia = p['id'], p['arquivo'], DADOS / 'envio' / f'{p["id"]}.mp4'
    try:  # envia uma cópia conferida: se o arquivo for regravado no meio, sai o que o dono aprovou
        copia.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, copia)
        if sha256(copia) != p['sha256']:
            raise OSError('o vídeo mudou agora mesmo')
    except (OSError, RuntimeError) as e:
        _gravar(n, estado='erro', erro=f'Não consegui preparar o vídeo: {e}. Nada foi enviado.')
        copia.unlink(missing_ok=True)
        return True

    def antes_de_publicar(i):
        """Última conferência: enquanto o vídeo subia, alguém pode ter programado o mesmo pelo Chrome."""
        if motivo := agendafb.ja_foi(p['canal'], original):
            raise Falha(motivo)
        try:
            fila.marcar(n, remoto=i)
        except sqlite3.Error:
            raise Falha('Não consegui anotar o número do vídeo. Nada foi publicado.') from None
    try:
        extra = {'anotar_id': antes_de_publicar} if CANAIS[p['canal']]['rede'] == 'facebook' else {}
        r, nota = rede(p['canal']).enviar({**p, 'arquivo': str(copia)}, **extra), ''
        _pausa.pop(p['canal'], None)
    except Falha as e:
        if e.certeza and (e.passageira or e.login):  # nada saiu e não é culpa da postagem: continua liberada
            r, nota = {'estado': 'liberada', 'remoto': '', 'aviso': f'{_pausar(p["canal"], e)}. Motivo: {e}'}, f'Postagem {n} em espera: {e}'
        else:
            r, nota = {'estado': 'erro' if e.certeza else 'incerta', 'erro': str(e)}, f'Postagem {n}: {e}'
    except Exception as e:  # defeito nosso: não sabemos até onde foi
        r, nota = {'estado': 'incerta', 'erro': f'Defeito no envio ({type(e).__name__}). Olhe o canal e diga se saiu.'}, f'Postagem {n}: {type(e).__name__}'
    finally:
        copia.unlink(missing_ok=True)
    _gravar(n, **r)
    if not nota and (aviso := _registrar({**p, **r})):
        _gravar(n, aviso=f'{r["aviso"]} {aviso}'.strip())
    anotar('carteiro', nota or f'Postagem {n} enviada para {p["canal"]}: {r["url"]}')
    return True


def acompanhar():
    """Capa, publicação na hora marcada, 1º comentário e envios em dúvida que dá para esclarecer."""
    agora, livres = time.time(), set(_livres())
    for p in fila.abertas():
        duvida, n = p['estado'] == 'incerta', p['id']
        falta_capa = p['capa'] and not p['capa_em'] and not p['aviso'].startswith('A capa')
        falta_coment = p['comentario'] and not p['comentario_em']
        if p['canal'] not in livres or not (duvida or falta_capa or p['estado'] == 'agendada' and (not p['quando'] or p['quando'] < agora) or p['estado'] == 'publicada' and falta_coment):
            continue
        atrasada = (p['quando'] or p['liberado'] or p['criado']) < agora - 3600
        if atrasada and _visto.get(n, 0) > agora - 1800:
            continue  # travada há mais de uma hora: olhar a cada meia hora basta e poupa o limite de uso
        _visto[n], m = agora, rede(p['canal'])
        try:
            r = m.conferir(p)
            if _pausa.get(p['canal'], (agora,))[0] < agora:
                _pausa.pop(p['canal'], None)  # voltou a responder: a próxima espera começa curta de novo
            if duvida and not r.get('achou') and not r.get('publico'):
                continue  # continua em dúvida: quem decide é o dono
            antes = p['aviso'].split(ESPERA)[0].strip()  # o aviso de espera sai: será escrito de novo se ainda valer
            aviso = r['aviso'] or (antes if antes.startswith(('A capa', 'O 1º')) else '')
            fila.marcar(n, estado=r['estado'], aviso=aviso, erro=r.get('erro', ''))
            if r['estado'] == 'erro':
                continue
            if CANAIS[p['canal']]['rede'] == 'facebook' and not p['url']:
                p['url'] = f'https://www.facebook.com/reel/{p["remoto"]}'
                fila.marcar(n, url=p['url'])
            if duvida or r.get('publico'):
                aviso = f'{aviso} {_registrar(p, r.get("publico"))}'.strip()
                fila.marcar(n, aviso=aviso)
            if falta_capa and r['pronto']:
                try:
                    if sha256(p['capa']) != p['capa_sha']:
                        raise Falha('ela mudou depois da liberação.')
                    m.por_capa(p)
                    fila.marcar(n, capa_em=agora)
                except (Falha, OSError, RuntimeError) as e:
                    if getattr(e, 'passageira', False):
                        _pausar(p['canal'], e)
                        livres.discard(p['canal'])
                        continue  # tenta de novo depois da pausa, antes do comentário
                    aviso = f'A capa não entrou: {e}'
                    fila.marcar(n, aviso=aviso)
            if falta_coment and r.get('publico'):
                fila.marcar(n, comentario_em=agora)  # antes de enviar: na dúvida, nunca comenta duas vezes
                fim, hora = 'O 1º comentário saiu.', time.strftime('%d/%m %H:%M')
                situacao = f'feito {hora}'
                try:
                    m.comentar(p)
                except Falha as e:
                    if e.passageira and e.certeza:  # recusado por limite: com certeza não saiu
                        espera = _pausar(p['canal'], e)
                        livres.discard(p['canal'])
                        fila.marcar(n, comentario_em=None, aviso=f'{aviso} {ESPERA} {espera}.'.strip())
                        continue
                    fim, situacao = f'O 1º comentário não saiu: {e}', f'erro: {" ".join(str(e).split())[:120].replace("|", "/")}'
                extra = _registrar(p, True, situacao)
                fila.marcar(n, aviso=f'{aviso} {fim} {extra}'.strip())  # soma: não apaga o aviso da capa
            if r['estado'] == 'publicada':
                _visto.pop(n, None)
        except Falha as e:
            if e.passageira or e.login:
                _pausar(p['canal'], e)
                livres.discard(p['canal'])
            fila.marcar(n, aviso=f'Não consegui conferir: {e}')
        except Exception as e:  # uma postagem com defeito não pode parar as outras
            anotar('carteiro', f'Conferir {n}: {type(e).__name__}: {str(e)[:200]}')


def resolver(n, saiu, link=''):
    """Resposta do dono para um envio em dúvida. O link é conferido no site antes de valer."""
    if not saiu or not link.strip():
        return fila.resolver(n, saiu)
    p = next((p for p in fila.postagens() if p['id'] == n), None)
    if not p or not rede(p['canal']).ligado(p['canal']):
        raise Falha('Para conferir o link, o canal precisa estar conectado.')
    fila.resolver(n, True, *rede(p['canal']).achar(p['canal'], link))


def medir(canais=None):
    """Lê as métricas dos canais conectados e guarda cada leitura, para comparar depois."""
    ok, erros = [], []
    with _lendo:
        for c in canais or _livres():
            try:
                linhas, agora = rede(c).metricas(c), time.time()
                with banco() as b:
                    b.executemany('INSERT OR REPLACE INTO metricas VALUES(?,?,?,?)', [(c, x['id'], agora, json.dumps(x, ensure_ascii=False)) for x in linhas])
                postados.da_api(c, linhas)
                ok.append(c)
            except Exception as e:  # um canal com defeito não impede a leitura dos outros
                if isinstance(e, Falha) and (e.passageira or e.login):
                    _pausar(c, e)
                erros.append(f'{CANAIS[c]["nome"]}: {e if isinstance(e, Falha) else type(e).__name__}')
                anotar('carteiro', f'Métrica de {c}: {type(e).__name__}: {str(e)[:200]}')
    return ok, erros


def ultimas_metricas():
    with banco() as b:
        r = {}
        for l in b.execute('SELECT m.* FROM metricas m JOIN (SELECT canal, remoto, MAX(lido) u FROM metricas GROUP BY canal, remoto) x ON m.canal=x.canal AND m.remoto=x.remoto AND m.lido=x.u'):
            r.setdefault(l['canal'], []).append({**json.loads(l['dados']), 'lido': l['lido']})
    return {c: sorted(v, key=lambda x: x.get('publicado') or '', reverse=True) for c, v in r.items()}


def _laco(f, pausa):
    while True:
        try:
            if f():
                continue
        except Exception as e:  # o laço não pode morrer; o motivo fica no registro
            with contextlib.suppress(Exception):
                anotar('carteiro', f'{f.__name__}: {type(e).__name__}: {str(e)[:200]}')
        time.sleep(pausa)


def _medir_se_velho():
    with banco() as b:
        lidos = {r['canal']: r['u'] for r in b.execute('SELECT canal, MAX(lido) u FROM metricas GROUP BY canal')}
    # YouTube gasta 3 unidades por leitura; o Facebook faz uma chamada por reel, por isso lê menos vezes
    velhos = [c for c in _livres() if lidos.get(c, 0) < time.time() - (1 if CANAIS[c]['rede'] == 'youtube' else 6) * 3600]
    if velhos:
        medir(velhos)


def ligar():
    recuperar()
    postados.carregar_iniciais()
    from . import aovivo, garimpo, postar, zap  # eles usam o carteiro
    lacos = [(postar.soltar, 1)] + [(enviar_uma, 10)] * 3 + aovivo.ligar() + [  # três canais ao mesmo tempo
        (acompanhar, 90), (_medir_se_velho, 300), (trello.ler_quadros, 30), (trello.sondar, 60), (avisos.varrer, 20), (zap.passar, 15)]
    if ESCREVE_COFRE:  # teste não sai para a internet
        lacos += aovivo.ligar_publico() + [(postados.reler_antigo, 60), (garimpo.medir_um, 5)]
    for f, pausa in lacos:
        threading.Thread(target=_laco, args=(f, pausa), daemon=True).start()

"""O botão "Aprovar e programar": um clique do dono na tela aprova, monta a postagem e libera depois de 10 segundos.
Só a tela chega aqui. O que sai é exatamente o que a prévia mostrou: se algo mudou no meio, nada é feito e a tela pede outro clique.
A espera mora só na memória: se o painel fechar nesses 10 segundos, a postagem fica "esperando você" e não sai sozinha."""
import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

from . import agendafb, carteiro, fila, fontes
from .base import CANAIS, anotar, banco, sha256
from .fila import Recusa

ESPERA = 10
SEGURA = 9e11  # espera o resto da lista entrar
_vez = threading.RLock()
_soltando = {}  # postagem -> {em: hora de liberar ou None se já liberou, decisao: a que este clique criou, vale: o ok que sustenta, antes: a postagem como era (None se nasceu neste clique), mexido}


def _video(chave):
    v, arq = next((v for v in fontes.ultimos if v.get('chave') == chave), None), fontes.caminho_de(chave)
    if not v or not arq:
        raise Recusa('Este vídeo saiu da lista. Atualize a tela.')
    return v, Path(arq)


def _da_fila(b, canal, arq):
    return b.execute(f"SELECT * FROM postagens WHERE canal=? AND arquivo=? AND estado IN ('erro',{','.join('?' * len(fila.VIVOS))}) ORDER BY estado='erro', id DESC LIMIT 1",
                     (canal, str(arq), *fila.VIVOS)).fetchone()


def _de_pe(n, p):
    """A espera desta postagem, se ninguém mexeu nela depois do clique."""
    e = _soltando.get(n)
    return e if e and p['estado'] == ('liberada' if e['em'] is None else 'aguardando') and p['mexido'] == e['mexido'] else None


def _mais_nova(v):
    """O vídeo é uma versão antiga e já existe outra valendo no lugar."""
    x = v['etapa'] == 'decidido' and next((x for x in fontes.ultimos if x.get('chave') and x['etapa'] != 'decidido' and x['canal'] == v['canal'] and x['nome'] == v['nome']), None)
    if not x:
        return False
    arq = str(fontes.caminho_de(x['chave']))
    return (fila.decisoes_vivas([arq]).get(arq) or {}).get('acao') not in ('ajuste', 'reprovado')  # a nova foi recusada: a antiga volta a valer


def previa(chave, tomados=()):
    """O que vai sair se o dono clicar agora: texto, capa, comentário e horário. `falta` diz o que completar; `motivo`, por que não pode."""
    v, arq = _video(chave)
    c, yt, selo = CANAIS[v['canal']], CANAIS[v['canal']]['rede'] == 'youtube', fontes.selo(arq.stat())
    with banco() as b:
        p = _da_fila(b, v['canal'], arq)
        outra = None if p else fila._outra_versao(b, v['canal'], arq, fila.VIVOS)
    foi = agendafb.ja_foi(v['canal'], arq)  # também avisa quando a agenda não abre
    r = {'chave': chave, 'selo': selo, 'canal': v['canal'], 'id': p['id'] if p else None, 'estado': p['estado'] if p else '', 'falta': [], 'motivo': '', 'ligado': carteiro.rede(v['canal']).ligado(v['canal'])}
    if p:
        r.update({k: p[k] for k in ('titulo', 'descricao', 'comentario')}, ia=bool(p['ia']), capa=f'/capa/{p["id"]}?s={p["capa_sha"][:12]}', _capa=p['capa_sha'])
    else:
        d, falta = fila.campos(v) if not foi else ({'titulo': v.get('titulo') or '', 'descricao': '', 'comentario': '', 'capa': ''}, [])
        r.update(titulo=d.get('titulo', ''), descricao=d['descricao'], comentario=d['comentario'], ia=True, falta=falta, _dados=d, capa='', _capa='')
        q = fila.QUADRO.fullmatch(d['capa'])
        if q:
            r.update(capa=f'/previa_capa/{chave}?t={q[1]}&s={selo}', _capa=d['capa'])
        elif d['capa']:
            try:
                st = Path(d['capa']).stat()
                r.update(capa=f'/previa_capa/{chave}?s={fontes.selo(st)}', _capa=f'{d["capa"]}|{fontes.selo(st)}')
            except OSError:
                r['falta'] = falta + ['thumb']
    if p and p['estado'] not in ('aguardando', 'erro'):
        r['motivo'] = 'Este vídeo já está na fila ou no canal.'
    elif v['etapa'] in ('agendado', 'postado'):
        r['motivo'] = f'Já está {v["etapa"]}, segundo as notas da operação.'
    elif outra:
        r['motivo'] = f'Outra versão desta história já está neste canal ({Path(outra["arquivo"]).name}).'
    else:
        r['motivo'] = foi or ('Esta é uma versão antiga. Abra a versão atual para programar.' if _mais_nova(v) else '')
    if not r['motivo'] and not yt and not r['ia']:
        r['falta'] = r['falta'] + ['marcação de IA']
    r['quando'] = None
    if not r['motivo']:
        try:
            meu = p['quando'] if p else None
            if meu and p['estado'] == 'erro':  # quem deu erro perdeu a vaga: outra postagem pode ter pegado
                try:
                    fila._confere_vago(v['canal'], meu, arq)
                except fila.Tomado:
                    meu = None
            r['quando'] = meu if meu and meu > time.time() + 960 and meu not in tomados else fila.proximo_horario(v['canal'], arquivo=arq, tomados=tomados)
        except Recusa as e:
            r['motivo'] = str(e)
        r['falta'] = r['falta'] + ([] if r['quando'] or r['motivo'] else ['horário'])
    r['afiliado'] = c.get('dinheiro') == 'Shopee'
    r['marca'] = hashlib.sha1(json.dumps([r[k] for k in ('canal', 'selo', 'id', 'titulo', 'descricao', 'comentario', 'ia', '_capa')], ensure_ascii=False).encode()).hexdigest()[:16]
    return r


def tela(r):
    return {k: x for k, x in r.items() if not k.startswith('_')}


def capa_da_previa(chave, t=None):
    """Imagem que a prévia mostra: a thumb do vídeo ou o quadro que vira capa."""
    v, arq = _video(chave)
    if t is not None:
        s = float(t)
        if not 0 <= s <= 90:
            raise Recusa('Segundo fora do vídeo.')
        return fila._quadro(arq, s)
    d, _ = fila.campos(v)
    p = Path(d['capa'])
    return p if p.suffix.lower() in ('.jpg', '.jpeg', '.png') and p.is_file() else None


def previas(chaves):
    """As prévias de vários vídeos de uma vez: cada um já conta o horário que os de cima vão ocupar."""
    tomados, certas, erros = {}, [], []
    for k in dict.fromkeys(chaves):
        try:
            r = previa(k, tomados.get(_video(k)[0]['canal'], ()))
        except Recusa as e:
            erros.append({'chave': k, 'erro': str(e)})
            continue
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):  # um arquivo ruim não derruba a lista
            erros.append({'chave': k, 'erro': 'Não consegui ler os dados deste vídeo agora. Tente de novo.'})
            continue
        if r['quando']:
            tomados.setdefault(r['canal'], []).append(r['quando'])
        certas.append(tela(r))
    return {'certas': certas, 'erros': erros}


def postar(chave, selo, marca, quando, lote=False):
    """`marca` e `quando` são o que a tela mostrou. Devolve {id, libera_em}, ou {mudou: prévia nova} sem ter feito nada."""
    if quando is not None and (type(quando) not in (int, float) or not 0 < quando < 1e11):
        raise Recusa('Horário inválido.')
    v, arq = _video(chave)
    canal = v['canal']
    if selo != fontes.selo(arq.stat()):
        raise Recusa('O vídeo mudou desde que a tela abriu. Atualize e assista de novo.')
    if not carteiro.rede(canal).ligado(canal):
        raise Recusa(f'{CANAIS[canal]["nome"]} ainda não está ligado. Ligue o canal em Conexões.')
    sha256(arq)  # lê o vídeo inteiro antes de entrar na vez
    with _vez:
        r = previa(chave)
        with banco() as b:
            meu = fila._linha(b, r['id']) if r['id'] else None
            ok = fila._decisao(b, str(arq))
        if meu and _de_pe(r['id'], meu):
            raise Recusa('Este vídeo já vai sair. Um clique basta.')
        if lote and (not ok or ok['acao'] != 'aprovado'):
            raise Recusa('Este vídeo não está mais aprovado. Assista e decida de novo.')
        if r['motivo']:
            raise Recusa(r['motivo'])
        if r['marca'] != marca:
            return {'mudou': tela(r)}
        falta = [f for f in r['falta'] if f != 'horário' or quando is not None]
        if falta:
            raise Recusa('Falta ' + ' e '.join(falta) + '. Abra "Mudar" e complete.')
        n, nova, decisao = r['id'], r['id'] is None, None
        try:
            if nova:
                n = fila.criar(canal, arq, origem='dono', quando=quando, vago=quando is not None, ia=True, **{k: x for k, x in r['_dados'].items()})
            elif meu['quando'] != quando or meu['estado'] == 'erro':
                fila.editar(n, quando=quando, vago=quando is not None)
        except fila.Tomado:
            return {'mudou': tela(previa(chave))}
        try:
            if not ok or ok['acao'] != 'aprovado':
                decisao = fila.decidir(chave, 'aprovado', selo)
            with banco() as b:
                mexido, vale = fila._linha(b, n)['mexido'], fila._decisao(b, str(arq))['id']
        except BaseException:
            fila.cancelar(n) if nova else fila.segurar(n, meu)
            raise
        em = SEGURA if lote else time.time() + ESPERA
        _soltando[n] = {'em': em, 'decisao': decisao, 'vale': vale, 'antes': None if nova else dict(meu), 'mexido': mexido}
    anotar('dono', f'Postagem {n}: aprovada na tela, sai da espera em {ESPERA} s')
    return {'id': n, 'libera_em': em, 'decisao': decisao}


def postar_lote(itens):
    """A lista que o dono conferiu, num ok só. Ninguém sai antes do último entrar: os 10 segundos contam juntos."""
    foram, erros = [], []
    try:
        for i in itens:
            try:
                x = postar(i['chave'], i['selo'], i['marca'], i['quando'], lote=True)
                if 'mudou' in x:
                    raise Recusa('Mudou depois que a lista abriu. Confira e programe de novo.')
                foram.append(x['id'])
            except Recusa as e:
                erros.append({'chave': i['chave'], 'erro': str(e)})
            except (OSError, RuntimeError, sqlite3.OperationalError):
                erros.append({'chave': i['chave'], 'erro': 'Não consegui ler este vídeo agora. Tente de novo.'})
    except BaseException:  # pedido quebrado no meio: nada fica armado
        for n in foram:
            cancelar(n)
        raise
    with _vez:
        em = time.time() + ESPERA
        for n in foram:
            if n in _soltando:
                _soltando[n]['em'] = em
    return {'ids': foram, 'erros': erros, 'libera_em': em}


def cancelar(n):
    """O Desfazer: a postagem volta ao que era e a aprovação deste clique também."""
    with _vez:
        e = _soltando.get(n)
        if not e:
            raise Recusa('Não dá mais para desfazer aqui. Veja a postagem na tela Publicar.')
        fila.segurar(n, e['antes']) if e['antes'] else fila.cancelar(n)  # recusam sozinhos se o envio já começou
        _soltando.pop(n)
        if e['decisao']:
            try:
                fila.desfazer(e['decisao'])
            except Recusa:  # o dono já tinha mudado a decisão
                pass


def soltar():
    """Passa a cada segundo: libera o que já esperou, com todas as travas de sempre."""
    for n, e in list(_soltando.items()):
        if e['em'] is None:
            with _vez:
                if time.time() > e['solto'] + 600:
                    _soltando.pop(n, None)
            continue
        if time.time() < e['em']:
            continue
        with _vez:
            if _soltando.get(n) is not e:
                continue
            try:
                with banco() as b:
                    p = fila._linha(b, n)
                    ok = fila._decisao(b, p['arquivo'])
                if not _de_pe(n, p):  # mexeram nela pela tela: vale o que fizeram depois
                    _soltando.pop(n)
                    continue
                if not ok or ok['id'] != e['vale']:  # reprovar derruba a espera, mesmo que aprove de novo em seguida
                    raise Recusa('A sua decisão mudou antes de sair. Clique em programar de novo.')
                if time.time() > e['em'] + 120:
                    raise Recusa('O computador ficou parado bem na hora de liberar. Clique de novo para sair.')
                if not carteiro.rede(p['canal']).ligado(p['canal']):
                    raise Recusa('O canal desligou antes de liberar. Ligue de novo e clique outra vez.')
                fila.liberar(n)
                with banco() as b:
                    e.update(em=None, solto=time.time(), mexido=fila._linha(b, n)['mexido'])
            except Recusa as x:
                _soltando.pop(n, None)
                fila.marcar(n, erro=str(x))
            except sqlite3.OperationalError:  # banco ocupado: tenta no próximo segundo
                pass


def juntar(postagens):
    """A tela mostra a contagem dos que ainda dá para desfazer."""
    for p in postagens:
        if e := _de_pe(p['id'], p):
            p.update(libera_em=time.time() + ESPERA if e['em'] == SEGURA else e['em'], desfaz=True)
    return postagens

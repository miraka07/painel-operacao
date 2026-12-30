"""Comando do painel. Os agentes usam isto no lugar do Chrome para postar e medir.

  python painel.py abrir                              liga o painel e abre a janela do programa
  python painel.py postar --canal brunoff --video X.mp4 --capa X.jpg --titulo "..." --descricao "..." [--comentario "..."]
                          [--quando "2026-12-27 19:00" | --proximo] [--tags a,b] [--sem-ia] [--sessao "nome do chat"]
                          Página do Facebook aceita --capa quadro:3.5 (quadro aos 3,5 s do vídeo) e exige --descricao (a legenda)
  python painel.py fila [--canal brunoff]             postagens e em que pé estão
  python painel.py decisoes [--canal elpatron]        o que o dono aprovou, reprovou ou pediu para ajustar, com os motivos
  python painel.py cancelar 12                        tira da fila uma postagem que o dono ainda não liberou
  python painel.py metricas --canal brunoff [--agora] última leitura (ou lê na hora com --agora)
  python painel.py retencao --canal brunoff --video ID   curva de retenção do Short
  python painel.py garimpo [--etiqueta gancho] [--favoritos]   vídeos de referência guardados no Garimpo, com a nota do dono
  python painel.py garimpo-salvar --url LINK [--nota "..."] [--etiquetas a,b]   guarda um vídeo de referência; nota nova entra embaixo da antiga
  python painel.py conexoes                           quais canais já estão na API
  python painel.py avisos                             o sino: vídeo novo no ar, marca de views e erro (só lê, não marca como visto)

"postar" só coloca na fila. Aprovar e liberar é só do dono, na tela. Resposta sempre em JSON.
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

if sys.stdout:  # sem janela pode não haver saída
    sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from painel import avisos, carteiro, fila, fontes, garimpo, janela, servidor, youtube  # noqa: E402
from painel.base import CANAIS, DADOS, anotar  # noqa: E402
from painel.rede import Falha  # noqa: E402

URL = f'http://127.0.0.1:{servidor.PORTA}'


def vivo():
    try:
        with urllib.request.urlopen(URL + '/api/vivo', timeout=2) as r:
            return json.load(r).get('painel') == 'operacao'
    except (OSError, ValueError):
        return False


def abrir(navegador=True):
    if not vivo():
        exe = Path(sys.executable).with_name('python.exe')
        DADOS.mkdir(parents=True, exist_ok=True)
        with open(DADOS / 'painel.log', 'w', encoding='utf-8') as log:  # se não ligar, o motivo fica aqui
            subprocess.Popen([str(exe if exe.exists() else sys.executable), '-X', 'utf8', str(Path(__file__).resolve()), 'servir'],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, close_fds=True,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
        for _ in range(40):
            if vivo():
                break
            time.sleep(.25)
        else:
            raise fila.Recusa(f'O painel não ligou. Pode haver outro programa na porta {servidor.PORTA}. O motivo está em {DADOS / "painel.log"}.')
    if navegador and not janela.abrir(URL):
        webbrowser.open(URL)
    return {'painel': URL}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = a.add_subparsers(dest='cmd', required=True)
    s.add_parser('abrir').add_argument('--sem-navegador', action='store_true')
    s.add_parser('servir')
    s.add_parser('conexoes')
    s.add_parser('avisos')
    p = s.add_parser('postar')
    for o in ('canal', 'video', 'capa'):
        p.add_argument('--' + o, required=True)
    for o in ('titulo', 'descricao', 'comentario', 'tags', 'sessao'):
        p.add_argument('--' + o, default='')
    p.add_argument('--quando')
    p.add_argument('--proximo', action='store_true')
    p.add_argument('--sem-ia', action='store_true')
    for n in ('fila', 'decisoes'):
        s.add_parser(n).add_argument('--canal', choices=CANAIS)
    p = s.add_parser('cancelar')
    p.add_argument('id', type=int)
    p = s.add_parser('metricas')
    p.add_argument('--canal', choices=CANAIS, required=True)
    p.add_argument('--agora', action='store_true')
    p = s.add_parser('retencao')
    p.add_argument('--canal', choices=CANAIS, required=True)
    p.add_argument('--video', required=True)
    p = s.add_parser('garimpo')
    p.add_argument('--etiqueta', default='')
    p.add_argument('--favoritos', action='store_true')
    p = s.add_parser('garimpo-salvar')
    p.add_argument('--url', required=True)
    p.add_argument('--nota', default='')
    p.add_argument('--etiquetas', default='')
    x = a.parse_args()
    hora = lambda t: dt.datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M') if t else None

    if x.cmd == 'servir':
        return servidor.servir()
    if x.cmd == 'abrir':
        return abrir(not x.sem_navegador)
    if x.cmd == 'conexoes':
        return {i: carteiro.rede(i).ligado(i) for i in CANAIS}
    if x.cmd == 'avisos':
        return [{**{k: a[k] for k in ('id', 'tipo', 'canal', 'texto', 'link', 'views')}, 'em': hora(a['em']), 'visto': bool(a['visto'])} for a in avisos.lista()]
    if x.cmd in ('garimpo', 'garimpo-salvar'):
        ficha = lambda i: {**i, **{k: hora(i[k]) for k in ('criado', 'mexido', 'publicado', 'medido')}, 'views': 'não medido' if i['views'] is None else i['views']}
        if x.cmd == 'garimpo':
            return [ficha(i) for i in garimpo.lista(x.etiqueta, x.favoritos)]
        return ficha(garimpo.somar(x.url, x.nota, x.etiquetas.split(',')))
    if x.cmd == 'postar':
        if x.canal not in CANAIS:
            raise fila.Recusa(f'Canal desconhecido. Use um destes: {", ".join(CANAIS)}.')
        fontes.tudo()  # para saber o que já está agendado
        q = dt.datetime.strptime(x.quando, '%Y-%m-%d %H:%M').timestamp() if x.quando else None
        n = fila.criar(x.canal, x.video, x.titulo, x.descricao, x.capa, x.comentario, [t.strip() for t in x.tags.split(',') if t.strip()], not x.sem_ia, q, 'agente', x.sessao, x.proximo and not q)
        q = next(p['quando'] for p in fila.postagens(100000) if p['id'] == n)
        return {'postagem': n, 'estado': 'aguardando', 'quando': hora(q) or 'assim que o dono liberar', 'falta': 'o dono aprovar o vídeo e liberar a postagem no painel',
                'canal_conectado': carteiro.rede(x.canal).ligado(x.canal)}
    if x.cmd == 'fila':
        return [{**{k: p[k] for k in ('id', 'canal', 'titulo', 'arquivo', 'estado', 'url', 'erro', 'aviso', 'sessao')}, 'codigo': fila.codigo(p['canal'], p['arquivo']), 'quando': hora(p['quando'])}
                for p in fila.postagens() if not x.canal or p['canal'] == x.canal]
    if x.cmd == 'decisoes':
        d = [d for d in fila.historico() if not x.canal or d['canal'] == x.canal]
        vivas = fila.decisoes_vivas({i['arquivo'] for i in d})
        posts = {}
        for p in fila.postagens(100000):
            posts.setdefault((p['canal'], p['sha256']), p['estado'])
        return [{**{k: i[k] for k in ('canal', 'nome', 'arquivo', 'sha256', 'acao', 'motivos', 'notas', 'analise')}, 'em': hora(i['em']),
                 'ainda_vale': (vivas.get(i['arquivo']) or {}).get('id') == i['id'],
                 'postagem': posts.get((i['canal'], i['sha256']), 'fora da fila')} for i in d]
    if x.cmd == 'cancelar':
        if next((p['estado'] for p in fila.postagens(100000) if p['id'] == x.id), 'aguardando') != 'aguardando':
            raise fila.Recusa('Essa postagem já passou pelo dono. Só ele cancela, no painel.')
        fila.cancelar(x.id, 'agente')
        return {'cancelada': x.id}
    if x.cmd == 'metricas':
        if x.agora:
            if not carteiro.rede(x.canal).ligado(x.canal):
                raise fila.Recusa('Este canal ainda não está conectado à API.')
            _, erros = carteiro.medir([x.canal])
            if erros:
                raise fila.Recusa(erros[0])
        return carteiro.ultimas_metricas().get(x.canal, [])
    if x.cmd == 'retencao':
        if CANAIS[x.canal]['rede'] != 'youtube':
            raise fila.Recusa('Curva de retenção por aqui só do YouTube.')
        return youtube.retencao(x.canal, x.video)


if __name__ == '__main__':
    try:
        r = main()
        if r is not None:
            print(json.dumps(r, ensure_ascii=False, indent=1))
    except (fila.Recusa, Falha, ValueError) as e:
        print(json.dumps({'erro': str(e)}, ensure_ascii=False))
        if not sys.stdout:  # aberto pelo ícone: sem isto, o erro não apareceria em lugar nenhum
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(e), 'Painel da operação', 0x10)
        sys.exit(1)
    except Exception as e:
        anotar('painel.py', f'{type(e).__name__}: {str(e)[:300]}')
        raise

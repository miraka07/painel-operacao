"""Abre o painel como programa: janela própria do Edge, com perfil separado, fora dos Chromes da operação.

E uma janela por conta: cada uma com a sua pasta, então os logins não se misturam e ficam guardados. É um navegador comum:
nada nele esconde ou finge ser outro computador."""
import ctypes
import os
import re
import subprocess
from ctypes import wintypes
from pathlib import Path

NAVEGADORES = [Path(os.environ.get(v, '')) / 'Microsoft/Edge/Application/msedge.exe' for v in ('ProgramFiles(x86)', 'ProgramFiles')]
PERFIL = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'PainelDaOperacao' / 'app'
PROGRAMA = Path(__file__).resolve().parent.parent / 'programa' / 'Painel.exe'  # o painel como programa do Windows; o código está ao lado, em Painel.cs
TITULO = re.compile(r'(\(\d+\) )?Painel da operação')


def trazer(classe='Chrome_WidgetWin'):
    """Se a janela já está aberta, põe na frente em vez de abrir outra."""
    u, achada = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def ver(j, _):
        t, c = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(80)
        u.GetWindowTextW(j, t, 300)
        u.GetClassNameW(j, c, 80)
        if u.IsWindowVisible(j) and c.value.startswith(classe) and TITULO.fullmatch(t.value):
            achada.append(j)
        return not achada

    u.EnumWindows(ver, 0)
    if not achada:
        return False
    if u.IsIconic(achada[0]):
        u.ShowWindow(achada[0], 9)
    u.SetForegroundWindow(achada[0])
    return True


SEM_CONTA = ['--no-first-run', '--no-default-browser-check', '--disable-sync', '--allow-browser-signin=false']  # sem isto o Edge entra na conta do Windows e sincroniza


def _pasta(conta):
    return PERFIL.parent / 'contas' / conta


def usada(conta):
    """A janela desta conta já foi aberta alguma vez neste computador."""
    return (_pasta(conta) / 'Default').is_dir()


def abrir_conta(conta, url):
    """Janela só desta conta. Já aberta, o endereço entra nela como aba nova."""
    exe = next((n for n in NAVEGADORES if n.is_file()), None)
    if not exe:
        return False
    _pasta(conta).mkdir(parents=True, exist_ok=True)
    subprocess.Popen([str(exe), f'--user-data-dir={_pasta(conta)}', *SEM_CONTA, url], close_fds=True)
    return True


def abrir(url):
    """No programa do painel; sem ele, numa janela do Edge. Devolve False se não há nenhum dos dois (aí abre no navegador comum)."""
    if all((PROGRAMA.parent / n).is_file() for n in (PROGRAMA.name, 'Microsoft.Web.WebView2.Core.dll', 'WebView2Loader.dll')):
        if not trazer('WindowsForms'):
            PERFIL.parent.mkdir(parents=True, exist_ok=True)
            try:
                if subprocess.Popen([str(PROGRAMA), f'{url}/?app', str(PERFIL.parent)], close_fds=True).wait(4) == 0:
                    return True
            except subprocess.TimeoutExpired:  # continua aberto: é o normal
                return True
            except OSError:  # bloqueado por antivírus, por exemplo: segue pelo Edge
                pass
        else:
            return True
    exe = next((n for n in NAVEGADORES if n.is_file()), None)
    if not exe:
        return False
    if not trazer():
        PERFIL.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([str(exe), f'--app={url}/?app', f'--user-data-dir={PERFIL}', *SEM_CONTA, '--start-maximized'], close_fds=True)
    return True

"""As chamadas do Windows que o garimpo usa para encaixar uma janela. Só funções pequenas: os testes trocam o módulo inteiro por um dublê.

A janela é reconhecida pelo processo e pela pasta de dados dele, nunca pelo título. Tudo em pixels físicos."""
import ctypes
import os
import sys
from ctypes import wintypes

from .janela import TITULO

WINDOWS = sys.platform == 'win32'
SEM_ATIVAR, SEM_MEXER, ASSINCRONO = 0x10, 0x1 | 0x2, 0x4000  # ASSINCRONO: Edge travado não trava o painel
ACIMA_DE_TUDO, COMUM = -1, -2
CANTO = 24  # curva dos cantos, a mesma da área na tela

if WINDOWS:
    _u, _k, _s = ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32'), ctypes.WinDLL('shell32')
    _nt, _dwm, _g = ctypes.WinDLL('ntdll'), ctypes.WinDLL('dwmapi'), ctypes.WinDLL('gdi32')
    _VER = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _H = wintypes.HWND
    for _f, _a in ((_u.IsWindowVisible, [_H]), (_u.IsIconic, [_H]), (_u.IsZoomed, [_H]), (_u.GetWindowLongW, [_H, ctypes.c_int]), (_u.ShowWindowAsync, [_H, ctypes.c_int]),
                   (_u.GetWindowRect, [_H, ctypes.POINTER(wintypes.RECT)]), (_u.GetClassNameW, [_H, wintypes.LPWSTR, ctypes.c_int]),
                   (_u.GetWindowTextW, [_H, wintypes.LPWSTR, ctypes.c_int]), (_u.PostMessageW, [_H, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
                   (_u.SetWindowPos, [_H, _H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]), (_u.EnumWindows, [_VER, wintypes.LPARAM]), (_u.EnumChildWindows, [_H, _VER, wintypes.LPARAM]),
                   (_u.SetWindowRgn, [_H, wintypes.HANDLE, wintypes.BOOL]), (_u.GetWindowRgnBox, [_H, ctypes.POINTER(wintypes.RECT)]), (_g.DeleteObject, [wintypes.HANDLE]),
                   (_u.GetWindowThreadProcessId, [_H, ctypes.POINTER(wintypes.DWORD)]), (_k.CloseHandle, [wintypes.HANDLE]),
                   (_dwm.DwmGetWindowAttribute, [_H, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]),
                   (_nt.NtQueryInformationProcess, [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)])):
        _f.argtypes = _a
    _u.GetWindow.argtypes, _u.GetWindow.restype = [_H, wintypes.UINT], _H
    _u.GetForegroundWindow.restype = _g.CreateRoundRectRgn.restype = _H
    _k.OpenProcess.argtypes, _k.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    _k.LocalFree.argtypes = [ctypes.c_void_p]
    _s.CommandLineToArgvW.argtypes, _s.CommandLineToArgvW.restype = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)], ctypes.POINTER(wintypes.LPWSTR)


def _fisico():
    """Nesta thread, as medidas são pixels de verdade, mesmo com a tela em 125% ou 150%."""
    try:
        _u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:  # Windows antigo
        pass


def _dono(j):
    p = wintypes.DWORD()
    _u.GetWindowThreadProcessId(j, ctypes.byref(p))
    return p.value


def _argumentos(pid):
    """A linha de comando de um processo, já separada. Lista vazia se o Windows não deixar ler."""
    h = _k.OpenProcess(0x1000, False, pid)  # só consulta limitada
    if not h:
        return []
    try:
        b, n = ctypes.create_string_buffer(1 << 17), wintypes.ULONG()
        if _nt.NtQueryInformationProcess(h, 60, b, len(b), ctypes.byref(n)):
            return []
        t = ctypes.wstring_at(ctypes.c_void_p.from_buffer(b, ctypes.sizeof(ctypes.c_void_p)).value, ctypes.c_ushort.from_buffer(b).value // 2)
    finally:
        _k.CloseHandle(h)
    q = ctypes.c_int()
    v = _s.CommandLineToArgvW(t, ctypes.byref(q)) if t else None
    if not v:
        return []
    try:
        return [v[i] for i in range(q.value)]
    finally:
        _k.LocalFree(v)


def _iguais(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def janelas(pasta):
    """As janelas principais do Edge que usa esta pasta de dados."""
    achadas, donos = [], {}

    @_VER
    def ver(j, _):
        c = ctypes.create_unicode_buffer(80)
        _u.GetClassNameW(j, c, 80)
        if c.value == 'Chrome_WidgetWin_1' and not _u.GetWindow(j, 4):  # 4 = dona: menus e balões têm uma
            p = _dono(j)
            if p not in donos:
                donos[p] = any(a.startswith('--user-data-dir=') and _iguais(a[16:], pasta) for a in _argumentos(p))
            if donos[p]:
                achadas.append(j)
        return True

    _u.EnumWindows(ver, 0)
    return achadas


def _ret(j):
    r = wintypes.RECT()
    _u.GetWindowRect(j, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _pagina(j):
    """(esquerda, topo, direita, base) só da página do site, sem a barra e as bordas do Edge. Nada se ela ainda não existe."""
    achadas = []

    @_VER
    def ver(f, _):
        c = ctypes.create_unicode_buffer(80)
        _u.GetClassNameW(f, c, 80)
        if c.value == 'Chrome_RenderWidgetHostHWND':
            achadas.append(_ret(f))
        return True

    _u.EnumChildWindows(j, ver, 0)
    maior = max(achadas, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), default=None)
    return maior if maior and maior[2] - maior[0] > 99 and maior[3] - maior[1] > 99 else None


def moldura(j):
    """(x, y, largura, altura) do que a pessoa vê: a página, sem nada do Edge em volta."""
    _fisico()
    r = wintypes.RECT()
    p = _pagina(j)
    if not p:
        if _dwm.DwmGetWindowAttribute(j, 9, ctypes.byref(r), ctypes.sizeof(r)):
            _u.GetWindowRect(j, ctypes.byref(r))
        p = r.left, r.top, r.right, r.bottom
    return p[0], p[1], p[2] - p[0], p[3] - p[1]


def _bordas(j):
    """Quanto do Edge sobra em volta da página, de cada lado."""
    r, (x, y, l, a) = _ret(j), moldura(j)
    b = x - r[0], y - r[1], r[2] - x - l, r[3] - y - a
    return b if all(0 <= n <= 200 for n in b) else (0, 0, 0, 0)


def recortada(j):
    """O Windows está mostrando só a página?"""
    _fisico()
    if not _pagina(j):
        return True  # ainda abrindo: não há o que recortar
    e, c, _, _ = _bordas(j)
    _, _, l, a = moldura(j)
    r = wintypes.RECT()
    return bool(_u.GetWindowRgnBox(j, ctypes.byref(r))) and all(abs(m - n) <= 2 for m, n in zip((r.left, r.top, r.right, r.bottom), (e, c, e + l, c + a)))


def _recorte(j, e, c, largura, altura):
    g = _g.CreateRoundRectRgn(e, c, e + largura + 1, c + altura + 1, CANTO, CANTO)
    if g and not _u.SetWindowRgn(j, g, True):  # aceito, o recorte passa a ser do Windows
        _g.DeleteObject(g)


def inteira(j):
    """Devolve a barra do Edge, para a pessoa poder mexer na janela fora do painel."""
    _u.SetWindowRgn(j, None, True)


def navegar(j, o_que):
    """Voltar, avançar ou recarregar, como as teclas do teclado multimídia."""
    _u.PostMessageW(j, 0x319, 0, {'voltar': 1, 'avancar': 2, 'recarregar': 3}[o_que] << 16)


def aparece(j):
    return bool(_u.IsWindowVisible(j)) and not _u.IsIconic(j)


def cheia(j):
    return bool(_u.IsZoomed(j))


def colocar(j, x, y, largura, altura):
    _fisico()
    e, c, d, b = _bordas(j)
    _u.SetWindowPos(j, None, x - e, y - c, largura + e + d, altura + c + b, SEM_ATIVAR | ASSINCRONO | 0x4)  # 0x4: não mexe na ordem
    if _pagina(j):
        _recorte(j, e, c, largura, altura)


def mostrar(j):
    _u.ShowWindowAsync(j, 4)  # aparece sem roubar o teclado


def esconder(j):
    _por(j, COMUM)
    _u.ShowWindowAsync(j, 0)


def minimizar(j):
    _por(j, COMUM)
    inteira(j)
    _u.ShowWindowAsync(j, 7)


def fechar(j):
    _u.PostMessageW(j, 0x10, 0, 0)


def ordem(j, depois):
    """Põe a janela logo abaixo de `depois` (outra janela), ou acima de tudo com ACIMA_DE_TUDO."""
    if depois != ACIMA_DE_TUDO:
        _por(j, COMUM)  # só ir para baixo de outra não tira a marca de "acima de tudo"
        if acima_de_tudo(depois):  # a barra de tarefas, por exemplo: abaixo dela a marca voltaria
            return
    _por(j, depois)


def acima_de_tudo(j):
    return bool(_u.GetWindowLongW(j, -20) & 0x8)


def _por(j, depois):
    _u.SetWindowPos(j, depois, 0, 0, 0, 0, SEM_ATIVAR | SEM_MEXER | ASSINCRONO)


def na_frente():
    """(janela em uso agora, ela é o painel?)."""
    j = _u.GetForegroundWindow()
    if not j:
        return None, False
    t, c = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(80)
    _u.GetWindowTextW(j, t, 300)
    _u.GetClassNameW(j, c, 80)
    return j, c.value.startswith('Chrome_WidgetWin') and bool(TITULO.match(t.value))

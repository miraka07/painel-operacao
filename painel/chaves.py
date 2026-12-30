"""Chaves nas variáveis de ambiente do usuário do Windows (regra da casa). Nunca em arquivo, nota ou log.

Lidas direto do registro: valem na hora e não ficam no ambiente dos programas que já estão abertos."""
import os

TESTE = 'PAINEL_DADOS' in os.environ
_memoria = {}  # em teste, nada toca o Windows


def ler(nome):
    if TESTE:
        return _memoria.get(nome, '')
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k:
            return winreg.QueryValueEx(k, nome)[0]
    except OSError:
        return ''


def guardar(nome, valor):
    if not nome.startswith('PAINEL_'):
        raise ValueError('O painel só grava chaves que começam com PAINEL_.')
    if TESTE:
        _memoria[nome] = valor
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment', 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, nome, 0, winreg.REG_SZ, valor)

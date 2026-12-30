"""HTTP simples, com erros que uma pessoa entende e sem vazar chave em mensagem."""
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request


class Falha(Exception):
    """certeza=True: temos certeza de que NADA foi publicado e dá para tentar de novo.
    passageira=True: internet fora, limite de uso ou site com defeito. Só quem fala com o site diz isso; recusa nossa nunca é passageira."""

    def __init__(self, texto, codigo=0, certeza=True, dados=None, passageira=False):
        super().__init__(limpar(texto))
        self.codigo, self.certeza, self.dados, self.passageira = codigo, certeza, dados or {}, passageira

    def com(self, certeza):
        """A mesma falha, dizendo se algo pode ter sido publicado."""
        return Falha(str(self), self.codigo, certeza, self.dados, self.passageira)

    @property
    def motivo(self):
        return _motivo(self.dados)

    @property
    def login(self):
        """A autorização caiu: só resolve entrando de novo."""
        e = self.dados.get('error')
        return e == 'invalid_grant' or isinstance(e, dict) and e.get('code') == 190


LIMITES = {4, 17, 32, 613, 80001, 'quotaExceeded', 'dailyLimitExceeded', 'rateLimitExceeded', 'userRateLimitExceeded', 'uploadLimitExceeded'}


def _motivo(j):
    """Número do erro na Meta ou nome do erro no Google."""
    e = j.get('error') if isinstance(j, dict) else None
    if not isinstance(e, dict):
        return ''
    return (e.get('errors') or [{}])[0].get('reason') or e.get('code', '')


def limpar(t):
    return re.sub(r'((?:access_token|client_secret|refresh_token|fb_exchange_token|input_token|oauth_consumer_key|oauth_token|token|code|key)=)"?[^&\s",]+"?|(OAuth |Bearer )(?!oauth_)\S+', r'\1\2***', str(t))[:600]


class _SemDesvio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None  # 308 do envio em partes não é desvio


_abrir = urllib.request.build_opener(_SemDesvio).open


def pedir(metodo, url, params=None, form=None, corpo=None, dados=None, headers=None, tempo=60, aceita=()):
    """Devolve (status, headers, json). `dados` pode ser arquivo aberto, enviado sem carregar na memória."""
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    headers = dict(headers or {})
    if form is not None:
        dados = urllib.parse.urlencode(form).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    elif corpo is not None:
        dados = json.dumps(corpo, ensure_ascii=False).encode()
        headers['Content-Type'] = 'application/json; charset=UTF-8'
    try:
        with _abrir(urllib.request.Request(url, data=dados, headers=headers, method=metodo), timeout=tempo) as r:
            return r.status, r.headers, _json(r.read())
    except urllib.error.HTTPError as e:
        j = _json(e.read())
        if e.code in aceita:
            return e.code, e.headers, j
        raise Falha(_mensagem(e.code, j), e.code, e.code < 500, j if isinstance(j, dict) else None, e.code == 429 or e.code >= 500 or _motivo(j) in LIMITES) from None
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as e:
        raise Falha(f'Sem resposta do site ({getattr(e, "reason", e)}).', 0, False, passageira=True) from None


def _json(b):
    try:
        return json.loads(b or b'{}')
    except ValueError:
        return {}


def _mensagem(codigo, j):
    e = j.get('error') if isinstance(j, dict) else None
    if isinstance(e, dict):
        motivo = (e.get('errors') or [{}])[0].get('reason', '')
        numero = e.get('code', codigo)
        return f'{e.get("error_user_msg") or e.get("message", "")} [{numero}{" " + motivo if motivo else ""}{"/" + str(e["error_subcode"]) if e.get("error_subcode") else ""}]'
    return f'{e or "erro"}: {j.get("error_description", "") if isinstance(j, dict) else ""} [{codigo}]'

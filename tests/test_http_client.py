"""
Pruebas del helper de reintentos (src/common/http_client.py).

Simula respuestas HTTP sin hacer llamadas de red reales, para reproducir
el incidente real: un 503 transitorio de Google Sheets que antes fallaba
directo y ahora debe reintentarse automáticamente.
"""

import sys
import os
import urllib.error
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from common.http_client import urlopen_with_retries  # noqa: E402


def _http_error(code):
    return urllib.error.HTTPError(url="https://example.com", code=code, msg="error", hdrs=None, fp=None)


@patch("common.http_client.time.sleep", return_value=None)  # no esperar de verdad en el test
@patch("common.http_client.urllib.request.urlopen")
def test_reintenta_ante_503_y_finalmente_funciona(mock_urlopen, mock_sleep):
    # Primeras dos llamadas fallan con 503 (como el incidente real), la tercera funciona.
    mock_urlopen.side_effect = [_http_error(503), _http_error(503), MagicMock()]

    result = urlopen_with_retries(req=MagicMock(), max_retries=3)

    assert result is not None
    assert mock_urlopen.call_count == 3
    assert mock_sleep.call_count == 2  # esperó entre el intento 1->2 y 2->3


@patch("common.http_client.time.sleep", return_value=None)
@patch("common.http_client.urllib.request.urlopen")
def test_no_reintenta_ante_error_del_cliente(mock_urlopen, mock_sleep):
    # 401/403/404 no son transitorios: reintentarlos no ayuda, debe fallar de inmediato.
    mock_urlopen.side_effect = _http_error(401)

    try:
        urlopen_with_retries(req=MagicMock(), max_retries=3)
        assert False, "Debió lanzar la excepción"
    except urllib.error.HTTPError as exc:
        assert exc.code == 401

    assert mock_urlopen.call_count == 1  # ni un solo reintento
    assert mock_sleep.call_count == 0


@patch("common.http_client.time.sleep", return_value=None)
@patch("common.http_client.urllib.request.urlopen")
def test_agota_reintentos_y_lanza_la_excepcion_original(mock_urlopen, mock_sleep):
    mock_urlopen.side_effect = _http_error(503)  # siempre falla

    try:
        urlopen_with_retries(req=MagicMock(), max_retries=2)
        assert False, "Debió lanzar la excepción tras agotar los reintentos"
    except urllib.error.HTTPError as exc:
        assert exc.code == 503

    assert mock_urlopen.call_count == 3  # intento inicial + 2 reintentos

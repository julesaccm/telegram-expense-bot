"""
Pruebas de la Fase 4 de botones: responder por botón a una pregunta
pendiente (categoría de un gasto sin match, o efectivo/tarjeta).

Verifica que:
- Al preguntar la categoría, el mensaje trae un botón por cada categoría
  existente del usuario, más "Otra (escribir abajo)".
- Tocar una categoría existente hace exactamente lo mismo que escribirla:
  reutiliza _resolve_pending_step, sin una segunda implementación.
- Tocar "Otra" no inventa nada: le recuerda al usuario que la escriba.
- Al preguntar el método de pago, el mensaje trae botones Efectivo/Tarjeta,
  y tocarlos resuelve el pendiente y termina de registrar el gasto.
- Un botón de una pregunta que ya expiró, o que ya no aplica (el pendiente
  avanzó a otro paso, o ya no existe), no revienta ni corrompe el gasto.

Ejecutar con:
    PYTHONPATH=src pytest tests/test_botones_pendientes.py -v
"""

import sys
import os
import json
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-telegram-expense-bot-pendientes")
os.environ.setdefault("ENCRYPTION_KEY", "sPRWNAxOJcvHrDbe9lgt45Ck1nSevAK7yYU9y5jxc-c=")

import pytest  # noqa: E402
from moto import mock_aws  # noqa: E402
import boto3  # noqa: E402


@pytest.fixture
def dynamo_table():
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="us-east-1")
        ddb.create_table(
            TableName=os.environ["DYNAMODB_TABLE_NAME"],
            KeySchema=[{"AttributeName": "chat_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "chat_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield ddb


@pytest.fixture
def sent():
    return []  # (chat_id, text, reply_markup)


@pytest.fixture
def written_rows():
    return []


@pytest.fixture
def edited_markups():
    return []  # (chat_id, message_id, reply_markup) de cada edit_message_reply_markup


@pytest.fixture(autouse=True)
def mocked_externals(dynamo_table, sent, written_rows, edited_markups):
    with patch("handler.send_message") as mock_send, \
         patch("handler.edit_message_reply_markup") as mock_edit_markup, \
         patch("handler.answer_callback_query"), \
         patch("handler.append_expense_row") as mock_append, \
         patch("handler.ensure_payment_method_column", return_value=None), \
         patch("handler.google_oauth.refresh_access_token", return_value={"access_token": "fake"}):
        _next_message_id = [1000]

        def _send(chat_id, text, reply_markup=None):
            sent.append((chat_id, text, reply_markup))
            _next_message_id[0] += 1
            return _next_message_id[0]  # simula el message_id que regresa Telegram
        mock_send.side_effect = _send

        mock_edit_markup.side_effect = lambda chat_id, message_id, reply_markup: edited_markups.append(
            (chat_id, message_id, reply_markup)
        )

        def _append(token, sheet_id, row):
            written_rows.append(row)
        mock_append.side_effect = _append

        yield


def _setup_user(chat_id="123", categories=None, default_payment_method=None):
    import handler
    handler.save_user(
        chat_id,
        encrypted_refresh_token=__import__("oauth.encryption", fromlist=["encrypt"]).encrypt("fake-refresh-token"),
        spreadsheet_id="sheet-abc",
        sheet_id=0,
        categories=categories if categories is not None else {"Comida": ["almuerzo"], "Salud": [], "Otros": []},
    )
    if default_payment_method:
        handler.save_default_payment_method(chat_id, default_payment_method)


def _message_event(text, chat_id="123"):
    return {
        "headers": {},
        "body": json.dumps({"message": {"chat": {"id": chat_id}, "text": text}}),
        "requestContext": {"http": {"method": "POST"}},
    }


def _callback_event(data, chat_id="123", message_id=77, callback_id="cb-1"):
    body = {
        "callback_query": {
            "id": callback_id,
            "data": data,
            "message": {"message_id": message_id, "chat": {"id": chat_id}},
        }
    }
    return {
        "headers": {},
        "body": json.dumps(body),
        "requestContext": {"http": {"method": "POST"}},
    }


# ----------------------------------------------------------------- Categoría --

def test_pregunta_de_categoria_trae_un_boton_por_categoria_existente(sent):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_message_event("Cosa rara $50"))

    assert len(sent) == 1
    _, texto, reply_markup = sent[0]
    assert "qué categoría" in texto.lower()
    botones = [b["callback_data"] for row in reply_markup["inline_keyboard"] for b in row]
    assert "pendiente:categoria:idx:0" in botones
    assert "pendiente:categoria:otra" in botones


def test_tocar_categoria_existente_registra_igual_que_escribirla(sent, written_rows):
    import handler
    _setup_user(default_payment_method="Efectivo")  # así no pregunta también el método de pago

    handler.handle_telegram_webhook(_message_event("Cosa rara $50"))
    assert len(sent) == 1

    handler.handle_telegram_webhook(_callback_event("pendiente:categoria:idx:0"))  # "Comida" (primera categoría)

    assert len(written_rows) == 1
    assert written_rows[0][2] == "Comida"
    user = handler.get_user("123")
    assert not user.get("pending_expense")


def test_tocar_otra_no_inventa_nada_solo_recuerda_escribir(sent):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_message_event("Cosa rara $50"))
    handler.handle_telegram_webhook(_callback_event("pendiente:categoria:otra"))

    assert any("escribe el nombre" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert user.get("pending_expense")  # sigue pendiente, no se tocó nada


# ------------------------------------------------------------- Método de pago --

def test_pregunta_de_pago_trae_botones_efectivo_y_tarjeta(sent):
    import handler
    _setup_user(categories={"Comida": ["almuerzo"], "Otros": []})

    handler.handle_telegram_webhook(_message_event("Almuerzo $15"))  # sí clasifica, no default de pago

    assert len(sent) == 1
    _, texto, reply_markup = sent[0]
    assert "efectivo" in texto.lower() and "tarjeta" in texto.lower()
    botones = {b["callback_data"] for row in reply_markup["inline_keyboard"] for b in row}
    assert {"pendiente:pago:efectivo", "pendiente:pago:tarjeta"} <= botones


def test_tocar_tarjeta_termina_de_registrar_el_gasto(sent, written_rows):
    import handler
    _setup_user(categories={"Comida": ["almuerzo"], "Otros": []})

    handler.handle_telegram_webhook(_message_event("Almuerzo $15"))
    handler.handle_telegram_webhook(_callback_event("pendiente:pago:tarjeta"))

    assert len(written_rows) == 1
    assert written_rows[0][4] == "Tarjeta"
    user = handler.get_user("123")
    assert not user.get("pending_expense")
    assert user["default_payment_method"] == "Tarjeta"  # se recuerda como default, igual que por texto


# ------------------------------------------------------------------ Casos borde --

def test_boton_sin_pendiente_no_revienta(sent):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_callback_event("pendiente:pago:efectivo"))

    assert any("expiró o no aplica" in t.lower() for _, t, _ in sent)


def test_boton_de_categoria_cuando_el_pendiente_ya_es_de_pago_no_aplica(sent):
    """
    El pendiente avanzó de 'categoria' a 'metodo_pago' (ya sea por texto o
    por botón); un tap tardío en el botón viejo de categoría no debe
    reescribir nada.
    """
    import handler
    _setup_user(categories={"Comida": ["almuerzo"], "Otros": []})

    handler.handle_telegram_webhook(_message_event("Almuerzo $15"))  # pasa directo a preguntar el pago
    user = handler.get_user("123")
    assert user["pending_expense"]["step"] == "metodo_pago"

    handler.handle_telegram_webhook(_callback_event("pendiente:categoria:idx:0"))

    assert any("ya no aplica" in t.lower() for _, t, _ in sent)
    user = handler.get_user("123")
    assert user.get("pending_expense")  # el pendiente de pago sigue intacto


def test_boton_de_pendiente_expirado_no_revienta(sent):
    import handler
    _setup_user()

    handler.handle_telegram_webhook(_message_event("Cosa rara $50"))
    # Forzamos que el pendiente luzca viejo, simulando el timeout.
    user = handler.get_user("123")
    vencido = (datetime.now(timezone.utc) - timedelta(minutes=999)).isoformat()
    user["pending_expense"]["created_at"] = vencido
    handler.save_pending_expense(
        "123", float(user["pending_expense"]["amount"]), user["pending_expense"]["description"],
        vencido, step="categoria",
    )

    handler.handle_telegram_webhook(_callback_event("pendiente:categoria:idx:0"))

    assert any("expiró o no aplica" in t.lower() for _, t, _ in sent)


# ------------------------------------------------- Quitar el teclado (F4.1) --

def test_responder_por_texto_quita_el_teclado_de_la_pregunta(sent, edited_markups):
    """
    El mensaje "¿qué categoría...?" trae botones; una vez que el usuario
    responde ESCRIBIENDO (no tocando un botón), ese teclado debe quitarse
    igual — no solo cuando se responde por botón.
    """
    import handler
    _setup_user(default_payment_method="Efectivo")  # una sola pregunta, no dos

    handler.handle_telegram_webhook(_message_event("Cosa rara $50"))
    user = handler.get_user("123")
    pregunta_message_id = user["pending_expense"]["question_message_id"]

    handler.handle_telegram_webhook(_message_event("Salud"))  # responde escribiendo

    assert len(edited_markups) == 1
    chat_id, message_id, reply_markup = edited_markups[0]
    assert message_id == pregunta_message_id
    assert reply_markup == {"inline_keyboard": []}


def test_responder_por_boton_quita_el_teclado_de_la_pregunta(sent, edited_markups):
    import handler
    _setup_user(default_payment_method="Efectivo")

    handler.handle_telegram_webhook(_message_event("Cosa rara $50"))
    user = handler.get_user("123")
    pregunta_message_id = user["pending_expense"]["question_message_id"]

    handler.handle_telegram_webhook(_callback_event("pendiente:categoria:idx:0"))

    assert len(edited_markups) == 1
    assert edited_markups[0][1] == pregunta_message_id
    assert edited_markups[0][2] == {"inline_keyboard": []}


def test_quita_el_teclado_de_cada_pregunta_por_separado(sent, edited_markups):
    """
    Categoría sin default de pago -> hay DOS preguntas seguidas (categoría,
    luego pago), cada una con su propio mensaje. Al responder ambas, se
    deben quitar los DOS teclados, cada uno del mensaje correcto (no el
    mismo mensaje dos veces).
    """
    import handler
    _setup_user()  # sin default_payment_method -> también preguntará el pago

    handler.handle_telegram_webhook(_message_event("Cosa rara $50"))
    user = handler.get_user("123")
    id_pregunta_categoria = user["pending_expense"]["question_message_id"]

    handler.handle_telegram_webhook(_message_event("Salud"))  # responde la categoría
    user = handler.get_user("123")
    id_pregunta_pago = user["pending_expense"]["question_message_id"]
    assert id_pregunta_pago != id_pregunta_categoria

    handler.handle_telegram_webhook(_callback_event("pendiente:pago:tarjeta"))  # responde el pago

    assert len(edited_markups) == 2
    ids_editados = {m for _, m, _ in edited_markups}
    assert ids_editados == {id_pregunta_categoria, id_pregunta_pago}


def test_responder_con_metodo_de_pago_invalido_no_quita_el_teclado_todavia(sent, edited_markups):
    """Si la respuesta de pago no se reconoce y el bot vuelve a preguntar, el teclado original debe seguir intacto."""
    import handler
    _setup_user(categories={"Comida": ["almuerzo"], "Otros": []})  # clasifica directo, sin default de pago

    handler.handle_telegram_webhook(_message_event("Almuerzo $15"))
    handler.handle_telegram_webhook(_message_event("no sé"))  # ni "efectivo" ni "tarjeta"

    assert any("no reconocí esa opción" in t.lower() for _, t, _ in sent)
    assert len(edited_markups) == 0
    user = handler.get_user("123")
    assert user.get("pending_expense")  # sigue pendiente

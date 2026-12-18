"""API de la casa inteligente y puente opcional con Ethereum Sepolia."""

import json
import os
import time
from threading import Lock

from dotenv import load_dotenv
from flask import Flask, jsonify, request, render_template
from web3 import Web3

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RPC_URL = os.getenv("RPC_URL", "https://ethereum-sepolia-rpc.publicnode.com")
PRIVATE_KEY = os.getenv("PRIVATE_KEY", "").strip()
CONTRACT_ADDRESS = os.getenv("CONTRACT_ADDRESS", "0xB304B0588AB62f87EffAe8e662E945F883334278")
CHAIN_ID = int(os.getenv("CHAIN_ID", "11155111"))
CASA_ID = os.getenv("CASA_ID", "casa01").strip() or "casa01"
API_TOKEN = os.getenv("API_TOKEN", "").strip()
PORT = int(os.getenv("PORT", "5001"))
MAX_TX_FEE_WEI = int(os.getenv("MAX_TX_FEE_WEI", "1000000000000"))
WAIT_FOR_RECEIPT = os.getenv("WAIT_FOR_RECEIPT", "false").lower() == "true"
ALLOWED_DEVICES = {"foco1", "foco2"}
ALLOWED_STATES = {"ON", "OFF"}

app = Flask(__name__, template_folder=BASE_DIR)
nonce_lock = Lock()

with open(os.path.join(BASE_DIR, "casa.abi.json"), encoding="utf-8") as archivo:
    CONTRATO_ABI = json.load(archivo)

w3 = Web3(Web3.HTTPProvider(RPC_URL, request_kwargs={"timeout": 20}))
account = None
contrato = None
startup_error = None

try:
    if not w3.is_connected():
        raise RuntimeError("No se pudo conectar al nodo blockchain")
    contrato = w3.eth.contract(
        address=Web3.to_checksum_address(CONTRACT_ADDRESS),
        abi=CONTRATO_ABI,
    )
    if PRIVATE_KEY:
        account = w3.eth.account.from_key(PRIVATE_KEY)
except Exception as error:
    startup_error = str(error)


def error_response(message, status=400):
    return jsonify({"ok": False, "error": message}), status


def require_token():
    if API_TOKEN and request.headers.get("Authorization") != f"Bearer {API_TOKEN}":
        return error_response("No autorizado", 401)
    return None


def validate_event(data):
    if not isinstance(data, dict):
        return None, "Se requiere un objeto JSON"
    casa = str(data.get("casa", CASA_ID)).strip()
    dispositivo = str(data.get("dispositivo", "")).strip().lower()
    estado = str(data.get("estado", "")).strip().upper()
    if casa != CASA_ID:
        return None, "Casa no autorizada"
    if dispositivo not in ALLOWED_DEVICES:
        return None, "Dispositivo inválido"
    if estado not in ALLOWED_STATES:
        return None, "Estado inválido"
    try:
        timestamp = int(data.get("timestamp", time.time()))
    except (TypeError, ValueError):
        return None, "Timestamp inválido"
    now = int(time.time())
    if timestamp <= 0 or timestamp > now + 300 or timestamp < now - 60 * 60 * 24 * 365:
        return None, "Timestamp fuera de rango"
    return {"casa": casa, "dispositivo": dispositivo, "estado": estado, "timestamp": timestamp}, None


@app.get("/")
def inicio():
    return jsonify({
        "ok": True,
        "servicio": "Casa Inteligente + Blockchain",
        "casa": CASA_ID,
        "wallet": account.address if account else None,
        "contrato": CONTRACT_ADDRESS,
        "chain_id": CHAIN_ID,
        "blockchain_disponible": contrato is not None,
        "error_inicio": startup_error,
    })


@app.get("/view")
def ver_casa():
    return render_template("view.html", casa_id=CASA_ID)


@app.post("/registrar")
def registrar():
    denied = require_token()
    if denied:
        return denied
    if contrato is None or account is None:
        return error_response("Blockchain no configurada. Define PRIVATE_KEY en .env", 503)
    evento, error = validate_event(request.get_json(silent=True))
    if error:
        return error_response(error, 400)
    try:
        llamada = contrato.functions.registrarEvento(
            evento["casa"], evento["dispositivo"], evento["estado"], evento["timestamp"]
        )
        gas_estimado = llamada.estimate_gas({"from": account.address})
        gas_limite = (gas_estimado * 120 + 99) // 100
        gas_precio = w3.eth.gas_price
        if gas_limite * gas_precio > MAX_TX_FEE_WEI:
            return error_response("Gas supera el límite configurado", 422)
        with nonce_lock:
            nonce = w3.eth.get_transaction_count(account.address, "pending")
            tx = llamada.build_transaction({
                "from": account.address,
                "nonce": nonce,
                "chainId": CHAIN_ID,
                "gas": gas_limite,
                "gasPrice": gas_precio,
            })
            signed = account.sign_transaction(tx)
            tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
        response = {"ok": True, **evento, "transaction_hash": tx_hash.hex(), "pending": True}
        if WAIT_FOR_RECEIPT:
            receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
            if receipt.status != 1:
                return error_response("La transacción fue revertida", 502)
            response.update({"pending": False, "block_number": receipt.blockNumber})
        return jsonify(response), 202 if response["pending"] else 200
    except Exception:
        app.logger.exception("Error registrando evento")
        return error_response("No fue posible registrar el evento", 502)


def require_contract():
    if contrato is None:
        return error_response("Blockchain no disponible", 503)
    return None


@app.get("/eventos/count")
def total_eventos():
    unavailable = require_contract()
    if unavailable:
        return unavailable
    try:
        return jsonify({"ok": True, "total": contrato.functions.obtenerTotalEventos().call()})
    except Exception:
        app.logger.exception("Error consultando total")
        return error_response("No fue posible consultar los eventos", 502)


@app.get("/eventos/<int:evento_id>")
def obtener_evento(evento_id):
    unavailable = require_contract()
    if unavailable:
        return unavailable
    if evento_id < 0:
        return error_response("ID inválido", 400)
    try:
        evento = contrato.functions.obtenerEvento(evento_id).call()
        return jsonify({"ok": True, "id": evento_id, "evento": {
            "casa": evento[0], "dispositivo": evento[1], "estado": evento[2],
            "timestamp": evento[3], "registrado_por": evento[4],
        }})
    except Exception:
        return error_response("Evento no encontrado", 404)


@app.get("/eventos")
def obtener_todos_eventos():
    unavailable = require_contract()
    if unavailable:
        return unavailable
    try:
        eventos = contrato.functions.obtenerTodosLosEventos().call()
        resultado = [{
            "id": indice, "casa": evento[0], "dispositivo": evento[1],
            "estado": evento[2], "timestamp": evento[3], "registrado_por": evento[4],
        } for indice, evento in enumerate(eventos)]
        return jsonify({"ok": True, "total": len(resultado), "eventos": resultado})
    except Exception:
        app.logger.exception("Error consultando eventos")
        return error_response("No fue posible consultar los eventos", 502)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORT, debug=False)

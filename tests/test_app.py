"""Testes de integração: rodam contra a aplicação já em execução no contêiner."""
import os

import requests

BASE_URL = os.getenv("APP_URL", "http://localhost:5000")


def test_rota_raiz_responde():
    r = requests.get(f"{BASE_URL}/", timeout=5)
    assert r.status_code == 200
    assert r.json() == {"mensagem": "Olá, Docker!"}


def test_health():
    r = requests.get(f"{BASE_URL}/health", timeout=5)
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_soma_valida():
    r = requests.get(f"{BASE_URL}/soma", params={"a": 2, "b": 3}, timeout=5)
    assert r.status_code == 200
    assert r.json()["resultado"] == 5


def test_soma_sem_parametros_retorna_400():
    r = requests.get(f"{BASE_URL}/soma", timeout=5)
    assert r.status_code == 400


def test_metrics_expoe_contadores_e_latencia():
    requests.get(f"{BASE_URL}/health", timeout=5)
    r = requests.get(f"{BASE_URL}/metrics", timeout=5)
    assert r.status_code == 200
    assert "projeto_http_requests_total" in r.text
    assert "projeto_http_request_duration_seconds" in r.text


def test_resposta_tem_cabecalhos_de_seguranca_e_id_de_requisicao():
    r = requests.get(f"{BASE_URL}/", timeout=5)
    assert r.status_code == 200
    assert r.headers["X-Request-ID"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer"

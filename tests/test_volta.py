from fastapi.testclient import TestClient

from servidor.servidor import app

cliente = TestClient(app)


def test_volta_entra_e_sai():
    resposta = cliente.post("/voltas", json={
        "metodo": "Video_ArUco",
        "camera": "teste_ci",
        "voiture": 99,
        "tour": 1,
        "tempo": "1.5000",
        "heure": "08:00:00",
    })
    assert resposta.status_code == 200

    voltas = cliente.get("/voltas").json()
    assert any(
        v["camera"] == "teste_ci" and v["voiture"] == 99 and v["tour"] == 1
        for v in voltas
    )

def test_metodo_desconhecido_e_recusado():
    resposta = cliente.post("/voltas", json={
        "metodo": "nao_existe",
        "camera": "teste_ci",
        "voiture": 1,
        "tour": 1,
        "tempo": "1.5000",
        "heure": "08:00:00",
    })
    assert resposta.status_code == 422
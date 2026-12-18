"""Servidor das voltas do chronométrage.

A câmera e os outros computadores da rede local enviam cada volta com POST /voltas.
Cada volta entra no PostgreSQL.
O GET /voltas lê as sessões ainda abertas no banco.
Ainda não há autenticação: use apenas na rede do laboratório.
"""

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from servidor import banco

# Nomes aceitos no POST /voltas. O painel em web/cliente.js repete esta lista.
METODOS = ("Video_ArUco", "YOLO")


app = FastAPI()
# A página é aberta como arquivo local. Sem isto, o navegador bloqueia o GET /voltas.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
banco.criar_tabelas()
sessoes_abertas = {}


def id_sessao(metodo):
    if metodo not in sessoes_abertas:
        sessoes_abertas[metodo] = banco.abrir_sessao(metodo)
    return sessoes_abertas[metodo]


class Volta(BaseModel):
    metodo: str = "teste"
    # Nome da câmera que viu a volta (ex.: "webcam_1", "rtsp_2").
    camera: str = ""
    voiture: int = 0
    tour: int = 0
    tempo: str = "--"
    heure: str = "--"


@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/voltas")
def receber_volta(volta: Volta):
    dado = volta.model_dump()
    if dado["metodo"] not in METODOS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Método desconhecido: {dado['metodo']}. "
                f"Métodos aceitos: {', '.join(METODOS)}."
            ),
        )
    print("Volta recebida:", dado)
    banco.inserir_volta(
        id_sessao(dado["metodo"]),
        dado["camera"],
        dado["voiture"],
        dado["tour"],
        dado["tempo"],
        dado["heure"],
    )
    return dado


def para_painel(linha):
    """Traduz uma linha do banco para o JSON que o painel e o POST já usam."""
    return {
        "metodo": linha["metodo"],
        "camera": linha["camera"],
        "voiture": linha["carro"],
        "tour": linha["volta"],
        "tempo": f"{linha['tempo_s']:.4f}",
        "heure": linha["horario"],
    }


@app.get("/voltas")
def listar_voltas():
    return [para_painel(linha) for linha in banco.voltas_das_sessoes_abertas()]


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)

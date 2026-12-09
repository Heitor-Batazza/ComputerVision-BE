"""Acesso ao banco PostgreSQL das voltas.

Só SQL, sem FastAPI: a futura API e os testes apenas chamam estas funções.
A conexão vem da variável DATABASE_URL (arquivo .env na raiz do projeto; veja .env.example).

Cada função abre a própria conexão com `with conectar() as con:`. Ao sair do `with`,
o psycopg faz COMMIT (ou ROLLBACK se der erro) e fecha a conexão.
"""
import os
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO_SCHEMA = RAIZ / "db" / "schema.sql"

load_dotenv(RAIZ / ".env")


def conectar():
    """Abre uma conexão com o banco. As linhas voltam como dicionários."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Defina DATABASE_URL no arquivo .env (copie de .env.example).")
    return psycopg.connect(url, row_factory=dict_row)


def criar_tabelas():
    """Executa db/schema.sql. Pode ser chamada sempre que o programa inicia."""
    with conectar() as con:
        con.execute(ARQUIVO_SCHEMA.read_text(encoding="utf-8"))


def abrir_sessao(metodo):
    """Cria uma sessão nova e devolve o id.

    Antes, encerra sessões do mesmo método que ficaram abertas,
    por exemplo porque o detector travou sem fechar a dele.
    """
    with conectar() as con:
        abertas = con.execute(
            "SELECT id FROM sessoes WHERE metodo = %s AND fim IS NULL",
            (metodo,),
        ).fetchall()
    for linha in abertas:
        encerrar_sessao(linha["id"])

    with conectar() as con:
        linha = con.execute(
            "INSERT INTO sessoes (metodo) VALUES (%s) RETURNING id",
            (metodo,),
        ).fetchone()
    return linha["id"]


def obter_sessao(sessao_id):
    """Devolve os dados de uma sessão (dicionário) ou None se não existir."""
    with conectar() as con:
        return con.execute("SELECT * FROM sessoes WHERE id = %s", (sessao_id,)).fetchone()


def sessao_aberta(metodo=None):
    """Id da sessão aberta mais recente (de um método, se informado) ou None."""
    sql = "SELECT id FROM sessoes WHERE fim IS NULL"
    parametros = []
    if metodo is not None:
        sql += " AND metodo = %s"
        parametros.append(metodo)
    sql += " ORDER BY inicio DESC LIMIT 1"
    with conectar() as con:
        linha = con.execute(sql, parametros).fetchone()
    return linha["id"] if linha else None


def inserir_volta(sessao_id, camera, carro, volta, tempo_s, horario):
    """Grava uma volta. Devolve True se entrou, False se já existia (volta repetida)."""
    with conectar() as con:
        cursor = con.execute(
            """
            INSERT INTO voltas (sessao_id, camera, carro, volta, tempo_s, horario)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (sessao_id, camera, carro, volta) DO NOTHING
            """,
            # Decimal(str(...)) aceita tanto "5.4200" quanto 5.42 sem erro de arredondamento
            (sessao_id, camera, carro, volta, Decimal(str(tempo_s)), horario),
        )
        return cursor.rowcount == 1


def voltas_da_sessao(sessao_id):
    """Lista as voltas de uma sessão, na ordem em que chegaram."""
    with conectar() as con:
        return con.execute(
            """
            SELECT camera, carro, volta, tempo_s, horario, recebida_em
            FROM voltas
            WHERE sessao_id = %s
            ORDER BY id
            """,
            (sessao_id,),
        ).fetchall()


def voltas_das_sessoes_abertas():
    """Voltas das sessões ainda abertas, com o método de cada sessão."""
    with conectar() as con:
        return con.execute(
            """
            SELECT s.metodo, v.camera, v.carro, v.volta, v.tempo_s, v.horario
            FROM voltas v
            JOIN sessoes s ON s.id = v.sessao_id
            WHERE s.fim IS NULL
            ORDER BY v.id
            """
        ).fetchall()


def resumo_sessao(sessao_id):
    """Por câmera e carro: número de voltas, melhor tempo e tempo médio."""
    with conectar() as con:
        return con.execute(
            """
            SELECT camera,
                    carro,
                    COUNT(*)               AS voltas,
                    MIN(tempo_s)           AS melhor,
                    ROUND(AVG(tempo_s), 4) AS media
            FROM voltas
            WHERE sessao_id = %s
            GROUP BY camera, carro
            ORDER BY camera, carro
            """,
            (sessao_id,),
        ).fetchall()


def encerrar_sessao(sessao_id):
    """Marca o fim da sessão. A coluna arquivo_csv fica vazia."""
    with conectar() as con:
        con.execute(
            "UPDATE sessoes SET fim = now() WHERE id = %s AND fim IS NULL",
            (sessao_id,),
        )

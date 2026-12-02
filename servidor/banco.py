"""Acesso ao banco PostgreSQL das voltas.

Só SQL, sem FastAPI: a futura API e os testes apenas chamam estas funções.
A conexão vem da variável DATABASE_URL (arquivo .env na raiz do projeto; veja .env.example).

Cada função abre a própria conexão com `with conectar() as con:`. Ao sair do `with`,
o psycopg faz COMMIT (ou ROLLBACK se der erro) e fecha a conexão.
"""
import csv
import os
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO_SCHEMA = RAIZ / "db" / "schema.sql"
PASTA_CSV = RAIZ / "data"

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

    Antes, encerra (e exporta) sessões do mesmo método que ficaram abertas,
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


def inserir_volta(sessao_id, carro, volta, tempo_s, horario):
    """Grava uma volta. Devolve True se entrou, False se já existia (volta repetida)."""
    with conectar() as con:
        cursor = con.execute(
            """
            INSERT INTO voltas (sessao_id, carro, volta, tempo_s, horario)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (sessao_id, carro, volta) DO NOTHING
            """,
            # Decimal(str(...)) aceita tanto "5.4200" quanto 5.42 sem erro de arredondamento
            (sessao_id, carro, volta, Decimal(str(tempo_s)), horario),
        )
        return cursor.rowcount == 1


def voltas_da_sessao(sessao_id):
    """Lista as voltas de uma sessão, na ordem em que chegaram."""
    with conectar() as con:
        return con.execute(
            """
            SELECT carro, volta, tempo_s, horario, recebida_em
            FROM voltas
            WHERE sessao_id = %s
            ORDER BY id
            """,
            (sessao_id,),
        ).fetchall()


def resumo_sessao(sessao_id):
    """Por carro: número de voltas, melhor tempo e tempo médio."""
    with conectar() as con:
        return con.execute(
            """
            SELECT carro,
                   COUNT(*)               AS voltas,
                   MIN(tempo_s)           AS melhor,
                   ROUND(AVG(tempo_s), 4) AS media
            FROM voltas
            WHERE sessao_id = %s
            GROUP BY carro
            ORDER BY carro
            """,
            (sessao_id,),
        ).fetchall()


def exportar_csv(sessao_id):
    """Grava as voltas da sessão em data/sessao_<id>_<data>.csv e devolve o caminho."""
    sessao = obter_sessao(sessao_id)
    if sessao is None:
        raise ValueError(f"Sessão {sessao_id} não existe.")
    with conectar() as con:
        linhas = con.execute(
            """
            SELECT v.horario, s.metodo, v.carro, v.volta, v.tempo_s
            FROM voltas v
            JOIN sessoes s ON s.id = v.sessao_id
            WHERE v.sessao_id = %s
            ORDER BY v.id
            """,
            (sessao_id,),
        ).fetchall()

    inicio = sessao["inicio"].astimezone()  # converte para o fuso do computador
    arquivo = PASTA_CSV / f"sessao_{sessao_id}_{inicio:%Y-%m-%d_%H-%M}.csv"
    PASTA_CSV.mkdir(parents=True, exist_ok=True)
    with open(arquivo, "w", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        escritor.writerow(["Horario", "Metodo", "Carro_ID", "Volta", "Tempo_s"])
        for l in linhas:
            escritor.writerow([l["horario"], l["metodo"], l["carro"], l["volta"], l["tempo_s"]])
    return arquivo


def encerrar_sessao(sessao_id):
    """Marca o fim da sessão, exporta o CSV e devolve o caminho do arquivo."""
    with conectar() as con:
        con.execute(
            "UPDATE sessoes SET fim = now() WHERE id = %s AND fim IS NULL",
            (sessao_id,),
        )
    arquivo = exportar_csv(sessao_id)
    with conectar() as con:
        con.execute(
            "UPDATE sessoes SET arquivo_csv = %s WHERE id = %s",
            (arquivo.name, sessao_id),
        )
    return arquivo

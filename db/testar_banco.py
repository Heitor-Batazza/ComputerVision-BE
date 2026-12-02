"""Testa servidor/banco.py simulando uma corrida, sem câmera e sem API.

Uso (na raiz do projeto, com o .venv ativo):
    python db/testar_banco.py

As sessões de teste usam o método "Teste_Banco". Para apagá-las depois (no psql):
    DELETE FROM sessoes WHERE metodo = 'Teste_Banco';   -- as voltas vão junto (CASCADE)
"""
import csv
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))  # para conseguir importar servidor/banco.py

from servidor import banco  # noqa: E402

METODO = "Teste_Banco"
falhas = 0


def verificar(condicao, descricao):
    """Mostra [OK] ou [FALHOU] e conta as falhas."""
    global falhas
    print(("[OK]     " if condicao else "[FALHOU] ") + descricao)
    if not condicao:
        falhas += 1


def main():
    print("Conectando e criando as tabelas...")
    banco.criar_tabelas()

    # 1. Uma sessão que "esqueceram" de fechar (como se o detector tivesse travado)
    esquecida = banco.abrir_sessao(METODO)
    banco.inserir_volta(esquecida, 0, 1, 5.1, "10:00:05.100")

    # 2. Abrir uma nova deve encerrar a esquecida automaticamente
    sessao = banco.abrir_sessao(METODO)
    print(f"\nSessão de teste: {sessao} (a esquecida era a {esquecida})")
    verificar(banco.obter_sessao(esquecida)["fim"] is not None, "sessão esquecida foi encerrada")
    verificar(banco.obter_sessao(esquecida)["arquivo_csv"] is not None, "sessão esquecida gerou CSV")
    verificar(banco.sessao_aberta(METODO) == sessao, "sessao_aberta() devolve a sessão nova")

    # 3. Voltas de 3 carros: (carro, volta, tempo, horário)
    voltas = [
        (0, 1, 5.4200, "10:01:05.420"),
        (1, 1, 6.0100, "10:01:06.010"),
        (0, 2, 5.1000, "10:01:10.520"),
        (2, 1, "7.3300", "10:01:07.330"),  # tempo como texto, como o detector envia hoje
        (1, 2, 5.9000, "10:01:11.910"),
        (0, 3, 5.2500, "10:01:15.770"),
        (2, 2, 6.8000, "10:01:14.130"),
    ]
    for v in voltas:
        verificar(banco.inserir_volta(sessao, *v), f"inseriu carro {v[0]} volta {v[1]}")
    verificar(not banco.inserir_volta(sessao, 0, 1, 5.42, "10:01:05.420"),
              "volta repetida (carro 0, volta 1) foi ignorada")
    verificar(len(banco.voltas_da_sessao(sessao)) == len(voltas),
              f"sessão tem {len(voltas)} voltas")

    # 4. Resumo por carro (GROUP BY)
    print("\nResumo:")
    print(f"  {'carro':>5} {'voltas':>6} {'melhor':>8} {'média':>8}")
    resumo = banco.resumo_sessao(sessao)
    for r in resumo:
        print(f"  {r['carro']:>5} {r['voltas']:>6} {r['melhor']:>8} {r['media']:>8}")
    carro0 = next(r for r in resumo if r["carro"] == 0)
    verificar(carro0["voltas"] == 3 and float(carro0["melhor"]) == 5.1,
              "carro 0: 3 voltas, melhor 5.1000")

    # 5. Encerrar e conferir o CSV
    arquivo = banco.encerrar_sessao(sessao)
    print(f"\nCSV: {arquivo}")
    with open(arquivo, encoding="utf-8") as f:
        linhas = list(csv.reader(f))
    verificar(linhas[0] == ["Horario", "Metodo", "Carro_ID", "Volta", "Tempo_s"], "cabeçalho do CSV")
    verificar(len(linhas) - 1 == len(voltas), f"CSV tem {len(voltas)} voltas")
    verificar(banco.obter_sessao(sessao)["fim"] is not None, "sessão de teste foi encerrada")
    verificar(banco.sessao_aberta(METODO) is None, "nenhuma sessão de teste ficou aberta")

    print("\n" + ("Tudo certo!" if falhas == 0 else f"{falhas} verificação(ões) falharam."))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()

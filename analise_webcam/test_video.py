"""Bancada de testes: detecta ArUco num vídeo gravado e mede a qualidade da detecção.

Mude as variáveis do bloco CONFIGURAÇÃO, rode de novo e compare as rodadas em
data/comparacao_testes.csv.

Teclas na janela:  espaço = pausa/continua   n = próximo frame (pausado)   q = sair
"""
import csv
import json
import time
from datetime import datetime
from pathlib import Path

import cv2

PASTA = Path(__file__).resolve().parent

# =============================================================================
# CONFIGURAÇÃO
# =============================================================================
VIDEO = PASTA / "videos" / "teste.avi"  # vídeo a analisar
# Tempo de cada frame: se existir o .csv de mesmo nome (criado pelo gravar_video.py), ele é usado.
# Sem .csv, usa FPS_VIDEO; deixe None para usar o FPS marcado no arquivo.
# Vídeos gravados antes da correção do gravar_video.py estão marcados com FPS errado: use 30.
FPS_VIDEO = None

# --- Contagem de voltas ---
FAIXA = 1.0               # fração da largura analisada (1.0 = imagem inteira, 0.8 = corta 10% de cada lado)
POSICAO_LINHA = 0.5       # posição da linha de chegada (0 = esquerda, 0.5 = meio, 1 = direita)
DIRECAO = "ambas"         # "esq_dir", "dir_esq" ou "ambas"
INTERVALO_MAXIMO = 0.25   # s; duas detecções mais afastadas que isso não formam um cruzamento
TEMPO_MINIMO_VOLTA = 1.5  # s; cruzamentos mais próximos que isso são ignorados

# --- Pré-processamento da imagem ---
CLAHE = False             # realça o contraste local (ajuda com sombras e pouca luz)
NITIDEZ = 0.0             # 0 = desligado; 0.5 a 1.5 = realce de bordas (pode ajudar com borrão leve)
ESCALA = 1.0              # >1 amplia a imagem (ajuda marcadores pequenos, mas fica mais lento)

# --- Parâmetros do detector ArUco ---
# Os valores abaixo são os padrões do OpenCV. Comente/descomente para testar.
PARAMS_DETECTOR = {
    "adaptiveThreshWinSizeMin": 3,       # menor janela da binarização adaptativa
    "adaptiveThreshWinSizeMax": 23,      # maior janela (aumente para marcadores grandes)
    "adaptiveThreshWinSizeStep": 10,     # passo entre janelas (menor = mais tentativas, mais lento)
    "minMarkerPerimeterRate": 0.03,      # tamanho mínimo do marcador (fração da imagem)
    "polygonalApproxAccuracyRate": 0.03, # tolerância para aceitar um "quadrado" (maior = aceita deformado/borrado)
    "errorCorrectionRate": 0.6,          # quantos bits errados aceita corrigir (0 a 1)
    "cornerRefinementMethod": 0,         # 0 = nenhum, 1 = subpixel, 2 = contorno, 3 = AprilTag
    # "useAruco3Detection": True,        # detecção mais rápida em imagens grandes
}

# --- Exibição e saída ---
MOSTRAR_JANELA = True
MOSTRAR_REJEITADOS = True     # desenha em vermelho os quadrados que não foram decodificados
ATRASO_MS = 1                 # espera entre frames (1 = o mais rápido possível; 33 ≈ velocidade real a 30 FPS)
SALVAR_VIDEO_ANOTADO = False  # grava data/video_anotado.avi com os desenhos

ARQ_DETECCOES = PASTA / "data" / "deteccoes_video.csv"
ARQ_VOLTAS = PASTA / "data" / "voltas_video.csv"
ARQ_COMPARACAO = PASTA / "data" / "comparacao_testes.csv"
# =============================================================================


def criar_detector():
    """Monta o detector ArUco com o dicionário dos carros e os PARAMS_DETECTOR."""
    dicionario = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    parametros = cv2.aruco.DetectorParameters()
    for nome, valor in PARAMS_DETECTOR.items():
        setattr(parametros, nome, valor)
    return cv2.aruco.ArucoDetector(dicionario, parametros)


def preprocessar(frame, clahe):
    """Recorta a FAIXA, converte para cinza e aplica os realces escolhidos.

    Devolve a imagem a analisar e o deslocamento x0 do recorte.
    """
    largura = frame.shape[1]
    x0 = int(largura * (1 - FAIXA) / 2)
    cinza = cv2.cvtColor(frame[:, x0:largura - x0], cv2.COLOR_BGR2GRAY)
    if clahe is not None:
        cinza = clahe.apply(cinza)
    if NITIDEZ > 0:
        borrada = cv2.GaussianBlur(cinza, (0, 0), 3)
        cinza = cv2.addWeighted(cinza, 1 + NITIDEZ, borrada, -NITIDEZ, 0)
    if ESCALA != 1.0:
        cinza = cv2.resize(cinza, None, fx=ESCALA, fy=ESCALA, interpolation=cv2.INTER_LINEAR)
    return cinza, x0


def carregar_tempos():
    """Lê o instante de captura de cada frame do .csv gravado junto com o vídeo, se existir."""
    arquivo = VIDEO.with_suffix(".csv")
    if not arquivo.exists():
        return []
    with open(arquivo, encoding="utf-8") as f:
        return [float(linha["Tempo_s"]) for linha in csv.DictReader(f)]


def para_frame(cantos, x0):
    """Converte cantos da imagem processada para coordenadas do frame original."""
    return [c[0] / ESCALA + (x0, 0) for c in cantos]


def cruzou(x_antes, x, linha):
    """True se o centro passou pela linha entre duas detecções, no sentido permitido."""
    esq_dir = x_antes < linha <= x
    dir_esq = x_antes > linha >= x
    if DIRECAO == "esq_dir":
        return esq_dir
    if DIRECAO == "dir_esq":
        return dir_esq
    return esq_dir or dir_esq


def desenhar(frame, marcadores, rejeitados, x0, linha_x, indice, t, voltas):
    """Desenha marcadores, rejeitados, faixa, linha e informações no frame."""
    altura, largura = frame.shape[:2]
    if FAIXA < 1.0:
        cv2.rectangle(frame, (x0, 0), (largura - x0, altura - 1), (255, 200, 0), 1)
    cv2.line(frame, (int(linha_x), 0), (int(linha_x), altura), (0, 0, 255), 2)
    if MOSTRAR_REJEITADOS:
        for pontos in rejeitados:
            cv2.polylines(frame, [pontos.astype(int)], True, (0, 0, 255), 1)
    for carro, pontos in marcadores:
        cv2.polylines(frame, [pontos.astype(int)], True, (0, 255, 0), 2)
        x, y = pontos.mean(axis=0).astype(int)
        cv2.putText(frame, f"ID {carro}", (x - 20, y - 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
    texto = f"frame {indice}  t={t:.3f}s  voltas {dict(voltas)}"
    cv2.putText(frame, texto, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4)
    cv2.putText(frame, texto, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)


def nova_passagem(indice, t, x):
    return {"frame_ini": indice, "t_ini": t, "x_ini": x, "x_fim": x,
            "t_fim": t, "deteccoes": 1, "maior_buraco": 0.0, "cruzou": False}


def main():
    cap = cv2.VideoCapture(str(VIDEO))
    if not cap.isOpened():
        raise SystemExit(f"Não foi possível abrir o vídeo {VIDEO}")
    fps = FPS_VIDEO or cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    largura = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    altura = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    tempos = carregar_tempos()
    if tempos:
        fps = (len(tempos) - 1) / (tempos[-1] - tempos[0]) if len(tempos) > 1 else fps
        origem = f"tempos de {VIDEO.with_suffix('.csv').name}"
    else:
        origem = "FPS_VIDEO" if FPS_VIDEO else "FPS marcado no arquivo"
    print(f"Vídeo: {VIDEO.name}  {largura}x{altura}  {fps:.1f} FPS ({origem})  {total} frames")

    detector = criar_detector()
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)) if CLAHE else None
    linha_x = largura * POSICAO_LINHA

    anterior = {}       # carro -> (x, t) da última detecção
    inicio_volta = {}   # carro -> t do último cruzamento válido
    voltas = {}         # carro -> nº de voltas
    passagens = {}      # carro -> lista de passagens
    frames_com_deteccao = 0
    total_rejeitados = 0

    ARQ_DETECCOES.parent.mkdir(parents=True, exist_ok=True)
    gravador = None
    if SALVAR_VIDEO_ANOTADO:
        gravador = cv2.VideoWriter(str(PASTA / "data" / "video_anotado.avi"),
                                   cv2.VideoWriter_fourcc(*"MJPG"), fps, (largura, altura))

    arq_det = open(ARQ_DETECCOES, "w", newline="", encoding="utf-8")
    arq_vol = open(ARQ_VOLTAS, "w", newline="", encoding="utf-8")
    esc_det = csv.writer(arq_det)
    esc_vol = csv.writer(arq_vol)
    esc_det.writerow(["Frame", "Tempo_s", "Carro_ID", "X", "Y", "Perimetro_px"])
    esc_vol.writerow(["Frame", "Tempo_video_s", "Metodo", "Carro_ID", "Volta", "Tempo_s"])

    indice = -1
    pausado = False
    inicio_proc = time.perf_counter()
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            indice += 1
            # Tempo do VÍDEO (quando o frame foi capturado), não do computador
            t = tempos[indice] if indice < len(tempos) else indice / fps

            cinza, x0 = preprocessar(frame, clahe)
            cantos, ids, rejeitados = detector.detectMarkers(cinza)
            rejeitados = para_frame(rejeitados, x0) if rejeitados is not None else []
            total_rejeitados += len(rejeitados)

            marcadores = []
            if ids is not None:
                frames_com_deteccao += 1
                marcadores = list(zip(ids.ravel().tolist(), para_frame(cantos, x0)))

            for carro, pontos in marcadores:
                x, y = pontos.mean(axis=0)
                perimetro = cv2.arcLength(pontos.astype("float32"), True)
                esc_det.writerow([indice, f"{t:.4f}", carro, f"{x:.1f}", f"{y:.1f}", f"{perimetro:.1f}"])

                antes = anterior.get(carro)
                anterior[carro] = (x, t)

                # Atualiza estatísticas de passagem
                lista = passagens.setdefault(carro, [])
                if antes is None or t - antes[1] > INTERVALO_MAXIMO:
                    lista.append(nova_passagem(indice, t, x))
                    continue  # primeira detecção da passagem: só é guardada
                p = lista[-1]
                p["maior_buraco"] = max(p["maior_buraco"], t - antes[1])
                p["deteccoes"] += 1
                p["x_fim"], p["t_fim"] = x, t

                x_antes, t_antes = antes
                if not cruzou(x_antes, x, linha_x):
                    continue

                # Instante estimado em que o centro tocou a linha
                fracao = (linha_x - x_antes) / (x - x_antes)
                t_cruz = t_antes + fracao * (t - t_antes)
                p["cruzou"] = True

                if carro not in inicio_volta:
                    inicio_volta[carro] = t_cruz
                    voltas[carro] = 0
                    print(f"[{t:7.3f}s] carro {carro}: largada")
                    continue
                duracao = t_cruz - inicio_volta[carro]
                if duracao <= TEMPO_MINIMO_VOLTA:
                    continue
                inicio_volta[carro] = t_cruz
                voltas[carro] += 1
                esc_vol.writerow([indice, f"{t_cruz:.4f}", "Video_ArUco", carro, voltas[carro], f"{duracao:.4f}"])
                print(f"[{t:7.3f}s] carro {carro}: volta {voltas[carro]}  {duracao:.3f}s")

            if MOSTRAR_JANELA or gravador is not None:
                desenhar(frame, marcadores, rejeitados, x0, linha_x, indice, t, voltas)
            if gravador is not None:
                gravador.write(frame)
            if MOSTRAR_JANELA:
                cv2.imshow("Teste de video", frame)
                tecla = cv2.waitKey(0 if pausado else ATRASO_MS) & 0xFF
                if tecla == ord("q"):
                    break
                if tecla == ord(" "):
                    pausado = not pausado
    except KeyboardInterrupt:
        pass
    finally:
        tempo_proc = time.perf_counter() - inicio_proc
        cap.release()
        if gravador is not None:
            gravador.release()
        arq_det.close()
        arq_vol.close()
        cv2.destroyAllWindows()

    frames = indice + 1
    resumo(frames, fps, tempo_proc, frames_com_deteccao, total_rejeitados, passagens, voltas, linha_x, largura)


def resumo(frames, fps, tempo_proc, frames_com_deteccao, total_rejeitados, passagens, voltas, linha_x, largura):
    """Imprime as métricas e anexa uma linha em ARQ_COMPARACAO."""
    if frames <= 0:
        print("Nenhum frame lido.")
        return
    pct = 100 * frames_com_deteccao / frames
    print("\n" + "=" * 70)
    print(f"Frames: {frames}  |  com detecção: {frames_com_deteccao} ({pct:.1f}%)  |  "
          f"rejeitados: {total_rejeitados}  |  processamento: {frames / max(tempo_proc, 1e-9):.1f} FPS")
    print(f"Linha em x={linha_x:.0f} px ({POSICAO_LINHA:.0%} da largura)\n")

    n_passagens = n_sem_cruzar = 0
    for carro in sorted(passagens):
        print(f"Carro {carro}: {voltas.get(carro, 0)} voltas")
        print(f"  {'#':>3} {'1a det.':>9} {'x ini':>6} {'x fim':>6} {'dets':>5} {'buraco':>7}  cruzou?")
        for i, p in enumerate(passagens[carro], 1):
            n_passagens += 1
            n_sem_cruzar += not p["cruzou"]
            print(f"  {i:>3} {p['t_ini']:>8.3f}s {p['x_ini'] / largura:>6.0%} {p['x_fim'] / largura:>6.0%} "
                  f"{p['deteccoes']:>5} {p['maior_buraco']:>6.3f}s  {'sim' if p['cruzou'] else 'NÃO'}")
    print(f"\nPassagens: {n_passagens}  |  sem cruzamento: {n_sem_cruzar}")
    print("(x ini/x fim = posição da 1ª/última detecção. Se os dois estão do mesmo lado da linha,")
    print(" o programa não viu o carro dos dois lados e não tinha como contar.)")

    novo = not ARQ_COMPARACAO.exists()
    with open(ARQ_COMPARACAO, "a", newline="", encoding="utf-8") as arq:
        esc = csv.writer(arq)
        if novo:
            esc.writerow(["Data", "Video", "FAIXA", "POSICAO_LINHA", "DIRECAO", "INTERVALO_MAXIMO",
                          "CLAHE", "NITIDEZ", "ESCALA", "PARAMS_DETECTOR", "Frames",
                          "Pct_frames_detectados", "Rejeitados", "Passagens", "Passagens_sem_cruzar",
                          "Voltas", "FPS_processamento"])
        esc.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), VIDEO.name, FAIXA, POSICAO_LINHA,
                      DIRECAO, INTERVALO_MAXIMO, CLAHE, NITIDEZ, ESCALA, json.dumps(PARAMS_DETECTOR),
                      frames, f"{pct:.1f}", total_rejeitados, n_passagens, n_sem_cruzar,
                      json.dumps(voltas), f"{frames / max(tempo_proc, 1e-9):.1f}"])
    print(f"\nResultados em {ARQ_DETECCOES.name}, {ARQ_VOLTAS.name} e {ARQ_COMPARACAO.name}")


if __name__ == "__main__":
    main()

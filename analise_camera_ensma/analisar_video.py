"""Analisa um vídeo gravado da câmera e cronometra as voltas dos carros.

Para gravar a câmera da escola sem perder qualidade (com CAMERA_URL definida):
    ffmpeg -rtsp_transport udp -buffer_size 10M -i "$CAMERA_URL" -c copy -an "gravacao_$(date +%Y-%m-%d_%H-%M-%S).mkv"
(A câmera da escola só aceita UDP: com tcp ela recusa a conexão.)
Aperte q (ou Ctrl+C) para parar a gravação.

Para analisar:
    python analisar_video.py gravacao_2026-12-02_14-30-00.mkv
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta

import cv2

FAIXA = 0.8
TEMPO_MINIMO_VOLTA = 1.5
INTERVALO_MAXIMO = 0.25
MOSTRAR_JANELA = True
# Largura da imagem exibida na tela (a detecção continua usando o quadro original).
LARGURA_JANELA = 1280
# O servidor deste computador escuta na rede, mas a câmera fala com ele por aqui.
URL_VOLTAS = "http://127.0.0.1:8000/voltas"


def enviar_volta(carro, volta, tempo, hora):
    corpo = json.dumps({
        "metodo": "Video_ArUco",
        "voiture": carro,
        "tour": volta,
        "tempo": tempo,
        "heure": hora,
    }).encode("utf-8")
    pedido = urllib.request.Request(
        URL_VOLTAS,
        data=corpo,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=0.5) as resposta:
            resposta.read()
    except (urllib.error.URLError, TimeoutError) as erro:
        print("Não foi possível enviar a volta:", erro)


def abrir_video(caminho):
    cap = cv2.VideoCapture(caminho, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        raise SystemExit(f"Não foi possível abrir o vídeo {caminho}.")
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0:
        raise SystemExit("O vídeo não informa os quadros por segundo (FPS).")
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    print("Vídeo:", cap.get(cv2.CAP_PROP_FRAME_WIDTH), "x",
        cap.get(cv2.CAP_PROP_FRAME_HEIGHT), "a", round(fps, 2), "FPS,",
        total, "quadros")
    return cap, fps, total


def hora_inicio_gravacao(caminho, duracao_video):
    """Descobre a hora em que a gravação começou.

    Primeiro tenta o nome do arquivo (gravacao_AAAA-MM-DD_HH-MM-SS); se não
    der, usa a hora em que o arquivo foi salvo menos a duração do vídeo.
    """
    achado = re.search(r"(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})", os.path.basename(caminho))
    if achado:
        inicio = datetime.strptime(achado.group(1), "%Y-%m-%d_%H-%M-%S")
        print("Início da gravação (pelo nome do arquivo):", inicio)
        return inicio
    fim = datetime.fromtimestamp(os.path.getmtime(caminho))
    inicio = fim - timedelta(seconds=duracao_video)
    print("Início da gravação (estimado pela data do arquivo):", inicio)
    return inicio


def analisar_video(caminho):
    cap, fps, total = abrir_video(caminho)
    inicio_gravacao = hora_inicio_gravacao(caminho, total / fps)

    dicionario = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    parametros = cv2.aruco.DetectorParameters()
    parametros.minMarkerPerimeterRate = 0.01
    detector = cv2.aruco.ArucoDetector(dicionario, parametros)
    anterior = {}
    inicio_volta = {}
    voltas = {}

    if MOSTRAR_JANELA:
        # Janela redimensionável com o mouse (afeta só a exibição).
        cv2.namedWindow("Camera", cv2.WINDOW_NORMAL)

    numero_quadro = 0
    janela_ajustada = False
    try:
        while True:
            # Num vídeo gravado, todos os quadros são lidos (nenhum é descartado).
            ret, frame = cap.read()
            if not ret:
                break  # fim do vídeo
            # Tempo do VÍDEO, em segundos desde o início: não depende da
            # velocidade com que o computador processa os quadros.
            agora = numero_quadro / fps
            numero_quadro += 1

            largura = frame.shape[1]
            x0 = int(largura * (1 - FAIXA) / 2)
            linha_x = largura / 2 - x0
            cinza = cv2.cvtColor(frame[:, x0:largura - x0], cv2.COLOR_BGR2GRAY)
            cantos, ids, _ = detector.detectMarkers(cinza)

            if ids is not None:
                for canto, carro in zip(cantos, ids.ravel().tolist()):
                    x = float(canto[0][:, 0].mean())
                    antes = anterior.get(carro)
                    anterior[carro] = (x, agora)

                    if antes is None or agora - antes[1] > INTERVALO_MAXIMO:
                        continue
                    x_antes, t_antes = antes
                    if not x_antes < linha_x <= x:
                        continue

                    # Instante estimado em que o centro tocou a linha
                    fracao = (linha_x - x_antes) / (x - x_antes)
                    t = t_antes + fracao * (agora - t_antes)

                    if carro not in inicio_volta:
                        inicio_volta[carro] = t
                        voltas[carro] = 0
                        continue

                    duracao = t - inicio_volta[carro]
                    if duracao <= TEMPO_MINIMO_VOLTA:
                        continue  # não reinicia o cronômetro

                    inicio_volta[carro] = t
                    voltas[carro] += 1
                    # Hora real em que o carro cruzou a linha durante a gravação
                    hora = (inicio_gravacao + timedelta(seconds=t)).strftime("%H:%M:%S.%f")[:-3]
                    tempo = f"{duracao:.4f}"
                    print(f"Carro {carro} | volta {voltas[carro]} | {tempo} s"
                          f" | {t:.2f} s do vídeo | {hora}")
                    enviar_volta(carro, voltas[carro], tempo, hora)

            if MOSTRAR_JANELA:
                # Reduz só a cópia exibida; a detecção acima usou o quadro inteiro.
                escala = LARGURA_JANELA / largura
                tela = cv2.resize(frame, None, fx=escala, fy=escala,
                                  interpolation=cv2.INTER_AREA)
                if ids is not None:
                    for canto in cantos:
                        pontos = ((canto[0] + (x0, 0)) * escala).astype(int)
                        cv2.polylines(tela, [pontos], True, (0, 255, 0), 2)
                meio = int(largura / 2 * escala)
                cv2.line(tela, (meio, 0), (meio, tela.shape[0]), (0, 0, 255), 1)
                cv2.putText(tela, f"{agora:.2f} s", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
                cv2.imshow("Camera", tela)
                if not janela_ajustada:
                    # Com WINDOW_NORMAL a janela não segue o tamanho da imagem:
                    # define o tamanho inicial uma vez (depois dá para arrastar).
                    cv2.resizeWindow("Camera", tela.shape[1], tela.shape[0])
                    janela_ajustada = True
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        cv2.destroyAllWindows()

    print(f"\nAnalisados {numero_quadro} quadros ({numero_quadro / fps:.1f} s de vídeo).")
    if not voltas:
        print("Nenhuma volta completa encontrada.")
    for carro in sorted(voltas):
        print(f"Carro {carro}: {voltas[carro]} volta(s)")
    return voltas


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python analisar_video.py <arquivo_de_video>")
    analisar_video(sys.argv[1])

"""Grava um vídeo da câmera com exposição fixa, para analisar depois com test_video.py.

A exposição fica "gravada" no vídeo: para comparar exposições, grave um vídeo para cada valor.
O nome do arquivo registra a exposição usada (ex.: videos/exp-7_153012.avi).

Teclas:  r = começa/para de gravar   q = sair
"""
import time
from datetime import datetime
from pathlib import Path

import cv2

CAMERA = 0
LARGURA, ALTURA = 1280, 720
EXPOSICAO = -7          # mais negativo = mais escuro e MENOS borrão (DirectShow: -13 a 0)
PASTA_VIDEOS = Path(__file__).resolve().parent / "videos"


def abrir_camera():
    """Mesmas configurações de teste_imagens.py."""
    cap = cv2.VideoCapture(CAMERA, cv2.CAP_DSHOW)
    if not cap.isOpened():
        raise SystemExit(f"Não foi possível abrir a câmera {CAMERA}.")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, LARGURA)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, ALTURA)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)
    cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
    cap.set(cv2.CAP_PROP_EXPOSURE, EXPOSICAO)
    return cap


def medir_fps(cap, aquecimento=2.0, duracao=2.0):
    """Mede o FPS real da câmera (o valor informado pelo driver costuma estar errado).

    Os primeiros segundos são descartados: logo depois de abrir, a câmera ainda está se
    ajustando e entrega frames mais devagar, o que deixava o vídeo em câmera lenta.
    """
    fim = time.perf_counter() + aquecimento
    while time.perf_counter() < fim:
        cap.read()
    n = 0
    inicio = time.perf_counter()
    while time.perf_counter() - inicio < duracao:
        cap.read()
        n += 1
    return n / (time.perf_counter() - inicio)


def parar(gravador, tempos, n_frames, inicio_gravacao, fps):
    """Fecha os arquivos e avisa se o FPS real ficou diferente do gravado no vídeo."""
    gravador.release()
    tempos.close()
    duracao = time.perf_counter() - inicio_gravacao
    fps_real = n_frames / duracao if duracao > 0 else 0
    print(f"Gravação parada: {n_frames} frames em {duracao:.1f}s = {fps_real:.1f} FPS reais "
          f"(vídeo marcado com {fps:.1f} FPS)")
    if fps and abs(fps_real - fps) / fps > 0.05:
        print("  Atenção: FPS real diferente do marcado. O vídeo vai tocar em velocidade errada num "
              "player, mas o test_video.py usa o .csv de tempos e mede certo.")


def main():
    cap = abrir_camera()
    largura = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    altura = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = medir_fps(cap)
    print(f"Câmera: {largura}x{altura}  {fps:.1f} FPS reais  exposição {cap.get(cv2.CAP_PROP_EXPOSURE)}")
    print("r = gravar/parar   q = sair")

    PASTA_VIDEOS.mkdir(exist_ok=True)
    gravador = None
    tempos = None  # arquivo .csv com o instante de captura de cada frame
    try:
        while True:
            ret, frame = cap.read()
            agora = time.perf_counter()
            if not ret:
                break
            if gravador is not None:
                gravador.write(frame)
                tempos.write(f"{n_frames},{agora - inicio_gravacao:.4f}\n")
                n_frames += 1

            tela = frame.copy()
            if gravador is not None:
                cv2.circle(tela, (30, 30), 12, (0, 0, 255), -1)
                cv2.putText(tela, "REC", (50, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
            cv2.putText(tela, f"exp {EXPOSICAO}", (10, altura - 15),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            cv2.imshow("Gravar", tela)

            tecla = cv2.waitKey(1) & 0xFF
            if tecla == ord("q"):
                break
            if tecla == ord("r"):
                if gravador is None:
                    nome = PASTA_VIDEOS / f"exp{EXPOSICAO}_{datetime.now():%H%M%S}.avi"
                    gravador = cv2.VideoWriter(str(nome), cv2.VideoWriter_fourcc(*"MJPG"),
                                               fps, (largura, altura))
                    tempos = open(nome.with_suffix(".csv"), "w", encoding="utf-8")
                    tempos.write("Frame,Tempo_s\n")
                    n_frames = 0
                    inicio_gravacao = time.perf_counter()
                    print("Gravando", nome)
                else:
                    parar(gravador, tempos, n_frames, inicio_gravacao, fps)
                    gravador = tempos = None
    finally:
        if gravador is not None:
            parar(gravador, tempos, n_frames, inicio_gravacao, fps)
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

"""Cronometra as voltas com várias câmeras RTSP ao mesmo tempo (redundância).

Cada câmera tem uma thread de leitura (LeitorCamera) e uma de detecção, com o
próprio cronômetro, e envia as voltas ao servidor com o campo "camera" dizendo de
qual câmera elas vieram. Se uma câmera cair, as outras continuam.
Aperte q (ou Ctrl+C) para sair.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

# Opções equivalentes ao comando ffplay do professor (baixo atraso, UDP).
# Precisam estar definidas antes de abrir a câmera. Valem para todas as câmeras.
os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
    "rtsp_transport;udp|fflags;nobuffer|flags;low_delay|avioflags;direct"
)

import cv2

# Nome enviado ao servidor -> variável de ambiente com a URL RTSP da câmera.
# A URL contém a senha da câmera: por isso ela fica fora do código. Exemplo:
#   export CAMERA_URL_1='rtsp://usuario:senha@192.168.29.3:8554/hevc'
#   export CAMERA_URL_2='rtsp://usuario:senha@192.168.29.4:8554/hevc'
# Câmeras com a variável vazia são puladas.
CAMERAS = {
    "rtsp_1": "CAMERA_URL_1",
    "rtsp_2": "CAMERA_URL_2",
}
FAIXA = 1.0
TEMPO_MINIMO_VOLTA = 1.5
INTERVALO_MAXIMO = 0.25
MOSTRAR_JANELA = True
# Largura da imagem exibida na tela (a detecção continua usando o quadro original).
LARGURA_JANELA = 1280
ESPERA_RECONEXAO = 1.0
# O servidor deste computador escuta na rede, mas a câmera fala com ele por aqui.
URL_VOLTAS = "http://172.18.193.39:8000/voltas"


def enviar_volta(camera, carro, volta, tempo, hora):
    corpo = json.dumps({
        "metodo": "Video_ArUco",
        "camera": camera,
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
        print(f"[{camera}] Não foi possível enviar a volta:", erro)


def abrir_camera(nome, url):
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        return None
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    print(f"[{nome}] Câmera:", cap.get(cv2.CAP_PROP_FRAME_WIDTH), "x",
        cap.get(cv2.CAP_PROP_FRAME_HEIGHT), "a", cap.get(cv2.CAP_PROP_FPS), "FPS")
    return cap


class LeitorCamera:
    """Lê uma câmera numa thread e guarda só o quadro mais recente.

    Faz o papel do -framedrop do ffplay: se o processamento ficar mais lento
    que o vídeo, os quadros velhos são descartados e o atraso não se acumula.
    Se a conexão cair, tenta reabrir a câmera.
    """

    def __init__(self, nome, url):
        self.nome = nome
        self._url = url
        self._condicao = threading.Condition()
        self._frame = None
        self._instante = 0.0
        self._numero = 0
        self._rodando = True
        self._thread = threading.Thread(target=self._ler, name=f"leitor_{nome}", daemon=True)
        self._thread.start()

    def _ler(self):
        cap = None
        while self._rodando:
            if cap is None:
                cap = abrir_camera(self.nome, self._url)
                if cap is None:
                    print(f"[{self.nome}] Não foi possível abrir a câmera. Tentando de novo...")
                    time.sleep(ESPERA_RECONEXAO)
                    continue

            ret, frame = cap.read()
            instante = time.perf_counter()
            if not ret:
                print(f"[{self.nome}] Conexão com a câmera perdida. Reconectando...")
                cap.release()
                cap = None
                time.sleep(ESPERA_RECONEXAO)
                continue

            with self._condicao:
                self._frame = frame
                self._instante = instante
                self._numero += 1
                self._condicao.notify()

        if cap is not None:
            cap.release()

    def proximo(self, ultimo_numero, timeout=1.0):
        """Espera um quadro mais novo que ultimo_numero.

        Retorna (numero, frame, instante_da_captura) ou None se não chegar nada.
        """
        with self._condicao:
            if not self._condicao.wait_for(
                lambda: self._numero != ultimo_numero, timeout=timeout
            ):
                return None
            return self._numero, self._frame, self._instante

    def parar(self):
        self._rodando = False
        self._thread.join(timeout=2)


def detectar_camera(leitor, telas, trava, parar):
    """Detecta os marcadores de uma câmera e envia as voltas. Roda numa thread.

    A imagem reduzida e anotada vai para telas[nome]; quem mostra na tela é a
    thread principal.
    """
    nome = leitor.nome
    dicionario = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    detector = cv2.aruco.ArucoDetector(dicionario, cv2.aruco.DetectorParameters())
    # Estado próprio desta câmera: cada uma tem o seu cronômetro.
    anterior = {}
    inicio_volta = {}
    voltas = {}

    numero = 0
    while not parar.is_set():
        quadro = leitor.proximo(numero)
        if quadro is None:
            continue  # sem imagem nova (câmera reconectando)
        numero, frame, agora = quadro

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
                hora = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                tempo = f"{duracao:.4f}"
                print(f"[{nome}] Carro {carro} | volta {voltas[carro]} | {tempo} s | {hora}")
                enviar_volta(nome, carro, voltas[carro], tempo, hora)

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
            with trava:
                telas[nome] = tela


def main():
    urls = {}
    for nome, variavel in CAMERAS.items():
        url = os.environ.get(variavel)
        if url:
            urls[nome] = url
        else:
            print(f"[{nome}] Variável {variavel} não definida: câmera pulada.")
    if not urls:
        raise SystemExit(
            "Defina as variáveis com o endereço RTSP das câmeras, por exemplo:\n"
            + "\n".join(f"  export {variavel}='rtsp://usuario:senha@IP:8554/hevc'"
                        for variavel in CAMERAS.values())
        )

    telas = {}                  # nome da câmera -> última imagem anotada
    trava = threading.Lock()
    parar = threading.Event()
    leitores = [LeitorCamera(nome, url) for nome, url in urls.items()]
    threads = [
        threading.Thread(target=detectar_camera, args=(leitor, telas, trava, parar),
                         name=f"detector_{leitor.nome}", daemon=True)
        for leitor in leitores
    ]
    for thread in threads:
        thread.start()

    janelas_ajustadas = set()
    try:
        while True:
            if not MOSTRAR_JANELA:
                time.sleep(0.2)
                continue
            # namedWindow, imshow e waitKey ficam sempre na thread principal.
            with trava:
                novas = dict(telas)
                telas.clear()
            for nome, tela in novas.items():
                janela = f"Camera {nome}"
                if nome not in janelas_ajustadas:
                    # Janela redimensionável com o mouse (afeta só a exibição).
                    # Com WINDOW_NORMAL a janela não segue o tamanho da imagem:
                    # define o tamanho inicial uma vez (depois dá para arrastar).
                    cv2.namedWindow(janela, cv2.WINDOW_NORMAL)
                    cv2.resizeWindow(janela, tela.shape[1], tela.shape[0])
                    janelas_ajustadas.add(nome)
                cv2.imshow(janela, tela)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    except KeyboardInterrupt:
        pass
    finally:
        parar.set()
        for thread in threads:
            thread.join(timeout=2)
        for leitor in leitores:
            leitor.parar()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

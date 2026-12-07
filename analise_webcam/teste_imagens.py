"""Cronometra as voltas com várias webcams ao mesmo tempo (redundância).

Cada webcam roda numa thread própria, com o próprio cronômetro, e envia as voltas
ao servidor com o campo "camera" dizendo de qual câmera elas vieram.
Se uma câmera falhar, as outras continuam. Aperte q (ou Ctrl+C) para sair.
"""
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
import cv2

# Configuração usada por todas as câmeras, a não ser que a câmera mude o valor em CAMERAS.
PADRAO = {
    "largura": 640,
    "altura": 360,
    "fps": 60,                   # não aplicado (veja abrir_camera)
    "exposicao": -4,             # mais negativo = mais escuro e menos borrão (DirectShow: -13 a 0)
    "faixa": 0.8,                # fração da largura analisada (1.0 = imagem inteira)
    "tempo_minimo_volta": 1.5,   # s; cruzamentos mais próximos que isso são ignorados
    "intervalo_maximo": 0.25,    # s; detecções mais afastadas que isso não formam um cruzamento
}

# Nome enviado ao servidor -> configuração da câmera.
# "indice" (número da webcam no computador) é obrigatório; o resto é opcional
# e, se faltar, vem de PADRAO.
CAMERAS = {
    "webcam_1": {
        "indice": 1,
        "largura": 640,
        "altura": 360,
        "exposicao": -4,
        "faixa": 0.8,
        "tempo_minimo_volta": 1.5,
        "intervalo_maximo": 0.25,
    },
    "webcam_2": {
        "indice": 2,
        "largura": 640,
        "altura": 360,
        "exposicao": -7,
        "faixa": 0.8,
        "tempo_minimo_volta": 1.5,
        "intervalo_maximo": 0.25,
        # Exemplo: esta câmera fica num lugar mais claro.
        # "exposicao": -6,
    },
}
MOSTRAR_JANELA = True
# O servidor deste computador escuta na rede, mas a câmera fala com ele por aqui.
URL_VOLTAS = "http://172.18.193.39:8000/voltas"

# Abre uma câmera de cada vez: o DirectShow pode falhar se duas abrirem juntas.
trava_abertura = threading.Lock()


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


def configuracoes():
    """Junta PADRAO com o que cada câmera mudou. Recusa nomes de opção errados."""
    resultado = {}
    for nome, propria in CAMERAS.items():
        if "indice" not in propria:
            raise SystemExit(f"[{nome}] Falta o \"indice\" da webcam em CAMERAS.")
        desconhecidas = set(propria) - set(PADRAO) - {"indice"}
        if desconhecidas:
            raise SystemExit(f"[{nome}] Opção desconhecida em CAMERAS: {', '.join(sorted(desconhecidas))}. "
                             f"Opções válidas: indice, {', '.join(PADRAO)}.")
        resultado[nome] = {**PADRAO, **propria}
    return resultado


def abrir_camera(nome, cfg):
    """Abre a webcam. Devolve None se não conseguir (as outras câmeras continuam)."""
    with trava_abertura:
        cap = cv2.VideoCapture(cfg["indice"], cv2.CAP_DSHOW)
        if not cap.isOpened():
            print(f"[{nome}] Não foi possível abrir a câmera {cfg['indice']}.")
            return None
        #cap.set(cv2.CAP_PROP_FPS, cfg["fps"])
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg["largura"])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg["altura"])
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25)
        cap.set(cv2.CAP_PROP_EXPOSURE, cfg["exposicao"])
        print(f"[{nome}] Câmera {cfg['indice']}:", cap.get(cv2.CAP_PROP_FRAME_WIDTH), "x",
            cap.get(cv2.CAP_PROP_FRAME_HEIGHT), "a", cap.get(cv2.CAP_PROP_FPS), "FPS,",
            "exposição", cap.get(cv2.CAP_PROP_EXPOSURE), "| faixa", cfg["faixa"],
            "| tempo mínimo", cfg["tempo_minimo_volta"], "s | intervalo máximo",
            cfg["intervalo_maximo"], "s")
    return cap


def rodar_camera(nome, cfg, telas, trava, parar):
    """Lê uma webcam, detecta os marcadores e envia as voltas. Roda numa thread.

    A imagem anotada vai para telas[nome]; quem mostra na tela é a thread principal.
    """
    cap = abrir_camera(nome, cfg)
    if cap is None:
        return
    faixa = cfg["faixa"]
    tempo_minimo_volta = cfg["tempo_minimo_volta"]
    intervalo_maximo = cfg["intervalo_maximo"]

    dicionario = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    detector = cv2.aruco.ArucoDetector(dicionario, cv2.aruco.DetectorParameters())
    # Estado próprio desta câmera: cada uma tem o seu cronômetro.
    anterior = {}
    inicio_volta = {}
    voltas = {}

    try:
        while not parar.is_set():
            ret, frame = cap.read()
            agora = time.perf_counter()
            if not ret:
                print(f"[{nome}] A câmera parou de enviar imagens.")
                break

            largura = frame.shape[1]
            x0 = int(largura * (1 - faixa) / 2)
            linha_x = largura / 2 - x0
            cinza = cv2.cvtColor(frame[:, x0:largura - x0], cv2.COLOR_BGR2GRAY)
            cantos, ids, _ = detector.detectMarkers(cinza)

            if ids is not None:
                for canto, carro in zip(cantos, ids.ravel().tolist()):
                    x = float(canto[0][:, 0].mean())
                    antes = anterior.get(carro)
                    anterior[carro] = (x, agora)

                    if antes is None or agora - antes[1] > intervalo_maximo:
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
                    if duracao <= tempo_minimo_volta:
                        continue  # não reinicia o cronômetro

                    inicio_volta[carro] = t
                    voltas[carro] += 1
                    hora = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                    tempo = f"{duracao:.4f}"
                    print(f"[{nome}] Carro {carro} | volta {voltas[carro]} | {tempo} s | {hora}")
                    enviar_volta(nome, carro, voltas[carro], tempo, hora)

            if MOSTRAR_JANELA:
                if ids is not None:
                    for canto in cantos:
                        pontos = canto[0].astype(int) + (x0, 0)
                        cv2.polylines(frame, [pontos], True, (0, 255, 0), 2)
                cv2.line(frame, (largura // 2, 0), (largura // 2, frame.shape[0]), (0, 0, 255), 1)
                with trava:
                    telas[nome] = frame
    finally:
        cap.release()


def main():
    cfgs = configuracoes()
    telas = {}                  # nome da câmera -> última imagem anotada
    trava = threading.Lock()
    parar = threading.Event()
    threads = [
        threading.Thread(target=rodar_camera, args=(nome, cfg, telas, trava, parar),
                         name=nome, daemon=True)
        for nome, cfg in cfgs.items()
    ]
    for thread in threads:
        thread.start()

    try:
        # Termina quando todas as câmeras pararem ou quando apertar q.
        while any(thread.is_alive() for thread in threads):
            if not MOSTRAR_JANELA:
                time.sleep(0.2)
                continue
            # imshow e waitKey ficam sempre na thread principal.
            with trava:
                novas = dict(telas)
                telas.clear()
            for nome, tela in novas.items():
                cv2.imshow(f"Camera {nome}", tela)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    except KeyboardInterrupt:
        pass
    finally:
        parar.set()
        for thread in threads:
            thread.join(timeout=2)
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

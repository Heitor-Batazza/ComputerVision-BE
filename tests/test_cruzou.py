import analise_webcam.test_video as video
from analise_webcam.test_video import cruzou


def test_cruzou_nos_dois_sentidos():
    video.DIRECAO = "ambas"
    assert cruzou(0, 10, 5) is True
    assert cruzou(10, 0, 5) is True
    assert cruzou(0, 1, 5) is False


def test_cruzou_so_da_esquerda_para_a_direita():
    video.DIRECAO = "esq_dir"
    assert cruzou(0, 10, 5) is True
    assert cruzou(10, 0, 5) is False
    video.DIRECAO = "ambas"
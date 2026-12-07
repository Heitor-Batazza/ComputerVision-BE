-- Esquema do banco das voltas.
-- Pode ser executado várias vezes: IF NOT EXISTS não recria o que já existe.

-- Uma sessão = uma execução do detector (do momento em que abre a câmera até fechar).
CREATE TABLE IF NOT EXISTS sessoes (
    id          SERIAL PRIMARY KEY,
    metodo      TEXT        NOT NULL,               -- ex.: 'Video_ArUco'
    inicio      TIMESTAMPTZ NOT NULL DEFAULT now(),
    fim         TIMESTAMPTZ,                         -- NULL = sessão ainda aberta
    arquivo_csv TEXT                                 -- CSV gerado ao encerrar
);

-- Cada volta pertence a uma sessão e a uma câmera.
-- Duas câmeras podem registrar a mesma volta do mesmo carro.
CREATE TABLE IF NOT EXISTS voltas (
    id          SERIAL PRIMARY KEY,
    -- ON DELETE CASCADE: apagar uma sessão apaga as voltas dela
    sessao_id   INTEGER      NOT NULL REFERENCES sessoes(id) ON DELETE CASCADE,
    camera      TEXT         NOT NULL DEFAULT '',    -- ex.: 'webcam_1', 'rtsp_2'
    carro       INTEGER      NOT NULL,               -- ID do marcador ArUco
    volta       INTEGER      NOT NULL,               -- 1, 2, 3...
    tempo_s     NUMERIC(8,4) NOT NULL CHECK (tempo_s > 0),
    horario     TEXT         NOT NULL,               -- hora da volta enviada pelo detector
    recebida_em TIMESTAMPTZ  NOT NULL DEFAULT now(), -- hora em que chegou ao banco
    -- A mesma volta do mesmo carro não entra duas vezes na mesma câmera.
    CONSTRAINT voltas_sessao_id_camera_carro_volta_key UNIQUE (sessao_id, camera, carro, volta)
);

-- Bancos já criados não ganham coluna nova com CREATE TABLE IF NOT EXISTS.
ALTER TABLE voltas ADD COLUMN IF NOT EXISTS camera TEXT NOT NULL DEFAULT '';

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'voltas_sessao_id_carro_volta_key'
          AND conrelid = 'voltas'::regclass
    ) THEN
        ALTER TABLE voltas DROP CONSTRAINT voltas_sessao_id_carro_volta_key;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'voltas_sessao_id_camera_carro_volta_key'
          AND conrelid = 'voltas'::regclass
    ) THEN
        ALTER TABLE voltas
            ADD CONSTRAINT voltas_sessao_id_camera_carro_volta_key
            UNIQUE (sessao_id, camera, carro, volta);
    END IF;
END $$;

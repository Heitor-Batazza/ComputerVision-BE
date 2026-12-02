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

-- Cada volta pertence a uma sessão.
CREATE TABLE IF NOT EXISTS voltas (
    id          SERIAL PRIMARY KEY,
    -- ON DELETE CASCADE: apagar uma sessão apaga as voltas dela
    sessao_id   INTEGER      NOT NULL REFERENCES sessoes(id) ON DELETE CASCADE,
    carro       INTEGER      NOT NULL,               -- ID do marcador ArUco
    volta       INTEGER      NOT NULL,               -- 1, 2, 3...
    tempo_s     NUMERIC(8,4) NOT NULL CHECK (tempo_s > 0),
    horario     TEXT         NOT NULL,               -- hora da volta enviada pelo detector
    recebida_em TIMESTAMPTZ  NOT NULL DEFAULT now(), -- hora em que chegou ao banco
    -- A mesma volta do mesmo carro não entra duas vezes na sessão (ex.: reenvio após falha
    -- de rede). Isso também cria um índice começando por sessao_id, que deixa rápida a
    -- busca "voltas da sessão X".
    UNIQUE (sessao_id, carro, volta)
);

# Plano de arquitetura: sessões de corrida com PostgreSQL + Docker

## Objetivo

Guardar as voltas num banco de dados **enquanto o detector da câmera estiver rodando** e, quando ele
parar, **exportar aquela sessão para um CSV**. O servidor e o banco passam a rodar em **Docker**.

Decisões já tomadas (dá para rediscutir):

| Tema | Escolha |
|---|---|
| Banco de dados | **PostgreSQL**, num container |
| Quem abre/fecha a sessão | **O script da câmera**: abre ao iniciar, fecha ao sair (tecla `q`, Ctrl+C ou erro) |
| O que vai para o Docker | **API (FastAPI) + banco + painel web** |
| O que fica fora do Docker | **O detector (OpenCV)**, rodando direto no Windows |

O detector fica fora porque o Docker Desktop no Windows não acessa bem a webcam USB nem abre as
janelas do OpenCV (`cv2.imshow`). Ele conversa com o servidor pela rede, como já faz hoje.

---

## Como está hoje

```
detector (OpenCV)  ──POST /voltas (JSON)──▶  servidor/servidor.py (FastAPI)  ──▶ lista na memória
  teste_imagens.py        (webcam)                                          └─▶ data/resultados_video.csv
  teste_camera_rtsp.py    (câmera RTSP da escola)       ▲
  analisar_video.py       (vídeo gravado)               │ GET /voltas a cada 1 s
                                               web/painel.html + web/cliente.js
```

Problemas:

1. **O envio trava a câmera.** `enviar_volta()` faz o HTTP dentro do loop da câmera, com timeout
   de 0,5 s. Se o servidor estiver desligado, o loop fica parado até 0,5 s a cada volta e perde
   frames, que é justamente o que importa para detectar o carro.
2. **Não existe sessão.** Todas as corridas caem no mesmo CSV, e a lista na memória some quando o
   servidor reinicia.
3. **`enviar_volta()` está copiada nos 3 detectores.**
4. **O painel usa um IP fixo** (`172.18.0.35`) dentro do `cliente.js`.

---

## Arquitetura proposta

```
Windows (fora do Docker)                  Docker compose
┌──────────────────────┐   HTTP    ┌──────────────────────────┐    SQL    ┌────────────┐
│ detector (OpenCV)    │ ────────▶ │ api  (FastAPI :8000)     │ ────────▶ │ db         │
│  teste_imagens.py    │           │  /sessoes  /voltas       │           │ PostgreSQL │
│  teste_camera_rtsp   │           │  serve o painel em "/"   │           │ (volume)   │
│  analisar_video.py   │           │  exporta CSV → ./data    │           └────────────┘
│  └ cronometro.py     │           └──────────────────────────┘
│    (fila + thread)   │                  ▲ GET /voltas/atual
└──────────────────────┘           navegador (painel)
```

### Fluxo de uma corrida

1. O detector inicia e chama `POST /sessoes`, que cria uma linha em `sessoes` e devolve o `id`.
2. A cada volta, o detector coloca a volta numa **fila**. Uma thread envia em segundo plano com
   `POST /voltas` (com o `sessao_id`), e o servidor insere a linha em `voltas`. O loop da câmera
   nunca espera a rede.
3. O painel mostra a sessão aberta com `GET /voltas/atual`.
4. O detector termina e chama `POST /sessoes/{id}/fim`. O servidor grava o horário de fim e gera
   `data/sessao_{id}_{data}.csv`.
5. Se o detector travar sem fechar a sessão, a próxima execução fecha a sessão antiga e exporta o
   CSV dela.
6. Se o servidor cair durante a corrida, as voltas vão para `data/backup_<sessao>.csv` no
   computador do detector e nada se perde.

### Banco de dados (`db/schema.sql`)

```sql
CREATE TABLE sessoes (
    id          SERIAL PRIMARY KEY,
    metodo      TEXT NOT NULL,                 -- ex.: 'Video_ArUco'
    inicio      TIMESTAMPTZ NOT NULL DEFAULT now(),
    fim         TIMESTAMPTZ,                   -- NULL = sessão aberta
    arquivo_csv TEXT
);

CREATE TABLE voltas (
    id          SERIAL PRIMARY KEY,
    sessao_id   INT NOT NULL REFERENCES sessoes(id),
    carro       INT NOT NULL,
    volta       INT NOT NULL,
    tempo_s     NUMERIC(8,4) NOT NULL,
    horario     TEXT NOT NULL,                 -- hora da volta enviada pelo detector
    recebida_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

O SQL é escrito à mão (biblioteca `psycopg` 3, sem ORM), para praticar.

### API (`servidor/servidor.py`)

| Método e rota | O que faz |
|---|---|
| `POST /sessoes` `{metodo}` | Fecha sessões abertas do mesmo método, cria uma nova e devolve `id` |
| `POST /sessoes/{id}/fim` | Grava `fim`, exporta o CSV e devolve o nome do arquivo |
| `POST /voltas` | Mesmo JSON de hoje + `sessao_id`. Sem `sessao_id`, usa a última sessão aberta (compatível com scripts antigos) |
| `GET /voltas/atual` | Voltas da sessão aberta mais recente (usado pelo painel) |
| `GET /voltas` | Mantido |
| `GET /sessoes` | Lista as sessões |
| `GET /sessoes/{id}/csv` | Baixa o CSV de uma sessão |
| `GET /` | Serve o painel (`web/`). Acaba o IP fixo e o problema de CORS |

O CSV mantém as colunas atuais: `Horario,Metodo,Carro_ID,Volta,Tempo_s`.

---

## Arquivos

### Novos

- **`docker-compose.yml`**
  - `db`: imagem `postgres:17`, volume `pgdata` (os dados sobrevivem ao `docker compose down`),
    healthcheck, `db/schema.sql` montado em `/docker-entrypoint-initdb.d/` (cria as tabelas na 1ª vez).
  - `api`: build de `servidor/`, porta `8000`, `DATABASE_URL` por variável de ambiente,
    `./data` montado em `/app/data` (os CSV aparecem na pasta do projeto), sobe depois que o `db`
    estiver saudável.
- **`db/schema.sql`**: as tabelas acima.
- **`servidor/Dockerfile`**: `python:3.13-slim`, instala `servidor/requirements.txt`, roda uvicorn.
- **`servidor/requirements.txt`**: `fastapi`, `uvicorn`, `psycopg[binary]`. O OpenCV não entra no
  container.
- **`.env.example`**: `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`. Cada um copia para `.env`,
  que fica no `.gitignore` (a senha não vai para o GitHub).
- **`cronometro.py`**: cliente usado pelos detectores.
  ```python
  with Cronometro("Video_ArUco") as c:      # abre a sessão
      ...
      c.enviar_volta(carro, volta, tempo, hora)   # não bloqueia
  # ao sair do with: esvazia a fila e fecha a sessão (mesmo com erro ou Ctrl+C)
  ```
  O endereço do servidor vem de `SERVIDOR_URL` (padrão `http://127.0.0.1:8000`).

### Modificados

- **`servidor/servidor.py`**: troca a lista na memória e o `gravar_volta()` por SQL; novas rotas.
- **`web/cliente.js`**: `fetch("/voltas/atual")` com URL relativa; mostra o nº da sessão.
- **`teste_imagens.py`, `teste_camera_rtsp.py`, `analisar_video.py`**: apagam a `enviar_volta()`
  copiada e usam `Cronometro` em volta do loop.
- **`servidor/cliente.py`**: abre uma sessão, envia 3 voltas de teste e fecha.
- **`.gitignore`**: acrescentar `.env` e `videos/`.

---

## Ordem sugerida de implementação

1. `db/schema.sql` + `docker-compose.yml` só com o `db`, e testar com `psql`.
2. Novo `servidor.py` com as rotas + `Dockerfile` + serviço `api` no compose.
3. `servidor/cliente.py` atualizado, para testar a API sem câmera.
4. `cronometro.py` + migrar `analisar_video.py` (dá para testar com um vídeo gravado).
5. Migrar `teste_imagens.py` e `teste_camera_rtsp.py`.
6. Ajustar o painel (`cliente.js`).

As etapas 1–3 (Docker/banco/API) e 4–5 (detectores) podem ser feitas em paralelo por pessoas
diferentes, desde que o formato das rotas acima seja respeitado.

---

## Como testar

Pré-requisito: **Docker Desktop** instalado no Windows.

1. `docker compose up -d --build`, depois `curl http://127.0.0.1:8000/health` deve responder `ok`.
2. `python servidor/cliente.py` cria uma sessão, envia 3 voltas e fecha. Conferir
   `data/sessao_1_*.csv`.
3. `docker compose exec db psql -U <usuario> -d <banco> -c "select * from voltas;"` deve mostrar
   as voltas no banco.
4. Abrir `http://127.0.0.1:8000/`: o painel atualiza durante a sessão.
5. `python analisar_video.py <video>` (ou `teste_imagens.py` com a webcam): a sessão abre, as
   voltas aparecem no painel e, ao sair com `q`, o CSV é gerado.
6. Parar a API no meio (`docker compose stop api`) com o detector rodando: o loop não pode travar,
   e as voltas devem ir para `data/backup_*.csv`.
7. `docker compose down` e `up` de novo: as sessões antigas continuam no banco.

Para acessar de outro computador da rede, usar `http://<ip-do-pc-com-docker>:8000/` e liberar a
porta 8000 no firewall do Windows.

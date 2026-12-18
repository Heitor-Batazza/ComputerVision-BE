const tabelas = [
    {
        titulo: document.getElementById("titulo-camera-1"),
        linhas: document.getElementById("linhas-camera-1"),
    },
    {
        titulo: document.getElementById("titulo-camera-2"),
        linhas: document.getElementById("linhas-camera-2"),
    },
];

function comparar(a, b) {
    if (a.volta !== b.volta) return b.volta - a.volta;
    if (a.horario === "--" && b.horario === "--") return a.carro - b.carro;
    if (a.horario === "--") return 1;
    if (b.horario === "--") return -1;
    if (a.horario !== b.horario) return a.horario < b.horario ? -1 : 1;
    return a.carro - b.carro;
}

function nomesCameras(voltas) {
    const nomes = new Set();
    for (const volta of voltas) {
        if (volta.metodo !== "Video_ArUco" || !volta.camera) continue;
        nomes.add(volta.camera);
    }
    return [...nomes].sort();
}

function placar(voltas, camera) {
    const porCarro = new Map();
    for (const id of [0, 1, 2]) {
        porCarro.set(id, { carro: id, volta: 0, ultimo: "--", horario: "--" });
    }

    for (const volta of voltas) {
        if (volta.metodo !== "Video_ArUco" || volta.camera !== camera) continue;
        if (!porCarro.has(volta.voiture)) {
            porCarro.set(volta.voiture, {
                carro: volta.voiture,
                volta: 0,
                ultimo: "--",
                horario: "--",
            });
        }
        const atual = porCarro.get(volta.voiture);
        if (volta.tour > atual.volta) {
            atual.volta = volta.tour;
            atual.ultimo = volta.tempo;
            atual.horario = volta.heure;
        }
    }

    return [...porCarro.values()].sort(comparar);
}

function desenhar(linhas, carros) {
    linhas.replaceChildren();
    for (const carro of carros) {
        const tr = document.createElement("tr");
        for (const campo of ["carro", "volta", "ultimo", "horario"]) {
            const td = document.createElement("td");
            td.textContent = carro[campo];
            tr.appendChild(td);
        }
        linhas.appendChild(tr);
    }
}

async function atualizar() {
    try {
        const resposta = await fetch("http://127.0.0.1:8000/voltas");
        if (!resposta.ok) return;
        const voltas = await resposta.json();
        const nomes = nomesCameras(voltas);
        tabelas.forEach((tabela, indice) => {
            const nome = nomes[indice];
            tabela.titulo.textContent = nome || `Caméra ${indice + 1}`;
            desenhar(tabela.linhas, placar(voltas, nome || ""));
        });
    } catch {
        // O servidor pode estar desligado. A tabela fica como está.
    }
}

atualizar();
setInterval(atualizar, 1000);

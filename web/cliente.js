// Mesmos nomes aceitos em servidor/servidor.py (METODOS).
const METODOS = ["Video_ArUco", "YOLO"];
const CARROS = [0, 1, 2];
const painel = document.getElementById("metodos");

function comparar(a, b) {
    if (a.volta !== b.volta) return b.volta - a.volta;
    if (a.horario === "--" && b.horario === "--") return a.carro - b.carro;
    if (a.horario === "--") return 1;
    if (b.horario === "--") return -1;
    if (a.horario !== b.horario) return a.horario < b.horario ? -1 : 1;
    return a.carro - b.carro;
}

function camerasDoMetodo(voltas, metodo) {
    const nomes = new Set();
    for (const volta of voltas) {
        if (volta.metodo !== metodo || !volta.camera) continue;
        nomes.add(volta.camera);
    }
    const lista = [...nomes].sort();
    return lista.length ? lista : [""];
}

function placar(voltas, metodo, camera) {
    const porCarro = new Map();
    for (const id of CARROS) {
        porCarro.set(id, { carro: id, volta: 0, ultimo: "--", horario: "--" });
    }

    for (const volta of voltas) {
        if (volta.metodo !== metodo || volta.camera !== camera) continue;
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

function tabela(carros, camera) {
    const bloco = document.createElement("div");
    if (camera) {
        const subtitulo = document.createElement("h2");
        subtitulo.textContent = camera;
        bloco.appendChild(subtitulo);
    }
    const table = document.createElement("table");
    const cabecalho = document.createElement("thead");
    const linhaCabecalho = document.createElement("tr");
    for (const titulo of ["Voiture", "Tour", "Dernier tour", "Heure"]) {
        const th = document.createElement("th");
        th.textContent = titulo;
        linhaCabecalho.appendChild(th);
    }
    cabecalho.appendChild(linhaCabecalho);
    const linhas = document.createElement("tbody");
    desenhar(linhas, carros);
    table.append(cabecalho, linhas);
    bloco.appendChild(table);
    return bloco;
}

function desenharPainel(voltas) {
    painel.replaceChildren();
    for (const metodo of METODOS) {
        const section = document.createElement("section");
        section.className = "metodo";
        const titulo = document.createElement("h1");
        titulo.textContent = metodo;
        section.appendChild(titulo);
        for (const camera of camerasDoMetodo(voltas, metodo)) {
            section.appendChild(tabela(placar(voltas, metodo, camera), camera));
        }
        painel.appendChild(section);
    }
}

async function atualizar() {
    try {
        const resposta = await fetch("http://127.0.0.1:8000/voltas");
        if (!resposta.ok) return;
        desenharPainel(await resposta.json());
    } catch {
        // O servidor pode estar desligado. A tabela fica como está.
    }
}

desenharPainel([]);
atualizar();
setInterval(atualizar, 1000);

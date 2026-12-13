const VIEWS = [
  "view-home",
  "view-single-setup",
  "view-single-ready",
  "view-single-card",
  "view-single-end",
  "view-multi-entry",
  "view-multi-lobby",
  "view-multi-game",
  "view-multi-end",
];
function mostrarVista(id) {
  VIEWS.forEach((v) => {
    document.getElementById(v).classList.toggle("hidden", v !== id);
  });
}

function mezclar(lista) {
  const arr = [...lista];
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

// Estado del Modo 1 (Un solo celular)
const single = {
  jugadores: [],
  puntajes: {},
  turnoIdx: 0,
  mazo: [],
  actual: null,
  categoria: "Todas",
};

async function cargarCategorias() {
  const res = await fetch("/api/categorias");
  const data = await res.json();
  const select = document.getElementById("single-categoria");
  select.innerHTML = `<option value="Todas">Todas las categorías</option>`;
  data.categorias.forEach((cat) => {
    const opt = document.createElement("option");
    opt.value = cat;
    opt.textContent = cat;
    select.appendChild(opt);
  });
}

function renderJugadoresLocales() {
  const cont = document.getElementById("single-players-chips");
  cont.innerHTML = single.jugadores
    .map(
      (nombre, idx) => `
      <span class="chip">
        ${nombre}
        <button type="button" onclick="quitarJugadorLocal(${idx})">×</button>
      </span>`
    )
    .join("");
}

window.quitarJugadorLocal = function (idx) {
  single.jugadores.splice(idx, 1);
  renderJugadoresLocales();
};

function agregarJugadorLocal() {
  const input = document.getElementById("single-player-input");
  const nombre = input.value.trim();
  if (!nombre) return;
  if (!single.jugadores.includes(nombre)) {
    single.jugadores.push(nombre);
    renderJugadoresLocales();
  }
  input.value = "";
  input.focus();
}

async function iniciarModoLocal() {
  const errEl = document.getElementById("single-error");
  errEl.textContent = "";
  single.categoria = document.getElementById("single-categoria").value;

  const res = await fetch(`/api/personajes?categoria=${encodeURIComponent(single.categoria)}`);
  const data = await res.json();

  if (!data.personajes || data.personajes.length === 0) {
    errEl.textContent = "No hay personajes en esta categoría. Sube algunos primero.";
    return;
  }

  single.mazo = mezclar(data.personajes);
  single.turnoIdx = 0;
  single.puntajes = {};
  single.jugadores.forEach((j) => (single.puntajes[j] = 0));

  prepararSiguienteTurnoLocal();
}

function jugadorActualLocal() {
  if (single.jugadores.length === 0) return null;
  return single.jugadores[single.turnoIdx % single.jugadores.length];
}

function prepararSiguienteTurnoLocal() {
  if (single.mazo.length === 0) {
    mostrarFinLocal();
    return;
  }

  const jugador = jugadorActualLocal();
  document.getElementById("single-turn-title").textContent = jugador
    ? `Turno de ${jugador}`
    : "Siguiente personaje";
  document.getElementById("single-ready-remaining").textContent =
    `Quedan ${single.mazo.length} personaje${single.mazo.length === 1 ? "" : "s"}`;

  mostrarVista("view-single-ready");
}

function revelarPersonajeLocal() {
  single.actual = single.mazo.shift();
  const jugador = jugadorActualLocal();

  document.getElementById("single-card-player").textContent = jugador
    ? `Adivina: ${jugador}`
    : "Adivina el personaje";
  document.getElementById("single-card-remaining").textContent =
    `Quedan ${single.mazo.length} más`;
  document.getElementById("single-card-img").src = `/uploads/${single.actual.imagen}`;
  document.getElementById("single-card-name").textContent = single.actual.nombre;

  mostrarVista("view-single-card");
}

function adivinoLocal() {
  const jugador = jugadorActualLocal();
  if (jugador) {
    single.puntajes[jugador] = (single.puntajes[jugador] || 0) + 1;
    single.turnoIdx++;
  }
  single.actual = null;
  prepararSiguienteTurnoLocal();
}

function saltarLocal() {
  // Devuelve el personaje al final del mazo para que pueda salir después
  if (single.actual) {
    single.mazo.push(single.actual);
    single.actual = null;
  }
  if (single.mazo.length > 0) {
    revelarPersonajeLocal();
  }
}

function mostrarFinLocal() {
  const lista = document.getElementById("single-score-list");
  if (single.jugadores.length > 0) {
    const ordenados = [...single.jugadores].sort(
      (a, b) => (single.puntajes[b] || 0) - (single.puntajes[a] || 0)
    );
    lista.innerHTML = ordenados
      .map((j) => `<li><strong>${j}</strong><span>${single.puntajes[j] || 0} pts</span></li>`)
      .join("");
  } else {
    lista.innerHTML = "";
  }
  mostrarVista("view-single-end");
}

window.terminarPartidaLocal = function () {
  mostrarVista("view-single-setup");
};

// Eventos
document.getElementById("btn-mode-single").addEventListener("click", async () => {
  await cargarCategorias();
  mostrarVista("view-single-setup");
});

document.getElementById("btn-add-player").addEventListener("click", agregarJugadorLocal);
document.getElementById("single-player-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    agregarJugadorLocal();
  }
});

document.getElementById("btn-start-single").addEventListener("click", iniciarModoLocal);
document.getElementById("btn-reveal-card").addEventListener("click", revelarPersonajeLocal);
document.getElementById("btn-single-guessed").addEventListener("click", adivinoLocal);
document.getElementById("btn-single-skip").addEventListener("click", saltarLocal);
document.getElementById("btn-single-replay").addEventListener("click", iniciarModoLocal);

// --- Modo 2: Varios celulares (Salas + WebSocket) ---
const multi = {
  ws: null,
  codigo: null,
  estado: null,
};

async function cargarCategoriasMulti(seleccionada = "Todas") {
  const res = await fetch("/api/categorias");
  const data = await res.json();
  const select = document.getElementById("multi-categoria");
  select.innerHTML = `<option value="Todas">Todas las categorías</option>`;
  data.categorias.forEach((cat) => {
    const opt = document.createElement("option");
    opt.value = cat;
    opt.textContent = cat;
    select.appendChild(opt);
  });
  select.value = seleccionada;
}

function conectarSala(codigo, nombre) {
  const errEl = document.getElementById("multi-entry-error");
  errEl.textContent = "";

  if (multi.ws) {
    multi.ws.close();
    multi.ws = null;
  }

  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const url = `${proto}//${location.host}/ws/${encodeURIComponent(codigo)}?nombre=${encodeURIComponent(nombre)}`;
  const ws = new WebSocket(url);
  multi.ws = ws;
  multi.codigo = codigo.toUpperCase();

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.tipo === "error") {
      document.getElementById("lobby-error").textContent = msg.mensaje;
      return;
    }
    if (msg.tipo === "estado") {
      multi.estado = msg;
      renderEstadoMulti(msg);
    }
  };

  ws.onclose = (event) => {
    if (event.code === 4004) {
      errEl.textContent = "No existe ninguna sala con ese código.";
      mostrarVista("view-multi-entry");
    }
  };
}

function enviarAccion(payload) {
  if (multi.ws && multi.ws.readyState === WebSocket.OPEN) {
    multi.ws.send(JSON.stringify(payload));
  }
}

function renderEstadoMulti(st) {
  document.getElementById("lobby-error").textContent = st.aviso || "";

  if (st.estado === "lobby") {
    document.getElementById("lobby-code").textContent = st.codigo;
    document.getElementById("lobby-count").textContent = st.jugadores.length;

    const ul = document.getElementById("lobby-players");
    ul.innerHTML = st.jugadores
      .map(
        (j) => `
        <li>
          <span>${j.nombre}${j.id === st.tu_id ? " (Tú)" : ""}</span>
          ${j.es_host ? '<span class="host-tag">Anfitrión</span>' : ""}
        </li>`
      )
      .join("");

    const catWrap = document.getElementById("lobby-cat-wrapper");
    const catRead = document.getElementById("lobby-cat-readonly");
    const startBtn = document.getElementById("btn-start-multi");
    const waitMsg = document.getElementById("lobby-wait-msg");

    if (st.eres_host) {
      catWrap.classList.remove("hidden");
      catRead.textContent = "";
      startBtn.classList.remove("hidden");
      waitMsg.classList.add("hidden");
      cargarCategoriasMulti(st.categoria);
    } else {
      catWrap.classList.add("hidden");
      catRead.textContent = `Categoría elegida: ${st.categoria}`;
      startBtn.classList.add("hidden");
      waitMsg.classList.remove("hidden");
    }

    mostrarVista("view-multi-lobby");
    return;
  }

  if (st.estado === "jugando") {
    document.getElementById("game-room-label").textContent = `Sala ${st.codigo}`;
    document.getElementById("game-remaining").textContent =
      `Quedan ${st.restantes} personaje${st.restantes === 1 ? "" : "s"}`;

    const guesserView = document.getElementById("game-guesser-view");
    const cluesView = document.getElementById("game-clues-view");
    const hostControls = document.getElementById("game-host-controls");

    hostControls.classList.toggle("hidden", !st.eres_host);

    if (st.es_tu_turno) {
      guesserView.classList.remove("hidden");
      cluesView.classList.add("hidden");
    } else {
      guesserView.classList.add("hidden");
      cluesView.classList.remove("hidden");
      document.getElementById("game-current-guesser").textContent = st.adivinador;
      if (st.personaje) {
        document.getElementById("game-card-img").src = `/uploads/${st.personaje.imagen}`;
        document.getElementById("game-card-name").textContent = st.personaje.nombre;
      }
    }

    mostrarVista("view-multi-game");
    return;
  }

  if (st.estado === "terminado") {
    const ordenados = [...st.jugadores].sort((a, b) => b.puntos - a.puntos);
    document.getElementById("multi-score-list").innerHTML = ordenados
      .map((j) => `<li><strong>${j.nombre}</strong><span>${j.puntos} pts</span></li>`)
      .join("");
    document.getElementById("btn-multi-replay").classList.toggle("hidden", !st.eres_host);
    mostrarVista("view-multi-end");
  }
}

window.salirSala = function () {
  if (multi.ws) {
    multi.ws.close();
    multi.ws = null;
  }
  multi.codigo = null;
  history.replaceState({}, "", "/");
  mostrarVista("view-home");
};

document.getElementById("btn-mode-multi").addEventListener("click", () => {
  document.getElementById("multi-entry-error").textContent = "";
  mostrarVista("view-multi-entry");
});

document.getElementById("btn-create-room").addEventListener("click", async () => {
  const nombre = document.getElementById("multi-nombre").value.trim();
  const errEl = document.getElementById("multi-entry-error");
  if (!nombre) {
    errEl.textContent = "Escribe tu nombre primero.";
    return;
  }
  const res = await fetch("/api/salas", { method: "POST" });
  const data = await res.json();
  conectarSala(data.codigo, nombre);
});

document.getElementById("btn-join-room").addEventListener("click", async () => {
  const nombre = document.getElementById("multi-nombre").value.trim();
  const codigo = document.getElementById("multi-codigo").value.trim().toUpperCase();
  const errEl = document.getElementById("multi-entry-error");
  if (!nombre || codigo.length !== 4) {
    errEl.textContent = "Escribe tu nombre y un código de 4 letras.";
    return;
  }
  const res = await fetch(`/api/salas/${encodeURIComponent(codigo)}`);
  if (!res.ok) {
    errEl.textContent = "No se encontró esa sala.";
    return;
  }
  conectarSala(codigo, nombre);
});

document.getElementById("multi-categoria").addEventListener("change", (e) => {
  enviarAccion({ accion: "cambiar_categoria", categoria: e.target.value });
});

document.getElementById("btn-start-multi").addEventListener("click", () => {
  enviarAccion({ accion: "iniciar" });
});

document.getElementById("btn-multi-guessed").addEventListener("click", () => {
  enviarAccion({ accion: "adivino" });
});

document.getElementById("btn-multi-skip").addEventListener("click", () => {
  enviarAccion({ accion: "saltar" });
});

document.getElementById("btn-back-lobby").addEventListener("click", () => {
  enviarAccion({ accion: "volver_lobby" });
});

document.getElementById("btn-multi-replay").addEventListener("click", () => {
  enviarAccion({ accion: "iniciar" });
});

document.getElementById("btn-copy-link").addEventListener("click", async () => {
  if (!multi.codigo) return;
  const link = `${location.origin}/?sala=${multi.codigo}`;
  await navigator.clipboard.writeText(link);
  const fb = document.getElementById("copy-feedback");
  fb.textContent = "¡Enlace copiado!";
  setTimeout(() => (fb.textContent = ""), 2000);
});

// Si alguien entra con ?sala=XXXX, abre directo la pantalla de unirse
(function detectarSalaEnUrl() {
  const params = new URLSearchParams(location.search);
  const salaUrl = params.get("sala");
  if (salaUrl) {
    document.getElementById("multi-codigo").value = salaUrl.toUpperCase().slice(0, 4);
    mostrarVista("view-multi-entry");
  }
})();
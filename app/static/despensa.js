// Despensa: los alimentos del usuario con sus macros por 100 g o por unidad (1 huevo, 1 cucharada...).
// Se rellena sola con lo que se apunta en el Diario (desde la app o desde Claude) y aquí se puede
// buscar, cambiar la ración y los valores de cada alimento, añadir uno a mano o borrarlo.
// Usa API_BASE y el fetch con JWT de index.html y los estilos nx-* de dashboard360.js.
(function () {
    const esc = (t) => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const tr = (texto) => (window.t ? window.t(texto) : texto);
    const r1 = (x) => Math.round((x || 0) * 10) / 10;
    const normal = (t) => String(t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

    // Opcionales: grasas saturadas (de las grasas), azúcares y fibra (de los carbohidratos)
    const EXTRAS = [
        { k: "sat", campo: "saturadas", nombre: "Saturadas" },
        { k: "azu", campo: "azucares", nombre: "Azúcares" },
        { k: "fib", campo: "fibra", nombre: "Fibra" }
    ];

    let alimentos = [];
    let editando = null; // { id|null, modo: "g"|"u" }

    async function cargarDespensa() {
        const cont = document.getElementById("despensaList");
        try {
            const res = await fetch(`${API_BASE}/despensa`);
            if (!res.ok) throw new Error(res.status);
            alimentos = await res.json();
            pintarDespensa();
        } catch (e) {
            console.error("Error cargando despensa", e);
            if (cont) cont.innerHTML = `<p class="font-mono text-[11px] text-center text-rose-400 py-3">${ico("error")} <span>No se pudo cargar la despensa.</span></p>`;
        }
    }

    function valores(kcal, p, c, g) {
        return `${Math.round(kcal || 0)} kcal · P ${r1(p)}g · C ${r1(c)}g · G ${r1(g)}g`;
    }

    // «Saturadas 2 g · Azúcares 5 g · Fibra 3 g» con los que se sepan (vacío si ninguno)
    function valoresExtra(a, sufijo) {
        return EXTRAS.filter(x => a[`${x.campo}${sufijo}`] != null)
            .map(x => `<span>${x.nombre}</span> ${r1(a[`${x.campo}${sufijo}`])} g`).join(" · ");
    }

    function pintarDespensa() {
        const cont = document.getElementById("despensaList");
        if (!cont) return;
        const q = normal(document.getElementById("despensa-buscar")?.value).trim();
        const lista = alimentos.filter(a => !q || q.split(/\s+/).every(p => normal(a.nombre).includes(p)));
        if (!alimentos.length) {
            cont.innerHTML = '<p class="font-mono text-[11px] text-center text-zinc-500 py-3">Tu despensa está vacía. Se irá llenando con lo que apuntes en el Diario.</p>';
            return;
        }
        if (!lista.length) {
            cont.innerHTML = '<p class="font-mono text-[11px] text-center text-zinc-500 py-3">Ningún alimento coincide con la búsqueda.</p>';
            return;
        }
        cont.innerHTML = lista.map(a => {
            const extra = valoresExtra(a, a.unidad ? "_unidad" : "_100g");
            return `
            <div role="button" tabindex="0" onclick="abrirAlimentoDespensa('${esc(a.id)}')" onkeydown="if (event.key === 'Enter') abrirAlimentoDespensa('${esc(a.id)}')"
                 class="p-3 bg-canvas border border-panelBorder hover:border-matcha/60 rounded-xl flex justify-between items-center gap-2 font-mono text-[11px] cursor-pointer transition">
                <div class="min-w-0">
                    <span class="text-zinc-200 font-semibold block truncate" translate="no">${esc(a.nombre)}</span>
                    ${a.unidad
                        ? `<span class="text-zinc-500 text-[9px]"><span translate="no">1 ${esc(tr(a.unidad))}</span>${a.gramos_unidad ? ` (${r1(a.gramos_unidad)} g)` : ""}: <span>${valores(a.calorias_unidad, a.proteinas_unidad, a.carbohidratos_unidad, a.grasas_unidad)}</span></span>`
                        : `<span class="text-zinc-500 text-[9px]">Por 100 g: ${valores(a.calorias_100g, a.proteinas_100g, a.carbohidratos_100g, a.grasas_100g)}</span>`}
                    ${extra ? `<span class="text-zinc-500 text-[9px] block">${extra}</span>` : ""}
                </div>
                <span class="shrink-0 text-[9px] uppercase border border-panelBorder text-zinc-400 px-1.5 py-0.5 rounded" translate="no">${a.unidad ? esc(tr(a.unidad)) : "100 g"}</span>
            </div>`;
        }).join("");
    }

    // ---------- HOJA PARA AÑADIR O EDITAR UN ALIMENTO ----------
    function campo(id, etiqueta, valor, extra = "") {
        return `<label class="text-[10px] nx-muted space-y-1 block">${etiqueta}
            <input id="${id}" type="number" inputmode="decimal" min="0" step="0.1" value="${valor ?? ""}" class="nx-input text-center" ${extra}></label>`;
    }

    // Fila de opcionales bajo los 4 valores: saturadas, azúcares y fibra
    function camposExtra(pre, a, sufijo) {
        return `
                    <div class="grid grid-cols-3 gap-1.5">
                        ${EXTRAS.map(x => campo(`${pre}-${x.k}`, x.nombre, a?.[`${x.campo}${sufijo}`], 'placeholder="—"')).join("")}
                    </div>`;
    }

    function abrirAlimentoDespensa(id) {
        cerrarAlimentoDespensa();
        const a = alimentos.find(x => String(x.id) === String(id)) || null;
        editando = { id: a ? a.id : null, modo: a && a.unidad ? "u" : "g", alimento: a };
        const ov = document.createElement("div");
        ov.id = "dp-hoja";
        ov.className = "nx-overlay";
        ov.onclick = (e) => { if (e.target === ov) cerrarAlimentoDespensa(); };
        ov.innerHTML = `
            <form class="nx-sheet space-y-4" onsubmit="event.preventDefault(); guardarAlimentoDespensa()">
                <div class="flex justify-between items-center">
                    <h3 class="font-display font-semibold text-base">${a ? "Editar alimento" : "Nuevo alimento"}</h3>
                    <button type="button" class="nx-muted text-lg" onclick="cerrarAlimentoDespensa()" aria-label="Cerrar">${ico("cerrar")}</button>
                </div>
                <label class="text-[10px] nx-muted space-y-1 block">Nombre del alimento
                    <input id="dp-nombre" required maxlength="120" value="${esc(a ? a.nombre : "")}" class="nx-input font-semibold" translate="no"></label>
                <div class="space-y-1">
                    <span class="text-[10px] nx-muted block">Tamaño de ración</span>
                    <div class="grid grid-cols-2 gap-2">
                        <button type="button" id="dp-modo-g" onclick="cambiarModoDespensa('g')" class="nx-btn">100 g</button>
                        <button type="button" id="dp-modo-u" onclick="cambiarModoDespensa('u')" class="nx-btn">Por unidad</button>
                    </div>
                    <p class="text-[10px] nx-muted">Por unidad: 1 huevo es 1 huevo, pese lo que pese. Útil para huevos, cucharadas, rebanadas, piezas de fruta...</p>
                </div>
                <div id="dp-unidad" class="grid grid-cols-2 gap-2">
                    <label class="text-[10px] nx-muted space-y-1 block">Unidad
                        <input id="dp-unidad-nombre" maxlength="30" placeholder="huevo, cucharada…" value="${esc(a?.unidad || "")}" class="nx-input" translate="no"></label>
                    ${campo("dp-gramos-unidad", "Gramos por unidad (opcional)", a?.gramos_unidad, 'oninput="desdeGramosUnidad()"')}
                </div>
                <div id="dp-valores-u" class="space-y-1">
                    <span class="text-[10px] nx-muted block">Valores por unidad</span>
                    <div class="grid grid-cols-4 gap-1.5">
                        ${campo("dp-u-kcal", "kcal", a?.calorias_unidad)}${campo("dp-u-prot", "Prot", a?.proteinas_unidad)}${campo("dp-u-carb", "Carbs", a?.carbohidratos_unidad)}${campo("dp-u-gras", "Grasas", a?.grasas_unidad)}
                    </div>
                    ${camposExtra("dp-u", a, "_unidad")}
                </div>
                <div id="dp-valores-g" class="space-y-1">
                    <span class="text-[10px] nx-muted block">Valores por 100 g</span>
                    <div class="grid grid-cols-4 gap-1.5">
                        ${campo("dp-g-kcal", "kcal", a?.calorias_100g)}${campo("dp-g-prot", "Prot", a?.proteinas_100g)}${campo("dp-g-carb", "Carbs", a?.carbohidratos_100g)}${campo("dp-g-gras", "Grasas", a?.grasas_100g)}
                    </div>
                    ${camposExtra("dp-g", a, "_100g")}
                    <p class="text-[10px] nx-muted">Saturadas, azúcares y fibra son opcionales: saturadas de las grasas; azúcares y fibra de los carbohidratos.</p>
                </div>
                <p id="dp-error" class="text-[11px] text-rose-400 hidden"></p>
                <div class="flex gap-2">
                    ${a ? `<button type="button" class="nx-btn nx-btn-ghost flex-1" onclick="eliminarAlimentoDespensa()">${ico("papelera")} Eliminar</button>` : ""}
                    <button type="submit" class="nx-btn nx-btn-primary flex-[2]">Guardar</button>
                </div>
            </form>`;
        document.body.appendChild(ov);
        pintarModoDespensa();
        document.getElementById("dp-nombre").focus();
    }

    function pintarModoDespensa() {
        const u = editando.modo === "u";
        document.getElementById("dp-modo-g").className = `nx-btn ${u ? "nx-btn-ghost" : "nx-btn-primary"}`;
        document.getElementById("dp-modo-u").className = `nx-btn ${u ? "nx-btn-primary" : "nx-btn-ghost"}`;
        document.getElementById("dp-unidad").classList.toggle("hidden", !u);
        document.getElementById("dp-valores-u").classList.toggle("hidden", !u);
    }

    function cambiarModoDespensa(modo) {
        editando.modo = modo;
        pintarModoDespensa();
        if (modo === "u") {
            document.getElementById("dp-unidad-nombre").focus();
            desdeGramosUnidad();
        }
    }

    // Con el peso de una unidad y los valores por 100 g, los de la unidad se rellenan solos (si están vacíos)
    function desdeGramosUnidad() {
        const g = parseFloat(document.getElementById("dp-gramos-unidad").value);
        if (!(g > 0)) return;
        for (const k of ["kcal", "prot", "carb", "gras", "sat", "azu", "fib"]) {
            const v100 = parseFloat(document.getElementById(`dp-g-${k}`).value);
            const campoU = document.getElementById(`dp-u-${k}`);
            if (!isNaN(v100) && (campoU.value === "" || campoU.dataset.auto === "1")) {
                campoU.value = r1(v100 * g / 100);
                campoU.dataset.auto = "1";
            }
        }
    }

    function cerrarAlimentoDespensa() {
        document.getElementById("dp-hoja")?.remove();
        editando = null;
    }

    async function guardarAlimentoDespensa() {
        const num = (id) => { const v = parseFloat(document.getElementById(id).value); return isNaN(v) ? null : v; };
        const error = document.getElementById("dp-error");
        const u = editando.modo === "u";
        const unidad = document.getElementById("dp-unidad-nombre").value.trim();
        if (u && !unidad) {
            error.textContent = tr("Escribe la unidad: huevo, cucharada, rebanada...");
            error.classList.remove("hidden");
            return;
        }
        const datos = {
            nombre: document.getElementById("dp-nombre").value.trim(),
            cantidad_gramos: editando.alimento ? editando.alimento.cantidad_gramos : 0,
            calorias_100g: num("dp-g-kcal") || 0, proteinas_100g: num("dp-g-prot") || 0,
            carbohidratos_100g: num("dp-g-carb") || 0, grasas_100g: num("dp-g-gras") || 0,
            unidad: u ? unidad : null,
            gramos_unidad: u ? num("dp-gramos-unidad") : null,
            calorias_unidad: u ? num("dp-u-kcal") : null, proteinas_unidad: u ? num("dp-u-prot") : null,
            carbohidratos_unidad: u ? num("dp-u-carb") : null, grasas_unidad: u ? num("dp-u-gras") : null
        };
        // Opcionales: vacíos = no se saben
        for (const x of EXTRAS) {
            datos[`${x.campo}_100g`] = num(`dp-g-${x.k}`);
            datos[`${x.campo}_unidad`] = u ? num(`dp-u-${x.k}`) : null;
        }
        try {
            const res = await fetch(editando.id ? `${API_BASE}/despensa/${encodeURIComponent(editando.id)}` : `${API_BASE}/despensa`, {
                method: editando.id ? "PUT" : "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(datos)
            });
            if (!res.ok) throw new Error(res.status);
        } catch (e) {
            error.textContent = tr("No se pudo guardar. Revisa los valores y vuelve a intentarlo.");
            error.classList.remove("hidden");
            return;
        }
        cerrarAlimentoDespensa();
        cargarDespensa();
    }

    async function eliminarAlimentoDespensa() {
        if (!editando?.id || !confirm("¿Deseas eliminar este alimento de tu despensa?")) return;
        const res = await fetch(`${API_BASE}/pantry/${encodeURIComponent(editando.id)}`, { method: "DELETE" });
        if (res.ok) {
            cerrarAlimentoDespensa();
            cargarDespensa();
        }
    }

    Object.assign(window, {
        cargarDespensa, pintarDespensa, abrirAlimentoDespensa, cerrarAlimentoDespensa, cambiarModoDespensa,
        desdeGramosUnidad, guardarAlimentoDespensa, eliminarAlimentoDespensa
    });
})();

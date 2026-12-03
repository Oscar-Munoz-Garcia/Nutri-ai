// Platos (pestaña 02): cada plato se hace de dos formas.
//  - Con ingredientes: buscas pollo, arroz, aceite... con sus gramos (o unidades) y los macros se suman solos.
//  - Con macros a mano (p. ej. «Puré de mi abuela»): con tres de los cuatro valores (kcal, proteínas, carbos,
//    grasas) se calcula el que falta, como en los planes.
// Usa API_BASE y el fetch con JWT de index.html, abrirModoCocina de dashboard360.js y los estilos nx-*.
(function () {
    const esc = (t) => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const tr = (texto) => (window.t ? window.t(texto) : texto);
    const r1 = (x) => Math.round((x || 0) * 10) / 10;
    const ingles = () => window.idiomaActual?.() === "en";
    const MACROS = ["kcal", "prot", "carb", "gras"];
    const KCAL_G = { prot: 4, carb: 4, gras: 9 };

    let platos = [];
    let plato = null;        // plato que se está creando o editando
    let temporizador = null;
    let busqueda = 0;

    // ---------- LISTA ----------
    async function cargarRecetas() {
        const cont = document.getElementById("recetasList");
        try {
            const res = await fetch(`${API_BASE}/recetas`);
            if (!res.ok) throw new Error(res.status);
            platos = await res.json();
        } catch (e) {
            if (cont) cont.innerHTML = `<p class="font-mono text-[11px] text-center text-rose-400 py-4">${ico("error")} <span>No se pudieron cargar los platos.</span></p>`;
            return;
        }
        pintarPlatos();
    }

    function textoIngrediente(i) {
        if (i.unidad && i.cantidad) return `${r1(i.cantidad)} ${tr(i.unidad)}`;
        return i.cantidad_gramos ? `${r1(i.cantidad_gramos)} g` : "";
    }

    function pintarPlatos() {
        const cont = document.getElementById("recetasList");
        if (!cont) return;
        if (!platos.length) {
            cont.innerHTML = '<p class="font-mono text-[11px] text-center text-zinc-500 py-4">Aún no tienes platos. Crea uno con sus ingredientes o con sus macros a mano.</p>';
            return;
        }
        cont.innerHTML = platos.map(p => `
            <div class="p-4 bg-canvas border-l-2 border-l-matcha border border-panelBorder rounded-xl space-y-3">
                <div class="flex justify-between items-start gap-2">
                    <div class="min-w-0">
                        <h4 class="font-display font-bold text-sm text-zinc-100" translate="no">${esc(p.nombre)}</h4>
                        ${p.descripcion ? `<p class="text-[11px] text-zinc-400 mt-0.5">${esc(p.descripcion)}</p>` : ""}
                    </div>
                    <span class="shrink-0 font-mono text-xs bg-matchaDark text-matcha border border-matcha/30 px-2 py-0.5 rounded font-semibold">${Math.round(p.calorias_totales)} kcal</span>
                </div>
                ${p.ingredientes && p.ingredientes.length ? `
                <p class="font-mono text-[10px] text-zinc-400" translate="no">${p.ingredientes.map(i => `${esc(i.nombre)}${textoIngrediente(i) ? ` ${esc(textoIngrediente(i))}` : ""}`).join(" · ")}</p>` : `
                <p class="font-mono text-[10px] text-zinc-500">Macros a mano</p>`}
                <div class="flex gap-3 font-mono text-[10px] text-zinc-400 border-t border-panelBorder pt-2">
                    <span>PROT: <strong class="text-zinc-200">${r1(p.proteinas_totales)}g</strong></span>
                    <span>CARBS: <strong class="text-zinc-200">${r1(p.carbohidratos_totales)}g</strong></span>
                    <span>GRASAS: <strong class="text-zinc-200">${r1(p.grasas_totales)}g</strong></span>
                </div>
                <div class="flex gap-2">
                    <button onclick="abrirPlato('${esc(p.id)}')" class="flex-1 py-2 bg-panel border border-panelBorder hover:border-matcha text-zinc-200 font-mono text-[11px] font-semibold rounded uppercase transition">${ico("editar")} Editar</button>
                    ${p.pasos && p.pasos.length ? `<button onclick="abrirModoCocina('${esc(p.id)}')" class="flex-1 py-2 bg-panel border border-panelBorder hover:border-matcha text-zinc-200 font-mono text-[11px] font-semibold rounded uppercase transition">${ico("chef")} Modo cocina</button>` : ""}
                </div>
            </div>`).join("");
    }

    // ---------- CREAR / EDITAR ----------
    // Un ingrediente guardado (macros de su cantidad) pasa a fila editable con sus valores por 100 g o por unidad
    function filaDesdeGuardado(i) {
        const tot = { kcal: i.calorias || 0, prot: i.proteinas || 0, carb: i.carbohidratos || 0, gras: i.grasas || 0 };
        if (i.unidad && i.cantidad) {
            return {
                nombre: i.nombre, modo: "u", cantidad: i.cantidad, gramos: i.cantidad_gramos || 0,
                unidad: { unidad: i.unidad, gramos: i.cantidad_gramos ? i.cantidad_gramos / i.cantidad : null, por: dividir(tot, i.cantidad) },
                por100: i.cantidad_gramos ? dividir(tot, i.cantidad_gramos / 100) : null
            };
        }
        return { nombre: i.nombre, modo: "g", gramos: i.cantidad_gramos || 100, cantidad: 1, unidad: null,
                 por100: i.cantidad_gramos ? dividir(tot, i.cantidad_gramos / 100) : tot };
    }

    function dividir(m, d) {
        return Object.fromEntries(MACROS.map(k => [k, d > 0 ? m[k] / d : 0]));
    }

    function macrosFila(f) {
        if (f.modo === "u" && f.unidad) return Object.fromEntries(MACROS.map(k => [k, (f.unidad.por[k] || 0) * (parseFloat(f.cantidad) || 0)]));
        const base = f.por100 || { kcal: 0, prot: 0, carb: 0, gras: 0 };
        return Object.fromEntries(MACROS.map(k => [k, (base[k] || 0) * (parseFloat(f.gramos) || 0) / 100]));
    }

    function totalIngredientes() {
        return plato.ingredientes.map(macrosFila).reduce((s, m) => Object.fromEntries(MACROS.map(k => [k, s[k] + m[k]])),
            { kcal: 0, prot: 0, carb: 0, gras: 0 });
    }

    function abrirPlato(id) {
        cerrarPlato();
        const p = id ? platos.find(x => String(x.id) === String(id)) : null;
        const ingredientes = p?.ingredientes || [];
        const conMacros = ingredientes.length && ingredientes.every(i => i.calorias != null && i.proteinas != null && i.carbohidratos != null && i.grasas != null);
        plato = {
            id: p ? p.id : null,
            modo: !p || conMacros ? "ing" : "manual",
            ingredientes: conMacros ? ingredientes.map(filaDesdeGuardado) : [],
            // Ingredientes antiguos (solo nombre y gramos) se conservan para la lista de la compra
            antiguos: !conMacros ? ingredientes : [],
            manual: p ? { kcal: p.calorias_totales, prot: p.proteinas_totales, carb: p.carbohidratos_totales, gras: p.grasas_totales }
                      : { kcal: null, prot: null, carb: null, gras: null },
            resultados: []
        };

        const ov = document.createElement("div");
        ov.id = "pl-hoja";
        ov.className = "nx-overlay";
        ov.onclick = (e) => { if (e.target === ov) cerrarPlato(); };
        ov.innerHTML = `
            <form class="nx-sheet space-y-4" onsubmit="event.preventDefault(); guardarPlato()">
                <div class="flex justify-between items-center">
                    <h3 class="font-display font-semibold text-base">${p ? "Editar plato" : "Nuevo plato"}</h3>
                    <button type="button" class="nx-muted text-lg" onclick="cerrarPlato()" aria-label="Cerrar">${ico("cerrar")}</button>
                </div>
                <label class="text-[10px] nx-muted space-y-1 block">Nombre del plato
                    <input id="pl-nombre" required maxlength="80" value="${esc(p ? p.nombre : "")}" placeholder="Pollo con arroz, Puré de mi abuela…" class="nx-input font-semibold" translate="no"></label>
                <div class="grid grid-cols-2 gap-2">
                    <button type="button" id="pl-modo-ing" onclick="cambiarModoPlato('ing')" class="nx-btn">Con ingredientes</button>
                    <button type="button" id="pl-modo-manual" onclick="cambiarModoPlato('manual')" class="nx-btn">Macros a mano</button>
                </div>

                <div id="pl-bloque-ing" class="space-y-2">
                    <input id="pl-buscar" type="search" autocomplete="off" class="nx-input" placeholder="Añade un ingrediente: pollo, arroz, aceite…" oninput="buscarIngredientePlato(this.value)">
                    <div id="pl-resultados" class="space-y-1.5"></div>
                    <div id="pl-ingredientes" class="space-y-2"></div>
                </div>

                <div id="pl-bloque-manual" class="space-y-1.5">
                    <span class="text-[10px] nx-muted block">Valores del plato entero. Con tres de los cuatro, el que falta se calcula solo.</span>
                    <div class="grid grid-cols-4 gap-1.5">
                        ${MACROS.map(k => `<label class="text-[9px] nx-muted text-center">${{ kcal: "kcal", prot: "Prot", carb: "Carbs", gras: "Grasas" }[k]}
                            <input id="pl-m-${k}" type="number" inputmode="decimal" min="0" step="0.1" value="${plato.manual[k] ?? ""}" oninput="cambiarManualPlato('${k}', this.value)" class="nx-input text-center !px-1"></label>`).join("")}
                    </div>
                </div>

                <div id="pl-total" class="nx-stat"></div>

                <details class="text-[11px]">
                    <summary class="nx-muted cursor-pointer">Más detalles (descripción, pasos para el modo cocina…)</summary>
                    <div class="space-y-2 pt-2">
                        <input id="pl-desc" maxlength="300" value="${esc(p?.descripcion || "")}" placeholder="Descripción" class="nx-input">
                        <textarea id="pl-pasos" rows="3" placeholder="Pasos, uno por línea («5 min» crea un temporizador)" class="nx-input">${esc((p?.pasos || []).join("\n"))}</textarea>
                        <div class="grid grid-cols-2 gap-2">
                            <input id="pl-tiempo" type="number" min="1" value="${p?.tiempo_preparacion_min || 15}" placeholder="Minutos" class="nx-input" aria-label="Tiempo (min)">
                            <input id="pl-utensilios" value="${esc((p?.utensilios_necesarios || []).join(", "))}" placeholder="Utensilios: sartén, horno…" class="nx-input">
                        </div>
                    </div>
                </details>

                <p id="pl-error" class="text-[11px] text-rose-400 hidden"></p>
                <div class="flex gap-2">
                    ${p ? `<button type="button" class="nx-btn nx-btn-ghost flex-1" onclick="eliminarPlato()">${ico("papelera")} Eliminar</button>` : ""}
                    <button type="submit" class="nx-btn nx-btn-primary flex-[2]">Guardar plato</button>
                </div>
            </form>`;
        document.body.appendChild(ov);
        pintarModoPlato();
        if (!p) document.getElementById("pl-nombre").focus();
    }

    function cerrarPlato() {
        document.getElementById("pl-hoja")?.remove();
        plato = null;
    }

    function cambiarModoPlato(modo) {
        if (!plato) return;
        // Al pasar a macros a mano se parte de lo que sumaban los ingredientes
        if (modo === "manual" && plato.modo === "ing" && plato.ingredientes.length) {
            const t = totalIngredientes();
            plato.manual = Object.fromEntries(MACROS.map(k => [k, r1(t[k])]));
            MACROS.forEach(k => { document.getElementById(`pl-m-${k}`).value = plato.manual[k]; });
        }
        plato.modo = modo;
        pintarModoPlato();
    }

    function pintarModoPlato() {
        const ing = plato.modo === "ing";
        document.getElementById("pl-modo-ing").className = `nx-btn ${ing ? "nx-btn-primary" : "nx-btn-ghost"}`;
        document.getElementById("pl-modo-manual").className = `nx-btn ${ing ? "nx-btn-ghost" : "nx-btn-primary"}`;
        document.getElementById("pl-bloque-ing").classList.toggle("hidden", !ing);
        document.getElementById("pl-bloque-manual").classList.toggle("hidden", ing);
        pintarIngredientesPlato();
    }

    function buscarIngredientePlato(texto) {
        clearTimeout(temporizador);
        const q = texto.trim();
        const cont = document.getElementById("pl-resultados");
        if (!q) { cont.innerHTML = ""; return; }
        temporizador = setTimeout(async () => {
            const n = ++busqueda;
            let lista = [];
            try {
                const res = await fetch(`${API_BASE}/alimentos/buscar?q=${encodeURIComponent(q)}`);
                if (res.ok) lista = (await res.json()).filter(a => !a.por_racion);
            } catch (e) { /* sin resultados */ }
            if (n !== busqueda || !plato) return;
            plato.resultados = lista;
            cont.innerHTML = lista.map((a, i) => `
                <button type="button" class="ca-resultado" onclick="elegirIngredientePlato(${i})">
                    <span class="block text-xs font-semibold" translate="no">${esc(ingles() && a.nombre_en ? a.nombre_en : a.nombre)}${a.origen === "despensa" ? ` <span class="nx-muted font-normal" title="${tr("En tu despensa")}">· ${ico("paquete")}</span>` : ""}</span>
                    <span class="text-[10px] nx-muted">${a.unidad
                        ? `<span translate="no">1 ${esc(tr(a.unidad))}</span>: ${Math.round(a.calorias_unidad)} kcal`
                        : `${tr("Por 100 g:")} ${Math.round(a.calorias_100g)} kcal`} · P ${r1(a.unidad ? a.proteinas_unidad : a.proteinas_100g)}g</span>
                </button>`).join("") || '<p class="text-[11px] nx-muted text-center">No está en tu despensa ni en la base. Añádelo primero en Despensa o usa «Macros a mano».</p>';
        }, 250);
    }

    function elegirIngredientePlato(i) {
        const a = plato?.resultados?.[i];
        if (!a) return;
        const por100 = { kcal: a.calorias_100g, prot: a.proteinas_100g, carb: a.carbohidratos_100g, gras: a.grasas_100g };
        const unidad = a.unidad ? { unidad: a.unidad, gramos: a.gramos_unidad,
            por: { kcal: a.calorias_unidad, prot: a.proteinas_unidad, carb: a.carbohidratos_unidad, gras: a.grasas_unidad } } : null;
        plato.ingredientes.push({ nombre: ingles() && a.nombre_en ? a.nombre_en : a.nombre, modo: unidad ? "u" : "g",
                                  gramos: 100, cantidad: 1, unidad, por100: (a.calorias_100g || a.proteinas_100g || a.carbohidratos_100g || a.grasas_100g) ? por100 : null });
        document.getElementById("pl-buscar").value = "";
        document.getElementById("pl-resultados").innerHTML = "";
        pintarIngredientesPlato();
        const campos = document.querySelectorAll("#pl-ingredientes [data-cantidad]");
        campos[campos.length - 1]?.select();
    }

    function pintarIngredientesPlato() {
        const cont = document.getElementById("pl-ingredientes");
        if (!cont || !plato) return;
        cont.innerHTML = plato.ingredientes.length ? plato.ingredientes.map((f, i) => {
            const m = macrosFila(f);
            const enUnidades = f.modo === "u";
            return `
            <div class="nx-stat space-y-1.5">
                <div class="flex items-center gap-2">
                    <span class="flex-1 min-w-0 text-sm font-semibold truncate" translate="no">${esc(f.nombre)}</span>
                    <input type="number" data-cantidad inputmode="decimal" min="0" step="${enUnidades ? 0.5 : 1}" value="${enUnidades ? f.cantidad : f.gramos}"
                           oninput="cambiarCantidadIngrediente(${i}, this.value)" class="nx-input text-center font-semibold !w-20 shrink-0">
                    ${f.unidad && f.por100 ? `<select onchange="cambiarRacionIngrediente(${i}, this.value)" class="nx-input !w-auto shrink-0" aria-label="Ración">
                            <option value="g" ${enUnidades ? "" : "selected"}>g</option>
                            <option value="u" ${enUnidades ? "selected" : ""} translate="no">${esc(tr(f.unidad.unidad))}</option></select>`
                        : `<span class="text-xs nx-muted shrink-0 w-12" translate="no">${enUnidades ? esc(tr(f.unidad.unidad)) : "g"}</span>`}
                    <button type="button" class="nx-muted text-sm px-1" onclick="quitarIngredientePlato(${i})" aria-label="Quitar">${ico("cerrar")}</button>
                </div>
                <span id="pl-fila-${i}" class="text-[10px] nx-muted block">${Math.round(m.kcal)} kcal · P ${r1(m.prot)}g · C ${r1(m.carb)}g · G ${r1(m.gras)}g</span>
            </div>`;
        }).join("") : '<p class="text-[11px] nx-muted text-center">Busca y añade cada ingrediente con su cantidad: los macros del plato se suman solos.</p>';
        pintarTotalPlato();
    }

    function cambiarCantidadIngrediente(i, valor) {
        const f = plato.ingredientes[i];
        if (f.modo === "u") f.cantidad = parseFloat(valor) || 0; else f.gramos = parseFloat(valor) || 0;
        const m = macrosFila(f);
        document.getElementById(`pl-fila-${i}`).textContent = `${Math.round(m.kcal)} kcal · P ${r1(m.prot)}g · C ${r1(m.carb)}g · G ${r1(m.gras)}g`;
        pintarTotalPlato();
    }

    function cambiarRacionIngrediente(i, modo) {
        const f = plato.ingredientes[i];
        // Se mantiene la cantidad: 2 huevos de 60 g son 120 g
        if (modo === "g" && f.modo === "u") f.gramos = f.unidad.gramos ? r1(f.unidad.gramos * f.cantidad) : 100;
        if (modo === "u" && f.modo === "g") f.cantidad = f.unidad.gramos ? r1(f.gramos / f.unidad.gramos) : 1;
        f.modo = modo;
        pintarIngredientesPlato();
    }

    function quitarIngredientePlato(i) {
        plato.ingredientes.splice(i, 1);
        pintarIngredientesPlato();
    }

    function cambiarManualPlato(k, valor) {
        plato.manual[k] = valor === "" ? null : parseFloat(valor);
        pintarTotalPlato();
    }

    // Con tres valores se calcula el cuarto: kcal = 4·P + 4·C + 9·G
    function completarManual() {
        const m = { ...plato.manual };
        const faltan = MACROS.filter(k => m[k] == null || isNaN(m[k]));
        if (faltan.length > 1) return { m, auto: null, error: tr("Pon al menos tres de los cuatro valores.") };
        if (faltan.length === 0) return { m, auto: null };
        const k = faltan[0];
        if (k === "kcal") m.kcal = m.prot * 4 + m.carb * 4 + m.gras * 9;
        else {
            const resto = m.kcal - MACROS.filter(x => x !== "kcal" && x !== k).reduce((s, x) => s + m[x] * KCAL_G[x], 0);
            m[k] = Math.max(0, resto / KCAL_G[k]);
        }
        m[k] = r1(m[k]);
        return { m, auto: k };
    }

    function pintarTotalPlato() {
        const cont = document.getElementById("pl-total");
        if (!cont || !plato) return;
        MACROS.forEach(k => {
            const campo = document.getElementById(`pl-m-${k}`);
            if (campo) campo.placeholder = "";
        });
        let m, nota = "";
        if (plato.modo === "ing") {
            m = totalIngredientes();
        } else {
            const c = completarManual();
            m = c.m;
            if (c.error) {
                cont.innerHTML = `<p class="text-[11px] nx-muted text-center">${esc(c.error)}</p>`;
                return;
            }
            if (c.auto) {
                document.getElementById(`pl-m-${c.auto}`).placeholder = `${m[c.auto]}`;
                nota = `<p class="text-[10px] nx-muted">${tr({ kcal: "Calorías calculadas", prot: "Proteínas calculadas", carb: "Carbohidratos calculados", gras: "Grasas calculadas" }[c.auto])}: <strong translate="no">${m[c.auto]}</strong></p>`;
            }
        }
        cont.innerHTML = `
            <div class="flex justify-between items-baseline">
                <span class="text-xs font-semibold">Total del plato</span>
                <span class="font-display font-bold text-lg" translate="no">${Math.round(m.kcal || 0)} kcal</span>
            </div>
            <span class="text-[11px] nx-muted" translate="no">P ${r1(m.prot)}g · C ${r1(m.carb)}g · G ${r1(m.gras)}g</span>${nota}`;
    }

    async function guardarPlato() {
        const error = document.getElementById("pl-error");
        const fallo = (texto) => { error.textContent = tr(texto); error.classList.remove("hidden"); };
        error.classList.add("hidden");
        const nombre = document.getElementById("pl-nombre").value.trim();
        if (!nombre) return fallo("Ponle nombre al plato.");

        let totales, ingredientes;
        if (plato.modo === "ing") {
            if (!plato.ingredientes.length) return fallo("Añade al menos un ingrediente o usa «Macros a mano».");
            if (plato.ingredientes.some(f => !((f.modo === "u" ? f.cantidad : f.gramos) > 0))) return fallo("Pon la cantidad de cada ingrediente.");
            ingredientes = plato.ingredientes.map(f => {
                const m = macrosFila(f);
                const u = f.modo === "u";
                return {
                    nombre: f.nombre, cantidad_gramos: r1(u ? (f.unidad.gramos ? f.unidad.gramos * f.cantidad : 0) : f.gramos),
                    unidad: u ? f.unidad.unidad : null, cantidad: u ? f.cantidad : null,
                    calorias: r1(m.kcal), proteinas: r1(m.prot), carbohidratos: r1(m.carb), grasas: r1(m.gras)
                };
            });
            totales = totalIngredientes();
        } else {
            const c = completarManual();
            if (c.error) return fallo(c.error);
            totales = c.m;
            ingredientes = plato.antiguos;
        }
        const utensilios = document.getElementById("pl-utensilios").value.split(",").map(u => u.trim()).filter(Boolean);
        const cuerpo = {
            nombre, descripcion: document.getElementById("pl-desc").value.trim(),
            calorias_totales: r1(totales.kcal), proteinas_totales: r1(totales.prot),
            carbohidratos_totales: r1(totales.carb), grasas_totales: r1(totales.gras),
            tiempo_preparacion_min: parseInt(document.getElementById("pl-tiempo").value, 10) || 15,
            utensilios_necesarios: utensilios.length ? utensilios : ["Sartén"],
            ingredientes,
            pasos: document.getElementById("pl-pasos").value.split("\n").map(p => p.trim()).filter(Boolean)
        };
        try {
            const res = await fetch(plato.id ? `${API_BASE}/recetas/${encodeURIComponent(plato.id)}` : `${API_BASE}/recetas`, {
                method: plato.id ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo)
            });
            if (!res.ok) throw new Error(res.status);
        } catch (e) {
            return fallo("No se pudo guardar. Revisa los valores y vuelve a intentarlo.");
        }
        cerrarPlato();
        cargarRecetas();
    }

    async function eliminarPlato() {
        if (!plato?.id || !confirm(tr("¿Eliminar este plato? Lo que ya apuntaste en el Diario no cambia."))) return;
        const res = await fetch(`${API_BASE}/recetas/${encodeURIComponent(plato.id)}`, { method: "DELETE" });
        if (res.ok) {
            cerrarPlato();
            cargarRecetas();
        }
    }

    Object.assign(window, {
        cargarRecetas, abrirPlato, cerrarPlato, cambiarModoPlato, buscarIngredientePlato, elegirIngredientePlato,
        cambiarCantidadIngrediente, cambiarRacionIngrediente, quitarIngredientePlato, cambiarManualPlato, guardarPlato, eliminarPlato,
        toggleFormReceta: () => abrirPlato(null)
    });
})();

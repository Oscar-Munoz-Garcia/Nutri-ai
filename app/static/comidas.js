// Comidas del día: cada plan tiene su número de comidas con nombre (Desayuno, Pre-entreno, Cena...),
// el Diario agrupa los registros por esas comidas y el botón «+» añade alimentos por gramos y recetas por raciones,
// con sus macros en gramos y en % y una rueda de colores antes de confirmar; la comida se elige en cada uno tras añadirlo.
// Usa API_BASE, el fetch con JWT, colorTema, planHoy y cargarResumenDiario de index.html; los estilos nx-* de dashboard360.js.
(function () {
    const esc = (t) => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const tr = (texto) => (window.t ? window.t(texto) : texto);
    const r1 = (x) => Math.round(x * 10) / 10;
    const ingles = () => window.idiomaActual?.() === "en";

    // Mismo reparto que plan_service.COMIDAS_SUGERIDAS
    const SUGERIDAS = {
        1: ["Comida"],
        2: ["Comida", "Cena"],
        3: ["Desayuno", "Comida", "Cena"],
        4: ["Desayuno", "Comida", "Merienda", "Cena"],
        5: ["Desayuno", "Almuerzo", "Comida", "Merienda", "Cena"],
        6: ["Desayuno", "Almuerzo", "Comida", "Merienda", "Cena", "Recena"],
        7: ["Desayuno", "Almuerzo", "Comida", "Pre-entreno", "Post-entreno", "Cena", "Recena"],
        8: ["Desayuno", "Almuerzo", "Comida", "Merienda", "Pre-entreno", "Post-entreno", "Cena", "Recena"]
    };
    const sugeridas = (n) => SUGERIDAS[n].map(tr);

    const estilos = document.createElement("style");
    estilos.textContent = `
        .nx-fab-add { left: auto; right: 1.25rem; font-size: 1.9rem; font-weight: 300; }
        .ca-chip { border-radius: 9999px; padding: .3rem .75rem; font-size: .7rem; border: 1px solid var(--nx-border); background: var(--nx-surface-2); color: var(--nx-muted); }
        .ca-resultado { width: 100%; text-align: left; padding: .5rem .75rem; border-radius: .85rem; background: var(--nx-surface-2); border: 1px solid var(--nx-border); }
        .ca-resultado:hover { border-color: var(--nx-accent); }
        .ca-barra { display: flex; height: 6px; border-radius: 9999px; overflow: hidden; background: var(--nx-border); }
        .ca-punto { width: .55rem; height: .55rem; border-radius: 9999px; display: inline-block; }
    `;
    document.head.appendChild(estilos);

    // ---------- EDITOR DE COMIDAS (formulario de planes, perfil y cuestionario de alta) ----------
    function pintarEditorComidas(id, comidas) {
        const cont = document.getElementById(id);
        if (!cont) return;
        const lista = comidas && comidas.length ? comidas : sugeridas(3);
        cont.innerHTML = `
            <label class="text-zinc-400 block mb-1 text-[10px]">Comidas al día</label>
            <div class="flex items-center gap-2">
                <select data-num-comidas onchange="cambiarNumeroComidas('${id}', this.value)" class="w-16 bg-canvas border border-panelBorder text-zinc-200 px-2 py-2 rounded focus:outline-none focus:border-matcha">
                    ${Object.keys(SUGERIDAS).map(n => `<option value="${n}" ${+n === lista.length ? "selected" : ""}>${n}</option>`).join("")}
                </select>
                <span class="text-zinc-500 text-[10px] leading-snug">Ponles el nombre que quieras, por ejemplo Pre-entreno.</span>
            </div>
            <div class="grid grid-cols-2 gap-2 mt-2">
                ${lista.map((c, i) => `
                    <input type="text" data-comida value="${esc(c)}" maxlength="30" required placeholder="Comida ${i + 1}"
                           class="w-full bg-canvas border border-panelBorder text-zinc-200 px-3 py-2 rounded focus:outline-none focus:border-matcha">`).join("")}
            </div>`;
    }

    function leerComidas(id) {
        const cont = document.getElementById(id);
        if (!cont || !cont.querySelector("[data-comida]")) return null;
        const comidas = [...cont.querySelectorAll("[data-comida]")].map(i => i.value.trim()).filter(Boolean);
        return comidas.length ? comidas : null;
    }

    // Si las comidas siguen siendo las sugeridas se cambian por las del nuevo número;
    // si se han personalizado se conservan y solo se añaden o quitan al final.
    function cambiarNumeroComidas(id, numero) {
        const n = parseInt(numero, 10);
        const cont = document.getElementById(id);
        const actuales = [...cont.querySelectorAll("[data-comida]")].map(i => i.value.trim());
        // Las sugeridas pueden estar guardadas en español aunque la interfaz esté en inglés
        const enEspanol = SUGERIDAS[actuales.length]?.join("|") === actuales.join("|");
        const traducidas = SUGERIDAS[actuales.length] && sugeridas(actuales.length).join("|") === actuales.join("|");
        let nuevas;
        if (enEspanol || traducidas) {
            nuevas = enEspanol ? [...SUGERIDAS[n]] : sugeridas(n);
        } else {
            nuevas = actuales.slice(0, n);
            for (const s of sugeridas(n)) if (nuevas.length < n && !nuevas.includes(s)) nuevas.push(s);
            while (nuevas.length < n) nuevas.push(`${tr("Comida")} ${nuevas.length + 1}`);
        }
        pintarEditorComidas(id, nuevas);
    }

    // ---------- DIARIO AGRUPADO POR COMIDAS ----------
    let ultimosRegistros = [];
    const igual = (a, b) => String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();

    function comidasDelDia() {
        return (typeof planHoy !== "undefined" && planHoy && planHoy.comidas) || [];
    }

    // Comida del plan que corresponde a una detectada por voz ("Desayuno" o, en inglés, "Breakfast")
    function comidaSugerida(detectada) {
        const comidas = comidasDelDia();
        if (detectada) {
            const encontrada = comidas.find(c => igual(c, detectada) || igual(tr(c), detectada));
            if (encontrada) return encontrada;
        }
        return siguienteComida();
    }

    // La comida que toca: la siguiente a la última que ya tiene algo registrado
    function siguienteComida() {
        const comidas = comidasDelDia();
        let ultima = -1;
        comidas.forEach((c, i) => { if (ultimosRegistros.some(r => igual(r.comida, c))) ultima = i; });
        return comidas[Math.min(ultima + 1, comidas.length - 1)] || null;
    }

    // "2 huevos", "1 cucharada", "150 g"
    function plural(nombre) {
        if (ingles()) return /s$/i.test(nombre) ? nombre : `${nombre}s`;
        if (/[aeiouáéíóú]$/i.test(nombre)) return `${nombre}s`;
        return /s$/i.test(nombre) ? nombre : `${nombre}es`;
    }

    function textoUnidades(unidad, n) {
        const nombre = tr(unidad);
        return `${r1(n)} ${n == 1 ? nombre : plural(nombre)}`;
    }

    function cantidadRegistro(r) {
        if (r.unidad && r.cantidad) return textoUnidades(r.unidad, r.cantidad) + (r.gramos ? ` (${r1(r.gramos)} g)` : "");
        return r.gramos ? `${r1(r.gramos)} g` : "";
    }

    function pintarRegistrosPorComida(cont, registros, plan) {
        ultimosRegistros = registros;
        const comidas = (plan && plan.comidas) || [];
        const grupos = comidas.map(nombre => ({ nombre, enPlan: true, items: [] }));
        for (const r of registros) {
            let grupo = grupos.find(g => r.comida && igual(g.nombre, r.comida));
            if (!grupo) {
                grupo = grupos.find(g => !g.enPlan && igual(g.nombre, r.comida));
                if (!grupo) grupos.push(grupo = { nombre: r.comida || null, enPlan: false, items: [] });
            }
            grupo.items.push(r);
        }
        // Los grupos sin comida del plan (registros antiguos, recetas, escáner...) van al final
        grupos.sort((a, b) => (a.enPlan === b.enPlan ? 0 : a.enPlan ? -1 : 1) || (a.nombre === null) - (b.nombre === null));

        // Pulsar un alimento abre su edición (cantidad, ración, comida y reparto de macros)
        const item = (r) => `
            <div role="button" tabindex="0" onclick="abrirEditarRegistro(${r.id})" onkeydown="if (event.key === 'Enter') abrirEditarRegistro(${r.id})"
                 title="Editar" class="p-3 bg-canvas border border-panelBorder hover:border-matcha/60 rounded-xl flex justify-between items-center font-mono text-[11px] cursor-pointer transition">
                <div class="min-w-0">
                    <span class="text-zinc-200 font-semibold block truncate" translate="no">${esc(r.nombre)}</span>
                    ${cantidadRegistro(r) ? `<span class="text-zinc-400 text-[9px]" translate="no">${esc(cantidadRegistro(r))} · </span>` : ""}<span class="text-zinc-500 text-[9px]">P: ${r.proteinas}g · C: ${r.carbohidratos}g · G: ${r.grasas}g</span>
                </div>
                <span class="ml-auto pl-3 mr-1 shrink-0 self-center text-[11px] font-semibold text-zinc-300 whitespace-nowrap" translate="no">(${Math.round(r.calorias || 0)} kcal)</span>
                <button onclick="event.stopPropagation(); eliminarConsumoDiario(${r.id})" class="p-1.5 text-zinc-500 hover:text-rose-400 hover:bg-rose-500/10 rounded transition" title="Eliminar registro">
                    ${ico("papelera")}
                </button>
            </div>`;

        // Aviso cuando las comidas de este día no son las del plan (engranaje del Historial)
        const editadas = plan && plan.comidas_editadas ? `
            <button type="button" onclick="abrirComidasDia()" class="w-full text-left font-mono text-[10px] text-amberAccent flex items-center gap-1.5">
                ${ico("engranaje")} <span>Comidas cambiadas solo este día</span></button>` : "";
        cont.innerHTML = editadas + (registros.length ? "" : '<p class="font-mono text-[11px] text-center text-zinc-500 py-1">Sin consumos registrados este día.</p>') +
            grupos.map(g => {
                const kcal = Math.round(g.items.reduce((s, r) => s + (r.calorias || 0), 0));
                return `
                <div class="space-y-1.5 pt-1">
                    <div class="flex justify-between items-center gap-2">
                        <span class="font-mono text-[10px] uppercase tracking-wider font-semibold ${g.enPlan ? "text-matcha" : "text-zinc-400"} truncate">${g.nombre === null ? "Sin comida asignada" : esc(g.nombre)}</span>
                        <span class="flex items-center gap-2 shrink-0">
                            <span class="font-mono text-[10px] text-zinc-500">${kcal} kcal</span>
                            ${g.enPlan ? `<button data-comida="${esc(g.nombre)}" onclick="abrirAnadirAlimentos(this.dataset.comida)" title="Añadir a esta comida" aria-label="Añadir a esta comida"
                                class="w-6 h-6 leading-none rounded-full border border-matcha/40 text-matcha hover:border-matcha text-sm">+</button>` : ""}
                        </span>
                    </div>
                    ${g.items.map(item).join("")}
                </div>`;
            }).join("");
    }

    // ---------- ENGRANAJE: COMIDAS DE ESTE DÍA ----------
    // Cambia las comidas solo del día que se ve en el Diario (añadir, renombrar, quitar, ordenar); el plan no cambia.
    // Una comida con alimentos no se puede quitar; si se renombra, sus alimentos pasan al nuevo nombre.
    const MAX_COMIDAS = 8;
    let editorDia = null;

    async function abrirComidasDia() {
        cerrarComidasDia();
        const fecha = fechaDestino();
        const res = await fetch(`${API_BASE}/diario/comidas?fecha=${encodeURIComponent(fecha)}`);
        if (!res.ok) return;
        const dia = await res.json();
        editorDia = {
            fecha, plan: dia.comidas_plan, editadas: dia.editadas, aviso: null,
            filas: dia.comidas.map(c => ({ nombre: c, original: c, alimentos: dia.alimentos[c] || 0 }))
        };
        const esHoy = typeof window.esDiarioHoy === "function" ? window.esDiarioHoy() : true;
        const fechaTexto = window.fechaConDia ? window.fechaConDia(fecha)
            : new Date(`${fecha}T12:00:00`).toLocaleDateString(ingles() ? "en-GB" : "es-ES");

        const ov = document.createElement("div");
        ov.id = "cd-hoja";
        ov.className = "nx-overlay";
        ov.onclick = (e) => { if (e.target === ov) cerrarComidasDia(); };
        ov.innerHTML = `
            <div class="nx-sheet space-y-4">
                <div class="flex justify-between items-start gap-3">
                    <div>
                        <h3 class="font-display font-semibold text-base">Comidas de este día</h3>
                        <span class="text-[11px] ${esHoy ? "nx-muted" : "text-amberAccent font-semibold"}" translate="no">${ico("calendario")} ${esc(fechaTexto)}</span>
                    </div>
                    <button class="nx-muted text-lg" onclick="cerrarComidasDia()" aria-label="Cerrar">${ico("cerrar")}</button>
                </div>
                <p class="text-[11px] nx-muted leading-snug">Solo cambia este día: tu plan sigue igual. Puedes añadir una comida, cambiarle el nombre o quitar las que no tengan alimentos.</p>
                <div id="cd-filas" class="space-y-2"></div>
                <div id="cd-acciones" class="flex flex-wrap gap-2 items-center"></div>
                <p id="cd-error" class="text-[11px] text-rose-400 text-center hidden"></p>
                <button id="cd-guardar" class="nx-btn nx-btn-primary w-full !py-3" onclick="guardarComidasDia()">Guardar comidas del día</button>
            </div>`;
        document.body.appendChild(ov);
        pintarComidasDia();
    }

    function cerrarComidasDia() {
        document.getElementById("cd-hoja")?.remove();
        editorDia = null;
    }

    function textoAlimentos(n) {
        return n === 1 ? "1 alimento" : `${n} alimentos`;
    }

    function pintarComidasDia() {
        if (!editorDia) return;
        const filas = editorDia.filas;
        const cont = document.getElementById("cd-filas");
        cont.innerHTML = filas.map((f, i) => {
            const renombrada = f.alimentos > 0 && f.original && !igual(f.nombre, f.original);
            const bloqueada = editorDia.aviso === i;
            return `
            <div class="space-y-1">
                <div class="flex items-center gap-1.5">
                    <div class="flex flex-col shrink-0">
                        <button type="button" class="nx-muted leading-none disabled:opacity-30" onclick="moverComidaDia(${i}, -1)" ${i === 0 ? "disabled" : ""} title="Subir" aria-label="Subir">${ico("arriba")}</button>
                        <button type="button" class="nx-muted leading-none disabled:opacity-30" onclick="moverComidaDia(${i}, 1)" ${i === filas.length - 1 ? "disabled" : ""} title="Bajar" aria-label="Bajar">${ico("abajo")}</button>
                    </div>
                    <input type="text" class="nx-input flex-1" maxlength="30" value="${esc(f.nombre)}" placeholder="Nombre de la comida"
                           oninput="renombrarComidaDia(${i}, this.value)">
                    <span class="shrink-0 w-[4.75rem] text-right text-[10px] font-semibold text-matcha whitespace-nowrap">${f.alimentos ? textoAlimentos(f.alimentos) : ""}</span>
                    <button type="button" onclick="quitarComidaDia(${i})" title="${f.alimentos ? "Tiene alimentos: no se puede quitar" : "Quitar comida"}" aria-label="Quitar comida"
                        class="shrink-0 p-1.5 rounded transition ${f.alimentos ? "nx-muted opacity-40 cursor-not-allowed" : "nx-muted hover:text-rose-400"}">${ico("papelera")}</button>
                </div>
                ${renombrada ? `<p class="text-[10px] text-amberAccent leading-snug pl-6">${ico("aviso")} <span>Esta comida ya tiene alimentos registrados. Puedes cambiarle el nombre: se moverán con ella.</span></p>` : ""}
                ${bloqueada ? `<p class="text-[10px] text-rose-400 leading-snug pl-6">${ico("aviso")} <span>No se puede quitar: ya tiene alimentos registrados. Muévelos a otra comida o bórralos antes.</span></p>` : ""}
            </div>`;
        }).join("");

        const igualQuePlan = filas.length === editorDia.plan.length && filas.every((f, i) => f.nombre.trim() === editorDia.plan[i]);
        document.getElementById("cd-acciones").innerHTML = `
            <button type="button" class="nx-btn nx-btn-ghost" onclick="anadirComidaDia()" ${filas.length >= MAX_COMIDAS ? "disabled" : ""}>${ico("mas")} Añadir comida</button>
            ${igualQuePlan ? "" : `<button type="button" class="nx-btn nx-btn-ghost" onclick="volverComidasPlan()">${ico("deshacer")} Volver a las del plan</button>`}
            ${filas.length >= MAX_COMIDAS ? '<span class="text-[10px] nx-muted">Máximo 8 comidas al día.</span>' : ""}`;
    }

    function renombrarComidaDia(i, valor) {
        const f = editorDia.filas[i];
        const antes = f.alimentos > 0 && !igual(f.nombre, f.original);
        f.nombre = valor;
        // Repintar solo cuando aparece o desaparece el aviso, para no perder el foco al escribir
        if (antes !== (f.alimentos > 0 && !igual(f.nombre, f.original))) {
            pintarComidasDia();
            const input = document.querySelectorAll("#cd-filas input")[i];
            input?.focus();
            input?.setSelectionRange(input.value.length, input.value.length);
        }
        ocultarErrorDia();
    }

    function anadirComidaDia() {
        if (editorDia.filas.length >= MAX_COMIDAS) return;
        editorDia.filas.push({ nombre: "", original: null, alimentos: 0 });
        editorDia.aviso = null;
        pintarComidasDia();
        const inputs = document.querySelectorAll("#cd-filas input");
        inputs[inputs.length - 1]?.focus();
    }

    function quitarComidaDia(i) {
        if (editorDia.filas[i].alimentos > 0) {
            editorDia.aviso = i;
        } else {
            editorDia.filas.splice(i, 1);
            editorDia.aviso = null;
        }
        pintarComidasDia();
    }

    function moverComidaDia(i, paso) {
        const j = i + paso;
        const filas = editorDia.filas;
        if (j < 0 || j >= filas.length) return;
        [filas[i], filas[j]] = [filas[j], filas[i]];
        editorDia.aviso = null;
        pintarComidasDia();
    }

    // Las del plan; las comidas con alimentos que el plan no tiene se quedan (no se pueden quitar)
    function volverComidasPlan() {
        const actuales = editorDia.filas;
        const filas = editorDia.plan.map(nombre => {
            const previa = actuales.find(f => f.original && igual(f.original, nombre));
            return { nombre, original: previa ? previa.original : null, alimentos: previa ? previa.alimentos : 0 };
        });
        for (const f of actuales) {
            if (f.alimentos > 0 && !filas.some(n => n.original && igual(n.original, f.original))) {
                filas.push({ ...f, nombre: f.original });
            }
        }
        editorDia.filas = filas.slice(0, MAX_COMIDAS);
        editorDia.aviso = null;
        pintarComidasDia();
    }

    function mostrarErrorDia(texto) {
        const el = document.getElementById("cd-error");
        if (!el) return;
        el.textContent = texto;
        el.classList.remove("hidden");
    }

    function ocultarErrorDia() { document.getElementById("cd-error")?.classList.add("hidden"); }

    async function guardarComidasDia() {
        if (!editorDia) return;
        const filas = editorDia.filas.map(f => ({ nombre: f.nombre.trim(), original: f.original }));
        if (filas.some(f => !f.nombre)) return mostrarErrorDia("Ponle nombre a todas las comidas.");
        if (new Set(filas.map(f => f.nombre.toLowerCase())).size !== filas.length) return mostrarErrorDia("Hay dos comidas con el mismo nombre.");
        if (!filas.length) return mostrarErrorDia("El día necesita al menos una comida.");

        const boton = document.getElementById("cd-guardar");
        boton.disabled = true;
        try {
            const res = await fetch(`${API_BASE}/diario/comidas?fecha=${encodeURIComponent(editorDia.fecha)}`, {
                method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ comidas: filas })
            });
            if (!res.ok) {
                const err = await res.json().catch(() => ({}));
                return mostrarErrorDia(typeof err.detail === "string" ? err.detail : "No se han podido guardar las comidas.");
            }
            cerrarComidasDia();
            if (typeof cargarResumenDiario === "function") cargarResumenDiario();
        } finally {
            if (boton.isConnected) boton.disabled = false;
        }
    }

    // ---------- AÑADIR ALIMENTOS Y RECETAS ----------
    // alimentos: [{ nombre, por100: { kcal, prot, carb, gras }, gramos, comida, propia, origen }]
    // Una receta lleva racion: true, cantidad (raciones) y gramosRacion; su por100 son los valores de una ración.
    let hoja = null;
    let temporizadorBusqueda = null;
    let busquedaActual = 0;
    let graficoRueda = null;

    const MACROS = [
        { k: "prot", nombre: "Proteínas", corto: "P", color: () => colorMacro("--c-accent", "#A3E635") },
        { k: "carb", nombre: "Carbohidratos", corto: "C", color: () => colorMacro("--c-carb", "#7DD3FC") },
        { k: "gras", nombre: "Grasas", corto: "G", color: () => colorMacro("--c-fat", "#FDA4AF") }
    ];

    // Opcionales de cada alimento (null = no se sabe): grasas saturadas, azúcares y fibra
    const EXTRAS = [
        { k: "sat", campo: "saturadas", nombre: "Saturadas" },
        { k: "azu", campo: "azucares", nombre: "Azúcares" },
        { k: "fib", campo: "fibra", nombre: "Fibra" }
    ];
    const extrasDe = (a, sufijo) => Object.fromEntries(EXTRAS.map(x => [x.k, a?.[`${x.campo}${sufijo}`] ?? null]));
    const escalarExtras = (base, f) => Object.fromEntries(EXTRAS.map(x => [x.k, base?.[x.k] != null ? base[x.k] * f : null]));

    // «De las cuales: Saturadas 2 g · Azúcares 5 g · Fibra 3 g» con los que se sepan
    function lineaExtras(m) {
        const hay = EXTRAS.filter(x => m?.[x.k] != null);
        if (!hay.length) return "";
        return `<p class="text-[10px] nx-muted text-center">${hay.map(x => `<span>${x.nombre}</span> ${r1(m[x.k])} g`).join(" · ")}</p>`;
    }

    function colorMacro(variable, porDefecto) {
        try { return (typeof colorTema === "function" && colorTema(variable)) || porDefecto; } catch (e) { return porDefecto; }
    }

    function fechaDestino() {
        if (typeof window.fechaDiario === "function") return window.fechaDiario();
        const d = new Date();
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }

    // Valores de una ración del alimento según cómo se añade: por 100 g o por unidad (1 huevo, 1 cucharada...)
    function porRacion(a) {
        if (a.modo === "u" && a.unidadInfo) {
            const u = a.unidadInfo;
            // Unidad nueva de un alimento con valores por 100 g: sale del peso de una unidad
            if (u.nueva && !a.propia) {
                const f = (parseFloat(u.gramos) || 0) / 100;
                return { kcal: a.por100.kcal * f, prot: a.por100.prot * f, carb: a.por100.carb * f, gras: a.por100.gras * f, ...escalarExtras(a.por100, f) };
            }
            return u.por;
        }
        return a.por100;
    }

    // Ingredientes de un plato en la hoja del «+»: se pueden cambiar o quitar antes de añadirlo (el plato no cambia)
    function filasIngredientes(lista) {
        return lista.filter(i => i.calorias != null).map(i => {
            const u = !!(i.unidad && i.cantidad);
            const base = u ? i.cantidad : (i.cantidad_gramos || 0);
            return { ...i, porUnidades: u, base, valor: r1(base),
                     m0: { kcal: i.calorias, prot: i.proteinas || 0, carb: i.carbohidratos || 0, gras: i.grasas || 0 } };
        });
    }

    function factorFila(f) { return f.base > 0 ? (parseFloat(f.valor) || 0) / f.base : 1; }

    function ingredientesDeFilas(filas) {
        return filas.map(f => {
            const k = factorFila(f);
            return {
                nombre: f.nombre, unidad: f.porUnidades ? f.unidad : null,
                cantidad: f.porUnidades ? Math.round(f.cantidad * k * 100) / 100 : null,
                cantidad_gramos: r1((f.cantidad_gramos || 0) * k),
                calorias: r1(f.m0.kcal * k), proteinas: r1(f.m0.prot * k), carbohidratos: r1(f.m0.carb * k), grasas: r1(f.m0.gras * k)
            };
        }).filter(i => i.calorias > 0 || i.proteinas > 0 || i.carbohidratos > 0 || i.grasas > 0 || i.cantidad_gramos > 0);
    }

    function macrosDe(a) {
        if (a.filas) {
            return a.filas.reduce((s, f) => {
                const k = factorFila(f);
                return { kcal: s.kcal + f.m0.kcal * k, prot: s.prot + f.m0.prot * k, carb: s.carb + f.m0.carb * k, gras: s.gras + f.m0.gras * k };
            }, { kcal: 0, prot: 0, carb: 0, gras: 0 });
        }
        const porUnidades = a.racion || a.modo === "u";
        const f = porUnidades ? (parseFloat(a.cantidad) || 0) : (parseFloat(a.gramos) || 0) / 100;
        const base = porRacion(a);
        let kcal = base.kcal;
        // En un alimento propio sin kcal se calculan con los macros
        if (!kcal) kcal = base.prot * 4 + base.carb * 4 + base.gras * 9;
        return { kcal: kcal * f, prot: base.prot * f, carb: base.carb * f, gras: base.gras * f, ...escalarExtras(base, f) };
    }

    // % de cada macro sobre el total de gramos de macros (0 C, 20 P, 20 G -> 0 %, 50 %, 50 %)
    function porcentajes(m) {
        const total = m.prot + m.carb + m.gras;
        return Object.fromEntries(MACROS.map(({ k }) => [k, total > 0 ? Math.round(m[k] / total * 100) : 0]));
    }

    function sumar(lista) {
        const todos = lista.map(macrosDe);
        const total = todos.reduce((s, m) => ({ kcal: s.kcal + m.kcal, prot: s.prot + m.prot, carb: s.carb + m.carb, gras: s.gras + m.gras }),
            { kcal: 0, prot: 0, carb: 0, gras: 0 });
        // Un opcional se suma solo con los alimentos que lo tienen
        for (const x of EXTRAS) {
            const con = todos.filter(m => m[x.k] != null);
            total[x.k] = con.length ? con.reduce((s, m) => s + m[x.k], 0) : null;
        }
        return total;
    }

    function abrirAnadirAlimentos(comida) {
        cerrarAnadirAlimentos();
        const comidas = comidasDelDia();
        // Desde el «+» de una comida del Diario ya va a esa comida; si no, se elige en cada alimento tras añadirlo
        hoja = { comida: (comida && comidas.find(c => igual(c, comida))) || null, alimentos: [], foco: null, vista: "recientes" };

        const fecha = fechaDestino();
        const esHoy = typeof window.esDiarioHoy === "function" ? window.esDiarioHoy() : true;
        const locale = ingles() ? "en-GB" : "es-ES";
        const fechaTexto = window.fechaConDia ? window.fechaConDia(fecha)
            : new Date(`${fecha}T12:00:00`).toLocaleDateString(locale);

        const ov = document.createElement("div");
        ov.id = "ca-hoja";
        ov.className = "nx-overlay";
        ov.onclick = (e) => { if (e.target === ov) cerrarAnadirAlimentos(); };
        ov.innerHTML = `
            <div class="nx-sheet space-y-4">
                <div class="flex justify-between items-center">
                    <div>
                        <h3 class="font-display font-semibold text-base">Añadir alimentos</h3>
                        <span class="text-[11px] ${esHoy ? "nx-muted" : "text-amberAccent font-semibold"}" translate="no">${ico("calendario")} ${esc(fechaTexto)}</span>
                    </div>
                    <button class="nx-muted text-lg" onclick="cerrarAnadirAlimentos()" aria-label="Cerrar">${ico("cerrar")}</button>
                </div>
                <div class="space-y-1.5">
                    <input id="ca-buscar" type="search" autocomplete="off" class="nx-input" placeholder="Busca un alimento o plato: arroz, pollo…" oninput="buscarAlimentoDiario(this.value)">
                    <div id="ca-vistas" class="flex gap-2">
                        <button type="button" id="ca-vista-recientes" class="ca-chip" onclick="cambiarVistaAnadir('recientes')">${ico("recientes")} Recientes</button>
                        <button type="button" id="ca-vista-platos" class="ca-chip" onclick="cambiarVistaAnadir('platos')">${ico("chef")} Platos</button>
                    </div>
                    <div id="ca-resultados" class="space-y-1.5 max-h-72 overflow-y-auto"></div>
                </div>
                <div id="ca-lista" class="space-y-2"></div>
                <div id="ca-resumen"></div>
                <p id="ca-error" class="text-[11px] text-rose-400 text-center hidden"></p>
                <button id="ca-guardar" class="nx-btn nx-btn-primary w-full !py-3" onclick="guardarAlimentosDiario()" disabled>Añadir</button>
            </div>`;
        document.body.appendChild(ov);
        pintarListaAlimentos();
        buscarAlimentoDiario("");
        document.getElementById("ca-buscar").focus();
    }

    function cerrarAnadirAlimentos() {
        if (graficoRueda) { graficoRueda.destroy(); graficoRueda = null; }
        document.getElementById("ca-hoja")?.remove();
        hoja = null;
    }

    function opcionesComida(seleccionada) {
        return `<option value="" ${seleccionada ? "" : "selected"} disabled>¿A qué comida?</option>` +
            comidasDelDia().map(c => `<option value="${esc(c)}" ${igual(c, seleccionada) ? "selected" : ""}>${esc(c)}</option>`).join("");
    }

    // Sin texto: lo último que has apuntado (a mano o con Claude), o tus platos con el botón «Platos».
    // Con texto: platos, despensa y alimentos comunes.
    function cambiarVistaAnadir(vista) {
        if (!hoja) return;
        hoja.vista = vista;
        document.getElementById("ca-buscar").value = "";
        buscarAlimentoDiario("");
    }

    function buscarAlimentoDiario(texto) {
        clearTimeout(temporizadorBusqueda);
        const cont = document.getElementById("ca-resultados");
        const q = texto.trim();
        const vista = hoja?.vista || "recientes";
        document.getElementById("ca-vistas")?.classList.toggle("hidden", !!q);
        for (const v of ["recientes", "platos"]) {
            const chip = document.getElementById(`ca-vista-${v}`);
            if (chip) chip.style.cssText = v === vista ? "border-color: var(--nx-accent); color: var(--nx-accent-text)" : "";
        }
        temporizadorBusqueda = setTimeout(async () => {
            const n = ++busquedaActual;
            let resultados = [];
            try {
                const url = q ? `${API_BASE}/alimentos/buscar?q=${encodeURIComponent(q)}`
                    : vista === "platos" ? `${API_BASE}/alimentos/buscar?q=` : `${API_BASE}/alimentos/recientes`;
                const res = await fetch(url);
                if (res.ok) resultados = await res.json();
            } catch (e) { /* se ofrece igualmente crearlo a mano */ }
            if (n !== busquedaActual || !hoja) return;
            hoja.resultados = resultados;
            const valores = (a) => `${Math.round(a.calorias_100g)} kcal · P ${r1(a.proteinas_100g)}g · C ${r1(a.carbohidratos_100g)}g · G ${r1(a.grasas_100g)}g`;
            const valoresUnidad = (a) => `${Math.round(a.calorias_unidad)} kcal · P ${r1(a.proteinas_unidad)}g · C ${r1(a.carbohidratos_unidad)}g · G ${r1(a.grasas_unidad)}g`;
            const vacio = q ? "" : vista === "platos"
                ? '<p class="text-[11px] nx-muted text-center py-2">Aún no tienes platos. Créalos en la pestaña Platos.</p>'
                : '<p class="text-[11px] nx-muted text-center py-2">Aquí saldrá lo último que apuntes. Busca un alimento para empezar.</p>';
            cont.innerHTML = (resultados.length ? "" : vacio) +
                resultados.map((a, i) => `
                <button type="button" class="ca-resultado" onclick="elegirAlimentoDiario(${i})">
                    <span class="block text-xs font-semibold"><span translate="no">${a.por_racion ? ico("chef") + " " : ""}${esc(ingles() && a.nombre_en ? a.nombre_en : a.nombre)}</span>${a.origen === "despensa" ? ` <span class="nx-muted font-normal" title="${tr("En tu despensa")}">· ${ico("paquete")}</span>` : ""}</span>
                    ${a.por_racion
                        ? `<span class="text-[10px] nx-muted"><span>Ración</span>${a.gramos_racion ? ` (${r1(a.gramos_racion)} g)` : ""}: <span>${valores(a)}</span></span>`
                        : a.unidad
                        ? `<span class="text-[10px] nx-muted"><span translate="no">1 ${esc(tr(a.unidad))}</span>${a.gramos_unidad ? ` (${r1(a.gramos_unidad)} g)` : ""}: <span>${valoresUnidad(a)}</span></span>`
                        : `<span class="text-[10px] nx-muted">Por 100 g: ${valores(a)}</span>`}
                </button>`).join("") + (q ? `
                <button type="button" class="ca-resultado text-xs" data-nombre="${esc(q)}" onclick="anadirAlimentoPropio(this.dataset.nombre)">
                    ＋ <span>Crear a mano:</span> <strong translate="no">${esc(q)}</strong>
                </button>` : "");
        }, q ? 250 : 0);
    }

    // La comida empieza vacía (o la del «+» del Diario, o la última que hayas elegido en esta hoja)
    function nuevoAlimento(datos) {
        hoja.alimentos.push({ gramos: 100, comida: hoja.comida, ...datos });
        document.getElementById("ca-buscar").value = "";
        buscarAlimentoDiario("");
        hoja.foco = null;
        pintarListaAlimentos();
        // Lo normal es cambiar los gramos nada más añadirlo
        const campos = document.querySelectorAll("#ca-lista [data-gramos]");
        campos[campos.length - 1]?.select();
    }

    function elegirAlimentoDiario(i) {
        const a = hoja?.resultados?.[i];
        if (!a) return;
        if (a.por_racion) {
            return nuevoAlimento({
                nombre: a.nombre, origen: "receta", propia: false, racion: true, cantidad: 1, gramosRacion: a.gramos_racion,
                ingredientes: a.ingredientes || null,
                filas: a.ingredientes && a.ingredientes.length ? filasIngredientes(a.ingredientes) : null, verIngredientes: false,
                por100: { kcal: a.calorias_100g, prot: a.proteinas_100g, carb: a.carbohidratos_100g, gras: a.grasas_100g }
            });
        }
        // Si el alimento va por unidades (1 huevo es 1 huevo, pese lo que pese) se añade 1 unidad
        const unidadInfo = a.unidad ? {
            unidad: a.unidad, gramos: a.gramos_unidad,
            por: { kcal: a.calorias_unidad, prot: a.proteinas_unidad, carb: a.carbohidratos_unidad, gras: a.grasas_unidad, ...extrasDe(a, "_unidad") }
        } : null;
        nuevoAlimento({
            nombre: ingles() && a.nombre_en ? a.nombre_en : a.nombre, origen: a.origen, propia: false,
            por100: { kcal: a.calorias_100g, prot: a.proteinas_100g, carb: a.carbohidratos_100g, gras: a.grasas_100g, ...extrasDe(a, "_100g") },
            unidadInfo, unidadGuardada: unidadInfo, modo: unidadInfo ? "u" : "g", cantidad: 1
        });
    }

    function anadirAlimentoPropio(nombre) {
        nuevoAlimento({ nombre, origen: "propio", propia: true, por100: { kcal: 0, prot: 0, carb: 0, gras: 0 }, modo: "g", cantidad: 1 });
    }

    function lineaMacros(m) {
        const pct = porcentajes(m);
        return `
            <div class="grid grid-cols-4 gap-1 text-center text-[10px]">
                <div><span class="block font-bold text-xs">${Math.round(m.kcal)}</span><span class="nx-muted">kcal</span></div>
                ${MACROS.map(x => `<div><span class="block font-bold text-xs" style="color:${x.color()}">${r1(m[x.k])} g</span><span class="nx-muted">${x.corto} · ${pct[x.k]}%</span></div>`).join("")}
            </div>
            <div class="ca-barra">${MACROS.map(x => `<div style="width:${pct[x.k]}%; background:${x.color()}"></div>`).join("")}</div>
            ${lineaExtras(m)}`;
    }

    // Ración con la que se añade cada alimento: gramos, su unidad (huevo, cucharada...) u otra unidad nueva
    function opcionesRacion(a) {
        const opciones = [`<option value="g" ${a.modo === "g" ? "selected" : ""}>g</option>`];
        const guardada = a.unidadGuardada;
        if (guardada) opciones.push(`<option value="u" ${a.modo === "u" && !a.unidadInfo?.nueva ? "selected" : ""} translate="no">${esc(tr(guardada.unidad))}${guardada.gramos ? ` (${r1(guardada.gramos)} g)` : ""}</option>`);
        opciones.push(`<option value="nueva" ${a.unidadInfo?.nueva ? "selected" : ""}>${tr("Otra unidad…")}</option>`);
        return opciones.join("");
    }

    function pintarListaAlimentos() {
        const lista = document.getElementById("ca-lista");
        if (!lista || !hoja) return;
        const comidas = comidasDelDia();
        const campoValor = (i, k, v, etiqueta, fn) => `<label class="text-[9px] nx-muted text-center">${etiqueta}
            <input type="number" inputmode="decimal" step="0.1" min="0" value="${v || ""}" oninput="${fn}(${i}, '${k}', this.value)" class="nx-input text-center !px-1"></label>`;
        const cuatro = (i, v, fn) => `
            <div class="grid grid-cols-4 gap-1.5">
                ${campoValor(i, "kcal", v.kcal, "kcal", fn)}${campoValor(i, "prot", v.prot, "Prot", fn)}${campoValor(i, "carb", v.carb, "Carbs", fn)}${campoValor(i, "gras", v.gras, "Grasas", fn)}
            </div>
            <div class="grid grid-cols-3 gap-1.5">
                ${EXTRAS.map(x => campoValor(i, x.k, v[x.k], x.nombre, fn)).join("")}
            </div>
            <p class="text-[9px] nx-muted">Saturadas, azúcares y fibra: opcionales.</p>`;

        lista.innerHTML = hoja.alimentos.map((a, i) => {
            const porUnidad = a.modo === "u";
            const u = a.unidadInfo;
            return `
            <div class="nx-stat space-y-2${hoja.foco === i ? " ring-1 ring-[color:var(--nx-accent)]" : ""}">
                <div class="flex items-center gap-2">
                    ${a.propia
                        ? `<input value="${esc(a.nombre)}" maxlength="80" oninput="cambiarNombreAlimento(${i}, this.value)" class="nx-input font-semibold flex-1" translate="no">`
                        : `<button type="button" onclick="enfocarAlimento(${i})" title="Ver en la rueda" class="flex-1 min-w-0 text-left text-sm font-semibold truncate" translate="no">${esc(a.nombre)}</button>`}
                    <button type="button" class="nx-muted text-sm px-1" onclick="quitarAlimentoDiario(${i})" aria-label="Quitar">${ico("cerrar")}</button>
                </div>
                ${a.propia && !porUnidad ? `
                <div class="space-y-1">
                    <span class="text-[10px] nx-muted">Valores por 100 g</span>
                    ${cuatro(i, a.por100, "cambiarPor100")}
                </div>` : ""}
                ${porUnidad && u?.nueva ? `
                <div class="grid grid-cols-2 gap-1.5">
                    <label class="text-[9px] nx-muted">Unidad
                        <input value="${esc(u.unidad)}" maxlength="30" placeholder="huevo, cucharada…" oninput="cambiarUnidadNueva(${i}, 'unidad', this.value)" class="nx-input" translate="no"></label>
                    ${a.propia ? "" : `<label class="text-[9px] nx-muted">Gramos por unidad
                        <input type="number" inputmode="decimal" min="0.1" step="0.1" value="${u.gramos || ""}" oninput="cambiarUnidadNueva(${i}, 'gramos', this.value)" class="nx-input text-center"></label>`}
                </div>` : ""}
                ${porUnidad && a.propia ? `
                <div class="space-y-1">
                    <span class="text-[10px] nx-muted">Valores por unidad</span>
                    ${cuatro(i, u.por, "cambiarPorUnidad")}
                </div>` : ""}
                <div class="flex items-center gap-2">
                    ${a.racion
                        ? `<input type="number" inputmode="decimal" data-gramos min="0.25" step="0.25" value="${a.cantidad}" oninput="cambiarCantidadReceta(${i}, this.value)" class="nx-input text-center font-semibold shrink-0" style="width: 4.5rem">
                           <span class="text-xs nx-muted shrink-0">${a.cantidad == 1 ? "ración" : "raciones"}</span>`
                        : `<input type="number" inputmode="decimal" data-gramos min="${porUnidad ? 0.25 : 1}" step="${porUnidad ? 0.5 : 1}" value="${porUnidad ? a.cantidad : a.gramos}"
                               oninput="${porUnidad ? "cambiarCantidadReceta" : "cambiarGramosAlimento"}(${i}, this.value)" class="nx-input text-center font-semibold shrink-0" style="width: 4.5rem">
                           <select onchange="cambiarRacionAlimento(${i}, this.value)" class="nx-input shrink-0 !w-auto max-w-[8rem]" aria-label="Ración">${opcionesRacion(a)}</select>`}
                    ${comidas.length ? `<select id="ca-comida-${i}" onchange="cambiarComidaAlimento(${i}, this.value)" class="nx-input flex-1 min-w-0" aria-label="Elegir comida"
                        ${a.comida ? "" : 'style="border-color: rgb(var(--c-accent-2-text))"'}>${opcionesComida(a.comida)}</select>` : ""}
                </div>
                ${a.filas ? `
                <button type="button" class="ca-chip" onclick="alternarIngredientesPlato(${i})">${ico("lista")} <span>${a.verIngredientes ? tr("Ocultar ingredientes") : tr("Cambiar ingredientes")}</span> (${a.filas.length})</button>
                ${a.verIngredientes ? `
                <div class="space-y-1.5">
                    ${a.filas.map((f, n) => `
                    <div class="flex items-center gap-2 text-xs">
                        <span class="flex-1 min-w-0 truncate" translate="no">${esc(f.nombre)}</span>
                        <input id="ca-ing-${i}-${n}" type="number" inputmode="decimal" min="0" step="any" value="${f.valor}" ${f.base > 0 ? "" : "disabled"}
                               oninput="cambiarIngredientePlato(${i}, ${n}, this.value)" class="nx-input text-center font-semibold shrink-0" style="width: 4.5rem" aria-label="Cantidad">
                        <span class="nx-muted shrink-0 truncate" style="width: 3.5rem" translate="no">${f.porUnidades ? esc(tr(f.unidad)) : "g"}</span>
                        <button type="button" class="nx-muted px-1" onclick="quitarIngredientePlatoDia(${i}, ${n})" aria-label="Quitar">${ico("cerrar")}</button>
                    </div>`).join("")}
                    <p class="text-[10px] nx-muted">Solo para lo que apuntas hoy: el plato guardado no cambia.</p>
                </div>` : ""}` : ""}
                <div id="ca-macros-${i}" class="space-y-1.5">${lineaMacros(macrosDe(a))}</div>
            </div>`;
        }).join("");
        actualizarResumen();
    }

    function cambiarRacionAlimento(i, valor) {
        const a = hoja.alimentos[i];
        if (valor === "g") {
            a.modo = "g";
        } else if (valor === "u" && a.unidadGuardada) {
            a.modo = "u";
            a.unidadInfo = a.unidadGuardada;
            a.cantidad = 1;
        } else {
            a.modo = "u";
            a.cantidad = 1;
            a.unidadInfo = { unidad: "", gramos: null, nueva: true, por: { kcal: 0, prot: 0, carb: 0, gras: 0 } };
        }
        pintarListaAlimentos();
    }

    function cambiarUnidadNueva(i, campo, valor) {
        const u = hoja.alimentos[i].unidadInfo;
        u[campo] = campo === "gramos" ? (parseFloat(valor) || null) : valor;
        refrescarAlimento(i);
    }

    // Un opcional vacío (saturadas, azúcares, fibra) es que no se sabe, no 0
    const valorCampo = (k, valor) => EXTRAS.some(x => x.k === k) && String(valor).trim() === "" ? null : (parseFloat(valor) || 0);
    function cambiarPorUnidad(i, k, valor) { hoja.alimentos[i].unidadInfo.por[k] = valorCampo(k, valor); refrescarAlimento(i); }

    function refrescarAlimento(i) {
        const cont = document.getElementById(`ca-macros-${i}`);
        if (cont) cont.innerHTML = lineaMacros(macrosDe(hoja.alimentos[i]));
        actualizarResumen();
    }

    function cambiarGramosAlimento(i, valor) { hoja.alimentos[i].gramos = parseFloat(valor) || 0; refrescarAlimento(i); }
    function cambiarPor100(i, k, valor) { hoja.alimentos[i].por100[k] = valorCampo(k, valor); refrescarAlimento(i); }
    function cambiarNombreAlimento(i, valor) { hoja.alimentos[i].nombre = valor; actualizarResumen(); }
    function cambiarCantidadReceta(i, valor) {
        const a = hoja.alimentos[i];
        a.cantidad = parseFloat(valor) || 0;
        if (a.filas) {
            // Más raciones = más de cada ingrediente (partiendo de lo que haya en cada uno para una ración)
            a.filas.forEach((f, n) => {
                f.valor = r1((f.porRacion ?? f.base) * a.cantidad);
                const campo = document.getElementById(`ca-ing-${i}-${n}`);
                if (campo) campo.value = f.valor;
            });
        }
        refrescarAlimento(i);
    }

    function alternarIngredientesPlato(i) {
        const a = hoja.alimentos[i];
        a.verIngredientes = !a.verIngredientes;
        pintarListaAlimentos();
    }

    function cambiarIngredientePlato(i, n, valor) {
        const a = hoja.alimentos[i];
        const f = a.filas[n];
        f.valor = valor;
        // Lo que pones es para las raciones elegidas: así cambiar luego las raciones lo escala bien
        f.porRacion = a.cantidad > 0 ? (parseFloat(valor) || 0) / a.cantidad : f.base;
        refrescarAlimento(i);
    }

    function quitarIngredientePlatoDia(i, n) {
        const a = hoja.alimentos[i];
        a.filas.splice(n, 1);
        pintarListaAlimentos();
    }

    function cambiarComidaAlimento(i, valor) {
        hoja.alimentos[i].comida = valor;
        hoja.comida = valor; // los siguientes que añadas van, de entrada, a la misma comida
        document.getElementById(`ca-comida-${i}`)?.style.removeProperty("border-color");
        actualizarResumen();
    }

    function quitarAlimentoDiario(i) {
        hoja.alimentos.splice(i, 1);
        hoja.foco = null;
        pintarListaAlimentos();
    }

    function enfocarAlimento(i) {
        hoja.foco = hoja.foco === i ? null : i;
        pintarListaAlimentos();
    }

    function actualizarResumen() {
        const cont = document.getElementById("ca-resumen");
        const btn = document.getElementById("ca-guardar");
        if (!cont || !hoja) return;
        const n = hoja.alimentos.length;
        const sinComida = comidasDelDia().length > 0 && hoja.alimentos.some(a => !a.comida);
        const unidadOk = (a) => a.modo !== "u" || (a.unidadInfo && a.unidadInfo.unidad.trim() && (a.propia || !a.unidadInfo.nueva || a.unidadInfo.gramos > 0));
        const validos = n > 0 && !sinComida && hoja.alimentos.every(a => (a.racion || a.modo === "u" ? a.cantidad : a.gramos) > 0 && a.nombre.trim() && unidadOk(a)
            && (!a.filas || ingredientesDeFilas(a.filas).length > 0));
        btn.disabled = !validos;
        btn.textContent = sinComida ? tr("Elige la comida de cada alimento")
            : n === 1 ? tr("Añadir 1 alimento") : n ? tr(`Añadir ${n} alimentos`) : tr("Añadir");
        if (!n) {
            if (graficoRueda) { graficoRueda.destroy(); graficoRueda = null; }
            cont.innerHTML = '<p class="text-[11px] nx-muted text-center">Busca y añade cada alimento con sus gramos (por ejemplo 200 g de arroz y 150 g de pollo) o uno de tus platos.</p>';
            return;
        }

        const enFoco = hoja.foco !== null && hoja.alimentos[hoja.foco];
        const m = enFoco ? macrosDe(enFoco) : sumar(hoja.alimentos);
        const pct = porcentajes(m);
        if (!document.getElementById("ca-rueda")) {
            cont.innerHTML = `
                <div class="nx-stat space-y-3">
                    <div class="flex justify-between items-center gap-2">
                        <span id="ca-resumen-titulo" class="text-xs font-semibold truncate"></span>
                        <button id="ca-ver-total" type="button" class="ca-chip hidden">Ver total</button>
                    </div>
                    <div class="flex items-center gap-4">
                        <div class="relative w-32 h-32 shrink-0">
                            <canvas id="ca-rueda"></canvas>
                            <div class="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
                                <span id="ca-rueda-kcal" class="font-display font-bold text-xl leading-none"></span>
                                <span class="text-[10px] nx-muted">kcal</span>
                            </div>
                        </div>
                        <div id="ca-leyenda" class="flex-1 space-y-2 text-xs"></div>
                    </div>
                    <p class="text-[10px] nx-muted">% de cada macro sobre el total de gramos de macros.</p>
                </div>`;
            document.getElementById("ca-ver-total").onclick = () => enfocarAlimento(hoja.foco);
        }
        const titulo = document.getElementById("ca-resumen-titulo");
        titulo.textContent = enFoco ? enFoco.nombre : (n === 1 ? hoja.alimentos[0].nombre : tr("Total"));
        titulo.translate = !enFoco && n > 1;
        document.getElementById("ca-ver-total").classList.toggle("hidden", !enFoco || n === 1);
        document.getElementById("ca-rueda-kcal").textContent = Math.round(m.kcal);
        document.getElementById("ca-leyenda").innerHTML = MACROS.map(x => `
            <div class="flex items-center gap-2">
                <span class="ca-punto" style="background:${x.color()}"></span>
                <span class="flex-1">${x.nombre}</span>
                <strong class="whitespace-nowrap">${r1(m[x.k])} g</strong>
                <span class="nx-muted w-10 text-right">${pct[x.k]}%</span>
            </div>`).join("");
        pintarRueda(m);
    }

    function pintarRueda(m) {
        const canvas = document.getElementById("ca-rueda");
        if (!canvas || !window.Chart) return;
        const hayDatos = m.prot + m.carb + m.gras > 0;
        const datos = hayDatos ? MACROS.map(x => r1(m[x.k])) : [1];
        const colores = hayDatos ? MACROS.map(x => x.color()) : [colorMacro("--c-border", "#888")];
        const etiquetas = hayDatos ? MACROS.map(x => tr(x.nombre)) : [""];
        if (graficoRueda && graficoRueda.canvas === canvas) {
            Object.assign(graficoRueda.data, { labels: etiquetas });
            Object.assign(graficoRueda.data.datasets[0], { data: datos, backgroundColor: colores });
            graficoRueda.update();
            return;
        }
        graficoRueda?.destroy();
        graficoRueda = new Chart(canvas.getContext("2d"), {
            type: "doughnut",
            data: { labels: etiquetas, datasets: [{ data: datos, backgroundColor: colores, borderWidth: 0, hoverOffset: 4 }] },
            options: {
                responsive: true, maintainAspectRatio: false, cutout: "70%", animation: { duration: 250 },
                plugins: {
                    legend: { display: false },
                    tooltip: { enabled: hayDatos, callbacks: { label: (c) => ` ${c.label}: ${c.raw} g` } }
                }
            }
        });
    }

    async function guardarAlimentosDiario() {
        const btn = document.getElementById("ca-guardar");
        const error = document.getElementById("ca-error");
        btn.disabled = true;
        error.classList.add("hidden");
        const fecha = fechaDestino();
        // Se van quitando de la hoja según se guardan: si falla uno, reintentar no duplica los anteriores
        while (hoja && hoja.alimentos.length) {
            const a = hoja.alimentos[0];
            const m = macrosDe(a);
            const porUnidad = !a.racion && a.modo === "u";
            const gramosUnidad = porUnidad ? parseFloat(a.unidadInfo.gramos) || null : null;
            const gramos = a.filas ? null : a.racion ? (a.gramosRacion ? a.gramosRacion * a.cantidad : null)
                : porUnidad ? (gramosUnidad ? gramosUnidad * a.cantidad : null) : a.gramos;
            // Sin peso conocido, las raciones van en el nombre ("Lentejas · 1.5 raciones")
            const nombre = a.racion && !a.filas && !a.gramosRacion && a.cantidad != 1 ? `${a.nombre.trim()} · ${a.cantidad} ${tr("raciones")}` : a.nombre.trim();
            try {
                const res = await fetch(`${API_BASE}/diario/consumo?fecha=${encodeURIComponent(fecha)}`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        nombre, calorias: r1(m.kcal), proteinas: r1(m.prot), carbohidratos: r1(m.carb),
                        grasas: r1(m.gras), gramos: gramos ? r1(gramos) : null, comida: a.comida || null,
                        ...Object.fromEntries(EXTRAS.map(x => [x.campo, m[x.k] != null ? r1(m[x.k]) : null])),
                        unidad: porUnidad ? a.unidadInfo.unidad.trim() : null, cantidad: porUnidad ? a.cantidad : null,
                        // Un plato con ingredientes los guarda (por las raciones comidas) para cambiarlos solo ese día
                        ingredientes: a.filas ? ingredientesDeFilas(a.filas) : null,
                        // Así el alimento queda en la despensa (las recetas no)
                        origen: a.racion ? "receta" : (a.origen || "propio")
                    })
                });
                if (!res.ok) throw new Error(res.status);
            } catch (e) {
                error.textContent = tr("No se pudo guardar. Revisa la conexión y vuelve a intentarlo.");
                error.classList.remove("hidden");
                hoja.foco = null;
                pintarListaAlimentos();
                if (typeof cargarResumenDiario === "function") cargarResumenDiario();
                return;
            }
            hoja.alimentos.shift();
        }
        cerrarAnadirAlimentos();
        if (typeof cargarResumenDiario === "function") cargarResumenDiario();
    }

    // ---------- EDITAR UN ALIMENTO YA APUNTADO ----------
    // Como en la foto de ejemplo: tamaño de ración, número de raciones, comida y una rueda con el % de las kcal
    // que aporta cada macro y sus gramos. Los valores de una ración salen del propio registro (sus totales
    // entre sus gramos o sus unidades); si en la despensa el alimento va por unidades, también se ofrece esa ración.
    let edicion = null;
    let graficoEdicion = null;

    function racionesDeRegistro(r) {
        const tot = { kcal: r.calorias, prot: r.proteinas, carb: r.carbohidratos, gras: r.grasas };
        for (const x of EXTRAS) if (r[x.campo] != null) tot[x.k] = r[x.campo];
        const div = (d) => Object.fromEntries(Object.entries(tot).map(([k, v]) => [k, v / d]));
        const opciones = [];
        if (r.gramos) {
            opciones.push({ id: "g", etiqueta: "1 g", gramos: 1, por: div(r.gramos), inicial: r.gramos });
            opciones.push({ id: "100g", etiqueta: "100 g", gramos: 100, por: div(r.gramos / 100), inicial: r.gramos / 100 });
        }
        if (r.unidad && r.cantidad) {
            const g = r.gramos ? r.gramos / r.cantidad : null;
            opciones.push({ id: "u", etiqueta: `1 ${tr(r.unidad)}${g ? ` (${r1(g)} g)` : ""}`, unidad: r.unidad, gramos: g, por: div(r.cantidad), inicial: r.cantidad });
        }
        if (!opciones.length) opciones.push({ id: "racion", etiqueta: tr("1 ración"), gramos: null, por: tot, inicial: 1 });
        return opciones;
    }

    function abrirEditarRegistro(id) {
        const r = ultimosRegistros.find(x => x.id === id);
        if (!r) return;
        cerrarEditarRegistro();
        const opciones = racionesDeRegistro(r);
        // Por defecto, la ración con la que se apuntó: unidades si fue por unidades, si no gramos
        const inicial = opciones.find(o => o.id === "u") || opciones[0];
        edicion = { registro: r, opciones, racion: inicial.id, numero: r1(inicial.inicial), comida: r.comida || "" };
        // Un plato con ingredientes se edita ingrediente a ingrediente (solo cambia este registro, no el plato)
        const conIngredientes = (r.ingredientes || []).filter(i => i.calorias != null);
        if (conIngredientes.length) {
            edicion.ingredientes = conIngredientes.map(i => {
                const u = !!(i.unidad && i.cantidad);
                const base = u ? i.cantidad : (i.cantidad_gramos || 0);
                return { ...i, porUnidades: u, base, valor: r1(base),
                         m0: { kcal: i.calorias, prot: i.proteinas || 0, carb: i.carbohidratos || 0, gras: i.grasas || 0 } };
            });
        }
        const filasIngredientes = () => edicion.ingredientes.map((i, n) => `
                    <div class="flex items-center gap-2" data-ing="${n}">
                        <span class="flex-1 min-w-0 truncate" translate="no">${esc(i.nombre)}</span>
                        <input type="number" inputmode="decimal" min="0" step="any" value="${i.valor}" oninput="cambiarIngredienteEdicion(${n}, this.value)" ${i.base > 0 ? "" : "disabled"}
                               class="nx-input !w-[5.5rem] text-right font-semibold" style="color: var(--nx-accent-text)" aria-label="Cantidad">
                        <span class="w-14 text-xs nx-muted truncate" translate="no">${i.porUnidades ? esc(tr(i.unidad)) : "g"}</span>
                        <button type="button" class="nx-muted text-sm px-1" onclick="quitarIngredienteEdicion(${n})" aria-label="Quitar">${ico("cerrar")}</button>
                    </div>`).join("");

        const ov = document.createElement("div");
        ov.id = "ed-hoja";
        ov.className = "nx-overlay";
        ov.onclick = (e) => { if (e.target === ov) cerrarEditarRegistro(); };
        ov.innerHTML = `
            <div class="nx-sheet !p-0 overflow-hidden" role="dialog" aria-label="Editar registro">
                <div class="flex items-center justify-between px-4 py-3 border-b" style="border-color: var(--nx-border)">
                    <button type="button" class="text-xl nx-muted px-1" onclick="cerrarEditarRegistro()" aria-label="Volver">${ico("flecha-izq")}</button>
                    <h3 class="font-display font-semibold text-base">Editar registro</h3>
                    <button type="button" id="ed-guardar" class="text-xl px-1" style="color: var(--nx-accent-text)" onclick="guardarEdicionRegistro()" aria-label="Guardar" title="Guardar">${ico("check")}</button>
                </div>
                <div class="px-5 py-4 border-b" style="border-color: var(--nx-border)">
                    <h4 class="font-display font-bold text-2xl leading-tight" translate="no">${esc(r.nombre)}</h4>
                </div>
                <div class="px-5 py-4 space-y-3 text-sm">
                    ${edicion.ingredientes ? `
                    <div class="space-y-2">
                        <span class="text-[11px] uppercase tracking-wider nx-muted">Ingredientes</span>
                        <div id="ed-ingredientes" class="space-y-2">${filasIngredientes()}</div>
                        <p class="text-[10px] nx-muted">Los cambios solo valen para este día; el plato no cambia.</p>
                    </div>` : `
                    <label class="flex items-center justify-between gap-3">
                        <span>Tamaño de ración</span>
                        <select id="ed-racion" onchange="cambiarRacionEdicion(this.value)" class="nx-input !w-auto min-w-[8.5rem] text-right font-semibold" style="color: var(--nx-accent-text)" translate="no">
                            ${opciones.map(o => `<option value="${o.id}" ${o.id === edicion.racion ? "selected" : ""}>${esc(o.etiqueta)}</option>`).join("")}
                        </select>
                    </label>
                    <label class="flex items-center justify-between gap-3">
                        <span>Número de raciones</span>
                        <input id="ed-numero" type="number" inputmode="decimal" min="0" step="any" value="${edicion.numero}" oninput="cambiarNumeroEdicion(this.value)"
                               class="nx-input !w-[6.5rem] text-right font-semibold" style="color: var(--nx-accent-text)">
                    </label>`}
                    ${comidasDelDia().length || r.comida ? `
                    <label class="flex items-center justify-between gap-3">
                        <span>Comida del plan</span>
                        <select id="ed-comida" onchange="cambiarComidaEdicion(this.value)" class="nx-input !w-auto min-w-[8.5rem] text-right font-semibold" style="color: var(--nx-accent-text)">
                            ${(comidasDelDia().some(c => igual(c, r.comida)) || !r.comida ? "" : `<option value="${esc(r.comida)}" selected>${esc(r.comida)}</option>`)}
                            ${r.comida ? "" : `<option value="" selected>${tr("Sin comida asignada")}</option>`}
                            ${comidasDelDia().map(c => `<option value="${esc(c)}" ${igual(c, r.comida) ? "selected" : ""}>${esc(c)}</option>`).join("")}
                        </select>
                    </label>` : ""}
                </div>
                <div class="px-5 py-4 flex items-center gap-4 border-t" style="border-color: var(--nx-border)">
                    <div class="relative w-28 h-28 shrink-0">
                        <canvas id="ed-rueda"></canvas>
                        <div class="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
                            <span id="ed-kcal" class="font-display font-bold text-2xl leading-none"></span>
                            <span class="text-[11px] nx-muted">kcal</span>
                        </div>
                    </div>
                    <div id="ed-macros" class="flex-1 grid grid-cols-3 gap-1 text-center"></div>
                </div>
                <p class="px-5 text-[10px] nx-muted">% de las calorías que aporta cada macro.</p>
                <div id="ed-extras" class="px-5 pt-2"></div>
                <p id="ed-error" class="px-5 pt-2 text-[11px] text-rose-400 hidden"></p>
                <div class="p-4 flex gap-2">
                    <button type="button" class="nx-btn nx-btn-ghost flex-1" onclick="eliminarDesdeEdicion()">${ico("papelera")} Eliminar</button>
                    <button type="button" class="nx-btn nx-btn-primary flex-[2]" onclick="guardarEdicionRegistro()">Guardar cambios</button>
                </div>
            </div>`;
        document.body.appendChild(ov);
        pintarEdicion();
        if (!edicion.ingredientes && !opciones.some(o => o.id === "u")) buscarUnidadEdicion(r);
    }

    function macrosIngrediente(i) {
        const f = i.base > 0 ? (parseFloat(i.valor) || 0) / i.base : 1;
        return Object.fromEntries(Object.entries(i.m0).map(([k, v]) => [k, v * f]));
    }

    function cambiarIngredienteEdicion(n, valor) {
        if (!edicion?.ingredientes) return;
        edicion.ingredientes[n].valor = valor;
        pintarEdicion();
    }

    function quitarIngredienteEdicion(n) {
        if (!edicion?.ingredientes) return;
        edicion.ingredientes.splice(n, 1);
        document.querySelector(`#ed-ingredientes [data-ing="${n}"]`)?.remove();
        // Se renumeran las filas que quedan
        document.querySelectorAll("#ed-ingredientes [data-ing]").forEach((fila, i) => {
            fila.dataset.ing = i;
            fila.querySelector("input").setAttribute("oninput", `cambiarIngredienteEdicion(${i}, this.value)`);
            fila.querySelector("button").setAttribute("onclick", `quitarIngredienteEdicion(${i})`);
        });
        pintarEdicion();
    }

    // Si el alimento va por unidades en la despensa (o en la base), se ofrece también esa ración: «1 huevo (60 g)»
    async function buscarUnidadEdicion(r) {
        try {
            const res = await fetch(`${API_BASE}/alimentos/buscar?q=${encodeURIComponent(r.nombre)}`);
            if (!res.ok) return;
            const a = (await res.json()).find(x => !x.por_racion && x.unidad && (igual(x.nombre, r.nombre) || igual(x.nombre_en, r.nombre)));
            if (!a || !edicion || edicion.registro.id !== r.id) return;
            edicion.opciones.push({
                id: "u", etiqueta: `1 ${tr(a.unidad)}${a.gramos_unidad ? ` (${r1(a.gramos_unidad)} g)` : ""}`, unidad: a.unidad, gramos: a.gramos_unidad,
                por: { kcal: a.calorias_unidad, prot: a.proteinas_unidad, carb: a.carbohidratos_unidad, gras: a.grasas_unidad, ...extrasDe(a, "_unidad") }
            });
            const select = document.getElementById("ed-racion");
            if (select) select.insertAdjacentHTML("beforeend", `<option value="u">${esc(edicion.opciones.at(-1).etiqueta)}</option>`);
        } catch (e) { /* sin esa opción */ }
    }

    function cambiarComidaEdicion(valor) {
        if (edicion) edicion.comida = valor;
    }

    function cerrarEditarRegistro() {
        graficoEdicion?.destroy();
        graficoEdicion = null;
        document.getElementById("ed-hoja")?.remove();
        edicion = null;
    }

    function macrosEdicion() {
        if (edicion.ingredientes) {
            const m = edicion.ingredientes.map(macrosIngrediente).reduce((s, x) => ({
                kcal: s.kcal + x.kcal, prot: s.prot + x.prot, carb: s.carb + x.carb, gras: s.gras + x.gras }), { kcal: 0, prot: 0, carb: 0, gras: 0 });
            return { o: null, n: edicion.ingredientes.length, m };
        }
        const o = edicion.opciones.find(x => x.id === edicion.racion);
        const n = parseFloat(edicion.numero) || 0;
        return { o, n, m: { kcal: o.por.kcal * n, prot: o.por.prot * n, carb: o.por.carb * n, gras: o.por.gras * n, ...escalarExtras(o.por, n) } };
    }

    // Saturadas, azúcares y fibra del registro para lo que se ve: los de la ración elegida o, si no los tiene,
    // los apuntados escalados con su macro (igual que hace el servidor al guardar sin ellos)
    function extrasEdicion(m) {
        const r = edicion.registro;
        const de = { sat: ["gras", "grasas"], azu: ["carb", "carbohidratos"], fib: ["carb", "carbohidratos"] };
        return Object.fromEntries(EXTRAS.map(x => {
            if (m[x.k] != null) return [x.k, m[x.k]];
            if (r[x.campo] == null) return [x.k, null];
            const [k, campo] = de[x.k];
            const base = r[campo] || r.calorias, ahora = r[campo] ? m[k] : m.kcal;
            return [x.k, base ? r[x.campo] * ahora / base : r[x.campo]];
        }));
    }

    function cambiarRacionEdicion(id) {
        // Se mantiene la misma cantidad comida: 80 g son 0,8 raciones de 100 g
        const antes = macrosEdicion();
        const nueva = edicion.opciones.find(x => x.id === id);
        const total = antes.m.kcal || antes.m.prot + antes.m.carb + antes.m.gras;
        const porUna = nueva.por.kcal || nueva.por.prot + nueva.por.carb + nueva.por.gras;
        edicion.racion = id;
        edicion.numero = porUna > 0 ? Math.round(total / porUna * 100) / 100 : 1;
        document.getElementById("ed-numero").value = edicion.numero;
        pintarEdicion();
    }

    function cambiarNumeroEdicion(valor) {
        edicion.numero = valor;
        pintarEdicion();
    }

    // % de las kcal de cada macro (como en la foto: 36,4 g de carbos = 78 % de 187 kcal)
    function porcentajesKcal(m) {
        const kcal = { carb: m.carb * 4, gras: m.gras * 9, prot: m.prot * 4 };
        const total = kcal.carb + kcal.gras + kcal.prot;
        return Object.fromEntries(Object.entries(kcal).map(([k, v]) => [k, total > 0 ? Math.round(v / total * 100) : 0]));
    }

    function pintarEdicion() {
        if (!edicion) return;
        const { m, n } = macrosEdicion();
        const pct = porcentajesKcal(m);
        // Mismo orden que la foto: carbohidratos, grasas, proteínas
        const orden = ["carb", "gras", "prot"].map(k => MACROS.find(x => x.k === k));
        document.getElementById("ed-kcal").textContent = Math.round(m.kcal);
        document.getElementById("ed-macros").innerHTML = orden.map(x => `
            <div>
                <span class="block text-xs font-semibold" style="color:${x.color()}">${pct[x.k]}%</span>
                <span class="block font-display text-lg font-bold leading-tight">${r1(m[x.k])} g</span>
                <span class="block text-[11px] nx-muted">${x.nombre}</span>
            </div>`).join("");
        const extras = document.getElementById("ed-extras");
        if (extras) {
            // Siempre a la vista al pulsar un alimento del día; «—» si no se sabe
            const e = extrasEdicion(m);
            extras.innerHTML = `
                <div class="grid grid-cols-3 gap-1 text-center py-2 border-t" style="border-color: var(--nx-border)">
                    ${EXTRAS.map(x => `
                    <div>
                        <span class="block text-sm font-semibold">${e[x.k] != null ? `${r1(e[x.k])} g` : "—"}</span>
                        <span class="block text-[10px] nx-muted">${x.nombre}</span>
                    </div>`).join("")}
                </div>
                <p class="text-[10px] nx-muted text-center pb-1">De las grasas: saturadas. De los carbohidratos: azúcares y fibra.</p>`;
        }
        const btn = document.getElementById("ed-guardar");
        if (btn) btn.disabled = !(n > 0);

        const canvas = document.getElementById("ed-rueda");
        if (!canvas || !window.Chart) return;
        const hay = m.prot + m.carb + m.gras > 0;
        const datos = hay ? orden.map(x => x.k === "gras" ? m.gras * 9 : m[x.k] * 4) : [1];
        const colores = hay ? orden.map(x => x.color()) : [colorMacro("--c-border", "#888")];
        if (graficoEdicion) {
            graficoEdicion.data.datasets[0].data = datos;
            graficoEdicion.data.datasets[0].backgroundColor = colores;
            graficoEdicion.update();
            return;
        }
        graficoEdicion = new Chart(canvas.getContext("2d"), {
            type: "doughnut",
            data: { labels: hay ? orden.map(x => tr(x.nombre)) : [""], datasets: [{ data: datos, backgroundColor: colores, borderWidth: 0 }] },
            options: { responsive: true, maintainAspectRatio: false, cutout: "78%", animation: { duration: 200 },
                       plugins: { legend: { display: false }, tooltip: { enabled: false } } }
        });
    }

    async function guardarEdicionRegistro() {
        if (!edicion) return;
        const { o, n, m } = macrosEdicion();
        const error = document.getElementById("ed-error");
        if (!(n > 0) && !edicion.ingredientes) {
            error.textContent = tr("Pon cuántas raciones has comido.");
            error.classList.remove("hidden");
            return;
        }
        const r = edicion.registro;
        if (edicion.ingredientes) {
            const ingredientes = edicion.ingredientes.map(i => {
                const x = macrosIngrediente(i);
                const f = i.base > 0 ? (parseFloat(i.valor) || 0) / i.base : 1;
                return {
                    nombre: i.nombre, unidad: i.porUnidades ? i.unidad : null,
                    cantidad: i.porUnidades ? Math.round(i.cantidad * f * 100) / 100 : null,
                    cantidad_gramos: r1((i.cantidad_gramos || 0) * f),
                    calorias: r1(x.kcal), proteinas: r1(x.prot), carbohidratos: r1(x.carb), grasas: r1(x.gras)
                };
            }).filter(i => i.calorias > 0 || i.proteinas > 0 || i.carbohidratos > 0 || i.grasas > 0 || i.cantidad_gramos > 0);
            if (!ingredientes.length) {
                error.textContent = tr("Deja al menos un ingrediente o borra el registro.");
                error.classList.remove("hidden");
                return;
            }
            return enviarEdicion(r, {
                nombre: r.nombre, calorias: r1(m.kcal), proteinas: r1(m.prot), carbohidratos: r1(m.carb), grasas: r1(m.gras),
                comida: edicion.comida || null, gramos: r.gramos, ingredientes
            });
        }
        const porUnidad = o.id === "u";
        // Gramos: los de la ración elegida; con «1 ración» sin peso se escalan los que hubiera
        const gramos = o.gramos ? o.gramos * n : null;
        const cuerpo = {
            nombre: r.nombre, calorias: r1(m.kcal), proteinas: r1(m.prot), carbohidratos: r1(m.carb), grasas: r1(m.gras),
            comida: edicion.comida || null, gramos: gramos ? r1(gramos) : null,
            unidad: porUnidad ? o.unidad : null, cantidad: porUnidad ? Math.round(n * 100) / 100 : null,
            // Los que no se saben para esta ración los escala el servidor con su macro
            ...Object.fromEntries(EXTRAS.filter(x => m[x.k] != null).map(x => [x.campo, r1(m[x.k])]))
        };
        return enviarEdicion(r, cuerpo);
    }

    async function enviarEdicion(r, cuerpo) {
        const error = document.getElementById("ed-error");
        try {
            const res = await fetch(`${API_BASE}/diario/consumo/${r.id}`, {
                method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo)
            });
            if (!res.ok) throw new Error(res.status);
        } catch (e) {
            error.textContent = tr("No se pudo guardar. Revisa la conexión y vuelve a intentarlo.");
            error.classList.remove("hidden");
            return;
        }
        cerrarEditarRegistro();
        if (typeof cargarResumenDiario === "function") cargarResumenDiario();
    }

    async function eliminarDesdeEdicion() {
        const id = edicion?.registro.id;
        if (!id || !confirm("¿Deseas eliminar este registro de comida?")) return;
        const res = await fetch(`${API_BASE}/diario/consumo/${id}`, { method: "DELETE" });
        if (res.ok) {
            cerrarEditarRegistro();
            if (typeof cargarResumenDiario === "function") cargarResumenDiario();
        }
    }

    function crearFabAnadir() {
        if (document.getElementById("ca-fab")) return;
        const fab = document.createElement("button");
        fab.id = "ca-fab";
        fab.className = "nx-fab nx-fab-add";
        fab.title = "Añadir alimentos";
        fab.setAttribute("aria-label", "Añadir alimentos");
        fab.textContent = "+";
        fab.onclick = () => abrirAnadirAlimentos();
        document.body.appendChild(fab);
    }

    // La rueda usa los colores del tema
    window.addEventListener("nutri:tema", () => {
        if (hoja) { graficoRueda?.destroy(); graficoRueda = null; pintarListaAlimentos(); }
        if (edicion) { graficoEdicion?.destroy(); graficoEdicion = null; pintarEdicion(); }
    });

    Object.assign(window, {
        pintarEditorComidas, leerComidas, abrirComidasDia, cerrarComidasDia, renombrarComidaDia, anadirComidaDia, quitarComidaDia,
        moverComidaDia, volverComidasPlan, guardarComidasDia, cambiarNumeroComidas, pintarRegistrosPorComida, comidasDelDia, comidaSugerida,
        abrirAnadirAlimentos, cerrarAnadirAlimentos, buscarAlimentoDiario, elegirAlimentoDiario, cambiarVistaAnadir,
        alternarIngredientesPlato, cambiarIngredientePlato, quitarIngredientePlatoDia,
        anadirAlimentoPropio, cambiarGramosAlimento, cambiarCantidadReceta, cambiarPor100, cambiarNombreAlimento, cambiarComidaAlimento,
        cambiarRacionAlimento, cambiarUnidadNueva, cambiarPorUnidad, cantidadRegistro, textoUnidades,
        quitarAlimentoDiario, enfocarAlimento, guardarAlimentosDiario,
        abrirEditarRegistro, cerrarEditarRegistro, cambiarIngredienteEdicion, quitarIngredienteEdicion, cambiarComidaEdicion, cambiarRacionEdicion, cambiarNumeroEdicion, guardarEdicionRegistro, eliminarDesdeEdicion
    });

    crearFabAnadir();
})();

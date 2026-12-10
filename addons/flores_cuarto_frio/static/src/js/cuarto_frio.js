(function () {
    "use strict";

    const ETIQUETA_RE = /^ET-\d{4}-\d{5}$/;
    const PESO_RE = /^\d+(\.\d)?$/;
    const BOX_VOL_CENTI = { QB: 625, HB: 1250, FB: 2500 };
    const REQUEST_TIMEOUT_MS = 10000;

    const state = {
        token: "tok-cf-01",
        guias: [],
        resumen: null,
        sending: false,
    };

    const dom = {};

    function cacheDom() {
        dom.main = document.getElementById("contenido-principal");
        dom.selectSesion = document.getElementById("select-sesion");
        dom.btnCerrarTurno = document.getElementById("btn-cerrar-turno");
        dom.selectGuia = document.getElementById("select-guia");
        dom.alertaGlobal = document.getElementById("alerta-global");
        dom.badgeEstado = document.getElementById("badge-estado");
        dom.metaVuelo = document.getElementById("meta-vuelo");
        dom.metaMarcacion = document.getElementById("meta-marcacion");
        dom.metaCorte = document.getElementById("meta-corte");
        dom.kpiCajas = document.getElementById("kpi-cajas");
        dom.kpiFulls = document.getElementById("kpi-fulls");
        dom.kpiCobrable = document.getElementById("kpi-cobrable");
        dom.kpiDisponible = document.getElementById("kpi-disponible");
        dom.panelComercial = document.getElementById("panel-comercial");
        dom.comCliente = document.getElementById("com-cliente");
        dom.comTarifa = document.getElementById("com-tarifa");
        dom.comFlete = document.getElementById("com-flete");
        dom.tbodyUltimas = document.getElementById("tbody-ultimas");
        dom.seccionForm = document.getElementById("seccion-formulario");
        dom.form = document.getElementById("form-caja");
        dom.etiqueta = document.getElementById("input-etiqueta");
        dom.producto = document.getElementById("select-producto");
        dom.tallos = document.getElementById("input-tallos");
        dom.peso = document.getElementById("input-peso");
        dom.precheck = document.getElementById("precheck-cupo");
        dom.estadoRed = document.getElementById("estado-red");
        dom.btnRegistrar = document.getElementById("btn-registrar");
    }

    function getSelectedTipo() {
        const checked = dom.form.querySelector('input[name="tipo"]:checked');
        return checked ? checked.value : "";
    }

    function calcProjectedChargeable(resumen, tipo, pesoBrutoKg) {
        const volBoxCenti = BOX_VOL_CENTI[tipo];
        if (!resumen || !volBoxCenti || Number.isNaN(pesoBrutoKg)) {
            return null;
        }
        const brutoCenti = Math.round(resumen.peso_bruto_kg * 100) + Math.round(pesoBrutoKg * 100);
        const volCenti = Math.round(resumen.peso_volumetrico_kg * 100) + volBoxCenti;
        const mayorCenti = Math.max(brutoCenti, volCenti);
        return Math.ceil(mayorCenti / 50) / 2;
    }

    function validateClientForm() {
        const errores = [];
        const etiqueta = dom.etiqueta.value.trim();
        const tipo = getSelectedTipo();
        const producto = dom.producto.value;
        const tallosRaw = dom.tallos.value.trim();
        const tallos = Number(tallosRaw);
        const pesoRaw = dom.peso.value.trim();
        const peso = Number(pesoRaw);

        if (!ETIQUETA_RE.test(etiqueta)) {
            errores.push({ campo: "etiqueta", mensaje: "Formato requerido: ET-MMDD-NNNNN." });
        }
        if (!BOX_VOL_CENTI[tipo]) {
            errores.push({ campo: "tipo", mensaje: "Seleccione QB, HB o FB." });
        }
        if (!producto) {
            errores.push({ campo: "producto", mensaje: "Seleccione un producto válido." });
        }
        if (!tallosRaw || !Number.isInteger(tallos) || tallos < 1 || tallos > 600) {
            errores.push({ campo: "tallos", mensaje: "Debe ser un entero entre 1 y 600." });
        }
        if (!pesoRaw || !PESO_RE.test(pesoRaw) || peso <= 0 || peso > 40) {
            errores.push({ campo: "peso_bruto_kg", mensaje: "Debe ser mayor a 0, hasta 40 y con 1 decimal." });
        }

        return {
            errores,
            payload: { etiqueta, tipo, producto, tallos, peso_bruto_kg: peso },
        };
    }

    function clearFieldErrors() {
        const map = {
            etiqueta: dom.etiqueta,
            producto: dom.producto,
            tallos: dom.tallos,
            peso_bruto_kg: dom.peso,
        };
        Object.keys(map).forEach((k) => {
            map[k].removeAttribute("aria-invalid");
            const el = document.getElementById("err-" + k);
            if (el) el.textContent = "";
        });
        const errTipo = document.getElementById("err-tipo");
        if (errTipo) errTipo.textContent = "";
    }

    function renderFieldErrors(errores) {
        clearFieldErrors();
        const inputMap = {
            etiqueta: dom.etiqueta,
            producto: dom.producto,
            tallos: dom.tallos,
            peso_bruto_kg: dom.peso,
        };
        let firstField = null;
        errores.forEach((err) => {
            const errEl = document.getElementById("err-" + err.campo);
            if (errEl) errEl.textContent = err.mensaje;
            if (inputMap[err.campo]) {
                inputMap[err.campo].setAttribute("aria-invalid", "true");
                if (!firstField) firstField = inputMap[err.campo];
            }
        });
        if (firstField) firstField.focus();
    }

    function updatePrecheck() {
        const resumen = state.resumen;
        if (!resumen) return;

        if (resumen.estado === "CERRADA") {
            dom.precheck.className = "precheck-box precheck-err";
            dom.precheck.textContent = "Guía cerrada por corte: no se pueden registrar más cajas.";
            return;
        }

        const peso = Number(dom.peso.value);
        if (!dom.peso.value || Number.isNaN(peso) || peso <= 0) {
            dom.precheck.className = "precheck-box";
            dom.precheck.textContent = "Ingrese el peso bruto para verificar si la caja cabe en la guía.";
            return;
        }

        const proyectado = calcProjectedChargeable(resumen, getSelectedTipo(), peso);
        if (proyectado <= resumen.cupo_kg) {
            const restante = (resumen.cupo_kg - proyectado).toFixed(1);
            dom.precheck.className = "precheck-box precheck-ok";
            dom.precheck.textContent = `Cabe en la guía · Cobrable proyectado: ${proyectado.toFixed(1)} / ${resumen.cupo_kg} kg (quedarán ${restante} kg).`;
        } else {
            const exceso = (proyectado - resumen.cupo_kg).toFixed(1);
            dom.precheck.className = "precheck-box precheck-err";
            dom.precheck.textContent = `NO cabe en la guía · Cobrable proyectado: ${proyectado.toFixed(1)} kg (excede por ${exceso} kg).`;
        }
    }

    function renderResumen(resumen) {
        state.resumen = resumen;
        dom.badgeEstado.textContent = resumen.estado;
        dom.badgeEstado.className = resumen.estado === "ABIERTA" ? "badge badge-open" : "badge badge-closed";
        dom.metaVuelo.textContent = "Vuelo: " + resumen.vuelo;
        dom.metaMarcacion.textContent = "Marcación: " + resumen.marcacion;
        dom.metaCorte.textContent = "Corte: " + resumen.corte.slice(11, 16) + " COT";

        dom.kpiCajas.textContent = resumen.cajas;
        dom.kpiFulls.textContent = resumen.fulls.toFixed(2);
        dom.kpiCobrable.textContent = `${resumen.peso_cobrable_kg.toFixed(1)} / ${resumen.cupo_kg}`;
        dom.kpiDisponible.textContent = resumen.disponible_kg.toFixed(1);

        // Protección en cliente: solo renderiza si la API devolvió campos comerciales
        const isComercial = Object.prototype.hasOwnProperty.call(resumen, "cliente");
        dom.panelComercial.hidden = !isComercial;
        dom.seccionForm.hidden = isComercial;
        if (isComercial) {
            dom.comCliente.textContent = resumen.cliente;
            dom.comTarifa.textContent = resumen.tarifa_usd_kg.toFixed(2);
            dom.comFlete.textContent = resumen.flete_usd.toFixed(2);
        } else {
            dom.comCliente.textContent = "--";
            dom.comTarifa.textContent = "--";
            dom.comFlete.textContent = "--";
        }

        renderUltimasCajas(resumen.ultimas_cajas || []);
        updatePrecheck();
    }

    function renderUltimasCajas(cajas) {
        dom.tbodyUltimas.textContent = "";
        cajas.forEach((c) => {
            const tr = document.createElement("tr");
            [c.etiqueta, c.tipo, c.producto, c.peso_bruto_kg.toFixed(1), c.tableta].forEach((val) => {
                const td = document.createElement("td");
                td.textContent = String(val);
                tr.appendChild(td);
            });
            dom.tbodyUltimas.appendChild(tr);
        });
    }

    function showBanner(el, text, kind) {
        el.textContent = text;
        el.className = "banner banner-" + kind;
        el.hidden = false;
    }

    async function fetchWithTimeout(url, options) {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
        try {
            return await fetch(url, { ...options, signal: controller.signal, cache: "no-store" });
        } finally {
            clearTimeout(timer);
        }
    }

    async function loadGuia(numero) {
        dom.alertaGlobal.hidden = true;
        try {
            const resp = await fetchWithTimeout(`/api/v1/guias/${encodeURIComponent(numero)}`, {
                method: "GET",
                headers: { Authorization: "Bearer " + state.token },
            });
            if (!resp.ok) {
                showBanner(dom.alertaGlobal, `Error ${resp.status} al consultar la guía.`, "err");
                return;
            }
            const data = await resp.json();
            renderResumen(data);
        } catch (_err) {
            showBanner(dom.alertaGlobal, "Sin conexión al consultar la guía. Reintente.", "warn");
        }
    }

    async function handleFormSubmit(evt) {
        evt.preventDefault();
        if (state.sending) return;

        dom.estadoRed.hidden = true;
        dom.alertaGlobal.hidden = true;
        const { errores, payload } = validateClientForm();
        if (errores.length > 0) {
            renderFieldErrors(errores);
            return;
        }
        clearFieldErrors();
        await submitBoxToApi(payload);
    }

    async function submitBoxToApi(payload) {
        const numero = dom.selectGuia.value;
        state.sending = true;
        dom.btnRegistrar.disabled = true;
        dom.btnRegistrar.textContent = "Enviando...";

        try {
            const resp = await fetchWithTimeout(`/api/v1/guias/${encodeURIComponent(numero)}/cajas`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    Authorization: "Bearer " + state.token,
                },
                body: JSON.stringify(payload),
            });
            const body = await resp.json();
            await handleApiPostResponse(resp.status, body, numero);
        } catch (_networkErr) {
            // El formulario NO se limpia: el operario reintenta sin volver a digitar
            showBanner(
                dom.estadoRed,
                "Conexión interrumpida. Los datos de la caja se conservan; presione «Reintentar envío» cuando vuelva el Wi-Fi.",
                "warn"
            );
            dom.btnRegistrar.textContent = "Reintentar envío";
            return;
        } finally {
            state.sending = false;
            dom.btnRegistrar.disabled = false;
            if (dom.estadoRed.hidden) {
                dom.btnRegistrar.textContent = "Registrar caja";
            }
        }
    }

    async function handleApiPostResponse(status, body, numero) {
        if (status === 201) {
            dom.etiqueta.value = "";
            dom.tallos.value = "";
            dom.peso.value = "";
            // loadGuia() oculta la alerta al empezar: el mensaje de éxito se muestra después.
            await loadGuia(numero);
            showBanner(dom.alertaGlobal, `Caja ${body.etiqueta} registrada correctamente.`, "ok");
            dom.etiqueta.focus();
            return;
        }
        if (status === 400 && body.errores) {
            renderFieldErrors(body.errores);
            return;
        }
        if (status === 409) {
            showBanner(dom.alertaGlobal, `${body.motivo}: ${body.mensaje}`, "err");
            if (body.resumen) renderResumen(body.resumen);
            return;
        }
        showBanner(dom.alertaGlobal, body.mensaje || `Error HTTP ${status}.`, "err");
    }

    function handleCerrarTurno() {
        // Limpia estado sensible en memoria y formulario al rotar turno
        state.resumen = null;
        dom.form.reset();
        clearFieldErrors();
        dom.comCliente.textContent = "--";
        dom.comTarifa.textContent = "--";
        dom.comFlete.textContent = "--";
        dom.panelComercial.hidden = true;
        dom.tbodyUltimas.textContent = "";
        showBanner(dom.alertaGlobal, "Turno cerrado y datos limpiados de la tableta.", "ok");
    }

    function init() {
        cacheDom();
        state.guias = JSON.parse(dom.main.dataset.guias || "[]");
        state.guias.forEach((g) => {
            const opt = document.createElement("option");
            opt.value = g.numero;
            opt.textContent = `${g.numero} (${g.vuelo} · ${g.marcacion})`;
            dom.selectGuia.appendChild(opt);
        });

        dom.selectSesion.addEventListener("change", () => {
            state.token = dom.selectSesion.value;
            loadGuia(dom.selectGuia.value);
        });
        dom.btnCerrarTurno.addEventListener("click", handleCerrarTurno);
        dom.selectGuia.addEventListener("change", () => loadGuia(dom.selectGuia.value));
        dom.form.addEventListener("submit", handleFormSubmit);
        dom.form.addEventListener("input", updatePrecheck);
        dom.form.addEventListener("change", updatePrecheck);

        if (state.guias.length > 0) {
            loadGuia(state.guias[0].numero);
        }
    }

    document.addEventListener("DOMContentLoaded", init);
})();
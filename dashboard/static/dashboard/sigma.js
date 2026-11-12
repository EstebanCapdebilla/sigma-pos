/* =====================================================================
   SIGMA · Interacción de las páginas
   - Menú lateral en celular
   - Globos de ayuda al pasar el cursor (data-tip y data-tip-ref)
   - Ventanas emergentes (data-abrir="id" abre un <dialog>)
   - Avisos flotantes que se cierran solos
   - Cifras que "cuentan" al cargar
   - Tablas: buscar, filtrar por estado y ordenar por columna
   - Estilo común de los gráficos (Chart.js)
   Todo se conecta con addEventListener: la política de seguridad (CSP)
   no permite onclick="..." escrito en el HTML.
   ===================================================================== */
(function () {
    'use strict';

    const reducirMovimiento = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const $ = (sel, raiz) => (raiz || document).querySelector(sel);
    const $$ = (sel, raiz) => Array.from((raiz || document).querySelectorAll(sel));

    /* ---------- Menú lateral ----------
       En computador, el botón oculta o muestra el menú y lo recuerda en la cookie sigma_lateral
       (base.html la lee para que la página cargue ya con el menú como se dejó).
       En celular, el botón abre el menú encima de la página. */
    const esCelular = window.matchMedia('(max-width: 900px)');

    function iniciarMenu() {
        const boton = $('.boton-menu');
        if (!boton) return;
        const actualizarBoton = () => {
            const visible = esCelular.matches
                ? document.body.classList.contains('menu-abierto')
                : !document.body.classList.contains('lateral-oculto');
            boton.setAttribute('aria-expanded', visible);
            boton.setAttribute('aria-label', visible ? 'Ocultar menú' : 'Mostrar menú');
            boton.setAttribute('data-tip', visible ? 'Ocultar menú' : 'Mostrar menú');
        };
        actualizarBoton();
        esCelular.addEventListener('change', actualizarBoton);
        boton.addEventListener('click', () => {
            if (esCelular.matches) {
                document.body.classList.toggle('menu-abierto');
            } else {
                const oculto = document.body.classList.toggle('lateral-oculto');
                document.cookie = 'sigma_lateral=' + (oculto ? 'oculto' : 'visible') + '; path=/; max-age=31536000; SameSite=Lax';
                // Los gráficos se reajustan al nuevo ancho cuando termina la animación
                setTimeout(() => window.dispatchEvent(new Event('resize')), 260);
            }
            actualizarBoton();
        });
        document.addEventListener('click', e => {
            if (document.body.classList.contains('menu-abierto') && !e.target.closest('.lateral, .boton-menu')) {
                document.body.classList.remove('menu-abierto');
                actualizarBoton();
            }
        });
    }

    /* ---------- Globos de ayuda ---------- */
    let globo, dueno, temporizador;

    function contenidoGlobo(el) {
        const ref = el.getAttribute('data-tip-ref');
        if (ref) {
            const plantilla = document.getElementById(ref);
            return plantilla ? plantilla.innerHTML : '';
        }
        const texto = document.createElement('span');
        texto.textContent = el.getAttribute('data-tip');
        const titulo = el.getAttribute('data-tip-titulo');
        if (titulo) {
            const t = document.createElement('span');
            t.className = 'tip-titulo';
            t.textContent = titulo;
            return t.outerHTML + texto.outerHTML;
        }
        return texto.outerHTML;
    }

    function ubicarGlobo(el) {
        const r = el.getBoundingClientRect();
        const g = globo.getBoundingClientRect();
        const margen = 10;
        let top = r.top - g.height - margen;
        if (top < 8) top = r.bottom + margen;                       // si no cabe arriba, va abajo
        let left = r.left + r.width / 2 - g.width / 2;
        left = Math.max(8, Math.min(left, window.innerWidth - g.width - 8));
        globo.style.top = top + 'px';
        globo.style.left = left + 'px';
    }

    function mostrarGlobo(el) {
        clearTimeout(temporizador);
        temporizador = setTimeout(() => {
            if (!globo) {
                globo = document.createElement('div');
                globo.className = 'tip';
                globo.id = 'globo-sigma';
                globo.setAttribute('role', 'tooltip');
                document.body.appendChild(globo);
            }
            globo.innerHTML = contenidoGlobo(el);
            dueno = el;
            el.setAttribute('aria-describedby', 'globo-sigma');
            globo.classList.remove('visible');
            ubicarGlobo(el);
            requestAnimationFrame(() => globo.classList.add('visible'));
        }, 110);
    }

    function ocultarGlobo() {
        clearTimeout(temporizador);
        if (globo) globo.classList.remove('visible');
        if (dueno) dueno.removeAttribute('aria-describedby');
        dueno = null;
    }

    function iniciarGlobos() {
        const selector = '[data-tip], [data-tip-ref]';
        document.addEventListener('mouseover', e => {
            const el = e.target.closest(selector);
            if (el && el !== dueno) mostrarGlobo(el);
        });
        document.addEventListener('mouseout', e => {
            const el = e.target.closest(selector);
            if (el && !el.contains(e.relatedTarget)) ocultarGlobo();
        });
        document.addEventListener('focusin', e => {
            const el = e.target.closest(selector);
            if (el) mostrarGlobo(el);
        });
        document.addEventListener('focusout', ocultarGlobo);
        // En pantallas táctiles: un toque muestra el globo y otro lo esconde
        document.addEventListener('touchstart', e => {
            const el = e.target.closest(selector);
            if (!el) { ocultarGlobo(); return; }
            if (el === dueno) ocultarGlobo(); else mostrarGlobo(el);
        }, { passive: true });
        window.addEventListener('scroll', ocultarGlobo, { passive: true });
        document.addEventListener('keydown', e => { if (e.key === 'Escape') ocultarGlobo(); });
        // Los elementos con globo que no son enlaces ni botones deben poder recibir el foco con el teclado
        $$(selector).forEach(el => {
            if (!el.matches('a, button, input, [tabindex]')) el.setAttribute('tabindex', '0');
        });
    }

    /* ---------- Ventanas emergentes ---------- */
    function iniciarModales() {
        document.addEventListener('click', e => {
            const abrir = e.target.closest('[data-abrir]');
            if (abrir) {
                const d = document.getElementById(abrir.getAttribute('data-abrir'));
                if (d && typeof d.showModal === 'function') {
                    e.preventDefault();
                    ocultarGlobo();
                    d.showModal();
                }
                return;
            }
            const cerrar = e.target.closest('[data-cerrar]');
            if (cerrar) {
                const d = cerrar.closest('dialog');
                if (d) { e.preventDefault(); d.close(); }
            }
        });
        $$('dialog.modal').forEach(d => {
            // Clic en el fondo oscuro = cerrar
            d.addEventListener('click', e => { if (e.target === d) d.close(); });
            // Al cerrar el detalle de un insumo se limpia la dirección (?insumo=...)
            if (d.hasAttribute('data-limpiar-url')) {
                d.addEventListener('close', () => {
                    if (window.location.search || window.location.hash) {
                        history.replaceState(null, '', window.location.pathname);
                    }
                    $$('tr.elegida').forEach(tr => tr.classList.remove('elegida'));
                });
            }
        });
        const auto = $('dialog[data-auto-abrir]');
        if (auto && typeof auto.showModal === 'function') auto.showModal();
    }

    /* ---------- Avisos flotantes ---------- */
    function iniciarAvisos() {
        $$('.toast').forEach((t, i) => {
            const cerrar = () => {
                t.classList.add('saliendo');
                setTimeout(() => t.remove(), 260);
            };
            const b = $('button', t);
            if (b) b.addEventListener('click', cerrar);
            setTimeout(cerrar, 6500 + i * 600);
        });
    }

    /* ---------- Cifras que cuentan ---------- */
    function contar(el) {
        const texto = el.textContent;
        const m = texto.match(/\d[\d.]*(,\d+)?/);
        if (!m) return;
        const original = m[0];
        const decimales = m[1] ? m[1].length - 1 : 0;
        const valor = parseFloat(original.replace(/\./g, '').replace(',', '.'));
        if (!isFinite(valor) || valor === 0) return;
        const nodo = Array.from(el.childNodes).find(n => n.nodeType === 3 && n.textContent.includes(original));
        if (!nodo) return;
        const inicio = performance.now(), duracion = 800;
        const formato = v => v.toLocaleString('es-CL', { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
        const prefijo = nodo.textContent.slice(0, nodo.textContent.indexOf(original));
        const sufijo = nodo.textContent.slice(nodo.textContent.indexOf(original) + original.length);
        function paso(ahora) {
            const t = Math.min(1, (ahora - inicio) / duracion);
            const suave = 1 - Math.pow(1 - t, 3);
            nodo.textContent = prefijo + formato(valor * suave) + sufijo;
            if (t < 1) requestAnimationFrame(paso);
            else nodo.textContent = prefijo + original + sufijo;   // al final, el texto exacto del servidor
        }
        requestAnimationFrame(paso);
    }

    function iniciarCifras() {
        if (reducirMovimiento) return;
        $$('[data-contar]').forEach(contar);
    }

    /* ---------- Tablas: buscar, filtrar y ordenar ---------- */
    function iniciarTablas() {
        $$('[data-tabla]').forEach(contenedor => {
            const tabla = $('table', contenedor);
            if (!tabla) return;
            const cuerpo = tabla.tBodies[0];
            const filas = () => Array.from(cuerpo.rows);
            const buscador = $('[data-buscar]', contenedor);
            const filtros = $$('[data-filtro]', contenedor);
            const vacio = $('.sin-resultados', contenedor);
            let filtro = 'todos';

            function aplicar() {
                const q = buscador ? buscador.value.trim().toLowerCase() : '';
                let visibles = 0;
                filas().forEach(tr => {
                    const nombre = (tr.getAttribute('data-nombre') || tr.textContent).toLowerCase();
                    const estado = tr.getAttribute('data-estado') || '';
                    const ok = (!q || nombre.includes(q)) && (filtro === 'todos' || estado.split(' ').includes(filtro));
                    tr.hidden = !ok;
                    if (ok) visibles++;
                });
                if (vacio) vacio.hidden = visibles > 0;
            }

            if (buscador) buscador.addEventListener('input', aplicar);
            filtros.forEach(b => b.addEventListener('click', () => {
                filtro = b.getAttribute('data-filtro');
                filtros.forEach(x => x.setAttribute('aria-pressed', x === b));
                aplicar();
            }));

            // Ordenar: cada celda puede traer data-valor con el número exacto
            $$('th[data-orden]', tabla).forEach(th => {
                th.setAttribute('tabindex', '0');
                const ordenar = () => {
                    const col = th.cellIndex;
                    const tipo = th.getAttribute('data-orden');
                    const asc = th.getAttribute('aria-sort') !== 'ascending';
                    $$('th[data-orden]', tabla).forEach(x => x.removeAttribute('aria-sort'));
                    th.setAttribute('aria-sort', asc ? 'ascending' : 'descending');
                    const valor = tr => {
                        const td = tr.cells[col];
                        const v = td.getAttribute('data-valor') ?? td.textContent.trim();
                        return tipo === 'numero' ? (parseFloat(v) || 0) : v.toLowerCase();
                    };
                    filas().sort((a, b) => {
                        const x = valor(a), y = valor(b);
                        return (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1);
                    }).forEach(tr => cuerpo.appendChild(tr));
                };
                th.addEventListener('click', ordenar);
                th.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ordenar(); } });
            });
        });
    }

    /* ---------- Saludo según la hora ---------- */
    function iniciarSaludo() {
        const el = $('[data-saludo]');
        if (!el) return;
        const h = new Date().getHours();
        const saludo = h < 12 ? 'Buenos días' : h < 20 ? 'Buenas tardes' : 'Buenas noches';
        el.textContent = saludo + ', ' + el.getAttribute('data-saludo');
    }

    /* ---------- Mostrar u ocultar contraseña ---------- */
    function iniciarClaves() {
        $$('.ver-clave').forEach(b => b.addEventListener('click', () => {
            const input = $('input', b.closest('.campo-clave'));
            const ver = input.type === 'password';
            input.type = ver ? 'text' : 'password';
            b.setAttribute('aria-pressed', ver);
            b.setAttribute('aria-label', ver ? 'Ocultar contraseña' : 'Mostrar contraseña');
        }));
    }

    /* ---------- Estilo común para los gráficos ---------- */
    const COLORES = {
        primario: '#A8481F', primarioSuave: 'rgba(168,72,31,0.14)', gris: '#7C6A5C', grilla: '#EFE4D5',
        urgente: '#A3321F', bien: '#4F6B1E', mostaza: '#C98A00', texto: '#6B5647',
    };

    function estiloGraficos() {
        if (!window.Chart) return;
        const d = Chart.defaults;
        d.font.family = '"Segoe UI", system-ui, -apple-system, Roboto, Arial, sans-serif';
        d.font.size = 12;
        d.color = COLORES.texto;
        d.animation.duration = reducirMovimiento ? 0 : 700;
        d.plugins.tooltip.backgroundColor = '#2B1E17';
        d.plugins.tooltip.titleColor = '#FFFFFF';
        d.plugins.tooltip.bodyColor = '#FBF3EA';
        d.plugins.tooltip.padding = 11;
        d.plugins.tooltip.cornerRadius = 10;
        d.plugins.tooltip.titleFont = { weight: '700', size: 13 };
        d.plugins.tooltip.bodyFont = { size: 12 };
        d.plugins.tooltip.displayColors = false;
        // Leyenda: el punto mide boxHeight y el texto empieza después de boxWidth;
        // boxWidth más ancho que el punto deja aire entre el color y la palabra.
        d.plugins.legend.labels.usePointStyle = true;
        d.plugins.legend.labels.boxHeight = 9;
        d.plugins.legend.labels.boxWidth = 14;
        d.plugins.legend.labels.padding = 18;
    }

    // Degradado vertical bajo una línea
    function degradado(ctx, color) {
        const area = ctx.chart.chartArea;
        if (!area) return color;
        const g = ctx.chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
        g.addColorStop(0, color.replace('1)', '0.28)'));
        g.addColorStop(1, color.replace('1)', '0)'));
        return g;
    }

    const pesos = v => '$' + Math.round(v).toLocaleString('es-CL');

    window.SIGMA = { COLORES, estiloGraficos, degradado, pesos, ocultarGlobo };

    document.addEventListener('DOMContentLoaded', () => {
        iniciarMenu();
        iniciarGlobos();
        iniciarModales();
        iniciarAvisos();
        iniciarCifras();
        iniciarTablas();
        iniciarSaludo();
        iniciarClaves();
    });
})();

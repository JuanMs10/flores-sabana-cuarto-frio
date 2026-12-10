const { test, expect } = require("@playwright/test");
const AxeBuilder = require("@axe-core/playwright").default;

// Guías abiertas creadas por scripts/seed_e2e.py (salida = mañana).
// LECTURA replica 912-40017356 y nunca se modifica; REGISTRO recibe las cajas de las pruebas.
const GUIA_LECTURA = { numero: "912-40090001", vuelo: "AS900" };
const GUIA_REGISTRO = { numero: "912-40090002", vuelo: "AS901" };

async function abrirGuia(page, guia) {
    await page.goto("/cuarto-frio");
    // Espera la carga inicial antes de cambiar de guía, para que su respuesta no pise la elegida.
    await expect(page.locator("#meta-vuelo")).not.toHaveText("Vuelo: --");
    await page.selectOption("#select-guia", guia.numero);
    await expect(page.locator("#meta-vuelo")).toHaveText(`Vuelo: ${guia.vuelo}`);
}

test("WCAG 2.2 AA sin violaciones en pantalla de cuarto frío", async ({ page }) => {
    await abrirGuia(page, GUIA_LECTURA);

    const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
        .analyze();

    expect(results.violations).toEqual([]);
});

test("Pre-cálculo de cupo y validación coherente por campo", async ({ page }) => {
    await abrirGuia(page, GUIA_LECTURA);
    await expect(page.locator("#kpi-disponible")).toHaveText("75.0");

    // Error de validación en cliente indica el campo exacto
    await page.fill("#input-etiqueta", "INVALIDA");
    await page.fill("#input-tallos", "700");
    await page.fill("#input-peso", "17.25");
    await page.click("#btn-registrar");

    await expect(page.locator("#err-etiqueta")).toContainText("ET-MMDD-NNNNN");
    await expect(page.locator("#err-tallos")).toContainText("1 y 600");
    await expect(page.locator("#err-peso_bruto_kg")).toContainText("1 decimal");

    // Pre-cálculo indica que cabe antes de enviar
    await page.fill("#input-peso", "17.2");
    await expect(page.locator("#precheck-cupo")).toContainText("Cabe en la guía");
});

test("Corte de Wi-Fi conserva el formulario y el reintento no duplica la caja", async ({ page, context }) => {
    await abrirGuia(page, GUIA_REGISTRO);
    const cajasAntes = Number(await page.locator("#kpi-cajas").textContent());

    const etiqueta = `ET-1123-${String(Date.now()).slice(-5)}`;
    await page.fill("#input-etiqueta", etiqueta);
    await page.fill("#input-tallos", "200");
    await page.fill("#input-peso", "12.5");

    // Simular corte de Wi-Fi en cuarto frío
    await context.setOffline(true);
    await page.click("#btn-registrar");

    await expect(page.locator("#estado-red")).toContainText("Conexión interrumpida");
    await expect(page.locator("#input-etiqueta")).toHaveValue(etiqueta);
    await expect(page.locator("#btn-registrar")).toHaveText("Reintentar envío");

    // Reconectar y reintentar: debe registrar una sola vez
    await context.setOffline(false);
    await page.click("#btn-registrar");

    await expect(page.locator("#alerta-global")).toBeVisible();
    await expect(page.locator("#alerta-global")).toContainText(`Caja ${etiqueta} registrada`);
    await expect(page.locator("#kpi-cajas")).toHaveText(String(cajasAntes + 1));
});

test("Aislamiento de datos comerciales entre OPERARIO_CF y COMERCIAL", async ({ page }) => {
    await abrirGuia(page, GUIA_LECTURA);

    // Operario no ve panel comercial ni recibe cliente/tarifa
    await expect(page.locator("#panel-comercial")).toBeHidden();
    await expect(page.locator("#seccion-formulario")).toBeVisible();

    // Comercial ve información comercial y no ve el formulario de registro
    await page.selectOption("#select-sesion", "tok-comercial");
    await expect(page.locator("#panel-comercial")).toBeVisible();
    await expect(page.locator("#com-cliente")).toHaveText("Petalgate Distributors Inc.");
    await expect(page.locator("#seccion-formulario")).toBeHidden();
});

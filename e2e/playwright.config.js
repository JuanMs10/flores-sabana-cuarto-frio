const { defineConfig, devices } = require("@playwright/test");

module.exports = defineConfig({
    testDir: ".",
    // Un solo worker: las pruebas registran cajas en la misma guía y cuentan su total.
    workers: 1,
    reporter: [["list"], ["html", { outputFolder: "reporte", open: "never" }]],
    outputDir: "test-results",
    use: {
        baseURL: process.env.BASE_URL || "http://localhost:8090",
        viewport: { width: 1280, height: 800 },
    },
    projects: [
        // Chrome en las tabletas y Edge en comercial usan el mismo motor Chromium.
        { name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } } },
        { name: "firefox", use: { ...devices["Desktop Firefox"], viewport: { width: 1280, height: 800 } } },
    ],
});

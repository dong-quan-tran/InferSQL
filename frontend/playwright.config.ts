import { defineConfig } from "@playwright/test";

export default defineConfig({
    testDir: "./e2e",
    use: {
        baseURL: "http://127.0.0.1:5173",
        trace: "retain-on-failure",
    },
    webServer: [
        {
            command: "python -m uvicorn app.main:app --host 127.0.0.1 --port 8000",
            cwd: "../backend",
            env: { LLM_PROVIDER: "ollama", SEED_DEMO_DATA: "true" },
            url: "http://127.0.0.1:8000/catalog/datasets",
        },
        {
            command: "node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5173 --strictPort",
            url: "http://127.0.0.1:5173/",
        },
    ],
});

/**
 * Vercel build script: injects public BACKEND_API_URL environment variable into js/env.js
 * without exposing any backend secrets.
 */
const fs = require("fs");
const path = require("path");

const rawUrl =
    process.env.BACKEND_API_URL ||
    process.env.VITE_API_BASE_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    process.env.VITE_API_URL ||
    "";

const cleanUrl = rawUrl.trim().replace(/\/+$/, "");
const outDir = path.join(__dirname, "js");
fs.mkdirSync(outDir, { recursive: true });

const content =
    "// Auto-generated at build time from BACKEND_API_URL\n" +
    `window.__SMARTCROP_ENV__ = { API_BASE_URL: ${JSON.stringify(cleanUrl)} };\n`;

fs.writeFileSync(path.join(outDir, "env.js"), content, "utf8");
console.log(`[Vercel Build] Generated js/env.js (API_BASE_URL=${cleanUrl ? cleanUrl : "<auto>"})`);

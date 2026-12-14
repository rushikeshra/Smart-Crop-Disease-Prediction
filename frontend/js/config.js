/**
 * Centralized API Configuration & HTTP Client for Smart Crop AI (Vercel Frontend -> Render Backend).
 * Resolves backend URL from Vercel build env (js/env.js), meta tag, or local dev runtime origin.
 */
(function (global) {
    "use strict";

    const TOKEN_KEY = "smartcrop_token";
    const USER_KEY = "smartcrop_user";
    const LANG_KEY = "smartcrop_lang";
    const OVERRIDE_URL_KEY = "smartcrop_api_url";

    function resolveApiBaseUrl() {
        const envUrl = (global.__SMARTCROP_ENV__ && global.__SMARTCROP_ENV__.API_BASE_URL) || "";
        if (envUrl.trim()) {
            return envUrl.trim().replace(/\/+$/, "");
        }

        const metaTag = document.querySelector('meta[name="api-base-url"]');
        if (metaTag && metaTag.content && metaTag.content.trim()) {
            return metaTag.content.trim().replace(/\/+$/, "");
        }

        try {
            const overrideUrl = global.localStorage.getItem(OVERRIDE_URL_KEY);
            if (overrideUrl && overrideUrl.trim()) {
                return overrideUrl.trim().replace(/\/+$/, "");
            }
        } catch (e) {}

        // Local development auto-detection when static frontend runs separately from Flask port 5000
        if (global.location && global.location.protocol === "http:" && global.location.hostname) {
            if (global.location.port === "5000") {
                return global.location.origin;
            }
            return `${global.location.protocol}//${global.location.hostname}:5000`;
        }

        return "";
    }

    const API_BASE_URL = resolveApiBaseUrl();

    function getToken() {
        try {
            return global.localStorage.getItem(TOKEN_KEY) || "";
        } catch (e) {
            return "";
        }
    }

    function setAuth(token, user) {
        try {
            if (token) global.localStorage.setItem(TOKEN_KEY, token);
            if (user) global.localStorage.setItem(USER_KEY, JSON.stringify(user));
        } catch (e) {}
    }

    function clearAuth() {
        try {
            global.localStorage.removeItem(TOKEN_KEY);
            global.localStorage.removeItem(USER_KEY);
        } catch (e) {}
    }

    function getUser() {
        try {
            const raw = global.localStorage.getItem(USER_KEY);
            return raw ? JSON.parse(raw) : null;
        } catch (e) {
            return null;
        }
    }

    function getLanguage() {
        try {
            const lang = global.localStorage.getItem(LANG_KEY);
            return ["en", "hi", "mr"].includes(lang) ? lang : "en";
        } catch (e) {
            return "en";
        }
    }

    function setLanguage(lang) {
        if (["en", "hi", "mr"].includes(lang)) {
            try {
                global.localStorage.setItem(LANG_KEY, lang);
            } catch (e) {}
        }
    }

    async function request(path, options) {
        const opts = Object.assign({ method: "GET", timeoutMs: 65000 }, options || {});
        if (!API_BASE_URL) {
            throw new Error("Backend API URL is not configured. Set BACKEND_API_URL in Vercel Environment Variables and redeploy.");
        }

        const url = `${API_BASE_URL}${path.startsWith("/") ? path : "/" + path}`;
        const headers = Object.assign({ Accept: "application/json" }, opts.headers || {});
        const token = getToken();
        if (token) {
            headers["Authorization"] = `Bearer ${token}`;
        }

        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), opts.timeoutMs);

        try {
            const fetchOpts = {
                method: opts.method,
                headers: headers,
                signal: controller.signal,
            };
            if (opts.body !== undefined) {
                fetchOpts.body = opts.body;
            }

            const resp = await fetch(url, fetchOpts);
            clearTimeout(timer);

            const contentType = resp.headers.get("content-type") || "";
            const payload = contentType.includes("application/json") ? await resp.json() : null;

            if (resp.status === 401 && !opts.skipAuthRedirect) {
                clearAuth();
                const next = encodeURIComponent(global.location.pathname + global.location.search);
                global.location.href = `login.html?next=${next}`;
                throw new Error((payload && payload.error) || "Session expired. Please log in again.");
            }

            if (!resp.ok || (payload && payload.success === false)) {
                const msg = (payload && payload.error) || `Server responded with HTTP ${resp.status}`;
                const err = new Error(msg);
                err.status = resp.status;
                err.payload = payload;
                throw err;
            }

            return payload;
        } catch (err) {
            clearTimeout(timer);
            if (err.name === "AbortError") {
                throw new Error("Request timed out while waiting for the backend server. Please try again.");
            }
            if (err instanceof TypeError) {
                throw new Error("Unable to reach the AI backend server. Please verify the backend is awake and CORS is enabled.");
            }
            throw err;
        }
    }

    function jsonPost(path, data, extraOpts) {
        return request(
            path,
            Object.assign(
                {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(data || {}),
                },
                extraOpts || {}
            )
        );
    }

    async function waitUntilReady(onProgress, maxWaitMs) {
        const deadline = Date.now() + (maxWaitMs || 120000);
        const startTs = Date.now();
        let attempt = 0;

        while (true) {
            attempt += 1;
            const remaining = deadline - Date.now();
            if (remaining <= 0) {
                throw new Error("AI backend took too long to wake up. Please try again.");
            }
            const probeTimeout = Math.min(45000, Math.max(8000, remaining));
            try {
                const h = await request("/api/health", { timeoutMs: probeTimeout, skipAuthRedirect: true });
                if (h && h.status === "error") {
                    throw new Error(h.error || "ML model initialization failed on backend.");
                }
                if (h && h.status === "ok" && h.ml_ready) {
                    return h;
                }
            } catch (err) {
                if (err && err.payload && err.payload.status === "error") {
                    throw err;
                }
                if (Date.now() >= deadline - 1500) {
                    throw err;
                }
            }

            if (typeof onProgress === "function") {
                onProgress({
                    attempt: attempt,
                    elapsedSec: Math.max(1, Math.round((Date.now() - startTs) / 1000)),
                });
            }
            await new Promise((resolve) => setTimeout(resolve, 2500));
        }
    }

    global.SmartCropAPI = {
        getBaseUrl: () => API_BASE_URL,
        getToken,
        setAuth,
        clearAuth,
        getUser,
        isAuthenticated: () => Boolean(getToken()),
        getLanguage,
        setLanguage,
        health: (opts) => request("/api/health", Object.assign({ timeoutMs: 65000, skipAuthRedirect: true }, opts || {})),
        waitUntilReady,
        register: (name, email, password, confirm_password) =>
            jsonPost("/api/auth/register", { name, email, password, confirm_password }, { skipAuthRedirect: true }),
        login: (email, password) =>
            jsonPost("/api/auth/login", { email, password }, { skipAuthRedirect: true }),
        logout: async () => {
            try {
                await jsonPost("/api/auth/logout", {}, { skipAuthRedirect: true, timeoutMs: 5000 });
            } catch (e) {}
            clearAuth();
        },
        me: () => request("/api/auth/me"),
        getDashboard: () => request("/api/dashboard"),
        predictLeaf: (formData) =>
            request("/api/predict", {
                method: "POST",
                body: formData,
                timeoutMs: 120000,
            }),
        getPredictions: (lang) =>
            request(`/api/predictions?lang=${encodeURIComponent(lang || getLanguage())}`),
        getPrediction: (id, lang) =>
            request(`/api/predictions/${encodeURIComponent(id)}?lang=${encodeURIComponent(lang || getLanguage())}`),
        recommendCrop: (params) =>
            jsonPost("/api/crop/recommend", params, { timeoutMs: 95000 }),
        getCropHistory: () => request("/api/crop/history"),
        getCropResult: (id) => request(`/api/crop/history/${encodeURIComponent(id)}`),
        getCrops: () => request("/api/crops", { skipAuthRedirect: true }),
        getTranslations: (lang) =>
            request(`/api/translations/${encodeURIComponent(lang)}`, { skipAuthRedirect: true }),
    };
})(window);

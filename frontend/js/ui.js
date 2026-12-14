/**
 * Shared UI Shell, i18n Engine, Auth Guard & Result Renderers for Smart Crop AI Frontend.
 */
(function (global) {
    "use strict";

    const LANG_NAMES = { en: "English", hi: "हिंदी", mr: "मराठी" };
    const _dictCache = {};

    function escapeHtml(value) {
        if (value === null || value === undefined) return "";
        return String(value)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    async function loadTranslations(lang) {
        const target = ["en", "hi", "mr"].includes(lang) ? lang : "en";
        if (!_dictCache.en) {
            try {
                const resEn = await fetch("translations/en.json");
                _dictCache.en = resEn.ok ? await resEn.json() : {};
            } catch (e) {
                _dictCache.en = {};
            }
        }
        if (target !== "en" && !_dictCache[target]) {
            try {
                const res = await fetch(`translations/${target}.json`);
                _dictCache[target] = res.ok ? await res.json() : _dictCache.en;
            } catch (e) {
                _dictCache[target] = _dictCache.en;
            }
        }
        return _dictCache[target] || _dictCache.en || {};
    }

    function t(key, lang) {
        const l = lang || SmartCropAPI.getLanguage();
        const dicts = [_dictCache[l], _dictCache.en];
        const parts = key.split(".");
        for (const d of dicts) {
            if (!d) continue;
            let cur = d;
            let found = true;
            for (const p of parts) {
                if (cur && typeof cur === "object" && p in cur) {
                    cur = cur[p];
                } else {
                    found = false;
                    break;
                }
            }
            if (found) return cur;
        }
        return key;
    }

    function getCropDisplay(cropName, lang) {
        if (!cropName) return "";
        const normKey = String(cropName).split("(")[0].trim().replace(/ /g, "_");
        const val = t(`crops.${normKey}`, lang);
        return val !== `crops.${normKey}` ? val : cropName;
    }

    function getDiseaseDisplay(className, lang) {
        if (!className) return "";
        const val = t(`diseases.${className}`, lang);
        if (val !== `diseases.${className}`) return val;
        const clean = String(className).split("___").pop().replace(/_/g, " ");
        return clean.toLowerCase().includes("healthy") ? "Healthy Foliage" : clean;
    }

    function applyI18nAttributes() {
        const lang = SmartCropAPI.getLanguage();
        document.documentElement.lang = lang;
        document.querySelectorAll("[data-i18n]").forEach((el) => {
            const key = el.getAttribute("data-i18n");
            const translated = t(key, lang);
            if (translated && translated !== key) {
                el.textContent = translated;
            }
        });
    }

    function renderNavbar(activePage) {
        const header = document.getElementById("appHeader");
        if (!header) return;

        const isAuth = SmartCropAPI.isAuthenticated();
        const user = SmartCropAPI.getUser();
        const lang = SmartCropAPI.getLanguage();
        const langName = LANG_NAMES[lang] || "English";

        const navLink = (href, pageKey, icon, label) => {
            const isActive = activePage === pageKey;
            return `
            <li class="nav-item">
                <a class="nav-link text-white-50 ${isActive ? "active text-white fw-semibold" : ""}" href="${href}">
                    <i class="${icon} me-1"></i> ${escapeHtml(label)}
                </a>
            </li>`;
        };

        header.innerHTML = `
        <nav class="navbar navbar-expand-lg navbar-dark bg-forest sticky-top shadow-sm">
            <div class="container">
                <a class="navbar-brand d-flex align-items-center fw-bold" href="index.html">
                    <i class="fa-solid fa-seedling me-2 text-lime fs-4"></i>
                    <span>Smart<span class="text-lime">Crop</span> AI</span>
                </a>
                <button class="navbar-toggler" type="button" data-bs-toggle="collapse" data-bs-target="#navbarMain" aria-controls="navbarMain" aria-expanded="false" aria-label="Toggle navigation">
                    <span class="navbar-toggler-icon"></span>
                </button>
                <div class="collapse navbar-collapse" id="navbarMain">
                    <ul class="navbar-nav me-auto mb-2 mb-lg-0 ms-lg-3">
                        ${navLink("index.html", "index", "bi bi-house-door", t("nav.home"))}
                        ${isAuth ? navLink("dashboard.html", "dashboard", "bi bi-speedometer2", t("nav.dashboard")) : ""}
                        ${isAuth ? navLink("predict.html", "predict", "bi bi-cloud-arrow-up", t("nav.predict")) : ""}
                        ${isAuth ? navLink("crop-recommendation.html", "crop", "bi bi-flower1", t("nav.crop_recommendation")) : ""}
                        ${isAuth ? navLink("history.html", "history", "bi bi-clock-history", t("nav.history")) : ""}
                    </ul>
                    <ul class="navbar-nav ms-auto mb-2 mb-lg-0 align-items-lg-center">
                        <li class="nav-item dropdown me-lg-2 my-2 my-lg-0">
                            <a class="nav-link dropdown-toggle text-white d-flex align-items-center bg-white bg-opacity-10 px-2 py-1 rounded border border-white-25" href="#" role="button" data-bs-toggle="dropdown" aria-expanded="false">
                                <i class="fa-solid fa-globe me-1 text-lime"></i>
                                <span>${escapeHtml(t("nav.language"))}: <strong>${escapeHtml(langName)}</strong></span>
                            </a>
                            <ul class="dropdown-menu dropdown-menu-end shadow-sm">
                                ${["en", "hi", "mr"].map((code) => `
                                <li>
                                    <button type="button" class="dropdown-item d-flex align-items-center justify-content-between ${lang === code ? "active fw-bold" : ""}" data-lang-select="${code}">
                                        <span>${LANG_NAMES[code]}</span>
                                        ${lang === code ? '<i class="bi bi-check2 text-success ms-2"></i>' : ""}
                                    </button>
                                </li>`).join("")}
                            </ul>
                        </li>
                        ${isAuth ? `
                        <li class="nav-item dropdown">
                            <a class="nav-link dropdown-toggle text-white d-flex align-items-center" href="#" role="button" data-bs-toggle="dropdown" aria-expanded="false">
                                <div class="avatar-circle me-2"><i class="fa-solid fa-user"></i></div>
                                <span>${escapeHtml((user && user.name) || "User")}</span>
                            </a>
                            <ul class="dropdown-menu dropdown-menu-end shadow-sm">
                                <li><a class="dropdown-item" href="dashboard.html"><i class="bi bi-speedometer2 me-2"></i>${escapeHtml(t("nav.dashboard"))}</a></li>
                                <li><a class="dropdown-item" href="predict.html"><i class="bi bi-cloud-arrow-up me-2"></i>${escapeHtml(t("nav.upload_leaf"))}</a></li>
                                <li><a class="dropdown-item" href="crop-recommendation.html"><i class="bi bi-flower1 me-2"></i>${escapeHtml(t("nav.crop_recommendation"))}</a></li>
                                <li><a class="dropdown-item" href="history.html"><i class="bi bi-clock-history me-2"></i>${escapeHtml(t("nav.history"))}</a></li>
                                <li><a class="dropdown-item" href="crop-history.html"><i class="bi bi-journal-text me-2"></i>${escapeHtml(t("nav.crop_history"))}</a></li>
                                <li><hr class="dropdown-divider"></li>
                                <li><button type="button" id="logoutNavBtn" class="dropdown-item text-danger"><i class="bi bi-box-arrow-right me-2"></i>${escapeHtml(t("nav.logout"))}</button></li>
                            </ul>
                        </li>` : `
                        <li class="nav-item me-2 mb-2 mb-lg-0">
                            <a class="btn btn-outline-light btn-sm px-3" href="login.html">
                                <i class="bi bi-box-arrow-in-right me-1"></i> ${escapeHtml(t("nav.login"))}
                            </a>
                        </li>
                        <li class="nav-item">
                            <a class="btn btn-lime btn-sm px-3 fw-semibold" href="register.html">
                                <i class="bi bi-person-plus me-1"></i> ${escapeHtml(t("nav.register"))}
                            </a>
                        </li>`}
                    </ul>
                </div>
            </div>
        </nav>`;

        header.querySelectorAll("[data-lang-select]").forEach((btn) => {
            btn.addEventListener("click", async () => {
                const chosen = btn.getAttribute("data-lang-select");
                SmartCropAPI.setLanguage(chosen);
                if (typeof global.onSmartCropLanguageChanged === "function") {
                    await loadTranslations(chosen);
                    renderNavbar(activePage);
                    applyI18nAttributes();
                    await global.onSmartCropLanguageChanged(chosen);
                } else {
                    global.location.reload();
                }
            });
        });

        const logoutBtn = document.getElementById("logoutNavBtn");
        if (logoutBtn) {
            logoutBtn.addEventListener("click", async () => {
                await SmartCropAPI.logout();
                global.location.href = "login.html";
            });
        }
    }

    function renderFooter() {
        const footer = document.getElementById("appFooter");
        if (!footer) return;
        footer.innerHTML = `
        <footer class="footer bg-dark text-white py-4 mt-auto">
            <div class="container">
                <div class="row align-items-center">
                    <div class="col-md-6 mb-3 mb-md-0">
                        <h6 class="fw-bold text-lime mb-1"><i class="fa-solid fa-leaf me-1"></i> Smart Crop Disease Prediction System</h6>
                        <p class="text-white-50 small mb-0">Powered by MobileNetV2 Deep Learning &amp; Vetted Pathology Catalogs. High-precision diagnosis across 10 crops and 31 pathologies.</p>
                    </div>
                    <div class="col-md-6 text-md-end">
                        <p class="text-white-50 small mb-0">&copy; 2026 Smart Crop AI. Vercel + Render Cloud Architecture.</p>
                        <p class="text-muted xx-small mb-0">Disclaimer: All recommendations are for educational &amp; guidance purposes.</p>
                    </div>
                </div>
            </div>
        </footer>`;
    }

    function requireAuth() {
        if (!SmartCropAPI.isAuthenticated()) {
            const next = encodeURIComponent(global.location.pathname + global.location.search);
            global.location.href = `login.html?next=${next}`;
            return false;
        }
        return true;
    }

    function showAlert(containerId, message, type) {
        const el = document.getElementById(containerId);
        if (!el) return;
        const icon = type === "success" ? "fa-circle-check" : type === "warning" ? "fa-triangle-exclamation" : "fa-circle-exclamation";
        el.className = `alert alert-${type || "danger"} d-flex align-items-center rounded-3 shadow-sm`;
        el.innerHTML = `<i class="fa-solid ${icon} me-2 fs-5"></i><div class="flex-grow-1">${escapeHtml(message)}</div>`;
    }

    function hideAlert(containerId) {
        const el = document.getElementById(containerId);
        if (el) el.className = "d-none";
    }

    function _renderListOrText(val, iconClass) {
        if (!val) return `<p class="text-muted small mb-0">${escapeHtml(t("result.no_symptoms"))}</p>`;
        if (Array.isArray(val)) {
            return `<ul class="list-group list-group-flush">${val.map((item) => `
                <li class="list-group-item px-0 d-flex align-items-start border-0 text-muted small">
                    <i class="${iconClass} mt-1 me-2" style="font-size: 0.65rem;"></i>
                    <span>${escapeHtml(item)}</span>
                </li>`).join("")}</ul>`;
        }
        return `<p class="text-muted mb-0 lh-base">${escapeHtml(val)}</p>`;
    }

    function renderDiagnosisResult(container, data, onLangSwitch) {
        if (!container || !data) return;
        const status = data.status;

        if (status === "unsupported_crop" || status === "ambiguous_disease") {
            const isAmbig = status === "ambiguous_disease";
            const imgSrc = data.preview_data_uri || data.image_url || "";
            container.innerHTML = `
            <div class="row justify-content-center">
                <div class="col-lg-8">
                    <div class="card border-0 shadow-sm rounded-4 p-4 p-md-5 text-center bg-white border-top border-${isAmbig ? "warning" : "danger"} border-4">
                        <div class="stat-icon bg-${isAmbig ? "warning" : "danger"}-subtle text-${isAmbig ? "warning" : "danger"} mx-auto mb-3" style="width:70px;height:70px;border-radius:50%;display:flex;align-items:center;justify-content:center;">
                            <i class="fa-solid ${isAmbig ? "fa-triangle-exclamation" : "fa-ban"} fs-1"></i>
                        </div>
                        <h3 class="fw-bold text-dark mb-2">${escapeHtml(isAmbig ? t("ood.ambiguous_soybean_title") : t("ood.unsupported_crop_title"))}</h3>
                        <p class="text-danger fw-semibold mb-2 fs-5">${escapeHtml(isAmbig ? t("ood.ambiguous_soybean_msg") : t("ood.unsupported_crop_msg"))}</p>
                        <p class="text-muted col-md-10 mx-auto mb-3">${escapeHtml(data.message || t("ood.unsupported_crop_desc"))}</p>
                        ${imgSrc ? `<div class="mb-4"><img src="${imgSrc}" alt="Submitted Leaf" class="img-thumbnail rounded-4 shadow-sm" style="max-height:220px;"></div>` : ""}
                        <div class="card bg-light border-0 rounded-4 p-4 text-start mb-4">
                            <h6 class="fw-bold text-dark mb-2"><i class="fa-solid fa-seedling text-success me-2"></i> ${escapeHtml(t("ood.supported_crops_header"))}</h6>
                            <p class="small text-muted mb-0">${escapeHtml(t("ood.supported_policy_desc"))}</p>
                        </div>
                        <div class="d-flex justify-content-center gap-3 flex-wrap">
                            <a href="predict.html" class="btn btn-forest px-4 py-2 fw-semibold"><i class="bi bi-cloud-arrow-up-fill me-2"></i> ${escapeHtml(t("ood.diagnose_supported_btn"))}</a>
                            <a href="dashboard.html" class="btn btn-outline-secondary px-4 py-2"><i class="bi bi-speedometer2 me-2"></i> ${escapeHtml(t("ood.dashboard_btn"))}</a>
                        </div>
                    </div>
                </div>
            </div>`;
            return;
        }

        if (status === "invalid_image") {
            const imgSrc = data.preview_data_uri || "";
            container.innerHTML = `
            <div class="row justify-content-center">
                <div class="col-lg-8">
                    <div class="card border-0 shadow-sm rounded-4 p-4 p-md-5 text-center bg-white border-top border-warning border-4">
                        <div class="stat-icon bg-warning-subtle text-warning mx-auto mb-3" style="width:70px;height:70px;border-radius:50%;display:flex;align-items:center;justify-content:center;">
                            <i class="fa-solid fa-triangle-exclamation fs-1"></i>
                        </div>
                        <h3 class="fw-bold text-dark mb-2">${escapeHtml(t("ood.invalid_image_title"))}</h3>
                        <p class="text-danger fw-semibold mb-2 fs-5">${escapeHtml(t("ood.invalid_image_sub"))}</p>
                        <p class="text-muted col-md-10 mx-auto mb-4">${escapeHtml(data.message || t("ood.invalid_image_desc"))}</p>
                        ${imgSrc ? `<div class="mb-4"><img src="${imgSrc}" alt="Submitted Image" class="img-thumbnail rounded-4 shadow-sm" style="max-height:220px;"></div>` : ""}
                        <div class="card bg-light border-0 rounded-4 p-4 text-start mb-4">
                            <h6 class="fw-bold text-dark mb-2"><i class="fa-solid fa-circle-info text-primary me-2"></i> ${escapeHtml(t("ood.photo_tips_title"))}</h6>
                            <ul class="text-muted small ps-3 mb-0">
                                <li class="mb-1">${escapeHtml(t("ood.tip_single_leaf"))}</li>
                                <li class="mb-1">${escapeHtml(t("ood.tip_focus"))}</li>
                                <li class="mb-1">${escapeHtml(t("ood.tip_background"))}</li>
                                <li class="mb-0">${escapeHtml(t("ood.tip_crops"))}</li>
                            </ul>
                        </div>
                        <div class="d-flex justify-content-center gap-3 flex-wrap">
                            <a href="predict.html" class="btn btn-forest px-4 py-2 fw-semibold"><i class="bi bi-cloud-arrow-up-fill me-2"></i> ${escapeHtml(t("ood.try_another_btn"))}</a>
                            <a href="dashboard.html" class="btn btn-outline-secondary px-4 py-2"><i class="bi bi-speedometer2 me-2"></i> ${escapeHtml(t("ood.dashboard_btn"))}</a>
                        </div>
                    </div>
                </div>
            </div>`;
            return;
        }

        // Success Diagnosis View
        const pred = data.prediction || data;
        const rec = data.recommendation || {};
        const conf = Number(pred.confidence || data.confidence || 0);
        const barColor = conf >= 85 ? "bg-success" : conf >= 70 ? "bg-info" : "bg-warning";
        const curLang = SmartCropAPI.getLanguage();
        const imgSrc = data.preview_data_uri || pred.image_url || data.image_url || "";
        const timingBadge = data.timings && data.timings.total_ms
            ? `<small class="text-muted d-block mt-2"><i class="fa-solid fa-bolt text-warning me-1"></i> AI Inference: ${Number(data.timings.total_ms).toFixed(0)} ms</small>`
            : "";

        container.innerHTML = `
        <div class="row">
            <div class="col-lg-4 mb-4">
                <div class="card border-0 shadow-sm rounded-4 p-4 bg-white sticky-top" style="top: 85px;">
                    <div class="text-center mb-3">
                        ${imgSrc ? `<img src="${imgSrc}" alt="Diagnosed Leaf" class="img-fluid rounded-4 shadow-sm result-leaf-img mb-3" style="max-height:240px;width:100%;object-fit:cover;" onerror="this.style.display='none'">` : ""}
                        <span class="badge bg-success-subtle text-success px-3 py-2 rounded-pill fw-semibold border border-success-subtle">
                            <i class="fa-solid fa-circle-check me-1"></i> ${escapeHtml(t("result.complete_badge"))}
                        </span>
                    </div>
                    <div class="border-top pt-3 mb-3">
                        <small class="text-muted text-uppercase fw-semibold d-block">${escapeHtml(t("result.identified_crop"))}</small>
                        <h4 class="fw-bold text-forest mb-2"><i class="fa-solid fa-seedling me-1 text-success"></i> ${escapeHtml(data.localized_crop || rec.crop_name || pred.crop)}</h4>
                        <small class="text-muted text-uppercase fw-semibold d-block mt-2">${escapeHtml(t("result.diagnosed_condition"))}</small>
                        <h5 class="fw-bold text-dark mb-3">${escapeHtml(data.localized_disease || rec.disease_name || pred.disease)}</h5>
                        <small class="text-muted text-uppercase fw-semibold d-block">${escapeHtml(t("result.confidence_score"))}</small>
                        <div class="d-flex align-items-center mt-1">
                            <div class="progress flex-grow-1 me-2" style="height: 10px;">
                                <div class="progress-bar ${barColor}" role="progressbar" style="width: ${conf}%"></div>
                            </div>
                            <span class="fw-bold fs-6 text-dark">${conf.toFixed(1)}%</span>
                        </div>
                        ${timingBadge}
                    </div>
                    <div class="border-top pt-3 d-grid gap-2 d-print-none">
                        <a href="predict.html" class="btn btn-forest fw-semibold"><i class="bi bi-cloud-arrow-up-fill me-1"></i> ${escapeHtml(t("result.diagnose_another"))}</a>
                        <button type="button" class="btn btn-outline-forest btn-sm" onclick="window.print();"><i class="bi bi-printer me-1"></i> ${escapeHtml(t("result.print_report"))}</button>
                        <a href="history.html" class="btn btn-outline-secondary btn-sm"><i class="bi bi-clock-history me-1"></i> ${escapeHtml(t("result.view_in_history"))}</a>
                    </div>
                </div>
            </div>
            <div class="col-lg-8">
                <div class="card border-0 shadow-sm rounded-4 p-3 mb-3 bg-white border-start border-forest border-4 d-print-none">
                    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
                        <div class="d-flex align-items-center">
                            <div class="bg-success-subtle text-forest rounded-circle p-2 me-2" style="width:40px;height:40px;display:flex;align-items:center;justify-content:center;">
                                <i class="fa-solid fa-language text-success fs-5"></i>
                            </div>
                            <div>
                                <strong class="d-block text-dark small">${escapeHtml(t("nav.language"))}: ${escapeHtml(LANG_NAMES[curLang])}</strong>
                                <small class="text-muted xx-small">Switch language for report &amp; agricultural advisory</small>
                            </div>
                        </div>
                        <div class="btn-group" role="group">
                            ${["en", "hi", "mr"].map((code) => `
                            <button type="button" class="btn btn-sm ${curLang === code ? "btn-forest fw-bold active" : "btn-outline-forest"}" data-result-lang="${code}">
                                ${LANG_NAMES[code]}
                            </button>`).join("")}
                        </div>
                    </div>
                </div>

                <div class="card border-0 shadow-sm rounded-4 p-4 mb-3 bg-white">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-book-open-reader text-success me-2"></i>${escapeHtml(t("result.about_condition"))}</h5>
                    <p class="text-muted mb-0 lh-base">${escapeHtml(rec.description || pred.disease)}</p>
                </div>

                <div class="card border-0 shadow-sm rounded-4 p-4 mb-3 bg-white">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-magnifying-glass-plus text-danger me-2"></i>${escapeHtml(t("result.identified_symptoms"))}</h5>
                    ${_renderListOrText(rec.symptoms, "fa-solid fa-circle-dot text-danger")}
                </div>

                <div class="card border-0 shadow-sm rounded-4 p-4 mb-3 bg-white">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-shield-halved text-info me-2"></i>${escapeHtml(t("result.prevention_practices"))}</h5>
                    ${_renderListOrText(rec.prevention || pred.prevention, "fa-solid fa-circle-check text-info")}
                </div>

                <div class="card border-0 shadow-sm rounded-4 p-4 mb-3 bg-white">
                    <h5 class="fw-bold mb-3 pb-2 border-bottom text-dark"><i class="fa-solid fa-kit-medical text-warning me-2"></i>${escapeHtml(t("result.treatment_management"))}</h5>
                    <div class="p-3 mb-4 rounded-3 border-start border-warning border-4 bg-light">
                        <div class="text-muted small text-uppercase fw-bold mb-1"><i class="fa-solid fa-hourglass-half text-warning me-2"></i>${escapeHtml(t("result.recovery_period_title"))}</div>
                        <div class="fs-6 fw-bold text-forest">${escapeHtml(rec.recovery_period || pred.recovery_period || "7–14 days with proper management")}</div>
                    </div>
                    <div class="row g-3 mb-4">
                        <div class="col-md-6">
                            <div class="h-100 p-3 rounded-4 border border-success-subtle bg-success-subtle bg-opacity-10">
                                <div class="d-flex align-items-center mb-2">
                                    <span class="badge bg-forest text-white px-2 py-1 rounded-pill me-2">${escapeHtml(t("result.recommendation_1_badge"))}</span>
                                    <h6 class="fw-bold text-dark mb-0">${escapeHtml(t("result.recommendation_1_title"))}</h6>
                                </div>
                                <p class="text-muted small mb-0">${escapeHtml(rec.recommendation_1 || pred.recommendation_1 || "")}</p>
                            </div>
                        </div>
                        <div class="col-md-6">
                            <div class="h-100 p-3 rounded-4 border border-info-subtle bg-info-subtle bg-opacity-10">
                                <div class="d-flex align-items-center mb-2">
                                    <span class="badge bg-primary text-white px-2 py-1 rounded-pill me-2">${escapeHtml(t("result.recommendation_2_badge"))}</span>
                                    <h6 class="fw-bold text-dark mb-0">${escapeHtml(t("result.recommendation_2_title"))}</h6>
                                </div>
                                <p class="text-muted small mb-0">${escapeHtml(rec.recommendation_2 || pred.recommendation_2 || "")}</p>
                            </div>
                        </div>
                    </div>
                    <h6 class="fw-bold text-dark small text-uppercase mb-2"><i class="fa-solid fa-leaf text-success me-1"></i> ${escapeHtml(t("result.supportive_management"))}</h6>
                    ${_renderListOrText(rec.treatment_or_cure || pred.cure_treatment, "fa-solid fa-check text-success")}
                </div>

                <div class="card border-0 shadow-sm rounded-4 p-4 mb-4 bg-white border-start border-success border-4">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-flask-vial text-success me-2"></i>${escapeHtml(t("result.chemical_guidance"))}</h5>
                    <p class="text-muted mb-0 lh-base">${escapeHtml(rec.chemical_information || pred.chemical_information || "")}</p>
                </div>

                <div class="alert alert-secondary border-0 rounded-4 p-3 small text-muted d-flex align-items-start">
                    <i class="fa-solid fa-circle-exclamation fs-5 me-3 text-secondary mt-1"></i>
                    <div>
                        <strong class="d-block text-dark mb-1">${escapeHtml(t("result.disclaimer_title"))}</strong>
                        <span>${escapeHtml(rec.disclaimer || t("result.disclaimer_text"))}</span>
                    </div>
                </div>
            </div>
        </div>`;

        container.querySelectorAll("[data-result-lang]").forEach((btn) => {
            btn.addEventListener("click", async () => {
                const chosen = btn.getAttribute("data-result-lang");
                SmartCropAPI.setLanguage(chosen);
                await loadTranslations(chosen);
                renderNavbar("predict");
                if (typeof onLangSwitch === "function") {
                    await onLangSwitch(chosen, pred.id);
                }
            });
        });
    }

    function renderCropResult(container, payload) {
        if (!container || !payload) return;
        const crop = payload.recommended_crop || "";
        const conf = Number(payload.confidence || 0);
        const top = payload.top_recommendations || payload.top_suggestions || [];
        const inputs = payload.inputs || {};
        const info = payload.crop_information || {};

        container.innerHTML = `
        <div class="row justify-content-center">
            <div class="col-lg-4 mb-4">
                <div class="card border-0 shadow-sm rounded-4 p-4 bg-white sticky-top" style="top:85px;">
                    <div class="text-center mb-3">
                        <div class="stat-icon bg-success-subtle text-success mx-auto mb-3" style="width:72px;height:72px;border-radius:50%;display:flex;align-items:center;justify-content:center;">
                            <i class="fa-solid fa-wheat-awn fs-1"></i>
                        </div>
                        <span class="badge bg-success-subtle text-success px-3 py-2 rounded-pill fw-semibold border border-success-subtle">
                            <i class="fa-solid fa-circle-check me-1"></i> Recommendation Ready
                        </span>
                    </div>
                    <div class="border-top pt-3 mb-3 text-center">
                        <small class="text-muted text-uppercase fw-semibold d-block">Optimal Cultivation Crop</small>
                        <h2 class="fw-bold text-forest mb-1 text-capitalize">${escapeHtml(crop)}</h2>
                        <p class="text-muted small mb-3"><em>${escapeHtml(info.scientific_name || "Agronomic Field Variety")}</em></p>
                        <small class="text-muted text-uppercase fw-semibold d-block text-start">Suitability Confidence</small>
                        <div class="d-flex align-items-center mt-1 mb-3">
                            <div class="progress flex-grow-1 me-2" style="height:10px;">
                                <div class="progress-bar ${conf >= 75 ? "bg-success" : conf >= 50 ? "bg-primary" : "bg-warning"}" style="width:${conf}%"></div>
                            </div>
                            <span class="fw-bold fs-6 text-dark">${conf.toFixed(1)}%</span>
                        </div>
                        ${top.length > 1 ? `
                        <div class="text-start border-top pt-3 mb-3">
                            <small class="text-muted text-uppercase fw-semibold d-block mb-2">Alternative Suitable Crops</small>
                            ${top.slice(1, 3).map((alt) => `
                            <div class="d-flex justify-content-between align-items-center mb-2">
                                <span class="text-dark fw-semibold text-capitalize"><i class="fa-solid fa-seedling text-muted me-1 small"></i> ${escapeHtml(alt.crop)}</span>
                                <span class="badge bg-light text-dark border">${Number(alt.confidence).toFixed(1)}%</span>
                            </div>`).join("")}
                        </div>` : ""}
                    </div>
                    <div class="border-top pt-3 mb-3">
                        <small class="text-muted text-uppercase fw-semibold d-block mb-2">Analyzed Soil &amp; Climate Profile</small>
                        <div class="row g-2 text-center">
                            <div class="col-4"><div class="p-2 bg-light rounded-3"><small class="text-muted d-block xx-small">N</small><strong class="text-success">${escapeHtml(inputs.N ?? inputs.nitrogen)}</strong></div></div>
                            <div class="col-4"><div class="p-2 bg-light rounded-3"><small class="text-muted d-block xx-small">P</small><strong class="text-success">${escapeHtml(inputs.P ?? inputs.phosphorus)}</strong></div></div>
                            <div class="col-4"><div class="p-2 bg-light rounded-3"><small class="text-muted d-block xx-small">K</small><strong class="text-success">${escapeHtml(inputs.K ?? inputs.potassium)}</strong></div></div>
                            <div class="col-6"><div class="p-2 bg-light rounded-3"><small class="text-muted d-block xx-small">Temperature</small><strong>${Number(inputs.temperature || 0).toFixed(1)}&deg;C</strong></div></div>
                            <div class="col-6"><div class="p-2 bg-light rounded-3"><small class="text-muted d-block xx-small">Humidity</small><strong>${Number(inputs.humidity || 0).toFixed(1)}%</strong></div></div>
                            <div class="col-6"><div class="p-2 bg-light rounded-3"><small class="text-muted d-block xx-small">Soil pH</small><strong>${Number(inputs.ph || 0).toFixed(1)}</strong></div></div>
                            <div class="col-6"><div class="p-2 bg-light rounded-3"><small class="text-muted d-block xx-small">Rainfall</small><strong>${Number(inputs.rainfall || 0).toFixed(1)} mm</strong></div></div>
                        </div>
                    </div>
                    <div class="border-top pt-3 d-grid gap-2 d-print-none">
                        <a href="crop-recommendation.html" class="btn btn-forest fw-semibold"><i class="bi bi-arrow-repeat me-1"></i> Test New Parameters</a>
                        <button type="button" class="btn btn-outline-forest btn-sm" onclick="window.print();"><i class="bi bi-printer me-1"></i> Print / Save Report</button>
                        <a href="crop-history.html" class="btn btn-outline-secondary btn-sm"><i class="bi bi-journal-text me-1"></i> View In Crop History</a>
                    </div>
                </div>
            </div>
            <div class="col-lg-8">
                <div class="card border-0 shadow-sm rounded-4 p-4 mb-3 bg-white">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-book-open text-success me-2"></i>Crop Overview &amp; Classification</h5>
                    <div class="mb-2">
                        <span class="badge bg-forest px-3 py-1 me-2">${escapeHtml(info.category || "Agriculture")}</span>
                        ${info.harvest_duration ? `<span class="badge bg-light text-dark border px-3 py-1"><i class="bi bi-clock me-1"></i> ${escapeHtml(info.harvest_duration)}</span>` : ""}
                    </div>
                    <p class="text-muted mb-0 lh-base">${escapeHtml(info.description || "")}</p>
                </div>
                <div class="card border-0 shadow-sm rounded-4 p-4 mb-3 bg-white">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-layer-group text-primary me-2"></i>Soil Requirements &amp; pH Suitability</h5>
                    <p class="text-muted mb-0 lh-base">${escapeHtml(info.soil_information || "")}</p>
                </div>
                <div class="card border-0 shadow-sm rounded-4 p-4 mb-3 bg-white">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-seedling text-warning me-2"></i>Sowing &amp; Cultivation Guidelines</h5>
                    <p class="text-muted mb-0 lh-base">${escapeHtml(info.cultivation_information || "")}</p>
                </div>
                <div class="card border-0 shadow-sm rounded-4 p-4 mb-3 bg-white">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-droplet text-info me-2"></i>Water Requirements &amp; Irrigation</h5>
                    <p class="text-muted mb-0 lh-base">${escapeHtml(info.water_requirement || "")}</p>
                </div>
                <div class="card border-0 shadow-sm rounded-4 p-4 mb-4 bg-white border-start border-success border-4">
                    <h5 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-lightbulb text-success me-2"></i>Agronomic Best Practices &amp; Farming Tips</h5>
                    ${info.expected_benefits ? `<div class="mb-3 p-3 bg-light rounded-3"><strong class="d-block text-dark small mb-1">Expected Benefits:</strong><span class="text-muted small">${escapeHtml(info.expected_benefits)}</span></div>` : ""}
                    <p class="text-muted mb-0 lh-base">${escapeHtml(info.farming_tips || "")}</p>
                </div>
            </div>
        </div>`;
    }

    async function initShell(activePage, options) {
        const opts = options || {};
        if (opts.authRequired && !requireAuth()) {
            return false;
        }
        await loadTranslations(SmartCropAPI.getLanguage());
        renderNavbar(activePage);
        renderFooter();
        applyI18nAttributes();
        return true;
    }

    global.SmartCropUI = {
        initShell,
        loadTranslations,
        t,
        getCropDisplay,
        getDiseaseDisplay,
        escapeHtml,
        showAlert,
        hideAlert,
        renderDiagnosisResult,
        renderCropResult,
    };
})(window);

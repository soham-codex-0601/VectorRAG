// =========================================================
// ELEMENTS
// =========================================================
const platformElement = document.getElementById("platform");
const responseElement = document.getElementById("response");
const statusElement = document.getElementById("status");
const analyzeButton = document.getElementById("analyzeBtn");
const clearResponseButton = document.getElementById("clearResponse");
const scoreElement = document.getElementById("score");
const scoreFill = document.getElementById("scoreFill");
const scoreLabel = document.getElementById("scoreLabel");
const claimsElement = document.getElementById("claims");
const sourcesElement = document.getElementById("sources");
const historyElement = document.getElementById("history");
const clearHistoryButton = document.getElementById("clearHistory");
const manualInput = document.getElementById("manualInput");
const metricsSummaryElement = document.getElementById("metricsSummary");

let currentAnswer = "";
let currentPlatform = "";
let currentWebsite = "";
let currentURL = "";
let isAnalyzing = false;
let lastProcessedAnswer = "";
// =========================================================
// RESET CONTENT SCRIPT STATE
// Resets only the currently active supported AI tab
// =========================================================

async function resetContentScriptState(softReset = false) {
    try {
        const tab = await getActiveBrowserTab();

        if (!tab || !tab.id || !tab.url) return;

       function isSupportedAIUrl(url) {
    if (!url) return false;

    const u = url.toLowerCase();

    return (
        u.includes("chatgpt.com") ||
        u.includes("chat.openai.com") ||
        u.includes("gemini.google.com") ||
        u.includes("claude.ai") ||
        u.includes("grok.com") ||
        u.includes("copilot.microsoft.com")
    );
}

        let hostname;

        try {
            hostname = new URL(tab.url).hostname;
        } catch (_) {
            return;
        }

        const isSupported = supportedDomains.some(domain =>
            hostname === domain || hostname.endsWith("." + domain)
        );

        if (!isSupported) return;

        await chrome.tabs.sendMessage(tab.id, {
            type: "RESET_DETECTION_STATE",
            softReset: softReset
        });

        console.log("[RAG] Detection state reset for:", hostname);

    } catch (error) {
        console.log("[RAG] Could not reset content script:", error);
    }
}

// =========================================================
// LOAD DATA (Features 5 & 6)
// =========================================================
async function loadData() {
    try {
        const data = await chrome.storage.local.get([
            "analysisHistory",
            "latestAnswer",
            "latestResult",
            "platform",
            "sourceWebsite",
            "sourceURL"
        ]);

        // ---- Restore detected response ----
        if (data.latestAnswer && data.latestAnswer.trim().length > 0) {
            currentAnswer = data.latestAnswer;
            currentPlatform = data.platform || "AI";
            currentWebsite = data.sourceWebsite || "";
            currentURL = data.sourceURL || "";

            platformElement.textContent = currentPlatform;
            responseElement.textContent =
                currentAnswer.substring(0, 4000) +
                (currentAnswer.length > 4000 ? "..." : "");

            statusElement.classList.add("active");
            analyzeButton.disabled = false;
            lastProcessedAnswer = currentAnswer;
        } else {
            // No stored answer → Waiting state (Feature 5)
            currentAnswer = "";
            currentPlatform = "";
            currentWebsite = "";
            currentURL = "";
            lastProcessedAnswer = "";

            responseElement.textContent = "Waiting for an AI response...";
            platformElement.textContent = "Waiting...";
            statusElement.classList.remove("active");
            analyzeButton.disabled = true;
        }

        // ---- Restore analysis result (Feature 6) ----
        if (data.latestResult) {
            console.log("Restoring last analysis result.");
            renderResult(data.latestResult);
        } else {
            clearResults();
        }

        renderHistory(data.analysisHistory || []);

        // Always sync with the active supported AI tab (handles switching between Gemini <-> ChatGPT)
        await syncWithActiveAITab(data.latestAnswer || "");

    } catch (error) {
        console.error("Load data error:", error);
    }
}

function isSupportedAIUrl(url) {
    if (!url) return false;

    const u = url.toLowerCase();

    return (
        u.includes("chatgpt.com") ||
        u.includes("chat.openai.com") ||
        u.includes("gemini.google.com") ||
        u.includes("claude.ai") ||
        u.includes("grok.com") ||
        u.includes("copilot.microsoft.com")
    );
}

async function getActiveBrowserTab() {
    let tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    if (tabs && tabs[0] && tabs[0].id) return tabs[0];
    tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    return (tabs && tabs[0]) ? tabs[0] : null;
}

async function persistDetectedResponse(answer, platform, website, url) {
    try {
        const clean = String(answer || "").trim();
        if (!clean) return;
        const stored = await chrome.storage.local.get(["latestAnswer"]);
        const changed = (stored.latestAnswer || "").trim() !== clean;
        const payload = {
            latestAnswer: clean,
            platform: platform || "AI",
            sourceWebsite: website || "",
            sourceURL: url || "",
            detectedAt: new Date().toISOString()
        };
        if (changed) {
            payload.latestResult = null;
        }
        await chrome.storage.local.set(payload);
    } catch (_) {}
}

async function syncWithActiveAITab(previousStoredAnswer = "") {
    try {
        const tab = await getActiveBrowserTab();
        if (!tab || !tab.id || !isSupportedAIUrl(tab.url || "")) {
            if (!previousStoredAnswer) {
                await getResponseFromActiveTab();
            }
            return;
        }
        await getResponseFromActiveTab();
    } catch (error) {
        console.log("Tab sync skipped:", error);
    }
}

// =========================================================
// GET RESPONSE FROM ACTIVE TAB (used by Clear Response, Manual, etc.)
// =========================================================
async function getResponseFromActiveTab() {
    try {
        const tab = await getActiveBrowserTab();
        if (!tab || !tab.id) return;

        // Prefer content.js modular extractor first
        try {
            const msgRes = await chrome.tabs.sendMessage(tab.id, { type: "GET_LATEST_RESPONSE" });
            if (msgRes && msgRes.answer && msgRes.answer.length >= 20) {
                if (currentAnswer && msgRes.answer.trim() !== currentAnswer.trim()) {
                    clearResults();
                }
                showResponse(msgRes.answer, msgRes.platform, msgRes.website, msgRes.url);
                lastProcessedAnswer = msgRes.answer;
                await persistDetectedResponse(msgRes.answer, msgRes.platform, msgRes.website, msgRes.url);
                return;
            }
        } catch (_) {
            // If content.js wasn't injected on an already-open tab, inject it now
            try {
                if (isSupportedAIUrl(tab.url || "")) {
                    await chrome.scripting.executeScript({
                        target: { tabId: tab.id },
                        files: ["content.js"]
                    });
                    const retryRes = await chrome.tabs.sendMessage(tab.id, { type: "GET_LATEST_RESPONSE" });
                    if (retryRes && retryRes.answer && retryRes.answer.length >= 20) {
                        if (currentAnswer && retryRes.answer.trim() !== currentAnswer.trim()) {
                            clearResults();
                        }
                        showResponse(retryRes.answer, retryRes.platform, retryRes.website, retryRes.url);
                        lastProcessedAnswer = retryRes.answer;
                        await persistDetectedResponse(retryRes.answer, retryRes.platform, retryRes.website, retryRes.url);
                        return;
                    }
                }
            } catch (_) {}
        }

        const results = await chrome.scripting.executeScript({
            target: { tabId: tab.id },
            func: () => {
                const cleanKeepFormat = (raw) => {
                    if (!raw) return "";
                    return String(raw)
                        .replace(/[\u200B-\u200D\uFEFF\u2060]/g, "")
                        .replace(/\r\n?/g, "\n")
                        .split("\n")
                        .map(line => line.replace(/[ \t\u00A0]+/g, " ").trim())
                        .join("\n")
                        .replace(/\n{3,}/g, "\n\n")
                        .trim();
                };

                const filterTopLevel = (list) => {
                    const arr = Array.from(list);
                    return arr.filter(el => !arr.some(other => other !== el && other.contains(el)));
                };

                const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "SVG", "BUTTON", "NAV", "TEXTAREA", "INPUT", "SELECT"]);
                const BLOCK_TAGS = new Set(["P", "DIV", "SECTION", "ARTICLE", "LI", "H1", "H2", "H3", "H4", "H5", "H6", "PRE", "BLOCKQUOTE", "TR"]);

                const readWalk = (root, extraSkip = []) => {
                    if (!root) return "";
                    const parts = [];
                    const skipEl = (el) => {
                        if (!el || el.nodeType !== 1) return false;
                        if (SKIP_TAGS.has(el.tagName)) return true;
                        if (el.getAttribute("aria-hidden") === "true" || el.getAttribute("role") === "button") return true;
                        if (el.classList && (el.classList.contains("sr-only") || el.classList.contains("katex-mathml"))) return true;
                        for (const s of extraSkip) {
                            try { if (el.matches(s)) return true; } catch (_) {}
                        }
                        try {
                            const st = window.getComputedStyle(el);
                            if (st.display === "none" || st.visibility === "hidden") return true;
                        } catch (_) {}
                        return false;
                    };
                    const walk = (n) => {
                        if (!n) return;
                        if (n.nodeType === 3) { if (n.nodeValue) parts.push(n.nodeValue); return; }
                        if (n.nodeType !== 1) return;
                        if (n !== root && skipEl(n)) return;
                        if (n.tagName === "BR") { parts.push("\n"); return; }
                        const isCell = n.tagName === "TD" || n.tagName === "TH";
                        const blk = n !== root && BLOCK_TAGS.has(n.tagName);
                        if (blk) parts.push("\n");
                        if (n.shadowRoot) { for (const c of n.shadowRoot.childNodes) walk(c); }
                        for (const c of n.childNodes) walk(c);
                        if (isCell) parts.push(" | ");
                        if (blk) parts.push("\n");
                    };
                    walk(root);
                    let txt = cleanKeepFormat(parts.join(""));
                    if (!txt) txt = cleanKeepFormat(root.innerText || root.textContent || "");
                    return txt;
                };

                const hostname = window.location.hostname.toLowerCase();
                let platform = "AI";
                if (hostname.includes("chatgpt") || hostname.includes("openai")) platform = "ChatGPT";
                else if (hostname.includes("gemini")) platform = "Gemini";
                else if (hostname.includes("claude")) platform = "Claude";
                else if (hostname.includes("copilot")) platform = "Copilot";
                else if (hostname.includes("perplexity")) platform = "Perplexity";

                let text = "";
                if (platform === "ChatGPT") {
                    const stripPrefix = (t) => t.replace(/^(?:ChatGPT said|Assistant said)\s*:?\s*\n*/i, "").trim();
                    const skip = ["form", "#prompt-textarea"];
                    const msgSelectors = [
                        '[data-message-author-role="assistant"]',
                        '[data-message-role="assistant"]',
                        'article[data-turn="assistant"]',
                        '[data-turn="assistant"]',
                        '[data-message-model-slug]',
                        '[data-testid^="conversation-turn-"] .agent-turn'
                    ];
                    for (const sel of msgSelectors) {
                        const turns = document.querySelectorAll(sel);
                        for (let i = turns.length - 1; i >= 0; i--) {
                            const turn = turns[i];
                            const mdBlocks = filterTopLevel(turn.querySelectorAll('.markdown, .prose, [class*="markdown"]'));
                            const candidate = mdBlocks.length
                                ? cleanKeepFormat(mdBlocks.map(b => readWalk(b, skip)).filter(Boolean).join("\n\n"))
                                : stripPrefix(readWalk(turn, skip));
                            if (candidate.length > 20) { text = stripPrefix(candidate); break; }
                        }
                        if (text.length > 20) break;
                    }
                    if (text.length <= 20) {
                        const convTurns = document.querySelectorAll('[data-testid^="conversation-turn-"], main article');
                        for (let i = convTurns.length - 1; i >= 0; i--) {
                            const turn = convTurns[i];
                            if (turn.querySelector('[data-message-author-role="user"], [data-message-role="user"], [data-turn="user"]')) continue;
                            const rawTurn = (turn.innerText || turn.textContent || "").trim();
                            if (/^You said\s*:/i.test(rawTurn) && !/ChatGPT said\s*:/i.test(rawTurn)) continue;
                            const mdBlocks = filterTopLevel(turn.querySelectorAll('.markdown, .prose, [class*="markdown"]'));
                            const candidate = mdBlocks.length
                                ? cleanKeepFormat(mdBlocks.map(b => readWalk(b, skip)).filter(Boolean).join("\n\n"))
                                : stripPrefix(readWalk(turn, skip));
                            if (candidate.length > 20) { text = stripPrefix(candidate); break; }
                        }
                    }
                    if (text.length <= 20) {
                        const mainEl = document.querySelector("main") || document.body;
                        if (mainEl) {
                            const allMd = filterTopLevel(mainEl.querySelectorAll('.markdown, .prose, [class*="markdown"]'));
                            for (let i = allMd.length - 1; i >= 0; i--) {
                                if (allMd[i].closest("form, aside, nav, [data-message-author-role='user']")) continue;
                                const candidate = stripPrefix(readWalk(allMd[i], skip));
                                if (candidate.length > 20) { text = candidate; break; }
                            }
                        }
                    }
                } else if (platform === "Gemini") {
                    const skip = ["mat-icon", ".response-container-footer", ".model-thoughts", "model-thoughts"];
                    const containers = document.querySelectorAll('model-response, response-container, [data-response-index]');
                    for (let i = containers.length - 1; i >= 0; i--) {
                        const last = containers[i];
                        const bodyEls = filterTopLevel(last.querySelectorAll('message-content.model-response-text, .model-response-text, .markdown-main-panel'));
                        const candidate = bodyEls.length
                            ? cleanKeepFormat(bodyEls.map(b => readWalk(b, skip)).filter(Boolean).join("\n\n"))
                            : readWalk(last, skip);
                        if (candidate.length > 20) { text = candidate; break; }
                    }
                }

                if (text.length < 20) {
                    const selectors = [
                        '[data-message-author-role="assistant"]',
                        '[data-message-role="assistant"]',
                        'model-response',
                        'message-content.model-response-text',
                        '[data-message-author-role="model"]',
                        '.model-response-text',
                        '.markdown-main-panel',
                        '.markdown', '.prose', '.response-content',
                        '[class*="assistant"]', '[class*="response"]'
                    ];
                    for (const selector of selectors) {
                        const elements = document.querySelectorAll(selector);
                        for (let i = elements.length - 1; i >= 0; i--) {
                            const candidate = readWalk(elements[i]);
                            if (candidate.length >= 20) {
                                text = candidate;
                                break;
                            }
                        }
                        if (text.length >= 20) break;
                    }
                }

                if (text.length < 20) return null;
                return { answer: text, platform, website: window.location.hostname, url: window.location.href };
            }
        });

        const detected = results && results[0] && results[0].result;
        if (!detected || !detected.answer) return;

        if (currentAnswer && detected.answer.trim() !== currentAnswer.trim()) {
            clearResults();
        }
        showResponse(detected.answer, detected.platform, detected.website, detected.url);
        lastProcessedAnswer = detected.answer;
        await persistDetectedResponse(detected.answer, detected.platform, detected.website, detected.url);
    } catch (error) {
        console.error("Error getting response from active tab:", error);
    }
}

// =========================================================
// SHOW RESPONSE
// =========================================================
function showResponse(answer, aiPlatform, website = "", url = "") {
    if (!answer || !answer.trim()) return;

    currentAnswer = answer.trim();
    currentPlatform = aiPlatform || "AI";
    currentWebsite = website || "";
    currentURL = url || "";

    platformElement.textContent = currentPlatform;
    responseElement.textContent =
        currentAnswer.substring(0, 4000) +
        (currentAnswer.length > 4000 ? "..." : "");

    statusElement.classList.add("active");
    analyzeButton.disabled = false;
    if (clearResponseButton) clearResponseButton.disabled = false;

    // NOTE: do NOT clearResults here — that would wipe restored analysis
}

// =========================================================
// CLEAR RESULTS (only visual score/claims/sources)
// =========================================================
function clearResults() {
    scoreElement.textContent = "--";
    scoreLabel.textContent = "Waiting";
    scoreFill.style.width = "0%";
    if (metricsSummaryElement) metricsSummaryElement.innerHTML = "";
    claimsElement.innerHTML = `<div class="empty">Claims will appear after analysis.</div>`;
    sourcesElement.innerHTML = `<div class="empty">Verification sources will appear here.</div>`;
    document.getElementById("claimCount").textContent = "0";
    document.getElementById("sourceCount").textContent = "0";
}

// =========================================================
// ANALYZE BUTTON (Feature 4)
// =========================================================
analyzeButton.addEventListener("click", async () => {
    if (isAnalyzing) return;

    const manualText = manualInput ? manualInput.value.trim() : "";

    let answerToAnalyze = "";
    let platformToAnalyze = "";
    let websiteToAnalyze = "";
    let urlToAnalyze = "";
    let analysisSource = "automatic";

    // Feature 4: Manual box takes strict priority
    if (manualText.length > 10) {
        answerToAnalyze = manualText;
        platformToAnalyze = "Manual";
        websiteToAnalyze = "manual";
        urlToAnalyze = "";
        analysisSource = "manual";

        currentAnswer = answerToAnalyze;
        currentPlatform = platformToAnalyze;
        currentWebsite = websiteToAnalyze;
        currentURL = urlToAnalyze;

        manualInput.value = "";
        showResponse(answerToAnalyze, platformToAnalyze, websiteToAnalyze, urlToAnalyze);
    } else {
        await syncWithActiveAITab(currentAnswer);
        answerToAnalyze = currentAnswer;
        platformToAnalyze = currentPlatform || "AI";
        websiteToAnalyze = currentWebsite || "";
        urlToAnalyze = currentURL || "";
    }

    if (!answerToAnalyze || answerToAnalyze.length < 10) {
        alert("No AI response detected.\n\nAsk a question and wait for the AI response, or paste a response manually.");
        return;
    }

    isAnalyzing = true;
    analyzeButton.disabled = true;
    analyzeButton.textContent = "⏳ Analyzing...";

    clearResults();
    claimsElement.innerHTML = `<div class="empty">Analyzing claims...</div>`;
    sourcesElement.innerHTML = `<div class="empty">Searching trusted sources...</div>`;

    try {
        const response = await fetch("http://127.0.0.1:8000/analyze", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                answer: answerToAnalyze,
                platform: platformToAnalyze,
                website: websiteToAnalyze || "unknown",
                url: urlToAnalyze || ""
            })
        });

        if (!response.ok) {
            const errorText = await response.text();
            throw new Error(`Backend error (${response.status}): ${errorText}`);
        }

        const result = await response.json();

        const data = await chrome.storage.local.get(["analysisHistory"]);
        const history = data.analysisHistory || [];

        history.unshift({
            id: "analysis_" + Date.now(),
            timestamp: new Date().toISOString(),
            platform: platformToAnalyze,
            website: websiteToAnalyze || "unknown",
            url: urlToAnalyze || "",
            answer: answerToAnalyze,
            result: result,
            source: analysisSource
        });

        const limitedHistory = history.slice(0, 50);

        // Persist the answer too, so restoring works
        await chrome.storage.local.set({
            analysisHistory: limitedHistory,
            latestAnswer: answerToAnalyze,
            latestResult: result,
            platform: platformToAnalyze,
            sourceWebsite: websiteToAnalyze,
            sourceURL: urlToAnalyze,
            _lastUpdate: Date.now()
        });

        renderResult(result);
        renderHistory(limitedHistory.slice(0, 10));

    } catch (error) {
        console.error("Analysis error:", error);
        scoreElement.textContent = "❌";
        scoreLabel.textContent = "Error";
        claimsElement.innerHTML = `<div class="empty">Error: ${escapeHTML(error.message)}</div>`;
        sourcesElement.innerHTML = `<div class="empty">Make sure the backend is running at http://127.0.0.1:8000</div>`;
    } finally {
        isAnalyzing = false;
        analyzeButton.disabled = false;
        analyzeButton.textContent = "✦ Analyze Response";
        // Feature 3: do NOT reset content script detection here.
        // The 10-second periodic loop in content.js will resume.
    }
});

// =========================================================
// CLEAR RESPONSE (Features 2 & 5)
// Clears UI, then after 10s asks content script to re-detect.
// =========================================================
if (clearResponseButton) {
    clearResponseButton.addEventListener("click", async () => {
        currentAnswer = "";
        currentPlatform = "";
        currentWebsite = "";
        currentURL = "";
        lastProcessedAnswer = "";

        responseElement.textContent = "Waiting for an AI response...";
        platformElement.textContent = "Waiting...";
        statusElement.classList.remove("active");
        analyzeButton.disabled = true;

        clearResults();

        try {
            await chrome.storage.local.remove([
                "latestAnswer", "latestResult", "platform",
                "sourceWebsite", "sourceURL", "_lastUpdate"
            ]);
        } catch (error) {
            console.error("Clear response storage error:", error);
        }

        // Tell content script to re-arm its detection
        await resetContentScriptState(false);

        // Feature 2: 10 seconds later, re-read from the DOM
        setTimeout(async () => {
            await getResponseFromActiveTab();
            // Also nudge the content script to look again
            try {
                const tab = await getActiveBrowserTab();
                if (tab && tab.id) {
                    chrome.tabs.sendMessage(tab.id, {
                        type: "FORCE_DETECT_LATEST_RESPONSE"
                    }).catch(() => {});
                }
            } catch (_) {}
        }, 10000);
    });
}

// =========================================================
// RENDER RESULT
// =========================================================
function renderResult(result) {
    if (!result) return;

    const totalClaims = result.total_claims ?? (result.claims ? result.claims.length : 0);
    const verifiedCount = result.verified_claims ?? result.supported_claims ?? 0;
    const incorrectCount = result.incorrect_claims ?? result.contradicted_claims ?? 0;
    const partialCount = result.partially_correct_claims ?? result.partially_supported_claims ?? 0;
    const unverifiedCount = (result.unverified_claims ?? result.insufficient_evidence_claims ?? 0) + (result.context_required_claims ?? 0);

    const hasFactualAccuracy = result.factual_accuracy !== undefined && result.factual_accuracy !== null;
    const verifiableCount = verifiedCount + incorrectCount + partialCount;

    let reliability = hasFactualAccuracy ? Number(result.factual_accuracy) : result.reliability;
    if (reliability === undefined || reliability === null) {
        if (verifiableCount > 0) {
            reliability = ((verifiedCount + partialCount * 0.5) / verifiableCount) * 100;
        } else {
            reliability = 0;
        }
    }
    reliability = Math.max(0, Math.min(100, Number(reliability)));

    if (totalClaims > 0 && verifiableCount === 0 && !hasFactualAccuracy) {
        scoreElement.textContent = "N/A";
        scoreFill.style.width = "0%";
        scoreLabel.textContent = "UNVERIFIED (NO EVIDENCE) ❓";
    } else {
        scoreElement.textContent = Math.round(reliability) + "%";
        scoreFill.style.width = reliability + "%";
        scoreFill.style.transition = "width 0.8s ease";

        if (reliability >= 80) scoreLabel.textContent = "HIGHLY ACCURATE ✅";
        else if (reliability >= 60) scoreLabel.textContent = "MODERATELY ACCURATE ⚠️";
        else if (reliability >= 40) scoreLabel.textContent = "LOW ACCURACY ⚠️";
        else scoreLabel.textContent = "HIGH HALLUCINATION RISK ❌";
    }

    if (metricsSummaryElement) {
        const hallRate = result.hallucination_rate !== undefined && result.hallucination_rate !== null
            ? `${Math.round(Number(result.hallucination_rate))}%`
            : "--";
        const avgCos = result.avg_cosine_similarity !== undefined && result.avg_cosine_similarity !== null
            ? Number(result.avg_cosine_similarity).toFixed(2)
            : "--";
        const coverage = result.verification_coverage !== undefined && result.verification_coverage !== null
            ? `${Math.round(Number(result.verification_coverage))}%`
            : (totalClaims > 0 ? `${Math.round((verifiableCount / totalClaims) * 100)}%` : "0%");
        const evConf = result.evidence_confidence !== undefined && result.evidence_confidence !== null
            ? `${Math.round(Number(result.evidence_confidence))}%`
            : "--";
        const srcTrust = result.source_reliability !== undefined && result.source_reliability !== null
            ? `${Math.round(Number(result.source_reliability))}%`
            : "--";
        const durationText = result.duration_ms !== undefined
            ? `${(Number(result.duration_ms) / 1000).toFixed(1)}s${result.cache_hits ? ` (${result.cache_hits} cached)` : ""}`
            : "--";
        const totalChunks = result.total_chunks || 1;
        const keywords = Array.isArray(result.important_keywords) ? result.important_keywords.slice(0, 8) : [];

        let summaryHtml = `
            <div class="stats-grid">
                <div class="stat-box good"><span>Verified</span><b>${verifiedCount}</b></div>
                <div class="stat-box bad"><span>Incorrect</span><b>${incorrectCount}</b></div>
                <div class="stat-box warn"><span>Partial</span><b>${partialCount}</b></div>
                <div class="stat-box muted"><span>Unverified</span><b>${unverifiedCount}</b></div>
            </div>
            <div class="metrics-row">
                <span class="metric-chip">Coverage: <b>${escapeHTML(coverage)}</b></span>
                <span class="metric-chip">Ev. Conf: <b>${escapeHTML(evConf)}</b></span>
                <span class="metric-chip">Src Trust: <b>${escapeHTML(srcTrust)}</b></span>
                <span class="metric-chip">Hallucination: <b>${escapeHTML(hallRate)}</b></span>
                <span class="metric-chip">Avg Cosine: <b>${escapeHTML(avgCos)}</b></span>
                <span class="metric-chip">Chunks: <b>${escapeHTML(String(totalChunks))}</b></span>
                <span class="metric-chip">Time: <b>${escapeHTML(durationText)}</b></span>
            </div>
        `;

        if (keywords.length) {
            summaryHtml += `
                <div class="keyword-chips">
                    ${keywords.map(kw => `<span class="keyword-chip">${escapeHTML(kw)}</span>`).join("")}
                </div>
            `;
        }
        metricsSummaryElement.innerHTML = summaryHtml;
    }

    renderClaims(result.claims || []);
    renderSources(result.sources || []);
}

// =========================================================
// RENDER CLAIMS
// =========================================================
function renderClaims(data) {
    if (!Array.isArray(data)) data = [];
    document.getElementById("claimCount").textContent = data.length;

    if (!data.length) {
        claimsElement.innerHTML = `<div class="empty">No factual claims extracted from the response.</div>`;
        return;
    }

    let html = "";
    data.forEach((claim) => {
        const rawStatus = String(claim.verification_status || claim.status || claim.verdict || "UNVERIFIED").toUpperCase();
        let cssClass = "uncertain", icon = "❓", statusText = "UNVERIFIED";

        if (rawStatus === "SUPPORTED" || rawStatus === "VERIFIED") {
            cssClass = "supported"; icon = "✅"; statusText = "VERIFIED";
        } else if (rawStatus === "CONTRADICTED" || rawStatus === "INCORRECT") {
            cssClass = "hallucination"; icon = "❌"; statusText = "INCORRECT";
        } else if (rawStatus === "PARTIALLY SUPPORTED" || rawStatus === "PARTIALLY CORRECT") {
            cssClass = "uncertain"; icon = "⚠️"; statusText = "PARTIALLY CORRECT";
        } else if (rawStatus === "CONTEXT REQUIRED") {
            cssClass = "uncertain"; icon = "🔎"; statusText = "CONTEXT REQUIRED";
        } else if (rawStatus === "INSUFFICIENT EVIDENCE" || rawStatus === "UNVERIFIED") {
            cssClass = "uncertain"; icon = "❓"; statusText = "UNVERIFIED";
        } else if (rawStatus === "ERROR") {
            cssClass = "hallucination"; icon = "💥"; statusText = "ERROR";
        }

        let confidence = claim.confidence;
        if (confidence === undefined || confidence === null) {
            confidence = claim.similarity_score;
            if (confidence !== undefined && confidence !== null) confidence = Math.round(confidence * 100);
        }
        if (confidence === undefined || confidence === null) confidence = "--";
        else confidence = Math.round(confidence);

        const claimText = claim.claim || claim.text || claim.statement || "Unknown claim";
        const complexity = claim.complexity || "";

        const cosineVal = claim.cosine_similarity ?? claim.similarity_score;
        const cosineText = (cosineVal !== undefined && cosineVal !== null) ? Number(cosineVal).toFixed(2) : "--";
        const cosineClass = (cosineVal !== undefined && cosineVal !== null)
            ? (Number(cosineVal) >= 0.65 ? "good" : Number(cosineVal) >= 0.40 ? "warn" : "bad")
            : "";

        const hallScore = claim.hallucination_score;
        const isUnverified = (statusText === "UNVERIFIED" || statusText === "CONTEXT REQUIRED" || String(claim.hallucination_level || "").toUpperCase() === "UNVERIFIED");
        const hallText = isUnverified
            ? "N/A"
            : (hallScore !== undefined && hallScore !== null) ? `${Math.round(Number(hallScore))}%` : "--";
        const hallClass = isUnverified
            ? ""
            : (hallScore !== undefined && hallScore !== null)
                ? (Number(hallScore) >= 65 ? "bad" : Number(hallScore) >= 40 ? "warn" : "good")
                : "";

        const nli = claim.nli || {};
        const entailText = nli.entailment !== undefined ? `${Math.round(Number(nli.entailment) * 100)}%` : "--";
        const contraText = nli.contradiction !== undefined ? `${Math.round(Number(nli.contradiction) * 100)}%` : "--";
        const kwOverlapText = claim.keyword_overlap !== undefined ? `${Math.round(Number(claim.keyword_overlap) * 100)}%` : "--";
        const agreeText = claim.source_agreement !== undefined ? `${Math.round(Number(claim.source_agreement) * 100)}%` : "--";

        const chunkBadge = (claim.total_chunks && claim.total_chunks > 1)
            ? `Chunk ${(claim.chunk_index ?? 0) + 1}/${claim.total_chunks}`
            : "";

        let numPill = "";
        if (claim.numeric_conflict === true) {
            numPill = `<span class="param-pill bad">Numbers: Conflict</span>`;
        } else if (claim.numeric_consistency !== undefined && claim.numeric_consistency !== null) {
            const numPct = Math.round(Number(claim.numeric_consistency) * 100);
            const numCls = numPct >= 75 ? "good" : numPct >= 40 ? "warn" : "bad";
            numPill = `<span class="param-pill ${numCls}">Numbers: ${numPct}%</span>`;
        }

        const reasonText = claim.evidence_reason ? escapeHTML(claim.evidence_reason) : "";

        // Build expandable details section (context + evidence passages + clickable source links)
        const nliEvList = Array.isArray(claim.nli_evidence) ? claim.nli_evidence.slice(0, 3) : [];
        const srcList = Array.isArray(claim.sources) ? claim.sources.slice(0, 4) : [];
        let detailsHtml = "";
        if (nliEvList.length || srcList.length || claim.prev_sentence || claim.contextualized_claim) {
            let inner = "";
            if (claim.contextualized_claim && claim.contextualized_claim !== claimText) {
                inner += `<div class="claim-ev-item"><b>Resolved Context:</b> ${escapeHTML(claim.contextualized_claim)}</div>`;
            }
            if (claim.prev_sentence) {
                inner += `<div class="claim-ev-item"><b>Preceding Context:</b> ${escapeHTML(claim.prev_sentence.substring(0, 140))}</div>`;
            }
            nliEvList.forEach(ev => {
                const evTitle = ev.title || ev.domain || "Source";
                const evText = ev.focused_text || ev.text || "";
                const evUrl = ev.url || "#";
                const evCos = ev.cosine_similarity !== undefined ? Number(ev.cosine_similarity).toFixed(2) : "--";
                inner += `
                    <div class="claim-ev-item">
                        <a class="claim-source-link" href="${escapeHTML(evUrl)}" target="_blank" rel="noopener noreferrer">${escapeHTML(evTitle)}</a>
                        <span style="color:#777;"> (cos ${escapeHTML(evCos)})</span>
                        <div style="margin-top:2px;color:#9d97a6;">"${escapeHTML(evText.substring(0, 220))}${evText.length > 220 ? "..." : ""}"</div>
                    </div>
                `;
            });
            if (!nliEvList.length && srcList.length) {
                srcList.forEach(s => {
                    inner += `
                        <div class="claim-ev-item">
                            <a class="claim-source-link" href="${escapeHTML(s.url || "#")}" target="_blank" rel="noopener noreferrer">${escapeHTML(s.title || s.url || "Source")}</a>
                        </div>
                    `;
                });
            }
            detailsHtml = `
                <details class="claim-details">
                    <summary>Details &amp; Sources (${nliEvList.length || srcList.length})</summary>
                    <div class="claim-evidence-box">${inner}</div>
                </details>
            `;
        }

        html += `
            <div class="claim">
                <div class="claim-top">
                    <div class="claim-status ${cssClass}">
                        ${icon} ${statusText}
                        ${complexity ? `<span style="font-weight:normal;font-size:8px;color:#777;"> (${escapeHTML(complexity)})</span>` : ""}
                        ${chunkBadge ? `<span style="font-weight:normal;font-size:8px;color:#8e849e;"> · ${escapeHTML(chunkBadge)}</span>` : ""}
                        ${claim.cache_hit ? `<span style="font-weight:normal;font-size:7.5px;color:#68d99a;"> · cached</span>` : ""}
                    </div>
                    <div class="claim-score">${confidence}% conf</div>
                </div>
                <div class="claim-text">${escapeHTML(claimText)}</div>
                <div class="claim-params">
                    <span class="param-pill ${cosineClass}">Cosine: ${escapeHTML(cosineText)}</span>
                    <span class="param-pill ${hallClass}">Hallucination: ${escapeHTML(hallText)}</span>
                    <span class="param-pill">Entail: ${escapeHTML(entailText)}</span>
                    <span class="param-pill">Contra: ${escapeHTML(contraText)}</span>
                    <span class="param-pill">KW: ${escapeHTML(kwOverlapText)}</span>
                    <span class="param-pill">Agree: ${escapeHTML(agreeText)}</span>
                    ${numPill}
                </div>
                ${reasonText ? `<div class="claim-reason">${reasonText}</div>` : ""}
                ${detailsHtml}
            </div>
        `;
    });

    claimsElement.innerHTML = html;
}

// =========================================================
// RENDER SOURCES
// =========================================================
function renderSources(data) {
    if (!Array.isArray(data)) data = [];
    document.getElementById("sourceCount").textContent = data.length;

    if (!data.length) {
        sourcesElement.innerHTML = `<div class="empty">No trusted sources found.</div>`;
        return;
    }

    data = data.slice(0, 15);
    let html = "";

    data.forEach(source => {
        const url = source.url || source.link || "#";
        const title = source.title || source.name || "Source";
        const trustLevel = source.trust_level || "unknown";
        const snippet = source.snippet || "";
        let trustIcon = "🔵";
        if (trustLevel === "very_high") trustIcon = "🟢";
        else if (trustLevel === "high") trustIcon = "🟢";
        else if (trustLevel === "medium") trustIcon = "🟡";
        else if (trustLevel === "reference") trustIcon = "🔵";

        html += `
            <a class="source" href="${escapeHTML(url)}" target="_blank" rel="noopener noreferrer">
                <div class="source-title">${trustIcon} ${escapeHTML(title)}</div>
                <div class="source-url">${escapeHTML(url)}</div>
                ${snippet ? `<div style="font-size:7px;color:#666;margin-top:4px;">${escapeHTML(snippet.substring(0, 80))}...</div>` : ""}
            </a>
        `;
    });

    sourcesElement.innerHTML = html;
}

// =========================================================
// HISTORY
// =========================================================
async function loadHistory() {
    try {
        const data = await chrome.storage.local.get(["analysisHistory"]);
        renderHistory(data.analysisHistory || []);
    } catch (error) {
        console.error("Load history error:", error);
    }
}

function renderHistory(data) {
    if (!Array.isArray(data) || !data.length) {
        historyElement.innerHTML = `<div class="empty">No previous analyses.</div>`;
        return;
    }

    let html = "";
    data.slice(0, 10).forEach(item => {
        const reliability = item.result?.reliability ?? item.result?.score ?? "--";
        const answer = (item.answer || "").substring(0, 80);
        const platform = item.platform || "AI";

        html += `
            <div class="history-item">
                <div class="history-icon">◈</div>
                <div class="history-info">
                    <div class="history-platform">${escapeHTML(platform)}</div>
                    <div class="history-answer">${escapeHTML(answer)}${answer.length >= 80 ? "..." : ""}</div>
                </div>
                <div class="history-score">${reliability}%</div>
            </div>
        `;
    });

    historyElement.innerHTML = html;
}

// =========================================================
// CLEAR HISTORY
// =========================================================
clearHistoryButton.addEventListener("click", async () => {
    await chrome.storage.local.set({ analysisHistory: [] });
    loadHistory();
});

// =========================================================
// ESCAPE HTML
// =========================================================
function escapeHTML(text) {
    const div = document.createElement("div");
    div.textContent = String(text || "");
    return div.innerHTML;
}

// =========================================================
// RUNTIME MESSAGE LISTENER
// =========================================================
chrome.runtime.onMessage.addListener((message) => {
    if (!message || !message.type) return;

    // Handle explicit UI reset from content script (new chat)
    if (message.type === "UI_RESET") {
        console.log("Sidepanel: UI_RESET received. Clearing current response.");

        currentAnswer = "";
        currentPlatform = "";
        currentWebsite = "";
        currentURL = "";
        lastProcessedAnswer = "";

        responseElement.textContent = "Waiting for an AI response...";
        platformElement.textContent = "Waiting...";
        statusElement.classList.remove("active");
        analyzeButton.disabled = true;

        clearResults();
        return;
    }
    
    // Feature 4: ignore incoming responses while analyzing
    if (message.type === "NEW_AI_RESPONSE") {
        if (isAnalyzing) return;

        const answer = message.answer || "";

        if (!answer.trim()) {
            // Waiting state
            currentAnswer = "";
            currentPlatform = "";
            responseElement.textContent = "Waiting for an AI response...";
            platformElement.textContent = "Waiting...";
            statusElement.classList.remove("active");
            analyzeButton.disabled = true;
            clearResults();
            return;
        }

        if (currentAnswer && answer.trim() !== currentAnswer.trim()) {
            clearResults();
        }
        showResponse(
            answer,
            message.platform || "AI",
            message.website || "",
            message.url || ""
        );
        lastProcessedAnswer = answer;
    }

    if (message.type === "ANALYSIS_COMPLETE") {
        if (message.result) renderResult(message.result);
    }

    if (message.type === "ANALYSIS_ERROR") {
        scoreElement.textContent = "❌";
        scoreLabel.textContent = "Error";
        claimsElement.innerHTML = `<div class="empty">${escapeHTML(message.error || "Analysis failed")}</div>`;
    }

    if (message.type === "HISTORY_CLEARED") {
        renderHistory([]);
    }
});

// =========================================================
// INITIAL LOAD
// =========================================================
document.addEventListener("DOMContentLoaded", async () => {
    await loadData();
    console.log("Sidepanel loaded!");
});

// =========================================================
// VISIBILITY CHANGE (Feature 6 - keep result on restore)
// =========================================================
document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
        loadData();
    }
});

// =========================================================
// TAB SWITCH / URL CHANGE SYNC (Gemini <-> ChatGPT)
// =========================================================
if (chrome.tabs && chrome.tabs.onActivated) {
    chrome.tabs.onActivated.addListener(() => {
        if (!isAnalyzing) {
            syncWithActiveAITab(currentAnswer);
        }
    });
}

if (chrome.tabs && chrome.tabs.onUpdated) {
    chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
        if (isAnalyzing || !tab || !tab.active) return;
        if (changeInfo.status === "complete" && isSupportedAIUrl(tab.url || "")) {
            setTimeout(() => getResponseFromActiveTab(), 300);
        }
    });
}
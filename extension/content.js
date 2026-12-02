// // =========================================================
// // ADAPTIVE RAG CONTENT SCRIPT
// // Modular platform extractors (Gemini & ChatGPT + fallbacks)
// // =========================================================

// console.log("[RAG] content.js loaded!");

// let lastDetectedAnswer = "";
// let lastUserPrompt = "";
// let lastUrl = location.href;
// let domHadMessages = false;

// let tickTimer = null;
// let streamEndTimer = null;
// let observer = null;
// let streamingSince = 0;

// // =========================================================
// // HELPERS
// // =========================================================
// function cleanText(t) {
//     if (!t) return "";
//     return String(t)
//         .replace(/[\u200B-\u200D\uFEFF\u2060]/g, "")
//         .replace(/\r\n?/g, "\n")
//         .split("\n")
//         .map(line => line.replace(/[ \t\u00A0]+/g, " ").trim())
//         .join("\n")
//         .replace(/\n{3,}/g, "\n\n")
//         .trim();
// }

// function getPlatform() {
//     const h = location.hostname.toLowerCase();
//     if (h.includes("chatgpt") || h.includes("openai")) return "ChatGPT";
//     if (h.includes("gemini")) return "Gemini";
//     if (h.includes("claude")) return "Claude";
//     if (h.includes("copilot")) return "Copilot";
//     if (h.includes("perplexity")) return "Perplexity";
//     return "AI";
// }

// function isElementVisible(el) {
//     if (!el) return false;
//     try {
//         const style = window.getComputedStyle(el);
//         if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
//             return false;
//         }
//         const rect = el.getBoundingClientRect();
//         return rect.width > 0 && rect.height > 0;
//     } catch (_) {
//         return false;
//     }
// }

// const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "SVG", "BUTTON", "NAV", "TEXTAREA", "INPUT", "SELECT"]);
// const BLOCK_TAGS = new Set(["P", "DIV", "SECTION", "ARTICLE", "LI", "H1", "H2", "H3", "H4", "H5", "H6", "PRE", "BLOCKQUOTE", "TR"]);

// function readCleanDOMText(root, extraSkipSelectors = []) {
//     if (!root) return "";

//     const shouldSkipElement = (el) => {
//         if (!el || el.nodeType !== Node.ELEMENT_NODE) return false;
//         if (SKIP_TAGS.has(el.tagName)) return true;
//         if (el.getAttribute("aria-hidden") === "true") return true;
//         if (el.getAttribute("role") === "button") return true;
//         if (el.classList && (el.classList.contains("sr-only") || el.classList.contains("katex-mathml"))) return true;
//         for (const sel of extraSkipSelectors) {
//             try {
//                 if (el.matches(sel)) return true;
//             } catch (_) {}
//         }
//         try {
//             const st = window.getComputedStyle(el);
//             if (st.display === "none" || st.visibility === "hidden") return true;
//         } catch (_) {}
//         return false;
//     };

//     const parts = [];
//     const walk = (node) => {
//         if (!node) return;
//         if (node.nodeType === Node.TEXT_NODE) {
//             if (node.nodeValue) parts.push(node.nodeValue);
//             return;
//         }
//         if (node.nodeType !== Node.ELEMENT_NODE) return;
//         if (node !== root && shouldSkipElement(node)) return;

//         if (node.tagName === "BR") {
//             parts.push("\n");
//             return;
//         }

//         const isCell = node.tagName === "TD" || node.tagName === "TH";
//         const isBlock = node !== root && BLOCK_TAGS.has(node.tagName);
//         if (isBlock) parts.push("\n");

//         // Traverse shadowRoot if present (custom web components like Gemini)
//         if (node.shadowRoot) {
//             for (const child of node.shadowRoot.childNodes) {
//                 walk(child);
//             }
//         }
//         for (const child of node.childNodes) {
//             walk(child);
//         }

//         if (isCell) parts.push(" | ");
//         if (isBlock) parts.push("\n");
//     };

//     walk(root);
//     let text = cleanText(parts.join(""));

//     // Fallback to live innerText / textContent if walker returned empty
//     if (!text) {
//         text = cleanText(root.innerText || root.textContent || "");
//     }
//     return text;
// }

// function filterTopLevelElements(nodeList) {
//     const arr = Array.from(nodeList);
//     return arr.filter(el => !arr.some(other => other !== el && other.contains(el)));
// }

// function isActivelyStreaming() {
//     const platform = getPlatform();
//     const stopSelectors = [
//         'button[data-testid="stop-button"]',
//         'button[aria-label*="Stop streaming" i]',
//         'button[aria-label*="Stop generating" i]',
//         'button[aria-label*="Stop response" i]',
//         '[data-is-streaming="true"]',
//         '.result-streaming',
//     ];
//     if (platform === "Gemini") {
//         stopSelectors.push('mat-icon[fonticon="stop"]', 'button[aria-label="Stop"]');
//     }
//     for (const sel of stopSelectors) {
//         try {
//             const els = document.querySelectorAll(sel);
//             for (const el of els) {
//                 if (isElementVisible(el)) return true;
//             }
//         } catch (_) {}
//     }
//     return false;
// }

// // =========================================================
// // MODULAR PLATFORM EXTRACTORS
// // =========================================================
// const PLATFORM_EXTRACTORS = {
//     ChatGPT: {
//         getLatestResponse() {
//             const skip = [
//                 'form',
//                 '#prompt-textarea',
//                 '[data-testid="copy-turn-action-button"]',
//                 '[data-testid="good-response-turn-action-button"]',
//                 '[data-testid="bad-response-turn-action-button"]',
//                 '[data-testid="voice-play-turn-action-button"]'
//             ];

//             const stripChatGPTPrefix = (txt) =>
//                 txt.replace(/^(?:ChatGPT said|Assistant said)\s*:?\s*\n*/i, "").trim();

//             // 1. Explicit assistant message containers (scan backwards for latest non-empty)
//             const msgSelectors = [
//                 '[data-message-author-role="assistant"]',
//                 '[data-message-role="assistant"]',
//                 'article[data-turn="assistant"]',
//                 '[data-turn="assistant"]',
//                 '[data-message-model-slug]',
//                 '[data-testid^="conversation-turn-"] .agent-turn',
//             ];

//             for (const sel of msgSelectors) {
//                 const turns = document.querySelectorAll(sel);
//                 for (let i = turns.length - 1; i >= 0; i--) {
//                     const turn = turns[i];
//                     const mdBlocks = filterTopLevelElements(
//                         turn.querySelectorAll('.markdown, .prose, [class*="markdown"]')
//                     );
//                     if (mdBlocks.length) {
//                         const combined = cleanText(
//                             mdBlocks
//                                 .map(b => readCleanDOMText(b, skip))
//                                 .filter(Boolean)
//                                 .join("\n\n")
//                         );
//                         if (combined.length > 20) return stripChatGPTPrefix(combined);
//                     }
//                     const txt = stripChatGPTPrefix(readCleanDOMText(turn, skip));
//                     if (txt.length > 20) return txt;
//                 }
//             }

//             // 2. Conversation-turn / article wrappers (distinguishing user vs assistant turns)
//             const convTurns = document.querySelectorAll('[data-testid^="conversation-turn-"], main article');
//             for (let i = convTurns.length - 1; i >= 0; i--) {
//                 const turn = convTurns[i];
//                 if (turn.querySelector('[data-message-author-role="user"], [data-message-role="user"], [data-turn="user"]')) {
//                     continue;
//                 }
//                 const rawTurn = (turn.innerText || turn.textContent || "").trim();
//                 if (/^You said\s*:/i.test(rawTurn) && !/ChatGPT said\s*:/i.test(rawTurn)) {
//                     continue;
//                 }
//                 const mdBlocks = filterTopLevelElements(
//                     turn.querySelectorAll('.markdown, .prose, [class*="markdown"]')
//                 );
//                 if (mdBlocks.length) {
//                     const combined = cleanText(
//                         mdBlocks
//                             .map(b => readCleanDOMText(b, skip))
//                             .filter(Boolean)
//                             .join("\n\n")
//                     );
//                     if (combined.length > 20) return stripChatGPTPrefix(combined);
//                 }
//                 const txt = stripChatGPTPrefix(readCleanDOMText(turn, skip));
//                 if (txt.length > 20) return txt;
//             }

//             // 3. Fallback: latest substantial markdown/prose block inside <main> (outside composer form)
//             const mainEl = document.querySelector("main") || document.body;
//             if (mainEl) {
//                 const allMd = filterTopLevelElements(
//                     mainEl.querySelectorAll('.markdown, .prose, [class*="markdown"]')
//                 );
//                 for (let i = allMd.length - 1; i >= 0; i--) {
//                     const block = allMd[i];
//                     if (block.closest("form, aside, nav, [data-message-author-role='user']")) continue;
//                     const txt = stripChatGPTPrefix(readCleanDOMText(block, skip));
//                     if (txt.length > 20) return txt;
//                 }
//             }
//             return "";
//         },
//         getLatestPrompt() {
//             const sels = [
//                 '[data-message-author-role="user"]',
//                 '[data-message-role="user"]',
//                 '[data-turn="user"]'
//             ];
//             for (const sel of sels) {
//                 const els = document.querySelectorAll(sel);
//                 if (els.length) {
//                     const txt = readCleanDOMText(els[els.length - 1]);
//                     if (txt) return txt;
//                 }
//             }
//             return "";
//         },
//         hasMessages() {
//             return Boolean(document.querySelector(
//                 '[data-message-author-role], [data-message-role], [data-testid^="conversation-turn-"], main article, main .markdown'
//             ));
//         }
//     },

//     Gemini: {
//         getLatestResponse() {
//             const skip = [
//                 'mat-icon',
//                 '.response-container-footer',
//                 '.model-thoughts',
//                 'model-thoughts',
//                 '[data-test-id="thoughts-content"]',
//             ];
//             const containers = document.querySelectorAll('model-response, response-container, [data-response-index]');
//             for (let i = containers.length - 1; i >= 0; i--) {
//                 const last = containers[i];
//                 const bodyEls = filterTopLevelElements(
//                     last.querySelectorAll('message-content.model-response-text, .model-response-text, .markdown-main-panel')
//                 );
//                 if (bodyEls.length) {
//                     const combined = cleanText(
//                         bodyEls
//                             .map(b => readCleanDOMText(b, skip))
//                             .filter(Boolean)
//                             .join("\n\n")
//                     );
//                     if (combined.length > 20) return combined;
//                 }
//                 const txt = readCleanDOMText(last, skip);
//                 if (txt.length > 20) return txt;
//             }
//             const directSelectors = [
//                 'message-content.model-response-text',
//                 '.model-response-text',
//                 '.markdown-main-panel',
//                 '.response-content',
//                 '[id*="model-response"]',
//                 '[class*="model-response"]',
//             ];
//             for (const sel of directSelectors) {
//                 const els = document.querySelectorAll(sel);
//                 for (let i = els.length - 1; i >= 0; i--) {
//                     const txt = readCleanDOMText(els[i], skip);
//                     if (txt.length > 20) return txt;
//                 }
//             }
//             return "";
//         },
//         getLatestPrompt() {
//             const sels = ['user-query', '.query-text', '[data-testid*="user"]', '[class*="user-query"]'];
//             for (const sel of sels) {
//                 const els = document.querySelectorAll(sel);
//                 if (els.length) {
//                     const txt = readCleanDOMText(els[els.length - 1]);
//                     if (txt) return txt;
//                 }
//             }
//             return "";
//         },
//         hasMessages() {
//             return Boolean(document.querySelector('model-response, message-content, user-query, response-container'));
//         }
//     }
// };

// function getGenericResponse() {
//     const selectors = [
//         '.font-claude-message',
//         '[data-content="ai-message"]',
//         '[class*="ai-message"]',
//         '[data-message-author-role="assistant"]',
//         '.markdown',
//         '.prose',
//         '[class*="assistant"]',
//         '[class*="response"]'
//     ];
//     for (const sel of selectors) {
//         const els = document.querySelectorAll(sel);
//         for (let i = els.length - 1; i >= 0; i--) {
//             const txt = readCleanDOMText(els[i]);
//             if (txt.length > 20) return txt;
//         }
//     }
//     return "";
// }

// function getLatestResponse() {
//     const platform = getPlatform();
//     const extractor = PLATFORM_EXTRACTORS[platform];
//     if (extractor) {
//         const txt = extractor.getLatestResponse();
//         if (txt) return txt;
//     }
//     return getGenericResponse();
// }

// function getLatestUserPrompt() {
//     const platform = getPlatform();
//     const extractor = PLATFORM_EXTRACTORS[platform];
//     if (extractor) {
//         const p = extractor.getLatestPrompt();
//         if (p) return p;
//     }
//     const selectors = [
//         '[data-message-author-role="user"]',
//         '[data-testid*="user"]',
//         '[class*="user-message"]',
//         '[class*="human-message"]'
//     ];
//     for (const sel of selectors) {
//         const els = document.querySelectorAll(sel);
//         if (els.length > 0) {
//             const txt = readCleanDOMText(els[els.length - 1]);
//             if (txt) return txt;
//         }
//     }
//     return "";
// }

// function domHasAnyMessages() {
//     const platform = getPlatform();
//     const extractor = PLATFORM_EXTRACTORS[platform];
//     if (extractor) return extractor.hasMessages();
//     const probes = [
//         '[data-message-author-role="user"]',
//         '[data-message-author-role="assistant"]',
//         'model-response',
//         'message-content'
//     ];
//     for (const sel of probes) {
//         if (document.querySelector(sel)) return true;
//     }
//     return false;
// }

// // =========================================================
// // SEND HELPERS
// // =========================================================
// async function storeResponse(answer) {
//     try {
//         await chrome.storage.local.set({
//             latestAnswer: answer,
//             platform: getPlatform(),
//             sourceWebsite: location.hostname,
//             sourceURL: location.href,
//             detectedAt: new Date().toISOString()
//         });
//     } catch (_) {}
// }

// async function notifySidePanel(answer) {
//     const payload = {
//         answer: answer,
//         platform: getPlatform(),
//         website: location.hostname,
//         url: location.href
//     };
//     try {
//         await chrome.runtime.sendMessage({ type: "NEW_AI_RESPONSE", ...payload });
//     } catch (_) {}
//     try {
//         await chrome.runtime.sendMessage({ type: "AI_RESPONSE_DETECTED", ...payload });
//     } catch (_) {}
// }

// async function notifyUIReset() {
//     try {
//         await chrome.storage.local.remove([
//             "latestAnswer",
//             "latestResult",
//             "platform",
//             "sourceWebsite",
//             "sourceURL",
//             "detectedAt"
//         ]);
//     } catch (_) {}

//     try {
//         await chrome.runtime.sendMessage({
//             type: "UI_RESET",
//             answer: "",
//             platform: "Waiting...",
//             website: "",
//             url: ""
//         });
//     } catch (_) {}
// }

// // =========================================================
// // DETECTION ENGINE
// // =========================================================
// async function tick(force = false) {
//     if (document.hidden && !force) return;

//     const currentUrl = location.href;
//     if (currentUrl !== lastUrl) {
//         lastUrl = currentUrl;
//         lastDetectedAnswer = "";
//         lastUserPrompt = "";
//         await notifyUIReset();
//         if (!domHasAnyMessages()) {
//             return;
//         }
//     }

//     const hasMessages = domHasAnyMessages();
//     if (domHadMessages && !hasMessages) {
//         lastDetectedAnswer = "";
//         lastUserPrompt = "";
//         await notifyUIReset();
//         domHadMessages = false;
//         return;
//     }
//     domHadMessages = hasMessages;

//     const currentPrompt = getLatestUserPrompt();
//     if (currentPrompt && currentPrompt !== lastUserPrompt) {
//         lastUserPrompt = currentPrompt;
//         lastDetectedAnswer = "";
//         try {
//             await chrome.runtime.sendMessage({
//                 type: "UI_RESET",
//                 answer: "",
//                 platform: "Waiting...",
//                 website: "",
//                 url: ""
//             });
//         } catch (_) {}
//     }

//     if (!force && isActivelyStreaming()) {
//         if (!streamingSince) streamingSince = Date.now();
//         // Safety valve: if streaming indicator stays visible > 8s with a stable response, capture anyway
//         if (Date.now() - streamingSince < 8000) {
//             return;
//         }
//     } else {
//         streamingSince = 0;
//     }

//     const answer = getLatestResponse();
//     if (!answer) return;
//     if (answer === lastDetectedAnswer) return;

//     lastDetectedAnswer = answer;
//     streamingSince = 0;
//     console.log("[RAG] Complete response captured (" + getPlatform() + "), length:", answer.length);

//     await storeResponse(answer);
//     await notifySidePanel(answer);
// }

// // =========================================================
// // STREAMING-AWARE OBSERVER
// // =========================================================
// function scheduleStreamCheck(delayMs = 1200) {
//     if (streamEndTimer) clearTimeout(streamEndTimer);
//     streamEndTimer = setTimeout(() => {
//         streamEndTimer = null;
//         if (isActivelyStreaming()) {
//             if (!streamingSince) streamingSince = Date.now();
//             if (Date.now() - streamingSince < 8000) {
//                 scheduleStreamCheck(1500);
//                 return;
//             }
//         }
//         tick(true);
//     }, delayMs);
// }

// function startStreamObserver() {
//     if (observer) return;
//     if (!document.body) { setTimeout(startStreamObserver, 500); return; }

//     observer = new MutationObserver(() => {
//         const delay = isActivelyStreaming() ? 1800 : 1000;
//         scheduleStreamCheck(delay);
//     });

//     observer.observe(document.body, {
//         childList: true,
//         subtree: true,
//         characterData: true
//     });
// }

// function cleanupObservers() {
//     if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
//     if (streamEndTimer) { clearTimeout(streamEndTimer); streamEndTimer = null; }
//     if (observer) { observer.disconnect(); observer = null; }
// }

// function start() {
//     if (!document.body) { setTimeout(start, 500); return; }
//     tick(false);
//     if (!tickTimer) {
//         tickTimer = setInterval(() => tick(false), 10000);
//     }
//     startStreamObserver();
// }

// if (document.readyState === "loading") {
//     document.addEventListener("DOMContentLoaded", start);
// } else {
//     start();
// }

// window.addEventListener("pagehide", cleanupObservers);

// document.addEventListener("visibilitychange", () => {
//     if (document.hidden) return;
//     const hasMessages = domHasAnyMessages();
//     if (domHadMessages && !hasMessages) {
//         lastDetectedAnswer = "";
//         lastUserPrompt = "";
//         notifyUIReset();
//     }
//     domHadMessages = hasMessages;
//     setTimeout(() => tick(true), 300);
// });

// window.addEventListener("focus", () => {
//     if (document.hidden) return;
//     setTimeout(() => tick(true), 300);
// });

// // =========================================================
// // MESSAGES FROM SIDE PANEL / BACKGROUND
// // =========================================================
// chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
//     if (!message || !message.type) return false;

//     if (message.type === "GET_LATEST_RESPONSE") {
//         const answer = getLatestResponse();
//         sendResponse({
//             success: Boolean(answer),
//             answer: answer,
//             platform: getPlatform(),
//             website: location.hostname,
//             url: location.href,
//             streaming: isActivelyStreaming()
//         });
//         return true;
//     }

//     if (message.type === "FORCE_DETECT_LATEST_RESPONSE") {
//         if (streamEndTimer) { clearTimeout(streamEndTimer); streamEndTimer = null; }
//         lastDetectedAnswer = "";
//         tick(true);
//         sendResponse({ success: true });
//         return true;
//     }

//     if (message.type === "RESET_DETECTION_STATE") {
//         lastDetectedAnswer = "";
//         lastUserPrompt = message.softReset === true ? lastUserPrompt : "";
//         if (streamEndTimer) { clearTimeout(streamEndTimer); streamEndTimer = null; }
//         sendResponse({ success: true });
//         return true;
//     }

//     return false;
// });

// console.log("[RAG] content script ready!");

// =========================================================
// ADAPTIVE RAG CONTENT SCRIPT
// Modular platform extractors (Gemini & ChatGPT + fallbacks)
// =========================================================

console.log("[RAG] content.js loaded!");

let lastDetectedAnswer = "";
let lastUserPrompt = "";
let lastUrl = location.href;
let domHadMessages = false;

let tickTimer = null;
let streamEndTimer = null;
let observer = null;
let streamingSince = 0;

// =========================================================
// HELPERS
// =========================================================
function cleanText(t) {
    if (!t) return "";
    return String(t)
        .replace(/[\u200B-\u200D\uFEFF\u2060]/g, "")
        .replace(/\r\n?/g, "\n")
        .split("\n")
        .map(line => line.replace(/[ \t\u00A0]+/g, " ").trim())
        .join("\n")
        .replace(/\n{3,}/g, "\n\n")
        .trim();
}

function getPlatform() {
    const h = location.hostname.toLowerCase();
    if (h.includes("chatgpt") || h.includes("openai")) return "ChatGPT";
    if (h.includes("gemini")) return "Gemini";
    if (h.includes("claude")) return "Claude";
    if (h.includes("copilot")) return "Copilot";
    if (h.includes("perplexity")) return "Perplexity";
    return "AI";
}

function isElementVisible(el) {
    if (!el) return false;
    try {
        const style = window.getComputedStyle(el);
        if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
            return false;
        }
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    } catch (_) {
        return false;
    }
}

const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "SVG", "BUTTON", "NAV", "TEXTAREA", "INPUT", "SELECT"]);
const BLOCK_TAGS = new Set(["P", "DIV", "SECTION", "ARTICLE", "LI", "H1", "H2", "H3", "H4", "H5", "H6", "PRE", "BLOCKQUOTE", "TR"]);

function readCleanDOMText(root, extraSkipSelectors = []) {
    if (!root) return "";

    const shouldSkipElement = (el) => {
        if (!el || el.nodeType !== Node.ELEMENT_NODE) return false;
        if (SKIP_TAGS.has(el.tagName)) return true;
        if (el.getAttribute("aria-hidden") === "true") return true;
        if (el.getAttribute("role") === "button") return true;
        if (el.classList && (el.classList.contains("sr-only") || el.classList.contains("katex-mathml"))) return true;
        for (const sel of extraSkipSelectors) {
            try {
                if (el.matches(sel)) return true;
            } catch (_) { }
        }
        try {
            const st = window.getComputedStyle(el);
            if (st.display === "none" || st.visibility === "hidden") return true;
        } catch (_) { }
        return false;
    };

    const parts = [];
    const walk = (node) => {
        if (!node) return;
        if (node.nodeType === Node.TEXT_NODE) {
            if (node.nodeValue) parts.push(node.nodeValue);
            return;
        }
        if (node.nodeType !== Node.ELEMENT_NODE) return;
        if (node !== root && shouldSkipElement(node)) return;

        if (node.tagName === "BR") {
            parts.push("\n");
            return;
        }

        const isCell = node.tagName === "TD" || node.tagName === "TH";
        const isBlock = node !== root && BLOCK_TAGS.has(node.tagName);
        if (isBlock) parts.push("\n");

        // Traverse shadowRoot if present (custom web components like Gemini)
        if (node.shadowRoot) {
            for (const child of node.shadowRoot.childNodes) {
                walk(child);
            }
        }
        for (const child of node.childNodes) {
            walk(child);
        }

        if (isCell) parts.push(" | ");
        if (isBlock) parts.push("\n");
    };

    walk(root);
    let text = cleanText(parts.join(""));

    // Fallback to live innerText / textContent if walker returned empty
    if (!text) {
        text = cleanText(root.innerText || root.textContent || "");
    }
    return text;
}

function filterTopLevelElements(nodeList) {
    const arr = Array.from(nodeList);
    return arr.filter(el => !arr.some(other => other !== el && other.contains(el)));
}

function isActivelyStreaming() {
    const platform = getPlatform();
    const stopSelectors = [
        'button[data-testid="stop-button"]',
        'button[aria-label*="Stop streaming" i]',
        'button[aria-label*="Stop generating" i]',
        'button[aria-label*="Stop response" i]',
        '[data-is-streaming="true"]',
        '.result-streaming',
    ];
    if (platform === "Gemini") {
        stopSelectors.push('mat-icon[fonticon="stop"]', 'button[aria-label="Stop"]');
    }
    for (const sel of stopSelectors) {
        try {
            const els = document.querySelectorAll(sel);
            for (const el of els) {
                if (isElementVisible(el)) return true;
            }
        } catch (_) { }
    }
    return false;
}

// =========================================================
// MODULAR PLATFORM EXTRACTORS
// =========================================================
const PLATFORM_EXTRACTORS = {
    ChatGPT: {
        getLatestResponse() {
            const assistantSelectors = [
                '[data-message-author-role="assistant"]',
                '[data-message-role="assistant"]',
                '[data-turn="assistant"]',
                '[data-testid^="conversation-turn-"] [data-message-author-role="assistant"]',
                '[data-testid^="conversation-turn-"] .agent-turn',
                'main .agent-turn',
                'main [class*="assistant-message"]'
            ];

            const contentSelectors = [
                '.markdown',
                '.prose',
                '[class*="markdown"]',
                '[data-message-content]'
            ];

            const clean = (element) => {
                if (!element) return "";

                // Never capture user prompts or composer content
                if (element.closest(
                    '[data-message-author-role="user"], [data-message-role="user"], form, nav, aside'
                )) return "";

                const blocks = filterTopLevelElements(
                    element.querySelectorAll(contentSelectors.join(","))
                );

                if (blocks.length) {
                    const text = blocks
                        .map(block => readCleanDOMText(block))
                        .filter(Boolean)
                        .join("\n\n");

                    if (text.length > 20) return cleanText(text);
                }

                const text = readCleanDOMText(element);
                return text.length > 20 ? cleanText(text) : "";
            };

            // 1. Find explicitly marked assistant messages
            const candidates = new Set();

            assistantSelectors.forEach(selector => {
                document.querySelectorAll(selector).forEach(element => {
                    candidates.add(element);
                });
            });

            const assistantMessages = [...candidates];

            for (let i = assistantMessages.length - 1; i >= 0; i--) {
                const answer = clean(assistantMessages[i]);
                if (answer) return answer;
            }

            // 2. Fallback: find the latest markdown block not inside a user message
            const main = document.querySelector("main") || document.body;

            const markdownBlocks = main.querySelectorAll(
                '.markdown, .prose, [class*="markdown"], [data-message-content]'
            );

            for (let i = markdownBlocks.length - 1; i >= 0; i--) {
                const block = markdownBlocks[i];

                if (block.closest(
                    '[data-message-author-role="user"], [data-message-role="user"], form, nav, aside'
                )) continue;

                const answer = cleanText(readCleanDOMText(block));

                if (answer.length > 20) return answer;
            }

            // 3. Last fallback: inspect the latest conversation turn
            const turns = main.querySelectorAll(
                '[data-testid^="conversation-turn-"]'
            );

            for (let i = turns.length - 1; i >= 0; i--) {
                const turn = turns[i];

                const userTurn = turn.querySelector(
                    '[data-message-author-role="user"], [data-message-role="user"]'
                );

                if (userTurn) continue;

                const assistant = turn.querySelector(
                    '[data-message-author-role="assistant"], [data-message-role="assistant"], .agent-turn'
                );

                if (!assistant) continue;

                const answer = clean(assistant);
                if (answer) return answer;
            }

            return "";
        },
        getLatestPrompt() {
            const sels = [
                '[data-message-author-role="user"]',
                '[data-message-role="user"]',
                '[data-turn="user"]'
            ];
            for (const sel of sels) {
                const els = document.querySelectorAll(sel);
                if (els.length) {
                    const txt = readCleanDOMText(els[els.length - 1]);
                    if (txt) return txt;
                }
            }
            return "";
        },
        hasMessages() {
            return Boolean(document.querySelector(
                [
                    '[data-message-author-role="assistant"]',
                    '[data-message-author-role="user"]',
                    '[data-message-role="assistant"]',
                    '[data-message-role="user"]',
                    '[data-testid^="conversation-turn-"]',
                    'main .agent-turn',
                    'main .markdown'
                ].join(",")
            ));
        }
    },

    Gemini: {
        getLatestResponse() {
            const skip = [
                'mat-icon',
                '.response-container-footer',
                '.model-thoughts',
                'model-thoughts',
                '[data-test-id="thoughts-content"]',
            ];
            const containers = document.querySelectorAll('model-response, response-container, [data-response-index]');
            for (let i = containers.length - 1; i >= 0; i--) {
                const last = containers[i];
                const bodyEls = filterTopLevelElements(
                    last.querySelectorAll('message-content.model-response-text, .model-response-text, .markdown-main-panel')
                );
                if (bodyEls.length) {
                    const combined = cleanText(
                        bodyEls
                            .map(b => readCleanDOMText(b, skip))
                            .filter(Boolean)
                            .join("\n\n")
                    );
                    if (combined.length > 20) return combined;
                }
                const txt = readCleanDOMText(last, skip);
                if (txt.length > 20) return txt;
            }
            const directSelectors = [
                'message-content.model-response-text',
                '.model-response-text',
                '.markdown-main-panel',
                '.response-content',
                '[id*="model-response"]',
                '[class*="model-response"]',
            ];
            for (const sel of directSelectors) {
                const els = document.querySelectorAll(sel);
                for (let i = els.length - 1; i >= 0; i--) {
                    const txt = readCleanDOMText(els[i], skip);
                    if (txt.length > 20) return txt;
                }
            }
            return "";
        },
        getLatestPrompt() {
            const sels = ['user-query', '.query-text', '[data-testid*="user"]', '[class*="user-query"]'];
            for (const sel of sels) {
                const els = document.querySelectorAll(sel);
                if (els.length) {
                    const txt = readCleanDOMText(els[els.length - 1]);
                    if (txt) return txt;
                }
            }
            return "";
        },
        hasMessages() {
            return Boolean(document.querySelector('model-response, message-content, user-query, response-container'));
        }
    }
};

function getGenericResponse() {
    const selectors = [
        '.font-claude-message',
        '[data-content="ai-message"]',
        '[class*="ai-message"]',
        '[data-message-author-role="assistant"]',
        '.markdown',
        '.prose',
        '[class*="assistant"]',
        '[class*="response"]'
    ];
    for (const sel of selectors) {
        const els = document.querySelectorAll(sel);
        for (let i = els.length - 1; i >= 0; i--) {
            const txt = readCleanDOMText(els[i]);
            if (txt.length > 20) return txt;
        }
    }
    return "";
}

function getLatestResponse() {
    const platform = getPlatform();
    const extractor = PLATFORM_EXTRACTORS[platform];
    if (extractor) {
        const txt = extractor.getLatestResponse();
        if (txt) return txt;
    }
    return getGenericResponse();
}

function getLatestUserPrompt() {
    const platform = getPlatform();
    const extractor = PLATFORM_EXTRACTORS[platform];
    if (extractor) {
        const p = extractor.getLatestPrompt();
        if (p) return p;
    }
    const selectors = [
        '[data-message-author-role="user"]',
        '[data-testid*="user"]',
        '[class*="user-message"]',
        '[class*="human-message"]'
    ];
    for (const sel of selectors) {
        const els = document.querySelectorAll(sel);
        if (els.length > 0) {
            const txt = readCleanDOMText(els[els.length - 1]);
            if (txt) return txt;
        }
    }
    return "";
}

function domHasAnyMessages() {
    const platform = getPlatform();
    const extractor = PLATFORM_EXTRACTORS[platform];
    if (extractor) return extractor.hasMessages();
    const probes = [
        '[data-message-author-role="user"]',
        '[data-message-author-role="assistant"]',
        'model-response',
        'message-content'
    ];
    for (const sel of probes) {
        if (document.querySelector(sel)) return true;
    }
    return false;
}

// =========================================================
// SEND HELPERS
// =========================================================
async function storeResponse(answer) {
    try {
        await chrome.storage.local.set({
            latestAnswer: answer,
            platform: getPlatform(),
            sourceWebsite: location.hostname,
            sourceURL: location.href,
            detectedAt: new Date().toISOString()
        });
    } catch (_) { }
}

async function notifySidePanel(answer) {
    const payload = {
        answer: answer,
        platform: getPlatform(),
        website: location.hostname,
        url: location.href
    };
    try {
        await chrome.runtime.sendMessage({ type: "NEW_AI_RESPONSE", ...payload });
    } catch (_) { }
    try {
        await chrome.runtime.sendMessage({ type: "AI_RESPONSE_DETECTED", ...payload });
    } catch (_) { }
}

async function notifyUIReset() {
    try {
        await chrome.storage.local.remove([
            "latestAnswer",
            "latestResult",
            "platform",
            "sourceWebsite",
            "sourceURL",
            "detectedAt"
        ]);
    } catch (_) { }

    try {
        await chrome.runtime.sendMessage({
            type: "UI_RESET",
            answer: "",
            platform: "Waiting...",
            website: "",
            url: ""
        });
    } catch (_) { }
}

// =========================================================
// DETECTION ENGINE
// =========================================================
async function tick(force = false) {
    if (document.hidden) return;

    const currentUrl = location.href;
    if (currentUrl !== lastUrl) {
        lastUrl = currentUrl;
        lastDetectedAnswer = "";
        lastUserPrompt = "";
        await notifyUIReset();
        if (!domHasAnyMessages()) {
            return;
        }
    }

    const hasMessages = domHasAnyMessages();
    if (domHadMessages && !hasMessages) {
        lastDetectedAnswer = "";
        lastUserPrompt = "";
        await notifyUIReset();
        domHadMessages = false;
        return;
    }
    domHadMessages = hasMessages;

    const currentPrompt = getLatestUserPrompt();
    if (currentPrompt && currentPrompt !== lastUserPrompt) {
        lastUserPrompt = currentPrompt;
        lastDetectedAnswer = "";
        try {
            await chrome.runtime.sendMessage({
                type: "UI_RESET",
                answer: "",
                platform: "Waiting...",
                website: "",
                url: ""
            });
        } catch (_) { }
    }

    if (!force && isActivelyStreaming()) {
        if (!streamingSince) streamingSince = Date.now();
        // Safety valve: if streaming indicator stays visible > 8s with a stable response, capture anyway
        if (Date.now() - streamingSince < 8000) {
            return;
        }
    } else {
        streamingSince = 0;
    }

    const answer = getLatestResponse();
    if (!answer) return;
    if (answer === lastDetectedAnswer) return;

    lastDetectedAnswer = answer;
    streamingSince = 0;
    console.log("[RAG] Complete response captured (" + getPlatform() + "), length:", answer.length);

    await storeResponse(answer);
    await notifySidePanel(answer);
}

// =========================================================
// STREAMING-AWARE OBSERVER
// =========================================================
function scheduleStreamCheck(delayMs = 1200) {
    if (streamEndTimer) clearTimeout(streamEndTimer);
    streamEndTimer = setTimeout(() => {
        streamEndTimer = null;
        if (isActivelyStreaming()) {
            if (!streamingSince) streamingSince = Date.now();
            if (Date.now() - streamingSince < 8000) {
                scheduleStreamCheck(1500);
                return;
            }
        }
        tick(true);
    }, delayMs);
}

function startStreamObserver() {
    if (observer) return;
    if (!document.body) { setTimeout(startStreamObserver, 500); return; }

    observer = new MutationObserver(() => {
        const delay = isActivelyStreaming() ? 1800 : 1000;
        scheduleStreamCheck(delay);
    });

    observer.observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true
    });
}

function cleanupObservers() {
    if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
    if (streamEndTimer) { clearTimeout(streamEndTimer); streamEndTimer = null; }
    if (observer) { observer.disconnect(); observer = null; }
}

function start() {
    if (!document.body) { setTimeout(start, 500); return; }
    tick(false);
    if (!tickTimer) {
        tickTimer = setInterval(() => tick(false), 10000);
    }
    startStreamObserver();
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
} else {
    start();
}

window.addEventListener("pagehide", cleanupObservers);

document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    const hasMessages = domHasAnyMessages();
    if (domHadMessages && !hasMessages) {
        lastDetectedAnswer = "";
        lastUserPrompt = "";
        notifyUIReset();
    }
    domHadMessages = hasMessages;
    setTimeout(() => tick(true), 300);
});

window.addEventListener("focus", () => {
    if (document.hidden) return;
    setTimeout(() => tick(true), 300);
});

// =========================================================
// MESSAGES FROM SIDE PANEL / BACKGROUND
// =========================================================
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (!message || !message.type) return false;

    if (message.type === "GET_LATEST_RESPONSE") {
        const answer = getLatestResponse();
        sendResponse({
            success: Boolean(answer),
            answer: answer,
            platform: getPlatform(),
            website: location.hostname,
            url: location.href,
            streaming: isActivelyStreaming()
        });
        return true;
    }

    if (message.type === "FORCE_DETECT_LATEST_RESPONSE") {
        if (streamEndTimer) { clearTimeout(streamEndTimer); streamEndTimer = null; }
        lastDetectedAnswer = "";
        tick(true);
        sendResponse({ success: true });
        return true;
    }

    if (message.type === "RESET_DETECTION_STATE") {
        lastDetectedAnswer = "";
        lastUserPrompt = message.softReset === true ? lastUserPrompt : "";
        if (streamEndTimer) { clearTimeout(streamEndTimer); streamEndTimer = null; }
        sendResponse({ success: true });
        return true;
    }

    return false;
});

console.log("[RAG] content script ready!");

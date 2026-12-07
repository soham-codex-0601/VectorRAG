console.log("[RAG] Updated content.js loaded!");

let lastDetectedAnswer = "";
let lastUserPrompt = "";
let lastUrl = location.href;
let domHadMessages = false;

let tickTimer = null;
let streamEndTimer = null;
let observer = null;

let candidateAnswer = "";
let candidateSince = 0;
let answerAtPromptStart = "";

const STABILITY_DELAY = 1200;
const POLL_INTERVAL = 2000;

// =========================================================
// AUTOMATIC DETECTION TOGGLE
// =========================================================

let autoDetectionEnabled = true;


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

    if (h.includes("grok.com")) return "Grok";

    if (h.includes("chatgpt") || h.includes("openai")) {
        return "ChatGPT";
    }

    if (h.includes("gemini")) {
        return "Gemini";
    }

    if (h.includes("claude")) return "Claude";
    if (h.includes("copilot")) return "Copilot";
    if (h.includes("perplexity")) return "Perplexity";

    return "AI";
}

function isElementVisible(el) {
    if (!el) return false;

    try {
        const style = window.getComputedStyle(el);

        if (
            style.display === "none" ||
            style.visibility === "hidden" ||
            style.opacity === "0"
        ) {
            return false;
        }

        const rect = el.getBoundingClientRect();

        return rect.width > 0 && rect.height > 0;

    } catch (_) {
        return false;
    }
}

const SKIP_TAGS = new Set([
    "SCRIPT",
    "STYLE",
    "NOSCRIPT",
    "SVG",
    "BUTTON",
    "NAV",
    "TEXTAREA",
    "INPUT",
    "SELECT"
]);

const BLOCK_TAGS = new Set([
    "P", "DIV", "SECTION", "ARTICLE",
    "LI", "H1", "H2", "H3", "H4",
    "H5", "H6", "PRE", "BLOCKQUOTE", "TR"
]);

function readCleanDOMText(root, extraSkipSelectors = []) {
    if (!root) return "";

    const shouldSkipElement = (el) => {
        if (!el || el.nodeType !== Node.ELEMENT_NODE) {
            return false;
        }

        if (SKIP_TAGS.has(el.tagName)) return true;

        if (el.getAttribute("aria-hidden") === "true") {
            return true;
        }

        if (el.getAttribute("role") === "button") {
            return true;
        }

        if (
            el.classList &&
            (
                el.classList.contains("sr-only") ||
                el.classList.contains("katex-mathml")
            )
        ) {
            return true;
        }

        for (const selector of extraSkipSelectors) {
            try {
                if (el.matches(selector)) return true;
            } catch (_) {}
        }

        try {
            const style = window.getComputedStyle(el);

            if (
                style.display === "none" ||
                style.visibility === "hidden"
            ) {
                return true;
            }
        } catch (_) {}

        return false;
    };

    const parts = [];

    const walk = (node) => {
        if (!node) return;

        if (node.nodeType === Node.TEXT_NODE) {
            if (node.nodeValue) {
                parts.push(node.nodeValue);
            }
            return;
        }

        if (node.nodeType !== Node.ELEMENT_NODE) {
            return;
        }

        if (node !== root && shouldSkipElement(node)) {
            return;
        }

        if (node.tagName === "BR") {
            parts.push("\n");
            return;
        }

        const isCell =
            node.tagName === "TD" ||
            node.tagName === "TH";

        const isBlock =
            node !== root &&
            BLOCK_TAGS.has(node.tagName);

        if (isBlock) parts.push("\n");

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

    if (!text) {
        text = cleanText(root.innerText || root.textContent || "");
    }

    return text;
}

function filterTopLevelElements(nodeList) {
    const arr = Array.from(nodeList);

    return arr.filter(el =>
        !arr.some(other =>
            other !== el && other.contains(el)
        )
    );
}

// =========================================================
// STREAMING DETECTION
// =========================================================

function isActivelyStreaming() {

    const stopSelectors = [
        'button[data-testid="stop-button"]',
        'button[aria-label*="Stop streaming" i]',
        'button[aria-label*="Stop generating" i]',
        'button[aria-label*="Stop response" i]',
        '[data-is-streaming="true"]',
        '.result-streaming',
        'button[data-testid*="stop"]',

        // Additional streaming indicators
        'button[aria-label*="Stop" i]',
        'button[title*="Stop" i]',
        '[data-testid*="stop" i]',
        '[aria-label*="Cancel response" i]'
    ];

    if (getPlatform() === "Gemini") {
        stopSelectors.push(
            'mat-icon[fonticon="stop"]',
            'button[aria-label="Stop"]',
            'button[aria-label*="Stop response" i]'
        );
    }

    for (const selector of stopSelectors) {
        try {
            const elements = document.querySelectorAll(selector);

            for (const element of elements) {
                if (isElementVisible(element)) {
                    return true;
                }
            }
        } catch (_) {}
    }

    return false;
}

// =========================================================
// PLATFORM EXTRACTORS
// =========================================================

const PLATFORM_EXTRACTORS = {

    // =====================================================
    // CHATGPT EXTRACTOR - EXISTING CODE
    // =====================================================

    ChatGPT: {

        getLatestResponse() {

            const main = document.querySelector("main") || document.body;

            const selectors = [
                '[data-message-author-role="assistant"]',
                '[data-message-role="assistant"]',
                '[data-role="assistant"]',
                '[data-message-author="assistant"]',
                'article[data-turn="assistant"]',
                'section[data-turn="assistant"]',
                '[data-testid^="conversation-turn-"] .agent-turn',
                '.agent-turn',

                '[data-conversation-role="assistant"]',
                '[data-content-search-unit-key$=":assistant"]',
                '[data-chatgpt-search-unit-key$=":assistant"]',
                '[data-markdown-text-style="assistant-message"]',

                '[data-turn-key]',
                '[data-thread-find-target="conversation"]'
            ];

            const candidates = new Set();

            for (const selector of selectors) {

                try {

                    main.querySelectorAll(selector).forEach(element => {

                        if (
                            element.matches(
                                '[data-turn-key], ' +
                                '[data-thread-find-target="conversation"]'
                            )
                        ) {
                            const assistantUnits = element.querySelectorAll(
                                '[data-content-search-unit-key$=":assistant"], ' +
                                '[data-chatgpt-search-unit-key$=":assistant"], ' +
                                '[data-message-author-role="assistant"], ' +
                                '[data-conversation-role="assistant"]'
                            );

                            assistantUnits.forEach(unit => candidates.add(unit));

                        } else {
                            candidates.add(element);
                        }

                    });

                } catch (_) {}
            }

            const headings = main.querySelectorAll(
                'h4[data-conversation-role], h4.sr-only, h5.sr-only'
            );

            headings.forEach(heading => {

                const label = cleanText(
                    heading.getAttribute("data-conversation-role") ||
                    heading.innerText ||
                    heading.textContent
                ).toLowerCase();

                if (
                    !label.includes("chatgpt said") &&
                    !label.includes("assistant")
                ) {
                    return;
                }

                let sibling = heading.nextElementSibling;

                for (let i = 0; sibling && i < 4; i++) {

                    if (
                        sibling.matches(
                            '[data-content-search-unit-key$=":assistant"], ' +
                            '[data-chatgpt-search-unit-key$=":assistant"], ' +
                            '[data-markdown-text-style="assistant-message"]'
                        )
                    ) {
                        candidates.add(sibling);
                        break;
                    }

                    const nested = sibling.querySelector(
                        '[data-content-search-unit-key$=":assistant"], ' +
                        '[data-chatgpt-search-unit-key$=":assistant"], ' +
                        '[data-markdown-text-style="assistant-message"], ' +
                        '.markdown'
                    );

                    if (nested) {
                        candidates.add(nested);
                        break;
                    }

                    sibling = sibling.nextElementSibling;
                }

            });

            const contentSelectors = [
                '[data-markdown-text-style="assistant-message"]',
                '.markdown',
                '.prose',
                '[class*="markdown"]',
                '[data-message-content]'
            ];

            const excludedSelectors = [
                'form',
                'nav',
                'aside',
                '[data-message-author-role="user"]',
                '[data-message-role="user"]',
                '[data-content-search-unit-key$=":user"]',
                '[data-chatgpt-search-unit-key$=":user"]',
                '[data-user-message-bubble="true"]'
            ];

            function extract(element) {

                if (!element || !isElementVisible(element)) {
                    return "";
                }

                if (
                    element.closest(excludedSelectors.join(","))
                ) {
                    return "";
                }

                const content = element.querySelectorAll(
                    contentSelectors.join(",")
                );

                const blocks = filterTopLevelElements(content);

                if (blocks.length) {

                    const text = cleanText(
                        blocks
                            .map(block => readCleanDOMText(block))
                            .filter(Boolean)
                            .join("\n\n")
                    );

                    if (text.length > 10) {
                        return text;
                    }
                }

                const text = cleanText(
                    readCleanDOMText(element)
                );

                return text.length > 10 ? text : "";
            }

            const ordered = [...candidates].sort((a, b) => {

                const position = a.compareDocumentPosition(b);

                return position & Node.DOCUMENT_POSITION_FOLLOWING
                    ? -1
                    : 1;
            });

            for (let i = ordered.length - 1; i >= 0; i--) {

                const answer = extract(ordered[i]);

                if (answer) {
                    return answer;
                }
            }

            const newUnits = main.querySelectorAll(
                '[data-content-search-unit-key$=":assistant"], ' +
                '[data-chatgpt-search-unit-key$=":assistant"], ' +
                '[data-markdown-text-style="assistant-message"]'
            );

            for (let i = newUnits.length - 1; i >= 0; i--) {

                const answer = extract(newUnits[i]);

                if (answer) {
                    return answer;
                }
            }

            for (let i = headings.length - 1; i >= 0; i--) {

                const heading = headings[i];

                const label = cleanText(
                    heading.getAttribute("data-conversation-role") ||
                    heading.innerText ||
                    heading.textContent
                ).toLowerCase();

                if (
                    !label.includes("chatgpt said") &&
                    !label.includes("assistant")
                ) {
                    continue;
                }

                let sibling = heading.nextElementSibling;

                for (let j = 0; sibling && j < 4; j++) {

                    const answer = extract(sibling);

                    if (answer) {
                        return answer;
                    }

                    sibling = sibling.nextElementSibling;
                }
            }

            return "";
        },

        getLatestPrompt() {

            const main = document.querySelector("main") || document.body;

            const selectors = [
                '[data-message-author-role="user"]',
                '[data-message-role="user"]',
                '[data-role="user"]',
                '[data-message-author="user"]',
                '[data-user-message-bubble="true"]',
                '[data-content-search-unit-key$=":user"]',
                '[data-chatgpt-search-unit-key$=":user"]'
            ];

            const candidates = new Set();

            selectors.forEach(selector => {

                try {

                    main.querySelectorAll(selector).forEach(element => {
                        candidates.add(element);
                    });

                } catch (_) {}

            });

            const ordered = [...candidates].sort((a, b) => {

                const position = a.compareDocumentPosition(b);

                return position & Node.DOCUMENT_POSITION_FOLLOWING
                    ? -1
                    : 1;
            });

            for (let i = ordered.length - 1; i >= 0; i--) {

                const text = cleanText(
                    readCleanDOMText(ordered[i])
                );

                if (text.length > 0) {
                    return text;
                }
            }

            return "";
        },

        hasMessages() {

            const main = document.querySelector("main") || document.body;

            return Boolean(
                main.querySelector(
                    [
                        '[data-message-author-role]',
                        '[data-message-role]',
                        '[data-turn-key]',
                        '[data-content-search-unit-key]',
                        '[data-chatgpt-search-unit-key]',
                        '[data-user-message-bubble="true"]',
                        '[data-conversation-role]',
                        'h4.sr-only',
                        'h5.sr-only',
                        '[data-testid^="conversation-turn-"]'
                    ].join(",")
                )
            );
        }
    },

    // =====================================================
    // GEMINI EXTRACTOR - EXISTING CODE
    // =====================================================

    Gemini: {

        getLatestResponse() {

            const skip = [
                'mat-icon',
                '.response-container-footer',
                '.model-thoughts',
                'model-thoughts',
                '[data-test-id="thoughts-content"]'
            ];

            const containers = document.querySelectorAll(
                'model-response, response-container, [data-response-index]'
            );

            for (let i = containers.length - 1; i >= 0; i--) {

                const container = containers[i];

                const bodyElements = filterTopLevelElements(
                    container.querySelectorAll(
                        'message-content.model-response-text, ' +
                        '.model-response-text, ' +
                        '.markdown-main-panel'
                    )
                );

                if (bodyElements.length) {

                    const combined = cleanText(
                        bodyElements
                            .map(element =>
                                readCleanDOMText(element, skip)
                            )
                            .filter(Boolean)
                            .join("\n\n")
                    );

                    if (combined.length > 10) {
                        return combined;
                    }
                }

                const text = readCleanDOMText(container, skip);

                if (text.length > 10) {
                    return text;
                }
            }

            const directSelectors = [
                'message-content.model-response-text',
                '.model-response-text',
                '.markdown-main-panel',
                '.response-content',
                '[id*="model-response"]',
                '[class*="model-response"]'
            ];

            for (const selector of directSelectors) {

                const elements = document.querySelectorAll(selector);

                for (let i = elements.length - 1; i >= 0; i--) {

                    const text = readCleanDOMText(
                        elements[i],
                        skip
                    );

                    if (text.length > 10) {
                        return text;
                    }
                }
            }

            return "";
        },

        getLatestPrompt() {

            const selectors = [
                'user-query',
                '.query-text',
                '[data-testid*="user"]',
                '[class*="user-query"]'
            ];

            for (const selector of selectors) {

                const elements = document.querySelectorAll(selector);

                if (elements.length) {

                    const text = readCleanDOMText(
                        elements[elements.length - 1]
                    );

                    if (text) return text;
                }
            }

            return "";
        },

        hasMessages() {

            return Boolean(
                document.querySelector(
                    'model-response, message-content, user-query, response-container'
                )
            );
        }
    },

    // =====================================================
    // CLAUDE EXTRACTOR
    // =====================================================

    Claude: {

        getLatestResponse() {

            const main = document.querySelector("main") || document.body;

            const selectors = [
                '[data-testid="chat-message"]',
                '[data-testid*="assistant-message"]',
                '[data-testid*="message"]',
                '.font-claude-message',
                '[class*="font-claude-message"]',
                '[class*="assistant-message"]',
                '[class*="response-content"]',
                '.markdown',
                '.prose'
            ];

            const excludedSelectors = [
                '[data-testid*="user"]',
                '[data-testid*="human"]',
                '.font-user-message',
                '[class*="user-message"]',
                '[class*="human-message"]'
            ];

            const candidates = new Set();

            selectors.forEach(selector => {

                try {

                    main.querySelectorAll(selector).forEach(element => {

                        if (
                            !element.closest(excludedSelectors.join(","))
                        ) {
                            candidates.add(element);
                        }

                    });

                } catch (_) {}

            });

            const ordered = [...candidates].sort((a, b) => {

                const position = a.compareDocumentPosition(b);

                return position & Node.DOCUMENT_POSITION_FOLLOWING
                    ? -1
                    : 1;
            });

            for (let i = ordered.length - 1; i >= 0; i--) {

                const element = ordered[i];

                if (!isElementVisible(element)) continue;

                const text = cleanText(
                    readCleanDOMText(element)
                );

                if (text.length > 10) {
                    return text;
                }
            }

            return "";
        },

        getLatestPrompt() {

            const main = document.querySelector("main") || document.body;

            const selectors = [
                '[data-testid*="user-message"]',
                '[data-testid*="human-message"]',
                '.font-user-message',
                '[class*="user-message"]',
                '[class*="human-message"]'
            ];

            for (const selector of selectors) {

                const elements = main.querySelectorAll(selector);

                for (let i = elements.length - 1; i >= 0; i--) {

                    const text = cleanText(
                        readCleanDOMText(elements[i])
                    );

                    if (text.length > 0) {
                        return text;
                    }
                }
            }

            return "";
        },

        hasMessages() {

            const main = document.querySelector("main") || document.body;

            return Boolean(
                main.querySelector(
                    '[data-testid="chat-message"], ' +
                    '.font-claude-message, ' +
                    '[class*="user-message"], ' +
                    '[class*="assistant-message"]'
                )
            );
        }
    },

    // =====================================================
    // GROK EXTRACTOR
    // =====================================================

    Grok: {

        getLatestResponse() {

            const main = document.querySelector("main") || document.body;

            const selectors = [
                '[data-testid="assistant-message"]',
                '[data-testid="message"]',
                '[data-testid*="response"]',
                '[data-testid*="message"]',
                '[class*="response-content"]',
                '[class*="message-bubble"]',
                '[class*="assistant-message"]',
                '[class*="markdown"]',
                '.prose',
                'main article'
            ];

            const excludedSelectors = [
                '[data-testid*="user"]',
                '[data-testid*="human"]',
                '[class*="user-message"]',
                '[class*="human-message"]',
                '[class*="user-bubble"]'
            ];

            const candidates = new Set();

            selectors.forEach(selector => {

                try {

                    main.querySelectorAll(selector).forEach(element => {

                        if (
                            !element.closest(excludedSelectors.join(","))
                        ) {
                            candidates.add(element);
                        }

                    });

                } catch (_) {}

            });

            const ordered = [...candidates].sort((a, b) => {

                const position = a.compareDocumentPosition(b);

                return position & Node.DOCUMENT_POSITION_FOLLOWING
                    ? -1
                    : 1;
            });

            for (let i = ordered.length - 1; i >= 0; i--) {

                const element = ordered[i];

                if (!isElementVisible(element)) continue;

                const text = cleanText(
                    readCleanDOMText(element)
                );

                if (text.length > 10) {
                    return text;
                }
            }

            return "";
        },

        getLatestPrompt() {

            const main = document.querySelector("main") || document.body;

            const selectors = [
                '[data-testid*="user-message"]',
                '[data-testid*="human-message"]',
                '[class*="user-message"]',
                '[class*="human-message"]',
                '[class*="user-bubble"]'
            ];

            for (const selector of selectors) {

                const elements = main.querySelectorAll(selector);

                for (let i = elements.length - 1; i >= 0; i--) {

                    const text = cleanText(
                        readCleanDOMText(elements[i])
                    );

                    if (text.length > 0) {
                        return text;
                    }
                }
            }

            return "";
        },

        hasMessages() {

            const main = document.querySelector("main") || document.body;

            return Boolean(
                main.querySelector(
                    '[data-testid*="message"], ' +
                    '[data-testid*="response"], ' +
                    '[class*="message-bubble"], ' +
                    '[class*="assistant-message"], ' +
                    '[class*="response-content"]'
                )
            );
        }
    }

};

// =========================================================
// GENERIC EXTRACTOR
// =========================================================

function getGenericResponse() {

    const platform = getPlatform();

    // Claude and Grok use their dedicated extractors.
    // Prevent generic extraction from capturing user messages.

    if (platform === "Claude" || platform === "Grok") {
        return "";
    }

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

    for (const selector of selectors) {

        const elements = document.querySelectorAll(selector);

        for (let i = elements.length - 1; i >= 0; i--) {

            const text = readCleanDOMText(elements[i]);

            if (text.length > 10) {
                return text;
            }
        }
    }

    return "";
}

function getLatestResponse() {

    const platform = getPlatform();

    const extractor = PLATFORM_EXTRACTORS[platform];

    if (extractor) {

        const text = extractor.getLatestResponse();

        if (text) return text;
    }

    return getGenericResponse();
}

function getLatestUserPrompt() {

    const platform = getPlatform();

    const extractor = PLATFORM_EXTRACTORS[platform];

    if (extractor) {

        const prompt = extractor.getLatestPrompt();

        if (prompt) return prompt;
    }

    const selectors = [
        '[data-message-author-role="user"]',
        '[data-testid*="user"]',
        '[class*="user-message"]',
        '[class*="human-message"]'
    ];

    for (const selector of selectors) {

        const elements = document.querySelectorAll(selector);

        if (elements.length) {

            const text = readCleanDOMText(
                elements[elements.length - 1]
            );

            if (text) return text;
        }
    }

    return "";
}

function domHasAnyMessages() {

    const platform = getPlatform();

    const extractor = PLATFORM_EXTRACTORS[platform];

    if (extractor) {
        return extractor.hasMessages();
    }

    return Boolean(
        document.querySelector(
            '[data-message-author-role="user"], ' +
            '[data-message-author-role="assistant"], ' +
            'model-response, message-content'
        )
    );
}

// =========================================================
// STORAGE AND SIDE PANEL COMMUNICATION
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

    } catch (error) {

        console.warn("[RAG] Storage error:", error);
    }
}

async function notifySidePanel(answer) {

    const payload = {

        answer: answer,

        platform: getPlatform(),

        website: location.hostname,

        url: location.href,

        detectedAt: new Date().toISOString()

    };

    try {

        await chrome.runtime.sendMessage({
            type: "NEW_AI_RESPONSE",
            ...payload
        });

    } catch (_) {}

    try {

        await chrome.runtime.sendMessage({
            type: "AI_RESPONSE_DETECTED",
            ...payload
        });

    } catch (_) {}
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

    } catch (_) {}

    try {

        await chrome.runtime.sendMessage({

            type: "UI_RESET",

            answer: "",

            platform: "Waiting...",

            website: "",

            url: ""

        });

    } catch (_) {}
}

// =========================================================
// RESPONSE DETECTION ENGINE
// =========================================================

async function tick(force = false) {

    // Stop automatic DOM detection when toggle is OFF.
    if (!autoDetectionEnabled) return;

    const currentUrl = location.href;

    // Detect page navigation

    if (currentUrl !== lastUrl) {

        lastUrl = currentUrl;

        lastDetectedAnswer = "";
        lastUserPrompt = "";

        candidateAnswer = "";
        candidateSince = 0;
        answerAtPromptStart = "";

        await notifyUIReset();

        domHadMessages = domHasAnyMessages();
    }

    const hasMessages = domHasAnyMessages();

    if (domHadMessages && !hasMessages) {

        lastDetectedAnswer = "";
        lastUserPrompt = "";

        candidateAnswer = "";
        candidateSince = 0;

        await notifyUIReset();

        domHadMessages = false;

        return;
    }

    domHadMessages = hasMessages;

    // Detect latest user prompt

    const currentPrompt = getLatestUserPrompt();

    if (
        currentPrompt &&
        currentPrompt !== lastUserPrompt
    ) {

        answerAtPromptStart = getLatestResponse();

        lastUserPrompt = currentPrompt;

        lastDetectedAnswer = "";

        candidateAnswer = "";
        candidateSince = 0;

        try {

            await chrome.runtime.sendMessage({

                type: "UI_RESET",

                answer: "",

                platform: "Waiting...",

                website: "",

                url: ""

            });

        } catch (_) {}

        return;
    }

    // Do not capture while AI is generating.

    if (isActivelyStreaming()) {

        candidateAnswer = "";
        candidateSince = 0;

        return;
    }

    const answer = getLatestResponse();

    if (!answer) return;

    if (answer.length < 10) return;

    if (answer === lastDetectedAnswer) return;

    // Do not capture previous response after a new prompt.

    if (
        answerAtPromptStart &&
        answer === answerAtPromptStart
    ) {
        return;
    }

    // Wait until answer becomes stable.

    if (answer !== candidateAnswer) {

        candidateAnswer = answer;

        candidateSince = Date.now();

        return;
    }

    const stableFor = Date.now() - candidateSince;

    if (stableFor < STABILITY_DELAY) {
        return;
    }

    // Check streaming one final time.

    if (isActivelyStreaming()) {
        return;
    }

    // Final capture

    lastDetectedAnswer = answer;

    candidateAnswer = "";
    candidateSince = 0;

    answerAtPromptStart = "";

    console.log(
        "[RAG] Response captured:",
        getPlatform(),
        "Length:",
        answer.length
    );

    await storeResponse(answer);

    await notifySidePanel(answer);
}

// =========================================================
// STREAMING-AWARE MUTATION OBSERVER
// =========================================================

function scheduleStreamCheck(delayMs = 500) {

    if (!autoDetectionEnabled) return;

    if (streamEndTimer) {
        clearTimeout(streamEndTimer);
    }

    streamEndTimer = setTimeout(() => {

        streamEndTimer = null;

        if (!autoDetectionEnabled) return;

        tick(false);

    }, delayMs);
}

function startStreamObserver() {

    if (!autoDetectionEnabled) return;

    if (observer) return;

    if (!document.body) {

        setTimeout(() => {
            if (autoDetectionEnabled) {
                startStreamObserver();
            }
        }, 500);

        return;
    }

    observer = new MutationObserver(() => {

        if (!autoDetectionEnabled) return;

        scheduleStreamCheck(500);

    });

    observer.observe(document.body, {

        childList: true,

        subtree: true,

        characterData: true

    });

}

// =========================================================
// CLEANUP
// =========================================================

function cleanupObservers() {

    if (tickTimer) {

        clearInterval(tickTimer);

        tickTimer = null;
    }

    if (streamEndTimer) {

        clearTimeout(streamEndTimer);

        streamEndTimer = null;
    }

    if (observer) {

        observer.disconnect();

        observer = null;
    }

}

// =========================================================
// AUTOMATIC DETECTION CONTROL
// =========================================================

function setAutoDetection(enabled) {

    autoDetectionEnabled = Boolean(enabled);

    if (!autoDetectionEnabled) {

        console.log("[RAG] Automatic detection disabled.");

        cleanupObservers();

        candidateAnswer = "";
        candidateSince = 0;

        // Preserve lastDetectedAnswer and stored response.
        // Do not clear existing response data.

        return;
    }

    console.log("[RAG] Automatic detection enabled.");

    start();
}

// Listen for toggle changes saved in chrome.storage.
// This also updates detection in other already-open AI tabs.

chrome.storage.onChanged.addListener((changes, areaName) => {

    if (
        areaName === "local" &&
        changes.autoDetectionEnabled
    ) {

        setAutoDetection(
            changes.autoDetectionEnabled.newValue !== false
        );
    }

});

// =========================================================
// START DETECTION
// =========================================================

function start() {

    if (!autoDetectionEnabled) return;

    if (!document.body) {

        setTimeout(() => {
            if (autoDetectionEnabled) {
                start();
            }
        }, 500);

        return;
    }

    tick(false);

    if (!tickTimer) {

        tickTimer = setInterval(() => {

            if (!autoDetectionEnabled) return;

            tick(false);

        }, POLL_INTERVAL);
    }

    startStreamObserver();

    console.log(
        "[RAG] Detection active on:",
        getPlatform(),
        location.href
    );
}

// Load saved toggle setting before starting detection.

async function initializeDetection() {

    try {

        const settings = await chrome.storage.local.get([
            "autoDetectionEnabled"
        ]);

        autoDetectionEnabled =
            settings.autoDetectionEnabled !== false;

    } catch (error) {

        console.error(
            "[RAG] Could not load detection setting:",
            error
        );

        autoDetectionEnabled = true;
    }

    if (autoDetectionEnabled) {

        start();

    } else {

        console.log("[RAG] Automatic detection is OFF.");
    }
}

if (document.readyState === "loading") {

    document.addEventListener(
        "DOMContentLoaded",
        initializeDetection,
        { once: true }
    );

} else {

    initializeDetection();
}

// =========================================================
// TAB VISIBILITY AND FOCUS
// =========================================================

window.addEventListener("pagehide", cleanupObservers);

window.addEventListener("pageshow", () => {

    if (!autoDetectionEnabled) return;

    if (!observer) {
        startStreamObserver();
    }

    setTimeout(() => {

        if (autoDetectionEnabled) {
            tick(false);
        }

    }, 300);

});

document.addEventListener("visibilitychange", () => {

    if (!autoDetectionEnabled) return;

    if (!document.hidden) {

        setTimeout(() => {

            if (autoDetectionEnabled) {
                tick(false);
            }

        }, 300);
    }

});

window.addEventListener("focus", () => {

    if (!autoDetectionEnabled) return;

    setTimeout(() => {

        if (autoDetectionEnabled) {
            tick(false);
        }

    }, 300);

});

// =========================================================
// MESSAGES FROM SIDE PANEL / BACKGROUND
// =========================================================

chrome.runtime.onMessage.addListener(
    (message, sender, sendResponse) => {

        if (!message || !message.type) {
            return false;
        }

        // Set automatic detection ON/OFF

        if (message.type === "SET_AUTO_DETECTION") {

            setAutoDetection(message.enabled);

            sendResponse({
                success: true,
                enabled: autoDetectionEnabled
            });

            return true;
        }

        // Get latest response.
        // Do not extract DOM text when automatic detection is OFF.

        if (message.type === "GET_LATEST_RESPONSE") {

            if (!autoDetectionEnabled) {

                sendResponse({

                    success: false,

                    answer: "",

                    platform: getPlatform(),

                    website: location.hostname,

                    url: location.href,

                    streaming: false,

                    disabled: true

                });

                return true;
            }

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

        // Force detection.
        // Do not force DOM extraction when toggle is OFF.

        if (
            message.type === "FORCE_DETECT_LATEST_RESPONSE"
        ) {

            if (!autoDetectionEnabled) {

                sendResponse({
                    success: false,
                    disabled: true
                });

                return true;
            }

            lastDetectedAnswer = "";

            candidateAnswer = "";
            candidateSince = 0;

            tick(true);

            sendResponse({
                success: true
            });

            return true;
        }

        // Reset detection state

        if (
            message.type === "RESET_DETECTION_STATE"
        ) {

            lastDetectedAnswer = "";

            candidateAnswer = "";
            candidateSince = 0;

            if (message.softReset !== true) {
                lastUserPrompt = "";
                answerAtPromptStart = "";
            }

            if (streamEndTimer) {

                clearTimeout(streamEndTimer);

                streamEndTimer = null;
            }

            sendResponse({
                success: true
            });

            return true;
        }

        return false;
    }
);

console.log("[RAG] Updated content script ready!");
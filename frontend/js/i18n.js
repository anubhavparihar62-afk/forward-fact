/**
 * i18n.js — Forward Fact — The Narrative
 * ======================================
 *
 * Instant English ↔ Hindi (Devanagari) UI language switcher.
 * Supports two modes:
 *   1. Static text: any element with `data-i18n="key"` gets its textContent updated.
 *   2. Placeholder text: elements with `data-i18n-placeholder="key"` get placeholder updated.
 *
 * Usage:
 *   I18n.setLanguage('en');   // Switch to English
 *   I18n.setLanguage('hi');   // Switch to Hindi
 *   I18n.t('key');             // Get translated string
 *   I18n.current();            // Get current language code
 */

const I18n = (function () {
    'use strict';

    // ── Translation Dictionary ──────────────────────────────────
    const translations = {
        en: {
            // Brand
            brand: "Forward Fact",
            tagline: "Stop the Rumor. Know the Truth.",

            // Language toggle
            lang_en: "EN",
            lang_hi: "हिं",

            // Input section
            check_title: "Verify a Viral Message or Scheme Claim",
            check_subtitle: "Paste any forwarded message, WhatsApp viral text, or scheme-related claim to check it against official Government of India sources.",
            placeholder: "Paste the viral message or claim here...",
            language_label: "Language:",
            clear_btn: "Clear",
            check_btn: "Check Facts",
            try_examples: "Try an example:",
            example_50000: "₹50,000 student scheme",
            example_recharge: "Free ₹199 recharge",
            example_kisan: "PM-KISAN installment",
            example_pension: "Old Pension Scheme",
            select_english: "English",
            select_hindi: "हिंदी (Hindi)",
            checking: "Checking...",
            speak_claim: "Speak Claim",
            upload_screenshot: "📷 Upload Screenshot",
            drop_hint: "or drop a forwarded image here",
            clear_image: "Remove image",
            ocr_label: "Text read from image",
            listen_verdict: "🔊 Listen",
            stop_listen: "⏹ Stop",
            download_poster: "Download Verdict Card (PNG)",
            toast_poster: "Verdict card downloaded.",
            toast_poster_shared: "Sharing verdict card...",
            toast_voice_unsupported: "Voice input is not supported in this browser.",
            toast_listening: "Listening...",

            // Progress tracker
            analyzing: "Analyzing your claim...",
            step1_title: "Retrieving Evidence",
            step1_desc: "Searching official sources via AI vector database...",
            step2_title: "Extracting Claims",
            step2_desc: "AI is identifying and normalizing key claims...",
            step3_title: "Synthesizing Verdict",
            step3_desc: "Grounding claims against evidence for final verdict...",
            pending: "Pending",
            active: "Analyzing...",
            done: "Done",

            // Result section
            confidence: "Confidence",
            explanation_title: "Explanation",
            claims_title: "Individual Claims",
            sources_title: "Sources & Citations",
            categories_title: "Categories",
            no_claims: "No individual claims extracted.",
            no_citations: "No citations available for this verdict.",
            no_relevant_citations: "Verified against official PIB Fact Check & RBI public advisories — no supporting government notification exists.",
            no_categories: "No categories identified.",

            // Share
            share_label: "Share verdict:",
            share_whatsapp: "WhatsApp",
            share_copy: "Copy",
            copy_link: "Copy Link",

            // Stats
            stats_title: "Dashboard Statistics",
            stat_total: "Total Checks",
            stat_true: "Verified True",
            stat_false: "Debunked False",
            stat_other: "Other",

            // History
            history_title: "Recent Checks",
            load_more: "Load More",
            history_empty: "No fact-checks yet. Submit a claim above to get started.",

            // Footer
            footer_disclaimer: "Powered by RAG • PIB Fact Check • myScheme.gov.in • BAAI/bge-m3",

            // Verdict labels
            verdict_true: "True",
            verdict_false: "False",
            verdict_partially_true: "Partially True",
            verdict_misleading: "Misleading",
            verdict_unverifiable: "Unverifiable",

            // Time labels
            just_now: "Just now",
            minutes_ago: "min ago",
            hours_ago: "hr ago",
            days_ago: "days ago",

            // Toast & error messages
            toast_copied: "Copied to clipboard!",
            toast_shared: "Opening WhatsApp...",
            toast_link_copied: "Link copied!",
            error_empty_query: "Please enter a message or claim to verify.",
            error_api: "Could not connect to the server. Please check if the backend is running.",
            error_timeout: "The request timed out. Please try again.",

            // Share text template
            share_prefix: "Forward Fact — Fact Check Result",
            share_verdict: "Verdict",
            share_confidence: "Confidence",
            share_query: "Claim",
            share_source: "Verify at Forward Fact",
        },

        hi: {
            // Brand
            brand: "फॉरवर्ड फैक्ट",
            tagline: "अफवाह रोकें। सच जानें।",

            // Language toggle
            lang_en: "EN",
            lang_hi: "हिं",

            // Input section
            check_title: "वायरल संदेश या योजना दावे को सत्यापित करें",
            check_subtitle: "किसी भी अग्रेषित संदेश, व्हाट्सएप वायरल टेक्स्ट, या योजना-संबंधित दावे को भारत सरकार के आधिकारिक स्रोतों के विरुद्ध जांचने के लिए पेस्ट करें।",
            placeholder: "वायरल संदेश या दावा यहां पेस्ट करें...",
            language_label: "भाषा:",
            clear_btn: "साफ़ करें",
            check_btn: "तथ्य जांचें",
            try_examples: "उदाहरण आज़माएं:",
            example_50000: "₹50,000 छात्रवृत्ति योजना",
            example_recharge: "मुफ़्त ₹199 रिचार्ज",
            example_kisan: "PM-KISAN किस्त",
            example_pension: "पुरानी पेंशन योजना",
            select_english: "English",
            select_hindi: "हिंदी (Hindi)",
            checking: "जांच हो रही है...",
            speak_claim: "बोलकर जांचें",
            upload_screenshot: "📷 स्क्रीनशॉट अपलोड करें",
            drop_hint: "या अग्रेषित तस्वीर यहाँ छोड़ें",
            clear_image: "तस्वीर हटाएँ",
            ocr_label: "तस्वीर से पढ़ा गया पाठ",
            listen_verdict: "🔊 सुनें",
            stop_listen: "⏹ रोकें",
            download_poster: "निर्णय कार्ड डाउनलोड करें (PNG)",
            toast_poster: "निर्णय कार्ड डाउनलोड हुआ।",
            toast_poster_shared: "निर्णय कार्ड साझा हो रहा है...",
            toast_voice_unsupported: "इस ब्राउज़र में वॉइस इनपुट उपलब्ध नहीं है।",
            toast_listening: "सुन रहा है...",

            // Progress tracker
            analyzing: "आपके दावे का विश्लेषण हो रहा है...",
            step1_title: "साक्ष्य प्राप्त करना",
            step1_desc: "एआई वेक्टर डेटाबेस के माध्यम से आधिकारिक स्रोतों की खोज...",
            step2_title: "दावे निकालना",
            step2_desc: "एआई प्रमुख दावों की पहचान और सामान्यीकरण कर रहा है...",
            step3_title: "निर्णय संश्लेषण",
            step3_desc: "अंतिम निर्णय के लिए साक्ष्य के विरुद्ध दावों को तैयार करना...",
            pending: "लंबित",
            active: "विश्लेषण...",
            done: "पूर्ण",

            // Result section
            confidence: "विश्वास्यता",
            explanation_title: "व्याख्या",
            claims_title: "व्यक्तिगत दावे",
            sources_title: "स्रोत और उद्धरण",
            categories_title: "श्रेणियां",
            no_claims: "कोई व्यक्तिगत दावा नहीं निकाला गया।",
            no_citations: "इस निर्णय के लिए कोई उद्धरण उपलब्ध नहीं।",
            no_relevant_citations: "आधिकारिक पीआईबी फैक्ट चेक और आरबीआई सार्वजनिक सलाह के विरुद्ध सत्यापित — कोई समर्थक सरकारी अधिसूचना मौजूद नहीं है।",
            no_categories: "कोई श्रेणी पहचानी नहीं गई।",

            // Share
            share_label: "निर्णय साझा करें:",
            share_whatsapp: "व्हाट्सएप",
            share_copy: "कॉपी",
            copy_link: "लिंक कॉपी",

            // Stats
            stats_title: "डैशबोर्ड आँकड़े",
            stat_total: "कुल जांच",
            stat_true: "सत्यापित सत्य",
            stat_false: "असत्य पाया गया",
            stat_other: "अन्य",

            // History
            history_title: "हाल की जांच",
            load_more: "और लोड करें",
            history_empty: "अभी तक कोई तथ्य-जांच नहीं। शुरू करने के लिए ऊपर एक दावा जमा करें।",

            // Footer
            footer_disclaimer: "आरएजी द्वारा संचालित • पीआईबी फैक्ट चेक • myScheme.gov.in • BAAI/bge-m3",

            // Verdict labels
            verdict_true: "सत्य",
            verdict_false: "असत्य",
            verdict_partially_true: "आंशिक सत्य",
            verdict_misleading: "भ्रामक",
            verdict_unverifiable: "सत्यापित नहीं",

            // Time labels
            just_now: "अभी",
            minutes_ago: "मिनट पहले",
            hours_ago: "घंटे पहले",
            days_ago: "दिन पहले",

            // Toast & error messages
            toast_copied: "क्लिपबोर्ड पर कॉपी हुआ!",
            toast_shared: "व्हाट्सएप खुल रहा है...",
            toast_link_copied: "लिंक कॉपी हुआ!",
            error_empty_query: "कृपया सत्यापित करने के लिए एक संदेश या दावा दर्ज करें।",
            error_api: "सर्वर से कनेक्ट नहीं हो सका। कृपया जांचें कि बैकएंड चल रहा है।",
            error_timeout: "अनुरोध का समय समाप्त। कृपया पुनः प्रयास करें।",

            // Share text template
            share_prefix: "फॉरवर्ड फैक्ट — तथ्य जांच परिणाम",
            share_verdict: "निर्णय",
            share_confidence: "विश्वास्यता",
            share_query: "दावा",
            share_source: "फॉरवर्ड फैक्ट पर सत्यापित करें",
        }
    };

    // ── State ────────────────────────────────────────────────────
    let currentLang = 'en';

    // ── Public API ───────────────────────────────────────────────

    /**
     * Set the active language and update all DOM elements.
     * @param {string} lang — 'en' or 'hi'
     */
    function setLanguage(lang) {
        if (!translations[lang]) {
            console.warn(`Language '${lang}' not supported. Defaulting to 'en'.`);
            lang = 'en';
        }
        currentLang = lang;
        document.documentElement.setAttribute('data-lang', lang);
        document.documentElement.setAttribute('lang', lang);
        updateDOM();
        // Notify listeners
        document.dispatchEvent(new CustomEvent('languagechange', { detail: { lang } }));
    }

    /**
     * Get translated string for a key.
     * @param {string} key
     * @returns {string}
     */
    function t(key) {
        return (translations[currentLang] && translations[currentLang][key]) || key;
    }

    /**
     * Get current language code.
     * @returns {string} 'en' or 'hi'
     */
    function current() {
        return currentLang;
    }

    /**
     * Get the verdict label for the current language.
     * @param {string} verdict — e.g., 'TRUE', 'FALSE', etc.
     * @returns {string}
     */
    function verdictLabel(verdict) {
        const key = 'verdict_' + verdict.toLowerCase();
        return t(key);
    }

    // ── Internal: Update all DOM elements ────────────────────────

    /**
     * Apply translated text while preserving non-text children (icons).
     * Buttons like "Check Facts" contain an <i> icon plus a text label;
     * plain textContent assignment would destroy the icon.
     */
    function applyText(el, text) {
        var kids = Array.prototype.slice.call(el.childNodes);
        var labelNode = null;
        for (var i = 0; i < kids.length; i++) {
            var n = kids[i];
            if (n.nodeType === 3 && n.textContent.trim() !== '') {
                if (labelNode === null) {
                    labelNode = n;
                } else {
                    el.removeChild(n);
                }
            }
        }
        if (labelNode !== null) {
            labelNode.textContent = ' ' + text;
        } else {
            el.appendChild(document.createTextNode(' ' + text));
        }
    }

    function updateDOM() {
        // Update elements with data-i18n (icons preserved via applyText)
        document.querySelectorAll('[data-i18n]').forEach(function (el) {
            const key = el.getAttribute('data-i18n');
            const text = t(key);
            if (text && text !== key) {
                applyText(el, text);
            }
        });

        // Update placeholders
        document.querySelectorAll('[data-i18n-placeholder]').forEach(function (el) {
            const key = el.getAttribute('data-i18n-placeholder');
            const text = t(key);
            if (text && text !== key) {
                el.setAttribute('placeholder', text);
            }
        });

        // Update language toggle button states
        document.querySelectorAll('.ff-lang-btn').forEach(function (btn) {
            const lang = btn.getAttribute('data-lang');
            btn.classList.toggle('active', lang === currentLang);
        });

        // Update the lower Language: dropdown (value + option labels)
        const langSelect = document.getElementById('languageSelect');
        if (langSelect) {
            langSelect.value = currentLang;
            const options = langSelect.querySelectorAll('option');
            if (options[0]) options[0].textContent = t('select_english');
            if (options[1]) options[1].textContent = t('select_hindi');
        }
    }

    // ── Initialize from saved preference or browser language ─────

    function init() {
        // Check localStorage
        const saved = localStorage.getItem('ff_lang');
        if (saved && translations[saved]) {
            currentLang = saved;
        } else if (navigator.language && navigator.language.startsWith('hi')) {
            currentLang = 'hi';
        }
        setLanguage(currentLang);
    }

    // Auto-initialize on DOM ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    return {
        setLanguage: setLanguage,
        t: t,
        current: current,
        verdictLabel: verdictLabel,
        init: init
    };
})();

// Expose for console debugging and integration tests.
window.I18n = I18n;

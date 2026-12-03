/**
 * app.js — Forward Fact — The Narrative
 * =====================================
 *
 * Main application logic for the Forward Fact frontend.
 *
 * Features:
 *   - Fact-check submission with 3-step RAG progress tracker
 *   - Verdict display with color-coded badges and confidence meter
 *   - Individual claims, citations, and categories rendering
 *   - WhatsApp share and copy-to-clipboard
 *   - Dashboard statistics and paginated history
 *   - Language toggle integration (EN/HI)
 *   - Example chips for quick testing
 *   - Toast notifications
 */

const App = (function () {
    'use strict';

    // ── DOM Element References ───────────────────────────────────
    const elements = {};

    // ── Example query presets ────────────────────────────────────
    const EXAMPLES = {
        '50000-student': '₹50,000 being given to every college student under PM Scholarship Scheme',
        'free-recharge': 'Government is giving free ₹199 mobile recharge to all citizens under Digital India Free Recharge Scheme',
        'pm-kisan': 'PM-KISAN 17th installment of ₹2,000 per farmer has been released',
        'old-pension': 'Old Pension Scheme has been reinstated for all central government employees from April 2024',
    };

    // ── Verdict CSS class mapping ────────────────────────────────
    function verdictCssClass(verdict) {
        const map = {
            'TRUE': 'true',
            'FALSE': 'false',
            'PARTIALLY_TRUE': 'partially_true',
            'MISLEADING': 'misleading',
            'UNVERIFIABLE': 'unknown',
        };
        return map[verdict] || 'unknown';
    }

    // ── State ─────────────────────────────────────────────────────
    let isChecking = false;      // true while an API call is in-flight
    let isSubmitting = false;    // hard lock: true from button-down until finally block
    let historyPage = 0;
    const HISTORY_PAGE_SIZE = 10;
    let currentResult = null;
    let selectedImageFile = null;
    let speechRecognition = null;
    let isListening = false;
    let isSpeaking = false;

    // ── Step timers for progress tracker ─────────────────────────
    let stepTimers = [];

    // ═══════════════════════════════════════════════════════════════
    // DOM Initialization
    // ═══════════════════════════════════════════════════════════════

    function cacheElements() {
        elements.queryInput = document.getElementById('queryInput');
        elements.languageSelect = document.getElementById('languageSelect');
        elements.checkBtn = document.getElementById('checkBtn');
        elements.clearBtn = document.getElementById('clearBtn');

        elements.progressSection = document.getElementById('progressSection');
        elements.step1 = document.getElementById('step1');
        elements.step2 = document.getElementById('step2');
        elements.step3 = document.getElementById('step3');
        elements.connector1 = document.getElementById('connector1');
        elements.connector2 = document.getElementById('connector2');

        elements.errorSection = document.getElementById('errorSection');
        elements.errorText = document.getElementById('errorText');

        elements.resultSection = document.getElementById('resultSection');
        elements.verdictBadge = document.getElementById('verdictBadge');
        elements.verdictText = document.getElementById('verdictText');
        elements.verdictCard = document.querySelector('.ff-verdict-card');
        elements.verdictSummary = document.getElementById('verdictSummary');
        elements.confidenceFill = document.getElementById('confidenceFill');
        elements.confidenceValue = document.getElementById('confidenceValue');
        elements.explanationText = document.getElementById('explanationText');
        elements.claimsSection = document.getElementById('claimsSection');
        elements.claimsList = document.getElementById('claimsList');
        elements.citationsSection = document.getElementById('citationsSection');
        elements.citationsList = document.getElementById('citationsList');
        elements.categoriesSection = document.getElementById('categoriesSection');
        elements.categoriesList = document.getElementById('categoriesList');

        elements.whatsappShareBtn = document.getElementById('whatsappShareBtn');
        elements.downloadPosterBtn = document.getElementById('downloadPosterBtn');
        elements.copyShareBtn = document.getElementById('copyShareBtn');
        elements.copyLinkBtn = document.getElementById('copyLinkBtn');
        elements.voiceInputBtn = document.getElementById('voiceInputBtn');
        elements.listenVerdictBtn = document.getElementById('listenVerdictBtn');
        elements.verdictPosterCanvas = document.getElementById('verdictPosterCanvas');
        elements.imageDropZone = document.getElementById('imageDropZone');
        elements.imageInput = document.getElementById('imageInput');
        elements.uploadImageBtn = document.getElementById('uploadImageBtn');
        elements.imagePreviewWrap = document.getElementById('imagePreviewWrap');
        elements.imagePreview = document.getElementById('imagePreview');
        elements.clearImageBtn = document.getElementById('clearImageBtn');
        elements.ocrTextBadge = document.getElementById('ocrTextBadge');
        elements.ocrExtractedText = document.getElementById('ocrExtractedText');

        elements.statTotal = document.getElementById('statTotal');
        elements.statTrue = document.getElementById('statTrue');
        elements.statFalse = document.getElementById('statFalse');
        elements.statOther = document.getElementById('statOther');

        elements.historyList = document.getElementById('historyList');
        elements.loadMoreBtn = document.getElementById('loadMoreBtn');

        elements.toast = document.getElementById('toast');
        elements.toastText = document.getElementById('toastText');

        elements.langBtns = document.querySelectorAll('.ff-lang-btn');
        elements.exampleChips = document.querySelectorAll('.ff-example-chip');
    }

    // ═══════════════════════════════════════════════════════════════
    // Event Bindings
    // ═══════════════════════════════════════════════════════════════

    function bindEvents() {
        // Check Facts button
        elements.checkBtn.addEventListener('click', handleCheck);
        elements.queryInput.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                handleCheck();
            }
        });

        // Clear button
        elements.clearBtn.addEventListener('click', handleClear);

        // Language toggle
        elements.langBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const lang = btn.getAttribute('data-lang');
                I18n.setLanguage(lang);
                localStorage.setItem('ff_lang', lang);
            });
        });

        // Sync language select with I18n
        document.addEventListener('languagechange', function (e) {
            elements.languageSelect.value = e.detail.lang;
        });

        // Language select change
        elements.languageSelect.addEventListener('change', function () {
            I18n.setLanguage(this.value);
            localStorage.setItem('ff_lang', this.value);
        });

        // Example chips
        elements.exampleChips.forEach(function (chip) {
            chip.addEventListener('click', function () {
                const exampleKey = chip.getAttribute('data-example');
                const text = EXAMPLES[exampleKey];
                if (text) {
                    elements.queryInput.value = text;
                    elements.queryInput.focus();
                }
            });
        });

        // Share buttons
        elements.whatsappShareBtn.addEventListener('click', handleWhatsAppShare);
        if (elements.downloadPosterBtn) {
            elements.downloadPosterBtn.addEventListener('click', handleDownloadPoster);
        }
        elements.copyShareBtn.addEventListener('click', handleCopyShare);
        elements.copyLinkBtn.addEventListener('click', handleCopyLink);

        if (elements.uploadImageBtn && elements.imageInput) {
            elements.uploadImageBtn.addEventListener('click', function () {
                elements.imageInput.click();
            });
            elements.imageInput.addEventListener('change', function () {
                var file = elements.imageInput.files && elements.imageInput.files[0];
                if (file) setSelectedImage(file);
            });
        }
        if (elements.imageDropZone) {
            ['dragenter', 'dragover'].forEach(function (name) {
                elements.imageDropZone.addEventListener(name, function (e) {
                    e.preventDefault();
                    elements.imageDropZone.classList.add('is-dragover');
                });
            });
            ['dragleave', 'drop'].forEach(function (name) {
                elements.imageDropZone.addEventListener(name, function (e) {
                    e.preventDefault();
                    elements.imageDropZone.classList.remove('is-dragover');
                });
            });
            elements.imageDropZone.addEventListener('drop', function (e) {
                var file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
                if (file && file.type && file.type.indexOf('image/') === 0) {
                    setSelectedImage(file);
                }
            });
        }
        if (elements.clearImageBtn) {
            elements.clearImageBtn.addEventListener('click', clearSelectedImage);
        }

        if (elements.voiceInputBtn) {
            elements.voiceInputBtn.addEventListener('click', toggleVoiceInput);
        }
        if (elements.listenVerdictBtn) {
            elements.listenVerdictBtn.addEventListener('click', toggleListenVerdict);
        }
        document.addEventListener('languagechange', function () {
            if (speechRecognition) {
                speechRecognition.lang = recognitionLang();
            }
            if (isSpeaking) {
                stopSpeaking();
            }
        });

        // Load More history
        elements.loadMoreBtn.addEventListener('click', loadMoreHistory);
    }

    // ═══════════════════════════════════════════════════════════════
    // Fact Check Handler
    // ═══════════════════════════════════════════════════════════════

    async function handleCheck() {
        // isSubmitting is a hard lock set synchronously on the first click.
        // isChecking is the async guard that was already here — both are
        // needed: isSubmitting blocks re-entry before the first await,
        // isChecking blocks re-entry if the button is somehow re-enabled
        // while a request is still in flight.
        if (isSubmitting || isChecking) return;

        const query = elements.queryInput.value.trim();
        if (!query && !selectedImageFile) {
            showError(I18n.t('error_empty_query'));
            return;
        }

        const language = elements.languageSelect.value;

        // Set both locks synchronously before the first await so a rapid
        // double-click cannot sneak a second request through.
        isSubmitting = true;
        isChecking = true;

        // Disable button immediately (synchronous, before any await)
        elements.checkBtn.disabled = true;
        const originalBtnHtml = elements.checkBtn.innerHTML;
        elements.checkBtn.innerHTML =
            '<span class="ff-step-spinner"></span> ' + I18n.t('checking');

        // Reset UI state
        hideError();
        elements.resultSection.hidden = true;

        // Show progress tracker
        showProgressTracker();
        startStepProgression();

        try {
            const response = selectedImageFile
                ? await ApiClient.factCheckImage(selectedImageFile, language)
                : await ApiClient.factCheck(query, language);
            currentResult = response;

            completeAllSteps();
            await sleep(400);

            elements.progressSection.hidden = true;
            renderResults(response);

            loadStats();
            loadHistory(true);

        } catch (error) {
            console.error('Fact-check failed:', error);
            let msg = I18n.t('error_api');
            if (error.message === 'TIMEOUT') {
                msg = I18n.t('error_timeout');
            } else if (error.message) {
                msg = error.message;
            }
            showError(msg);
            elements.progressSection.hidden = true;
        } finally {
            // Always release both locks and restore button
            isChecking = false;
            isSubmitting = false;
            elements.checkBtn.disabled = false;
            elements.checkBtn.innerHTML = originalBtnHtml;
            clearStepTimers();
        }
    }

    // ═══════════════════════════════════════════════════════════════
    // 3-Step Progress Tracker
    // ═══════════════════════════════════════════════════════════════

    function showProgressTracker() {
        // Reset all steps to pending
        setStepState(elements.step1, 'pending');
        setStepState(elements.step2, 'pending');
        setStepState(elements.step3, 'pending');
        elements.connector1.classList.remove('active', 'done');
        elements.connector2.classList.remove('active', 'done');
        elements.progressSection.hidden = false;
    }

    function startStepProgression() {
        clearStepTimers();

        // Step 1: Active immediately
        stepTimers.push(setTimeout(function () {
            setStepState(elements.step1, 'active');
            updateStepStatus(elements.step1, 'active');
        }, 100));

        // Step 1 done, Step 2 active after 2s
        stepTimers.push(setTimeout(function () {
            setStepState(elements.step1, 'done');
            updateStepStatus(elements.step1, 'done');
            elements.connector1.classList.add('active');
            setStepState(elements.step2, 'active');
            updateStepStatus(elements.step2, 'active');
        }, 2000));

        // Step 2 done, Step 3 active after 5s
        stepTimers.push(setTimeout(function () {
            setStepState(elements.step2, 'done');
            updateStepStatus(elements.step2, 'done');
            elements.connector1.classList.remove('active');
            elements.connector1.classList.add('done');
            elements.connector2.classList.add('active');
            setStepState(elements.step3, 'active');
            updateStepStatus(elements.step3, 'active');
        }, 5000));
    }

    function completeAllSteps() {
        setStepState(elements.step1, 'done');
        setStepState(elements.step2, 'done');
        setStepState(elements.step3, 'done');
        updateStepStatus(elements.step1, 'done');
        updateStepStatus(elements.step2, 'done');
        updateStepStatus(elements.step3, 'done');
        elements.connector1.classList.remove('active');
        elements.connector1.classList.add('done');
        elements.connector2.classList.remove('active');
        elements.connector2.classList.add('done');
    }

    function setStepState(stepEl, state) {
        stepEl.classList.remove('pending', 'active', 'done');
        stepEl.classList.add(state);
    }

    function updateStepStatus(stepEl, state) {
        const statusEl = stepEl.querySelector('.ff-step-spinner');
        if (!statusEl) return;
        if (state === 'done') {
            statusEl.textContent = I18n.t('done');
        } else if (state === 'active') {
            statusEl.textContent = I18n.t('active');
        } else {
            statusEl.textContent = I18n.t('pending');
        }
    }

    function clearStepTimers() {
        stepTimers.forEach(clearTimeout);
        stepTimers = [];
    }

    // ═══════════════════════════════════════════════════════════════
    // Result Rendering
    // ═══════════════════════════════════════════════════════════════

    function renderResults(response) {
        // Verdict badge
        const cssClass = verdictCssClass(response.verdict);
        const verdictLabel = response.verdictLabel || I18n.verdictLabel(response.verdict);

        // Update verdict badge class
        elements.verdictBadge.className = 'ff-verdict-badge ff-verdict-' + cssClass;
        const verdictIcon = getVerdictIcon(response.verdict);
        elements.verdictText.textContent = verdictLabel;
        elements.verdictBadge.innerHTML = '<i class="bi ' + verdictIcon + '"></i><span id="verdictText">' + verdictLabel + '</span>';

        // Update verdict card border
        elements.verdictCard.className = 'ff-card ff-verdict-card mb-3 verdict-' + cssClass;

        const extracted = response.extractedText || response.extracted_text || '';
        if (elements.ocrTextBadge && elements.ocrExtractedText) {
            if (extracted) {
                elements.ocrExtractedText.textContent = extracted;
                elements.ocrTextBadge.hidden = false;
            } else {
                elements.ocrTextBadge.hidden = true;
                elements.ocrExtractedText.textContent = '';
            }
        }

        // Summary
        elements.verdictSummary.textContent = response.summary || '';

        // Confidence
        const confidencePercent = Math.round((response.confidence || 0) * 100);
        elements.confidenceFill.style.width = '0%';
        setTimeout(function () {
            elements.confidenceFill.style.width = confidencePercent + '%';
        }, 100);
        elements.confidenceValue.textContent = confidencePercent + '%';

        // Explanation
        elements.explanationText.textContent = response.explanation || '';

        // Claims
        if (response.claims && response.claims.length > 0) {
            elements.claimsSection.hidden = false;
            elements.claimsList.innerHTML = '';
            response.claims.forEach(function (claim) {
                elements.claimsList.appendChild(createClaimElement(claim));
            });
        } else {
            elements.claimsSection.hidden = true;
        }

        // Citations
        if (response.citations && response.citations.length > 0) {
            elements.citationsSection.hidden = false;
            elements.citationsList.innerHTML = '';
            response.citations.forEach(function (citation) {
                elements.citationsList.appendChild(createCitationElement(citation));
            });
        } else {
            elements.citationsSection.hidden = true;
        }

        // Categories
        if (response.categories && response.categories.length > 0) {
            elements.categoriesSection.hidden = false;
            elements.categoriesList.innerHTML = '';
            response.categories.forEach(function (category) {
                const tag = document.createElement('span');
                tag.className = 'ff-category-tag';
                tag.textContent = category;
                elements.categoriesList.appendChild(tag);
            });
        } else {
            elements.categoriesSection.hidden = true;
        }

        stopSpeaking();

        // Show results section
        elements.resultSection.hidden = false;

        // Scroll to results
        elements.resultSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    function getVerdictIcon(verdict) {
        const map = {
            'TRUE': 'bi-check-circle-fill',
            'FALSE': 'bi-x-circle-fill',
            'PARTIALLY_TRUE': 'bi-exclamation-circle-fill',
            'MISLEADING': 'bi-exclamation-triangle-fill',
            'UNVERIFIABLE': 'bi-question-circle-fill',
        };
        return map[verdict] || 'bi-question-circle-fill';
    }

    function createClaimElement(claim) {
        const item = document.createElement('div');
        item.className = 'ff-claim-item';

        const cssClass = verdictCssClass(claim.verdict);
        const verdictLabel = I18n.verdictLabel(claim.verdict);

        item.innerHTML =
            '<div class="ff-claim-header">' +
            '  <div class="ff-claim-text">' + escapeHtml(claim.claim || '') + '</div>' +
            '  <span class="ff-claim-verdict ff-verdict-' + cssClass + '">' + verdictLabel + '</span>' +
            '</div>' +
            '<div class="ff-claim-explanation">' + escapeHtml(claim.explanation || '') + '</div>';

        return item;
    }

    function createCitationElement(citation) {
        const item = document.createElement('div');
        item.className = 'ff-citation-item';

        let html = '<div class="ff-citation-source">' + escapeHtml(citation.source || '') + '</div>';
        html += '<div class="ff-citation-title">' + escapeHtml(citation.title || '') + '</div>';

        if (citation.url) {
            html += '<a href="' + escapeHtml(citation.url) + '" target="_blank" rel="noopener noreferrer" class="ff-citation-url">' +
                    escapeHtml(citation.url) + '</a>';
        }

        if (citation.publishedDate) {
            html += '<div class="ff-history-meta"><i class="bi bi-calendar3"></i> ' + escapeHtml(citation.publishedDate) + '</div>';
        }

        if (citation.snippet) {
            html += '<div class="ff-citation-snippet">' + escapeHtml(citation.snippet) + '</div>';
        }

        item.innerHTML = html;
        return item;
    }

    // ═══════════════════════════════════════════════════════════════
    // Share Functionality
    // ═══════════════════════════════════════════════════════════════

    function buildShareText(result) {
        if (!result) return '';

        const verdictLabel = result.verdictLabel || I18n.verdictLabel(result.verdict);
        const confidencePercent = Math.round((result.confidence || 0) * 100);

        let text = '✅ *' + I18n.t('share_prefix') + '*\n\n';
        text += '*' + I18n.t('share_query') + ':* ' + result.query + '\n';
        text += '*' + I18n.t('share_verdict') + ':* ' + verdictLabel + '\n';
        text += '*' + I18n.t('share_confidence') + ':* ' + confidencePercent + '%\n';

        if (result.summary) {
            text += '\n' + result.summary + '\n';
        }

        if (result.citations && result.citations.length > 0) {
            text += '\n*' + I18n.t('sources_title') + ':*\n';
            result.citations.forEach(function (cit, i) {
                text += (i + 1) + '. ' + cit.source + ': ' + (cit.title || '') + '\n';
                if (cit.url) text += '   ' + cit.url + '\n';
            });
        }

        text += '\n' + I18n.t('share_source') + ' — Stop the Rumor. Know the Truth.';
        return text;
    }

    function recognitionLang() {
        return I18n.current() === 'hi' ? 'hi-IN' : 'en-IN';
    }

    function toggleVoiceInput() {
        const SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SpeechRecognitionCtor) {
            showToast(I18n.t('toast_voice_unsupported'));
            return;
        }
        if (isListening && speechRecognition) {
            speechRecognition.stop();
            return;
        }
        speechRecognition = new SpeechRecognitionCtor();
        speechRecognition.lang = recognitionLang();
        speechRecognition.interimResults = true;
        speechRecognition.continuous = false;
        speechRecognition.onstart = function () {
            isListening = true;
            elements.voiceInputBtn.classList.add('is-listening');
            elements.voiceInputBtn.setAttribute('aria-pressed', 'true');
            showToast(I18n.t('toast_listening'));
        };
        speechRecognition.onresult = function (event) {
            let transcript = '';
            for (let i = 0; i < event.results.length; i++) {
                transcript += event.results[i][0].transcript;
            }
            elements.queryInput.value = transcript.trim();
        };
        speechRecognition.onerror = function () {
            isListening = false;
            elements.voiceInputBtn.classList.remove('is-listening');
            elements.voiceInputBtn.setAttribute('aria-pressed', 'false');
        };
        speechRecognition.onend = function () {
            isListening = false;
            elements.voiceInputBtn.classList.remove('is-listening');
            elements.voiceInputBtn.setAttribute('aria-pressed', 'false');
        };
        speechRecognition.start();
    }

    function listenLabel(playing) {
        const span = elements.listenVerdictBtn
            ? elements.listenVerdictBtn.querySelector('[data-i18n="listen_verdict"]')
            : null;
        const text = playing ? I18n.t('stop_listen') : I18n.t('listen_verdict');
        if (span) {
            span.textContent = text;
        } else if (elements.listenVerdictBtn) {
            elements.listenVerdictBtn.textContent = text;
        }
    }

    function stopSpeaking() {
        if (window.speechSynthesis) {
            window.speechSynthesis.cancel();
        }
        isSpeaking = false;
        if (elements.listenVerdictBtn) {
            elements.listenVerdictBtn.classList.remove('is-playing');
        }
        listenLabel(false);
    }

    function pickVoice(langCode) {
        if (!window.speechSynthesis) return null;
        const voices = window.speechSynthesis.getVoices() || [];
        const exact = voices.find(function (v) { return v.lang === langCode; });
        if (exact) return exact;
        const prefix = langCode.slice(0, 2).toLowerCase();
        return voices.find(function (v) {
            return (v.lang || '').toLowerCase().startsWith(prefix);
        }) || null;
    }

    function toggleListenVerdict() {
        if (!currentResult || !window.speechSynthesis) return;
        if (isSpeaking) {
            stopSpeaking();
            return;
        }
        const langCode = recognitionLang();
        const verdictLabel = currentResult.verdictLabel || I18n.verdictLabel(currentResult.verdict);
        const parts = [
            I18n.t('share_verdict') + ': ' + verdictLabel,
            currentResult.summary || '',
            currentResult.explanation || ''
        ].filter(Boolean);
        const utterance = new SpeechSynthesisUtterance(parts.join('. '));
        utterance.lang = langCode;
        const voice = pickVoice(langCode);
        if (voice) utterance.voice = voice;
        utterance.onend = function () { stopSpeaking(); };
        utterance.onerror = function () { stopSpeaking(); };
        isSpeaking = true;
        elements.listenVerdictBtn.classList.add('is-playing');
        listenLabel(true);
        window.speechSynthesis.speak(utterance);
    }

    function wrapCanvasText(ctx, text, maxWidth) {
        const words = String(text || '').split(/\s+/).filter(Boolean);
        const lines = [];
        let line = '';
        words.forEach(function (word) {
            const test = line ? line + ' ' + word : word;
            if (ctx.measureText(test).width > maxWidth && line) {
                lines.push(line);
                line = word;
            } else {
                line = test;
            }
        });
        if (line) lines.push(line);
        return lines;
    }

    function posterStamp(verdict) {
        const map = {
            TRUE: { label: 'VERIFIED TRUE', color: '#15803D', bg: '#DCFCE7' },
            FALSE: { label: 'DEBUNKED FALSE', color: '#B91C1C', bg: '#FEE2E2' },
            PARTIALLY_TRUE: { label: 'PARTIALLY TRUE', color: '#CA8A04', bg: '#FEF3C7' },
            MISLEADING: { label: 'MISLEADING', color: '#C2410C', bg: '#FFEDD5' },
            UNVERIFIABLE: { label: 'UNVERIFIABLE', color: '#4B5563', bg: '#E5E7EB' }
        };
        return map[verdict] || map.UNVERIFIABLE;
    }

    function govCitation(result) {
        const cites = (result && result.citations) || [];
        const gov = cites.find(function (c) {
            return (c.url || '').toLowerCase().indexOf('.gov.in') !== -1;
        });
        const pick = gov || cites[0] || {};
        const url = pick.url || '';
        const source = pick.source || '';
        return source && url ? source + ' — ' + url : (url || source || 'Official Government of India sources');
    }

    function drawVerdictPoster(result) {
        const canvas = elements.verdictPosterCanvas;
        const ctx = canvas.getContext('2d');
        const W = canvas.width;
        const H = canvas.height;
        const stamp = posterStamp(result.verdict);
        const confidence = Math.round((result.confidence || 0) * 100);
        const fontStack = '"Noto Sans Devanagari", "Segoe UI", "Nirmala UI", Arial, sans-serif';

        ctx.fillStyle = '#0F172A';
        ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = '#F8FAFC';
        ctx.fillRect(36, 36, W - 72, H - 72);

        ctx.fillStyle = '#1A2332';
        ctx.fillRect(36, 36, W - 72, 150);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = '700 42px ' + fontStack;
        ctx.fillText('FORWARD FACT', 72, 110);
        ctx.font = '600 22px ' + fontStack;
        ctx.fillStyle = '#93C5FD';
        ctx.fillText('OFFICIAL SCHEME VERIFICATION', 72, 150);

        ctx.fillStyle = stamp.bg;
        ctx.fillRect(72, 220, W - 144, 150);
        ctx.strokeStyle = stamp.color;
        ctx.lineWidth = 6;
        ctx.strokeRect(72, 220, W - 144, 150);
        ctx.fillStyle = stamp.color;
        ctx.font = '800 52px ' + fontStack;
        ctx.fillText(stamp.label, 96, 290);
        ctx.font = '700 32px ' + fontStack;
        ctx.fillText(confidence + '% CONFIDENCE', 96, 340);

        ctx.fillStyle = '#111827';
        ctx.font = '600 22px ' + fontStack;
        ctx.fillText('CLAIM', 72, 430);
        ctx.font = '500 28px ' + fontStack;
        const claimLines = wrapCanvasText(ctx, result.query || '', W - 160).slice(0, 5);
        let y = 475;
        claimLines.forEach(function (line) {
            ctx.fillText(line, 72, y);
            y += 40;
        });

        ctx.font = '600 22px ' + fontStack;
        ctx.fillText('SUMMARY', 72, y + 30);
        ctx.font = '500 26px ' + fontStack;
        ctx.fillStyle = '#1F2937';
        const summaryLines = wrapCanvasText(ctx, result.summary || '', W - 160).slice(0, 5);
        y += 75;
        summaryLines.forEach(function (line) {
            ctx.fillText(line, 72, y);
            y += 38;
        });

        ctx.fillStyle = '#1A2332';
        ctx.fillRect(36, H - 170, W - 72, 134);
        ctx.fillStyle = '#E5E7EB';
        ctx.font = '500 20px ' + fontStack;
        const sourceLines = wrapCanvasText(ctx, govCitation(result), W - 160).slice(0, 2);
        let fy = H - 120;
        sourceLines.forEach(function (line) {
            ctx.fillText(line, 72, fy);
            fy += 28;
        });
        const ts = result.timestamp ? new Date(result.timestamp).toLocaleString() : new Date().toLocaleString();
        ctx.fillStyle = '#93C5FD';
        ctx.font = '500 18px ' + fontStack;
        ctx.fillText(ts + '  •  Stop the Rumor. Know the Truth.', 72, H - 58);
        return canvas;
    }

    function canvasToPngFile(canvas) {
        return new Promise(function (resolve) {
            canvas.toBlob(function (blob) {
                resolve(new File([blob], 'forward-fact-verdict.png', { type: 'image/png' }));
            }, 'image/png');
        });
    }

    async function handleDownloadPoster() {
        if (!currentResult) return;
        const canvas = drawVerdictPoster(currentResult);
        const file = await canvasToPngFile(canvas);
        const shareData = { files: [file], title: 'Forward Fact Verdict', text: 'Official scheme verification' };
        if (navigator.canShare && navigator.canShare(shareData)) {
            try {
                await navigator.share(shareData);
                showToast(I18n.t('toast_poster_shared'));
                return;
            } catch (err) {
                if (err && err.name === 'AbortError') return;
            }
        }
        const url = URL.createObjectURL(file);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'forward-fact-verdict.png';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        showToast(I18n.t('toast_poster'));
    }

    function handleWhatsAppShare() {
        if (!currentResult) return;
        const text = buildShareText(currentResult);
        const encoded = encodeURIComponent(text);
        const url = 'https://wa.me/?text=' + encoded;
        window.open(url, '_blank');
        showToast(I18n.t('toast_shared'));
    }

    function handleCopyShare() {
        if (!currentResult) return;
        const text = buildShareText(currentResult);
        copyToClipboard(text);
        showToast(I18n.t('toast_copied'));
    }

    function handleCopyLink() {
        const url = window.location.origin + window.location.pathname;
        if (currentResult && currentResult.query) {
            const params = new URLSearchParams({ q: currentResult.query });
            const linkUrl = url + '?' + params.toString();
            copyToClipboard(linkUrl);
        } else {
            copyToClipboard(url);
        }
        showToast(I18n.t('toast_link_copied'));
    }

    function copyToClipboard(text) {
        if (navigator.clipboard) {
            navigator.clipboard.writeText(text).catch(function () {
                fallbackCopy(text);
            });
        } else {
            fallbackCopy(text);
        }
    }

    function fallbackCopy(text) {
        const textarea = document.createElement('textarea');
        textarea.value = text;
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        try {
            document.execCommand('copy');
        } catch (e) {
            console.error('Copy failed:', e);
        }
        document.body.removeChild(textarea);
    }

    // ═══════════════════════════════════════════════════════════════
    // Stats
    // ═══════════════════════════════════════════════════════════════

    async function loadStats() {
        try {
            const stats = await ApiClient.getStats();

            const total = stats.totalChecks || 0;
            const verdictDist = stats.verdictDistribution || {};
            const trueCount = verdictDist.TRUE || 0;
            const falseCount = verdictDist.FALSE || 0;
            const other = total - trueCount - falseCount;

            elements.statTotal.textContent = total;
            elements.statTrue.textContent = trueCount;
            elements.statFalse.textContent = falseCount;
            elements.statOther.textContent = other;
        } catch (error) {
            console.error('Failed to load stats:', error);
        }
    }

    // ═══════════════════════════════════════════════════════════════
    // History
    // ═══════════════════════════════════════════════════════════════

    async function loadHistory(reset) {
        if (reset) {
            historyPage = 0;
        }
        try {
            const data = await ApiClient.getHistory(historyPage, HISTORY_PAGE_SIZE);
            renderHistory(data, reset);

            // Show/hide Load More button
            if (data.hasNext) {
                elements.loadMoreBtn.style.display = '';
            } else {
                elements.loadMoreBtn.style.display = 'none';
            }
        } catch (error) {
            console.error('Failed to load history:', error);
        }
    }

    function loadMoreHistory() {
        historyPage++;
        loadHistory(false);
    }

    function renderHistory(data, reset) {
        if (reset) {
            elements.historyList.innerHTML = '';
        }

        const items = data.items || [];
        if (items.length === 0 && reset) {
            elements.historyList.innerHTML =
                '<div class="ff-history-empty">' + I18n.t('history_empty') + '</div>';
            return;
        }

        items.forEach(function (item) {
            elements.historyList.appendChild(createHistoryItem(item));
        });
    }

    function createHistoryItem(item) {
        const div = document.createElement('div');
        div.className = 'ff-history-item';

        const cssClass = verdictCssClass(item.verdict);
        const verdictLabel = item.verdictLabel || I18n.verdictLabel(item.verdict);
        const timeLabel = formatRelativeTime(item.timestamp || item.createdAt);

        div.innerHTML =
            '<div class="ff-history-verdict ' + cssClass + '"></div>' +
            '<div class="ff-history-content">' +
            '  <div class="ff-history-query">' + escapeHtml(item.query || '') + '</div>' +
            '  <div class="ff-history-meta">' +
            '    <span class="ff-history-badge ff-verdict-' + cssClass + '">' + verdictLabel + '</span>' +
            '    <span>' + timeLabel + '</span>' +
            '  </div>' +
            '</div>';

        // Click to re-check this query
        div.addEventListener('click', function () {
            elements.queryInput.value = item.query || '';
            if (item.language) {
                elements.languageSelect.value = item.language;
            }
            elements.queryInput.scrollIntoView({ behavior: 'smooth', block: 'center' });
            elements.queryInput.focus();
        });

        return div;
    }

    // ═══════════════════════════════════════════════════════════════
    // Utilities
    // ═══════════════════════════════════════════════════════════════

    function setSelectedImage(file) {
        selectedImageFile = file;
        if (elements.imagePreview) {
            elements.imagePreview.src = URL.createObjectURL(file);
        }
        if (elements.imagePreviewWrap) elements.imagePreviewWrap.hidden = false;
    }

    function clearSelectedImage() {
        selectedImageFile = null;
        if (elements.imageInput) elements.imageInput.value = '';
        if (elements.imagePreview) elements.imagePreview.removeAttribute('src');
        if (elements.imagePreviewWrap) elements.imagePreviewWrap.hidden = true;
    }

    function handleClear() {
        elements.queryInput.value = '';
        elements.queryInput.focus();
        clearSelectedImage();
        elements.resultSection.hidden = true;
        elements.progressSection.hidden = true;
        hideError();
        currentResult = null;
        stopSpeaking();
        if (isListening && speechRecognition) {
            speechRecognition.stop();
        }
    }

    function showError(message) {
        hideError();
        elements.errorText.textContent = message;
        elements.errorSection.hidden = false;
        elements.errorSection.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }

    function hideError() {
        elements.errorSection.hidden = true;
    }

    function showToast(message) {
        elements.toastText.textContent = message;
        elements.toast.hidden = false;
        setTimeout(function () {
            elements.toast.hidden = true;
        }, 2500);
    }

    function formatRelativeTime(timestamp) {
        if (!timestamp) return '';
        const date = new Date(timestamp);
        if (isNaN(date.getTime())) return '';
        const now = new Date();
        const diffMs = now - date;
        const diffMin = Math.floor(diffMs / 60000);
        const diffHr = Math.floor(diffMin / 60);
        const diffDay = Math.floor(diffHr / 24);

        if (diffMin < 1) return I18n.t('just_now');
        if (diffMin < 60) return diffMin + ' ' + I18n.t('minutes_ago');
        if (diffHr < 24) return diffHr + ' ' + I18n.t('hours_ago');
        return diffDay + ' ' + I18n.t('days_ago');
    }

    function escapeHtml(text) {
        if (!text) return '';
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    function sleep(ms) {
        return new Promise(function (resolve) { setTimeout(resolve, ms); });
    }

    // ═══════════════════════════════════════════════════════════════
    // Check URL params for pre-filled query
    // ═══════════════════════════════════════════════════════════════

    function checkUrlQuery() {
        const params = new URLSearchParams(window.location.search);
        const q = params.get('q');
        if (q) {
            elements.queryInput.value = q;
        }
        const lang = params.get('lang');
        if (lang && (lang === 'en' || lang === 'hi')) {
            I18n.setLanguage(lang);
            elements.languageSelect.value = lang;
        }
    }

    // ═══════════════════════════════════════════════════════════════
    // Init
    // ═══════════════════════════════════════════════════════════════

    // Guard so init() is idempotent — calling it more than once (e.g. from
    // external code or a hot-reload) must not register duplicate listeners.
    let _initialized = false;

    function init() {
        if (_initialized) return;
        _initialized = true;
        cacheElements();
        bindEvents();
        checkUrlQuery();
        loadStats();
        loadHistory(true);
    }

    // Auto-init on DOM ready — runs exactly once inside the IIFE.
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    return { init: init };
})();

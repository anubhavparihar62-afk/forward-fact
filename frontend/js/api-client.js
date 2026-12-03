/**
 * api-client.js — Forward Fact — The Narrative
 * ============================================
 *
 * Fetch client for the Spring Boot backend API.
 *
 * Endpoints:
 *   POST /api/v1/fact-check   — Submit a claim for fact-checking
 *   GET  /api/v1/history      — Paginated history of past checks
 *   GET  /api/v1/stats         — Aggregate dashboard statistics
 *   GET  /api/v1/health        — Backend health check
 *
 * Base URL resolution logic (evaluated in order):
 *   1. window.FORWARD_FACT_API_BASE (explicit override)
 *   2. localStorage key 'ff_api_base'
 *   3. file:// protocol → http://localhost:8080
 *   4. localhost:3000 or 127.0.0.1:3000 (local dev) → http://localhost:8080
 *   5. Any other origin (Docker nginx proxy on port 80) → '' (relative URLs)
 */

const ApiClient = (function () {
    'use strict';

    // ── Base URL resolution ──────────────────────────────────────
    function resolveBaseUrl() {
        // 1. Explicit override via global variable
        if (window.FORWARD_FACT_API_BASE) {
            return window.FORWARD_FACT_API_BASE.replace(/\/+$/, '');
        }
        // 2. Override via localStorage
        var stored = localStorage.getItem('ff_api_base');
        if (stored) {
            return stored.replace(/\/+$/, '');
        }
        // 3. file:// protocol (HTML opened directly in browser)
        if (window.location.protocol === 'file:') {
            return 'http://localhost:8080';
        }
        // 4. Local development: frontend on localhost:3000 / 127.0.0.1:3000
        //    (python -m http.server 3000, or Docker nginx mapped to 3000)
        var hostname = window.location.hostname;
        var port = window.location.port;
        if ((hostname === 'localhost' || hostname === '127.0.0.1') && port === '3000') {
            return 'http://localhost:8080';
        }
        // 5. Docker nginx reverse proxy (port 80, or any other port) —
        //    use empty string so /api/v1/... is resolved against the same origin
        //    and proxied by nginx to the backend container.
        return '';
    }

    var BASE_URL = resolveBaseUrl();
    var API_PREFIX = '/api/v1';

    // ── Default request options ──────────────────────────────────
    var defaultHeaders = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    };

    // ── Generic fetch wrapper ────────────────────────────────────

    async function request(method, path, body, timeoutMs) {
        // BASE_URL is either '' (Docker/nginx) or 'http://localhost:8080' (local dev).
        // path already starts with '/' (e.g. '/fact-check'), and API_PREFIX is '/api/v1'.
        // Result: 'http://localhost:8080' + '/api/v1' + '/fact-check' = 'http://localhost:8080/api/v1/fact-check'
        //      or '' + '/api/v1' + '/fact-check' = '/api/v1/fact-check'
        var url = BASE_URL + API_PREFIX + path;

        var controller = new AbortController();
        var timeoutId = setTimeout(function () { controller.abort(); }, timeoutMs || 60000);

        var options = {
            method: method,
            headers: Object.assign({}, defaultHeaders),
            signal: controller.signal,
        };

        if (body) {
            options.body = JSON.stringify(body);
        }

        try {
            var response = await fetch(url, options);
            clearTimeout(timeoutId);

            if (!response.ok) {
                // Try to parse error message
                var errorMsg = 'HTTP ' + response.status + ' ' + response.statusText;
                try {
                    var errorBody = await response.json();
                    if (errorBody.message) {
                        errorMsg = errorBody.message;
                    } else if (errorBody.error) {
                        errorMsg = errorBody.error;
                    }
                } catch (e) {
                    // Response body is not JSON, use status text
                }
                throw new Error(errorMsg);
            }

            return await response.json();
        } catch (error) {
            clearTimeout(timeoutId);
            if (error.name === 'AbortError') {
                throw new Error('TIMEOUT');
            }
            throw error;
        }
    }

    // ── Public API methods ───────────────────────────────────────

    /**
     * POST /api/v1/fact-check
     * Submit a claim/message for fact-checking.
     * @param {string} query — The viral message or claim text
     * @param {string} language — 'en' or 'hi'
     * @returns {Promise<Object>} FactCheckResponse
     */
    async function factCheck(query, language) {
        return request('POST', '/fact-check', {
            query: query,
            language: language || 'en',
        }, 120000); // 2 min timeout for AI processing
    }

    /**
     * POST /api/v1/fact-check/image
     * Upload a screenshot for OCR + fact-check.
     */
    async function factCheckImage(file, language) {
        var url = BASE_URL + API_PREFIX + '/fact-check/image';
        var form = new FormData();
        form.append('file', file);
        form.append('language', language || 'en');
        var controller = new AbortController();
        var timeoutId = setTimeout(function () { controller.abort(); }, 180000);
        try {
            var response = await fetch(url, {
                method: 'POST',
                body: form,
                signal: controller.signal,
                headers: { 'Accept': 'application/json' },
            });
            clearTimeout(timeoutId);
            if (!response.ok) {
                var errorMsg = 'HTTP ' + response.status;
                try {
                    var errorBody = await response.json();
                    errorMsg = errorBody.message || errorBody.detail || errorBody.error || errorMsg;
                    if (errorMsg && typeof errorMsg === 'object') {
                        errorMsg = errorMsg.message || JSON.stringify(errorMsg);
                    }
                } catch (e) { /* ignore */ }
                throw new Error(errorMsg);
            }
            return await response.json();
        } catch (error) {
            clearTimeout(timeoutId);
            if (error.name === 'AbortError') throw new Error('TIMEOUT');
            throw error;
        }
    }

    /**
     * GET /api/v1/history
     * Get paginated history of past fact-checks.
     * @param {number} page — Zero-indexed page number (default 0)
     * @param {number} size — Page size (default 20)
     * @returns {Promise<Object>} { items, page, size, totalElements, totalPages, hasNext, hasPrevious }
     */
    async function getHistory(page, size) {
        var params = new URLSearchParams({
            page: String(page || 0),
            size: String(size || 20),
        });
        return request('GET', '/history?' + params.toString(), null, 15000);
    }

    /**
     * GET /api/v1/stats
     * Get aggregate statistics for the dashboard.
     * @returns {Promise<Object>} { totalChecks, verdictDistribution, languageDistribution, categoryDistribution, recentVerdicts }
     */
    async function getStats() {
        return request('GET', '/stats', null, 15000);
    }

    /**
     * GET /api/v1/health
     * Check if the backend is healthy.
     * @returns {Promise<Object>} { status, service, version, timestamp }
     */
    async function checkHealth() {
        return request('GET', '/health', null, 5000);
    }

    return {
        factCheck: factCheck,
        factCheckImage: factCheckImage,
        getHistory: getHistory,
        getStats: getStats,
        checkHealth: checkHealth,
        getBaseUrl: function () { return BASE_URL; },
    };
})();

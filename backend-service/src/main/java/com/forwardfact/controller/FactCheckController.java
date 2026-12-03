package com.forwardfact.controller;

import com.forwardfact.dto.FactCheckRequest;
import com.forwardfact.dto.FactCheckResponse;
import com.forwardfact.service.FactCheckService;
import jakarta.validation.Valid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.util.Map;

/**
 * REST controller for the Forward Fact backend API.
 *
 * Endpoints:
 *   POST /api/v1/fact-check   — Submit a claim/message for verification
 *   GET  /api/v1/history       — Paginated list of past fact-checks
 *   GET  /api/v1/stats         — Aggregate statistics for the dashboard
 *   GET  /api/v1/health        — Backend health check
 */
@RestController
@RequestMapping("/api/v1")
@CrossOrigin
public class FactCheckController {

    private static final Logger log = LoggerFactory.getLogger(FactCheckController.class);

    private final FactCheckService factCheckService;

    public FactCheckController(FactCheckService factCheckService) {
        this.factCheckService = factCheckService;
    }

    // ──────────────────────────────────────────────────────────
    // POST /api/v1/fact-check
    // ──────────────────────────────────────────────────────────

    /**
     * Submit a viral message, claim, or scheme question for fact-checking.
     *
     * Request body: { "query": "...", "language": "en" }
     * Response:     Full verdict with claims, citations, and explanation
     */
    @PostMapping("/fact-check")
    public ResponseEntity<FactCheckResponse> factCheck(@Valid @RequestBody FactCheckRequest request) {
        log.info("POST /api/v1/fact-check — query length: {}", request.getQuery().length());
        FactCheckResponse response = factCheckService.factCheck(request);
        return ResponseEntity.ok(response);
    }

    /**
     * Upload a screenshot or forwarded image. The AI service OCRs the image
     * and runs the same verdict pipeline. History is stored once with
     * source=IMAGE_OCR.
     */
    @PostMapping(value = "/fact-check/image", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<FactCheckResponse> factCheckImage(
            @RequestParam("file") MultipartFile file,
            @RequestParam(value = "language", defaultValue = "en") String language) {
        log.info("POST /api/v1/fact-check/image — file: {}", file.getOriginalFilename());
        FactCheckResponse response = factCheckService.factCheckImage(file, language);
        return ResponseEntity.ok(response);
    }

    // ──────────────────────────────────────────────────────────
    // GET /api/v1/history
    // ──────────────────────────────────────────────────────────

    /**
     * Returns paginated history of past fact-checks, most recent first.
     *
     * Query params: ?page=0&size=20
     */
    @GetMapping("/history")
    public ResponseEntity<Map<String, Object>> getHistory(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size) {

        // Clamp page/size to reasonable bounds
        page = Math.max(0, page);
        size = Math.min(Math.max(1, size), 100);

        log.info("GET /api/v1/history — page: {}, size: {}", page, size);
        Map<String, Object> history = factCheckService.getHistory(page, size);
        return ResponseEntity.ok(history);
    }

    // ──────────────────────────────────────────────────────────
    // GET /api/v1/stats
    // ──────────────────────────────────────────────────────────

    /**
     * Returns aggregate statistics: total checks, verdict distribution,
     * language distribution, category distribution, and recent verdicts.
     */
    @GetMapping("/stats")
    public ResponseEntity<Map<String, Object>> getStats() {
        log.info("GET /api/v1/stats");
        Map<String, Object> stats = factCheckService.getStats();
        return ResponseEntity.ok(stats);
    }

    // ──────────────────────────────────────────────────────────
    // GET /api/v1/health
    // ──────────────────────────────────────────────────────────

    /**
     * Simple health check for the backend service.
     */
    @GetMapping("/health")
    public ResponseEntity<Map<String, Object>> health() {
        Map<String, Object> status = Map.of(
                "status", "healthy",
                "service", "forward-fact-backend",
                "version", "1.0.0",
                "timestamp", java.time.Instant.now().toString()
        );
        return ResponseEntity.ok(status);
    }
}

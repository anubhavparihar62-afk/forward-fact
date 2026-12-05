package com.forwardfact.service;

import com.forwardfact.dto.FactCheckRequest;
import com.forwardfact.dto.FactCheckResponse;
import com.forwardfact.model.UserQuery;
import com.forwardfact.repository.UserQueryRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Sort;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.aggregation.Aggregation;
import org.springframework.data.mongodb.core.aggregation.AggregationResults;
import org.springframework.data.mongodb.core.query.Criteria;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;
import org.bson.Document;

import java.time.Instant;
import java.util.*;
import java.util.stream.Collectors;

/**
 * Core business logic for the Forward Fact backend.
 *
 * - Delegates fact-checking to the FastAPI AI microservice via RestClient.
 * - Persists every result to MongoDB Atlas (user_queries) for audit/history.
 * - Provides history pagination and aggregate statistics.
 */
@Service
public class FactCheckService {

    private static final Logger log = LoggerFactory.getLogger(FactCheckService.class);

    private final RestClient aiServiceRestClient;
    private final UserQueryRepository repository;
    private final MongoTemplate mongoTemplate;

    @Value("${ai.service.analyze-endpoint:/internal/analyze}")
    private String analyzeEndpoint;

    @Value("${ai.service.analyze-image-endpoint:/internal/analyze-image}")
    private String analyzeImageEndpoint;

    public FactCheckService(RestClient aiServiceRestClient,
                            UserQueryRepository repository,
                            MongoTemplate mongoTemplate) {
        this.aiServiceRestClient = aiServiceRestClient;
        this.repository = repository;
        this.mongoTemplate = mongoTemplate;
    }

    // ──────────────────────────────────────────────────────────
    // POST /api/v1/fact-check
    // ──────────────────────────────────────────────────────────

    /**
     * Calls the AI microservice to perform fact-checking and saves
     * the result as an audit log in MongoDB.
     */
    public FactCheckResponse factCheck(FactCheckRequest request) {
        log.info("Fact-check request: query='{}', language='{}'",
                request.getQuery() != null && request.getQuery().length() > 80
                        ? request.getQuery().substring(0, 80) + "..."
                        : request.getQuery(),
                request.getLanguage());

        FactCheckResponse response;

        try {
            // Call the AI microservice
            response = aiServiceRestClient.post()
                    .uri(analyzeEndpoint)
                    .header("Content-Type", "application/json")
                    .body(request)
                    .retrieve()
                    .body(FactCheckResponse.class);

            if (response == null) {
                log.error("AI service returned null response");
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                        "AI service returned an empty response.");
            }

            log.info("AI service verdict: {} source={} confidence={}",
                    response.getVerdict(),
                    response.getVerdictLabel(),
                    response.getConfidence());

        } catch (ResponseStatusException rse) {
            throw rse;
        } catch (org.springframework.web.client.RestClientResponseException rcre) {
            int code = rcre.getStatusCode().value();
            String body = rcre.getResponseBodyAsString();
            if (code == 503 || code == 502) {
                log.error("AI service returned {}: {}", code, body);
                throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                        "AI verification service unavailable: " + body);
            }
            log.error("AI service HTTP {}: {}", code, body);
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "AI service error " + code + ": " + body);
        } catch (Exception e) {
            log.error("Failed to reach AI service: {}", e.getMessage(), e);
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                    "Could not reach the AI analysis service: " + e.getMessage());
        }

        // Save audit log to MongoDB
        try {
            UserQuery auditLog = mapToUserQuery(request, response);
            repository.save(auditLog);
            log.info("Audit log saved with id: {}", auditLog.getId());
        } catch (Exception e) {
            log.warn("Failed to save audit log: {}", e.getMessage());
        }

        return response;
    }

    /**
     * Forwards a screenshot to the AI service OCR endpoint and stores one
     * user_queries record tagged source=IMAGE_OCR.
     */
    public FactCheckResponse factCheckImage(MultipartFile file, String language) {
        if (file == null || file.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "No readable text could be detected in this image.");
        }
        String lang = (language == null || language.isBlank()) ? "en" : language;
        log.info("Image fact-check: name='{}' size={} language='{}'",
                file.getOriginalFilename(), file.getSize(), lang);

        byte[] bytes;
        try {
            bytes = file.getBytes();
        } catch (Exception e) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "Could not read the uploaded image.");
        }

        String filename = file.getOriginalFilename() != null ? file.getOriginalFilename() : "screenshot.png";
        ByteArrayResource resource = new ByteArrayResource(bytes) {
            @Override
            public String getFilename() {
                return filename;
            }
        };

        MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
        body.add("file", resource);
        body.add("language", lang);

        FactCheckResponse response;
        try {
            response = aiServiceRestClient.post()
                    .uri(analyzeImageEndpoint)
                    .contentType(MediaType.MULTIPART_FORM_DATA)
                    .body(body)
                    .retrieve()
                    .body(FactCheckResponse.class);
        } catch (RestClientResponseException e) {
            if (e.getStatusCode().value() == 422) {
                throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                        "No readable text could be detected in this image.");
            }
            log.error("AI image analysis failed: {}", e.getMessage());
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "Could not reach the AI analysis service.");
        } catch (Exception e) {
            log.error("AI image analysis failed: {}", e.getMessage(), e);
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "Could not reach the AI analysis service.");
        }

        if (response == null) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY,
                    "AI service returned an empty response.");
        }

        try {
            FactCheckRequest request = new FactCheckRequest();
            request.setQuery(response.getQuery() != null ? response.getQuery() : response.getExtractedText());
            request.setLanguage(lang);
            UserQuery auditLog = mapToUserQuery(request, response);
            auditLog.setSource("IMAGE_OCR");
            repository.save(auditLog);
            log.info("IMAGE_OCR audit log saved with id: {}", auditLog.getId());
        } catch (Exception e) {
            log.warn("Failed to save IMAGE_OCR audit log: {}", e.getMessage());
        }

        return response;
    }

    /**
     * Builds an error response when the AI service is unavailable.
     */
    private FactCheckResponse buildErrorResponse(FactCheckRequest request, String message) {
        FactCheckResponse resp = new FactCheckResponse();
        resp.setQuery(request.getQuery());
        resp.setLanguage(request.getLanguage());
        resp.setVerdict("UNVERIFIABLE");
        resp.setVerdictLabel("Unverifiable");
        resp.setConfidence(0.0);
        resp.setSummary("Could not complete fact-check.");
        resp.setExplanation(message);
        resp.setClaims(Collections.emptyList());
        resp.setCitations(Collections.emptyList());
        resp.setCategories(Collections.emptyList());
        resp.setTimestamp(Instant.now().toString());
        resp.setCacheHit(false);
        return resp;
    }

    /**
     * Maps the FactCheckResponse to a UserQuery document for persistence.
     */
    private UserQuery mapToUserQuery(FactCheckRequest request, FactCheckResponse response) {
        UserQuery log = new UserQuery();

        log.setQuery(request.getQuery());
        log.setLanguage(request.getLanguage());
        log.setVerdict(response.getVerdict());
        log.setVerdictLabel(response.getVerdictLabel());
        log.setConfidence(response.getConfidence());
        log.setSummary(response.getSummary());
        log.setExplanation(response.getExplanation());
        log.setTimestamp(response.getTimestamp());
        log.setCreatedAt(Instant.now());

        // Map claims
        if (response.getClaims() != null) {
            log.setClaims(response.getClaims().stream()
                    .map(c -> new UserQuery.ClaimRecord(
                            c.getClaim(), c.getVerdict(), c.getExplanation()))
                    .collect(Collectors.toList()));
        }

        // Map citations
        if (response.getCitations() != null) {
            log.setCitations(response.getCitations().stream()
                    .map(c -> new UserQuery.CitationRecord(
                            c.getSource(), c.getTitle(), c.getUrl(),
                            c.getPublishedDate(), c.getSnippet()))
                    .collect(Collectors.toList()));
        }

        log.setCategories(response.getCategories() != null
                ? response.getCategories() : Collections.emptyList());

        // Map retrieved document info
        if (response.getRetrievedDocuments() != null) {
            log.setRetrievedDocCount(response.getRetrievedDocuments().size());
            log.setRetrievedTitles(response.getRetrievedDocuments().stream()
                    .map(FactCheckResponse.RetrievedDocument::getTitle)
                    .collect(Collectors.toList()));
        } else {
            log.setRetrievedDocCount(0);
            log.setRetrievedTitles(Collections.emptyList());
        }

        return log;
    }

    // ──────────────────────────────────────────────────────────
    // GET /api/v1/history
    // ──────────────────────────────────────────────────────────

    /**
     * Returns paginated history of fact-checks, most recent first.
     */
    public Map<String, Object> getHistory(int page, int size) {
        Pageable pageable = PageRequest.of(page, size, Sort.by(Sort.Direction.DESC, "createdAt"));
        var pageResult = repository.findAll(pageable);

        List<Map<String, Object>> items = pageResult.stream()
                .map(this::toHistoryItem)
                .collect(Collectors.toList());

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("items", items);
        result.put("page", page);
        result.put("size", size);
        result.put("totalElements", pageResult.getTotalElements());
        result.put("totalPages", pageResult.getTotalPages());
        result.put("hasNext", pageResult.hasNext());
        result.put("hasPrevious", pageResult.hasPrevious());

        return result;
    }

    /**
     * Converts a UserQuery to a simplified map for the history list.
     */
    private Map<String, Object> toHistoryItem(UserQuery uq) {
        Map<String, Object> item = new LinkedHashMap<>();
        item.put("id", uq.getId());
        item.put("query", uq.getQuery());
        item.put("language", uq.getLanguage());
        item.put("verdict", uq.getVerdict());
        item.put("verdictLabel", uq.getVerdictLabel());
        item.put("confidence", uq.getConfidence());
        item.put("summary", uq.getSummary());
        item.put("categories", uq.getCategories());
        item.put("timestamp", uq.getTimestamp());
        item.put("createdAt", uq.getCreatedAt());
        return item;
    }

    // ──────────────────────────────────────────────────────────
    // GET /api/v1/stats
    // ──────────────────────────────────────────────────────────

    /**
     * Returns aggregate statistics for the dashboard.
     */
    public Map<String, Object> getStats() {
        Map<String, Object> stats = new LinkedHashMap<>();

        long totalChecks = repository.count();
        stats.put("totalChecks", totalChecks);

        if (totalChecks == 0) {
            stats.put("verdictDistribution", Collections.emptyMap());
            stats.put("languageDistribution", Collections.emptyMap());
            stats.put("categoryDistribution", Collections.emptyList());
            stats.put("recentVerdicts", Collections.emptyList());
            return stats;
        }

        // Verdict distribution
        Map<String, Long> verdictDist = new LinkedHashMap<>();
        for (String verdict : List.of("TRUE", "FALSE", "PARTIALLY_TRUE", "MISLEADING", "UNVERIFIABLE")) {
            verdictDist.put(verdict, repository.countByVerdict(verdict));
        }
        stats.put("verdictDistribution", verdictDist);

        // Language distribution
        Map<String, Long> langDist = new LinkedHashMap<>();
        langDist.put("en", repository.countByLanguage("en"));
        langDist.put("hi", repository.countByLanguage("hi"));
        stats.put("languageDistribution", langDist);

        // Category distribution via aggregation
        Aggregation catAgg = Aggregation.newAggregation(
                Aggregation.unwind("categories", true),
                Aggregation.group("categories").count().as("count"),
                Aggregation.sort(Sort.Direction.DESC, "count"),
                Aggregation.limit(10)
        );
        AggregationResults<Document> catResults = mongoTemplate.aggregate(
                catAgg, "user_queries", Document.class);
        List<Map<String, Object>> catDist = catResults.getMappedResults().stream()
                .map(doc -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("category", doc.get("_id"));
                    m.put("count", doc.get("count"));
                    return m;
                })
                .collect(Collectors.toList());
        stats.put("categoryDistribution", catDist);

        // Recent verdicts (last 10)
        List<UserQuery> recent = repository.findAllByOrderByCreatedAtDesc();
        if (recent.size() > 10) {
            recent = recent.subList(0, 10);
        }
        List<Map<String, Object>> recentVerdicts = recent.stream()
                .map(uq -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("verdict", uq.getVerdict());
                    m.put("query", uq.getQuery() != null && uq.getQuery().length() > 60
                            ? uq.getQuery().substring(0, 60) + "..."
                            : uq.getQuery());
                    m.put("timestamp", uq.getTimestamp());
                    return m;
                })
                .collect(Collectors.toList());
        stats.put("recentVerdicts", recentVerdicts);

        return stats;
    }
}

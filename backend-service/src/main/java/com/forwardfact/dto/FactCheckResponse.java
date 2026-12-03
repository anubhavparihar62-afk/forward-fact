package com.forwardfact.dto;

import com.fasterxml.jackson.annotation.JsonAlias;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.util.List;

/**
 * Response body for POST /api/v1/fact-check.
 * Mirrors the AI microservice's AnalyzeResponse structure.
 */
public class FactCheckResponse {

    private String query;
    private String language;

    private String verdict;

    @JsonProperty("verdictLabel")
    private String verdictLabel;

    private double confidence;
    private String summary;
    private String explanation;

    private List<Claim> claims;
    private List<Citation> citations;
    private List<RetrievedDocument> retrievedDocuments;
    private List<String> categories;

    private String timestamp;

    @JsonProperty("cacheHit")
    private boolean cacheHit;

    @JsonAlias({"extracted_text", "extractedText"})
    private String extractedText;

    // ── Inner DTO: Claim ────────────────────────────────────
    public static class Claim {
        private String claim;
        private String verdict;
        private String explanation;

        public Claim() {}

        public Claim(String claim, String verdict, String explanation) {
            this.claim = claim;
            this.verdict = verdict;
            this.explanation = explanation;
        }

        public String getClaim() { return claim; }
        public void setClaim(String claim) { this.claim = claim; }
        public String getVerdict() { return verdict; }
        public void setVerdict(String verdict) { this.verdict = verdict; }
        public String getExplanation() { return explanation; }
        public void setExplanation(String explanation) { this.explanation = explanation; }
    }

    // ── Inner DTO: Citation ─────────────────────────────────
    public static class Citation {
        private String source;
        private String title;
        private String url;

        @JsonProperty("publishedDate")
        private String publishedDate;

        private String snippet;

        public Citation() {}

        public Citation(String source, String title, String url,
                        String publishedDate, String snippet) {
            this.source = source;
            this.title = title;
            this.url = url;
            this.publishedDate = publishedDate;
            this.snippet = snippet;
        }

        public String getSource() { return source; }
        public void setSource(String source) { this.source = source; }
        public String getTitle() { return title; }
        public void setTitle(String title) { this.title = title; }
        public String getUrl() { return url; }
        public void setUrl(String url) { this.url = url; }
        public String getPublishedDate() { return publishedDate; }
        public void setPublishedDate(String publishedDate) { this.publishedDate = publishedDate; }
        public String getSnippet() { return snippet; }
        public void setSnippet(String snippet) { this.snippet = snippet; }
    }

    // ── Inner DTO: RetrievedDocument ────────────────────────
    public static class RetrievedDocument {
        private String title;
        private String text;
        private String source;

        @JsonProperty("sourceUrl")
        private String sourceUrl;

        private double score;
        private String category;
        private String subCategory;
        private String language;
        private String verdict;
        private String explanation;
        private boolean fallback;

        // Default constructor
        public RetrievedDocument() {}

        public String getTitle() { return title; }
        public void setTitle(String title) { this.title = title; }
        public String getText() { return text; }
        public void setText(String text) { this.text = text; }
        public String getSource() { return source; }
        public void setSource(String source) { this.source = source; }
        public String getSourceUrl() { return sourceUrl; }
        public void setSourceUrl(String sourceUrl) { this.sourceUrl = sourceUrl; }
        public double getScore() { return score; }
        public void setScore(double score) { this.score = score; }
        public String getCategory() { return category; }
        public void setCategory(String category) { this.category = category; }
        public String getSubCategory() { return subCategory; }
        public void setSubCategory(String subCategory) { this.subCategory = subCategory; }
        public String getLanguage() { return language; }
        public void setLanguage(String language) { this.language = language; }
        public String getVerdict() { return verdict; }
        public void setVerdict(String verdict) { this.verdict = verdict; }
        public String getExplanation() { return explanation; }
        public void setExplanation(String explanation) { this.explanation = explanation; }
        public boolean isFallback() { return fallback; }
        public void setFallback(boolean fallback) { this.fallback = fallback; }
    }

    // ── Getters & Setters ───────────────────────────────────
    public String getQuery() { return query; }
    public void setQuery(String query) { this.query = query; }

    public String getLanguage() { return language; }
    public void setLanguage(String language) { this.language = language; }

    public String getVerdict() { return verdict; }
    public void setVerdict(String verdict) { this.verdict = verdict; }

    public String getVerdictLabel() { return verdictLabel; }
    public void setVerdictLabel(String verdictLabel) { this.verdictLabel = verdictLabel; }

    public double getConfidence() { return confidence; }
    public void setConfidence(double confidence) { this.confidence = confidence; }

    public String getSummary() { return summary; }
    public void setSummary(String summary) { this.summary = summary; }

    public String getExplanation() { return explanation; }
    public void setExplanation(String explanation) { this.explanation = explanation; }

    public List<Claim> getClaims() { return claims; }
    public void setClaims(List<Claim> claims) { this.claims = claims; }

    public List<Citation> getCitations() { return citations; }
    public void setCitations(List<Citation> citations) { this.citations = citations; }

    public List<RetrievedDocument> getRetrievedDocuments() { return retrievedDocuments; }
    public void setRetrievedDocuments(List<RetrievedDocument> retrievedDocuments) {
        this.retrievedDocuments = retrievedDocuments;
    }

    public List<String> getCategories() { return categories; }
    public void setCategories(List<String> categories) { this.categories = categories; }

    public String getTimestamp() { return timestamp; }
    public void setTimestamp(String timestamp) { this.timestamp = timestamp; }

    public boolean isCacheHit() { return cacheHit; }
    public void setCacheHit(boolean cacheHit) { this.cacheHit = cacheHit; }

    public String getExtractedText() { return extractedText; }
    public void setExtractedText(String extractedText) { this.extractedText = extractedText; }
}

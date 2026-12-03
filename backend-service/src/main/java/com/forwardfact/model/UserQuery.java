package com.forwardfact.model;

import org.springframework.data.annotation.Id;
import org.springframework.data.mongodb.core.mapping.Document;
import org.springframework.data.mongodb.core.mapping.Field;

import java.time.Instant;
import java.util.List;

/**
 * MongoDB document storing audit logs of every fact-check performed.
 * Mapped to the `user_queries` collection in `forward_fact_db`.
 */
@Document(collection = "user_queries")
public class UserQuery {

    @Id
    private String id;

    @Field("query")
    private String query;

    @Field("language")
    private String language;

    @Field("verdict")
    private String verdict;

    @Field("verdict_label")
    private String verdictLabel;

    @Field("confidence")
    private double confidence;

    @Field("summary")
    private String summary;

    @Field("explanation")
    private String explanation;

    @Field("claims")
    private List<ClaimRecord> claims;

    @Field("citations")
    private List<CitationRecord> citations;

    @Field("categories")
    private List<String> categories;

    @Field("retrieved_doc_count")
    private int retrievedDocCount;

    @Field("retrieved_titles")
    private List<String> retrievedTitles;

    @Field("timestamp")
    private String timestamp;

    @Field("created_at")
    private Instant createdAt;

    @Field("source")
    private String source;

    // ── Nested record: Claim ──────────────────────────────
    public static class ClaimRecord {
        private String claim;
        private String verdict;
        private String explanation;

        // Default constructor for MongoDB mapping
        public ClaimRecord() {}

        public ClaimRecord(String claim, String verdict, String explanation) {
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

    // ── Nested record: Citation ────────────────────────────
    public static class CitationRecord {
        private String source;
        private String title;
        private String url;
        private String publishedDate;
        private String snippet;

        public CitationRecord() {}

        public CitationRecord(String source, String title, String url,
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

    // ── Constructors ──────────────────────────────────────
    public UserQuery() {}

    // ── Getters & Setters ──────────────────────────────────
    public String getId() { return id; }
    public void setId(String id) { this.id = id; }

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

    public List<ClaimRecord> getClaims() { return claims; }
    public void setClaims(List<ClaimRecord> claims) { this.claims = claims; }

    public List<CitationRecord> getCitations() { return citations; }
    public void setCitations(List<CitationRecord> citations) { this.citations = citations; }

    public List<String> getCategories() { return categories; }
    public void setCategories(List<String> categories) { this.categories = categories; }

    public int getRetrievedDocCount() { return retrievedDocCount; }
    public void setRetrievedDocCount(int retrievedDocCount) { this.retrievedDocCount = retrievedDocCount; }

    public List<String> getRetrievedTitles() { return retrievedTitles; }
    public void setRetrievedTitles(List<String> retrievedTitles) { this.retrievedTitles = retrievedTitles; }

    public String getTimestamp() { return timestamp; }
    public void setTimestamp(String timestamp) { this.timestamp = timestamp; }

    public Instant getCreatedAt() { return createdAt; }
    public void setCreatedAt(Instant createdAt) { this.createdAt = createdAt; }

    public String getSource() { return source; }
    public void setSource(String source) { this.source = source; }
}

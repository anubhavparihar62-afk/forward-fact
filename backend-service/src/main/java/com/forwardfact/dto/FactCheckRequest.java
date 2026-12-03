package com.forwardfact.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * Request body for POST /api/v1/fact-check.
 */
public class FactCheckRequest {

    @NotBlank(message = "Query is required")
    @Size(min = 3, max = 5000, message = "Query must be between 3 and 5000 characters")
    private String query;

    @Pattern(regexp = "^(en|hi)$", message = "Language must be 'en' or 'hi'")
    private String language = "en";

    // Default constructor
    public FactCheckRequest() {}

    public FactCheckRequest(String query, String language) {
        this.query = query;
        this.language = language;
    }

    public String getQuery() { return query; }
    public void setQuery(String query) { this.query = query; }

    public String getLanguage() { return language; }
    public void setLanguage(String language) { this.language = language; }
}

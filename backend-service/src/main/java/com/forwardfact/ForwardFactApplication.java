package com.forwardfact;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/**
 * Forward Fact — The Narrative
 * Backend API entry point.
 *
 * "Stop the Rumor. Know the Truth."
 *
 * A Spring Boot 3.x application that:
 *   - Exposes REST endpoints for fact-checking Government of India claims
 *   - Delegates AI analysis to a FastAPI microservice (RAG pipeline)
 *   - Persists audit logs to MongoDB Atlas (user_queries collection)
 */
@SpringBootApplication
public class ForwardFactApplication {

    public static void main(String[] args) {
        SpringApplication.run(ForwardFactApplication.class, args);
    }
}

package com.forwardfact.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.CorsConfigurationSource;
import org.springframework.web.cors.UrlBasedCorsConfigurationSource;
import org.springframework.web.filter.CorsFilter;

import java.util.List;

/**
 * CORS configuration for the Forward Fact backend.
 *
 * Allows requests from:
 *   - http://localhost:3000  (local dev frontend via python -m http.server)
 *   - http://127.0.0.1:3000  (local dev frontend via 127.0.0.1)
 *   - http://localhost:8080  (if backend serves the frontend directly)
 *   - "*" pattern fallback   (Docker nginx proxy and any other origin)
 *
 * Methods allowed: GET, POST, PUT, DELETE, OPTIONS.
 */
@Configuration
public class CorsConfig {

    @Bean
    @Primary
    public CorsConfigurationSource corsConfigurationSource() {
        CorsConfiguration config = new CorsConfiguration();

        // Allow localhost dev origins + wildcard pattern for Docker/proxy setups.
        // setAllowedOriginPatterns (not setAllowedOrigins) is used so that "*"
        // works even when credentials mode might be toggled later.
        config.setAllowedOriginPatterns(List.of(
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:8080",
                "http://localhost:80",
                "*"
        ));

        config.setAllowedMethods(List.of("GET", "POST", "PUT", "DELETE", "OPTIONS"));
        config.setAllowedHeaders(List.of("*"));
        config.setAllowCredentials(false);
        config.setMaxAge(3600L);

        UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
        source.registerCorsConfiguration("/**", config);

        return source;
    }

    @Bean
    @Primary
    public CorsFilter corsFilter(CorsConfigurationSource source) {
        // Inject the CorsConfigurationSource bean instead of calling the
        // @Bean method directly — avoids potential duplicate-creation issues.
        return new CorsFilter(source);
    }
}
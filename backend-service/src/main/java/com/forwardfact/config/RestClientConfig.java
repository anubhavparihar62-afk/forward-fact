package com.forwardfact.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.web.client.ClientHttpRequestFactorySettings;
import org.springframework.boot.web.client.ClientHttpRequestFactories;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.ClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

/**
 * Configures the RestClient bean used by FactCheckService to call
 * the FastAPI AI microservice at /internal/analyze.
 */
@Configuration
public class RestClientConfig {

    @Value("${ai.service.base-url:http://localhost:8000}")
    private String aiServiceBaseUrl;

    @Value("${ai.service.connect-timeout-ms:5000}")
    private int connectTimeoutMs;

    @Value("${ai.service.read-timeout-ms:60000}")
    private int readTimeoutMs;

    @Bean
    public RestClient aiServiceRestClient() {
        ClientHttpRequestFactorySettings settings = ClientHttpRequestFactorySettings.DEFAULTS
                .withConnectTimeout(java.time.Duration.ofMillis(connectTimeoutMs))
                .withReadTimeout(java.time.Duration.ofMillis(readTimeoutMs));

        ClientHttpRequestFactory factory = ClientHttpRequestFactories.get(settings);

        return RestClient.builder()
                .baseUrl(aiServiceBaseUrl)
                .requestFactory(factory)
                .build();
    }
}

package com.forwardfact.service;

import com.forwardfact.dto.FactCheckResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Sends formatted fact-check replies to Telegram.
 * If TELEGRAM_BOT_TOKEN is blank, sendMessage is skipped with a warning.
 */
@Service
public class TelegramBotService {

    private static final Logger log = LoggerFactory.getLogger(TelegramBotService.class);

    private final RestClient http = RestClient.create();

    @Value("${telegram.bot-token:}")
    private String botToken;

    public boolean isConfigured() {
        return botToken != null && !botToken.isBlank();
    }

    public String formatReply(FactCheckResponse response) {
        String header = verdictHeader(response.getVerdict());
        int confidence = (int) Math.round((response.getConfidence()) * 100.0);
        StringBuilder text = new StringBuilder();
        text.append(header).append("\n");
        text.append("Confidence: ").append(confidence).append("%\n\n");
        if (response.getSummary() != null && !response.getSummary().isBlank()) {
            text.append(response.getSummary().trim()).append("\n");
        }
        String source = firstGovSource(response);
        if (source != null) {
            text.append("\nSource: ").append(source);
        }
        String body = text.toString().trim();
        return body.length() > 4000 ? body.substring(0, 4000) : body;
    }

    public void sendMessage(Object chatId, String text) {
        if (!isConfigured()) {
            log.warn("TELEGRAM_BOT_TOKEN is not configured — skipping Telegram sendMessage");
            return;
        }
        if (chatId == null || text == null || text.isBlank()) {
            log.warn("Telegram send skipped: missing chat id or text");
            return;
        }
        String url = "https://api.telegram.org/bot" + botToken + "/sendMessage";
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("chat_id", chatId);
        payload.put("text", text);
        payload.put("disable_web_page_preview", false);
        try {
            http.post()
                    .uri(url)
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(payload)
                    .retrieve()
                    .toBodilessEntity();
            log.info("Telegram reply sent to chat {}", chatId);
        } catch (Exception e) {
            log.warn("Telegram sendMessage failed: {}", e.getMessage());
        }
    }

    public static boolean isHindi(String text) {
        if (text == null) {
            return false;
        }
        return text.codePoints().anyMatch(cp -> cp >= 0x0900 && cp <= 0x097F);
    }

    private static String verdictHeader(String verdict) {
        if (verdict == null) {
            return "❓ UNVERIFIABLE";
        }
        return switch (verdict) {
            case "TRUE" -> "✅ VERIFIED TRUE";
            case "FALSE" -> "❌ DEBUNKED FALSE";
            case "PARTIALLY_TRUE" -> "⚠️ PARTIALLY TRUE";
            case "MISLEADING" -> "⚠️ MISLEADING";
            default -> "❓ UNVERIFIABLE";
        };
    }

    private static String firstGovSource(FactCheckResponse response) {
        if (response.getCitations() == null) {
            return null;
        }
        String fallback = null;
        for (FactCheckResponse.Citation citation : response.getCitations()) {
            String url = citation.getUrl() == null ? "" : citation.getUrl().trim();
            if (fallback == null && !url.isEmpty()) {
                fallback = url;
            }
            if (url.toLowerCase().contains(".gov.in")) {
                String source = citation.getSource() == null ? "" : citation.getSource();
                return source.isBlank() ? url : source + " — " + url;
            }
        }
        return fallback;
    }
}

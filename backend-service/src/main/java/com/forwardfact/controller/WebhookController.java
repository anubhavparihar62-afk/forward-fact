package com.forwardfact.controller;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.forwardfact.dto.FactCheckRequest;
import com.forwardfact.dto.FactCheckResponse;
import com.forwardfact.service.FactCheckService;
import com.forwardfact.service.TelegramBotService;
import jakarta.servlet.http.HttpServletRequest;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/**
 * Inbound chat webhooks.
 *
 *   POST /api/v1/webhooks/telegram   — Telegram Bot API Update JSON
 *   POST /api/v1/webhooks/whatsapp   — Twilio form body or Meta Cloud API JSON
 *   GET  /api/v1/webhooks/whatsapp   — Meta webhook verification handshake
 */
@RestController
@RequestMapping("/api/v1/webhooks")
public class WebhookController {

    private static final Logger log = LoggerFactory.getLogger(WebhookController.class);

    private final FactCheckService factCheckService;
    private final TelegramBotService telegramBotService;
    private final ObjectMapper objectMapper;

    @Value("${whatsapp.verify-token:}")
    private String whatsappVerifyToken;

    public WebhookController(FactCheckService factCheckService,
                             TelegramBotService telegramBotService,
                             ObjectMapper objectMapper) {
        this.factCheckService = factCheckService;
        this.telegramBotService = telegramBotService;
        this.objectMapper = objectMapper;
    }

    @PostMapping("/telegram")
    public ResponseEntity<Map<String, Object>> telegram(@RequestBody Map<String, Object> update) {
        Map<String, Object> message = asMap(update.get("message"));
        if (message == null) {
            message = asMap(update.get("edited_message"));
        }
        if (message == null) {
            return ResponseEntity.ok(Map.of("ok", true, "skipped", "no message"));
        }

        String text = message.get("text") instanceof String s ? s.trim() : "";
        Map<String, Object> chat = asMap(message.get("chat"));
        Object chatId = chat != null ? chat.get("id") : null;

        if (text.isBlank() || chatId == null) {
            log.info("Telegram update ignored (no text or chat id)");
            return ResponseEntity.ok(Map.of("ok", true, "skipped", "empty"));
        }

        String language = TelegramBotService.isHindi(text) ? "hi" : "en";
        log.info("Telegram fact-check chat={} language={} chars={}", chatId, language, text.length());

        FactCheckRequest request = new FactCheckRequest();
        request.setQuery(text);
        request.setLanguage(language);
        FactCheckResponse verdict = factCheckService.factCheck(request);
        telegramBotService.sendMessage(chatId, telegramBotService.formatReply(verdict));
        return ResponseEntity.ok(Map.of("ok", true));
    }

    @GetMapping(value = "/whatsapp", produces = MediaType.TEXT_PLAIN_VALUE)
    public ResponseEntity<String> verifyWhatsApp(
            @RequestParam(name = "hub.mode", required = false) String mode,
            @RequestParam(name = "hub.verify_token", required = false) String token,
            @RequestParam(name = "hub.challenge", required = false) String challenge) {
        if ("subscribe".equals(mode)
                && whatsappVerifyToken != null
                && !whatsappVerifyToken.isBlank()
                && whatsappVerifyToken.equals(token)
                && challenge != null) {
            return ResponseEntity.ok(challenge);
        }
        return ResponseEntity.status(403).body("verification failed");
    }

    @PostMapping(value = "/whatsapp", produces = MediaType.APPLICATION_XML_VALUE)
    public ResponseEntity<String> whatsapp(HttpServletRequest httpRequest) {
        String contentType = httpRequest.getContentType() == null ? "" : httpRequest.getContentType();
        String text = null;
        String sender = null;
        if (contentType.contains("json")) {
            try {
                Map<String, Object> json = objectMapper.readValue(
                        httpRequest.getInputStream(), new TypeReference<Map<String, Object>>() {});
                text = extractMetaText(json);
                sender = extractMetaFrom(json);
            } catch (Exception e) {
                log.warn("Could not parse WhatsApp JSON payload: {}", e.getMessage());
            }
        } else {
            text = httpRequest.getParameter("Body");
            sender = httpRequest.getParameter("From");
        }
        if (text == null || text.isBlank()) {
            log.info("WhatsApp webhook ignored (empty body)");
            return ResponseEntity.ok(twiml("Send a claim or forwarded message to fact-check it."));
        }

        String language = TelegramBotService.isHindi(text) ? "hi" : "en";
        log.info("WhatsApp fact-check from={} language={} chars={}", sender, language, text.length());

        FactCheckRequest request = new FactCheckRequest();
        request.setQuery(text.trim());
        request.setLanguage(language);
        FactCheckResponse verdict = factCheckService.factCheck(request);
        return ResponseEntity.ok(twiml(telegramBotService.formatReply(verdict)));
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> asMap(Object value) {
        if (value instanceof Map<?, ?> map) {
            return (Map<String, Object>) map;
        }
        return null;
    }

    @SuppressWarnings("unchecked")
    private static String extractMetaText(Map<String, Object> payload) {
        try {
            List<Map<String, Object>> entry = (List<Map<String, Object>>) payload.get("entry");
            if (entry == null || entry.isEmpty()) {
                return null;
            }
            List<Map<String, Object>> changes = (List<Map<String, Object>>) entry.get(0).get("changes");
            if (changes == null || changes.isEmpty()) {
                return null;
            }
            Map<String, Object> value = (Map<String, Object>) changes.get(0).get("value");
            List<Map<String, Object>> messages = (List<Map<String, Object>>) value.get("messages");
            if (messages == null || messages.isEmpty()) {
                return null;
            }
            Map<String, Object> text = (Map<String, Object>) messages.get(0).get("text");
            Object body = text != null ? text.get("body") : null;
            return body instanceof String s ? s : null;
        } catch (Exception e) {
            return null;
        }
    }

    @SuppressWarnings("unchecked")
    private static String extractMetaFrom(Map<String, Object> payload) {
        try {
            List<Map<String, Object>> entry = (List<Map<String, Object>>) payload.get("entry");
            List<Map<String, Object>> changes = (List<Map<String, Object>>) entry.get(0).get("changes");
            Map<String, Object> value = (Map<String, Object>) changes.get(0).get("value");
            List<Map<String, Object>> messages = (List<Map<String, Object>>) value.get("messages");
            Object from = messages.get(0).get("from");
            return from == null ? null : String.valueOf(from);
        } catch (Exception e) {
            return null;
        }
    }

    private static String twiml(String message) {
        return "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                + "<Response><Message>" + xmlEscape(message) + "</Message></Response>";
    }

    private static String xmlEscape(String value) {
        if (value == null) {
            return "";
        }
        return value
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;");
    }
}

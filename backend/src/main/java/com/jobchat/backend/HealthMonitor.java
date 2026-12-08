package com.jobchat.backend;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Consumer;
import javax.sql.DataSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/**
 * Periodically checks the AI server, the LLM and the DB, and posts to Discord
 * only when a component changes state (down / recovered), so an outage does not spam.
 * "llm" is down when the AI server reports new LLM failures since the previous check
 * (the AI server falls back to evidence-only answers, so the failure must be surfaced here).
 */
@Component
public class HealthMonitor {

    private static final Logger log = LoggerFactory.getLogger(HealthMonitor.class);

    private final AiClient aiClient;
    private final DataSource dataSource;
    private final String webhookUrl;
    private final RestClient restClient = RestClient.create();
    private final Map<String, Boolean> up = new LinkedHashMap<>();
    private long lastLlmFailures = -1;
    Consumer<String> sender;

    public HealthMonitor(AiClient aiClient, DataSource dataSource,
                         @Value("${alert.webhook-url:}") String webhookUrl) {
        this.aiClient = aiClient;
        this.dataSource = dataSource;
        this.webhookUrl = webhookUrl;
        this.sender = this::postToWebhook;
    }

    @Scheduled(fixedDelayString = "${alert.check-interval-ms:60000}", initialDelayString = "${alert.check-interval-ms:60000}")
    public void check() {
        Map<String, String> errors = new LinkedHashMap<>();
        checkAi(errors);
        checkDb(errors);
        for (String name : new String[] {"ai-server", "llm", "db"}) {
            if (errors.containsKey(name)) {
                transition(name, false, errors.get(name));
            } else if (up.containsKey(name)) {
                transition(name, true, "");
            }
        }
    }

    private void checkAi(Map<String, String> errors) {
        try {
            Map<String, Object> h = aiClient.health();
            up.putIfAbsent("ai-server", true);
            Object f = h.get("llm_failures");
            long failures = f instanceof Number n ? n.longValue() : 0;
            // restart of the AI server resets the counter; treat a decrease as a fresh baseline
            if (lastLlmFailures >= 0 && failures > lastLlmFailures) {
                errors.put("llm", "LLM 호출 실패 " + (failures - lastLlmFailures) + "건 (근거 답변으로 전환됨)");
            }
            up.putIfAbsent("llm", true);
            lastLlmFailures = failures;
        } catch (RuntimeException e) {
            errors.put("ai-server", e.toString());
        }
    }

    private void checkDb(Map<String, String> errors) {
        try (var conn = dataSource.getConnection()) {
            if (!conn.isValid(2)) {
                errors.put("db", "connection invalid");
            }
        } catch (Exception e) {
            errors.put("db", e.toString());
        }
        up.putIfAbsent("db", true);
    }

    private void transition(String name, boolean nowUp, String detail) {
        Boolean before = up.get(name);
        if (before != null && before == nowUp) {
            return;
        }
        up.put(name, nowUp);
        String text = nowUp ? "✅ 복구: " + name : "🚨 장애: " + name + "\n> " + detail;
        log.warn("health {} -> {} {}", name, nowUp ? "UP" : "DOWN", detail);
        sender.accept(text);
    }

    private void postToWebhook(String text) {
        if (webhookUrl == null || webhookUrl.isBlank()) {
            return;
        }
        try {
            restClient.post().uri(webhookUrl).contentType(MediaType.APPLICATION_JSON)
                    .body(Map.of("content", text)).retrieve().toBodilessEntity();
        } catch (RuntimeException e) {
            log.warn("alert webhook failed: {}", e.toString());
        }
    }
}

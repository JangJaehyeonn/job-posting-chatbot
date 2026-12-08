package com.jobchat.backend;

import com.jobchat.backend.Dtos.ChatResponse;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/** Calls the Python AI server. */
@Component
public class AiClient {

    private final RestClient restClient;

    public AiClient(@Value("${ai-server.base-url:http://localhost:8000}") String baseUrl) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(3_000);
        factory.setReadTimeout(30_000);
        this.restClient = RestClient.builder().baseUrl(baseUrl).requestFactory(factory).build();
    }

    public ChatResponse chat(String message, String sessionId) {
        JsonNode body = restClient.post()
                .uri("/chat")
                .contentType(MediaType.APPLICATION_JSON)
                .body(Map.of("message", message, "session_id", sessionId))
                .retrieve()
                .body(JsonNode.class);
        if (body == null) {
            throw new IllegalStateException("empty AI response");
        }
        return new ChatResponse(
                body.path("answer").asText(),
                body.path("intent").asText(),
                toList(body.path("sources")),
                toList(body.path("risks")),
                body.path("handoff_suggested").asBoolean(false),
                body.path("attribution").asText());
    }

    /** Calls the AI server's /health; throws when it is unreachable or not OK. */
    @SuppressWarnings("unchecked")
    public Map<String, Object> health() {
        Map<String, Object> body = restClient.get().uri("/health").retrieve().body(Map.class);
        if (body == null || !"ok".equals(body.get("status"))) {
            throw new IllegalStateException("AI server unhealthy: " + body);
        }
        return body;
    }

    private static List<Map<String, String>> toList(JsonNode node) {
        List<Map<String, String>> out = new ArrayList<>();
        node.forEach(item -> {
            Map<String, String> m = new java.util.LinkedHashMap<>();
            item.fields().forEachRemaining(e -> m.put(e.getKey(), e.getValue().asText()));
            out.add(m);
        });
        return out;
    }
}

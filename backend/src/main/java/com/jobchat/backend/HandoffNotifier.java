package com.jobchat.backend;

import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/**
 * Tells the operator that a user asked for a human.
 * Posts to a Discord webhook when HANDOFF_WEBHOOK_URL is set; otherwise only logs.
 * Failures never break the user's request.
 */
@Component
public class HandoffNotifier {

    private static final Logger log = LoggerFactory.getLogger(HandoffNotifier.class);
    private static final int PREVIEW = 300;

    private final String webhookUrl;
    private final RestClient restClient;

    public HandoffNotifier(@Value("${handoff.webhook-url:}") String webhookUrl) {
        this.webhookUrl = webhookUrl;
        this.restClient = RestClient.create();
    }

    public void notifyOpened(HandoffTicket ticket) {
        String preview = ticket.getLastMessage() == null ? "" : ticket.getLastMessage();
        if (preview.length() > PREVIEW) {
            preview = preview.substring(0, PREVIEW) + "…";
        }
        String text = "🙋 상담원 연결 요청 #" + ticket.getId() + " (세션 " + ticket.getSessionId() + ")\n> " + preview;
        if (webhookUrl == null || webhookUrl.isBlank()) {
            log.info("handoff #{} opened (no webhook configured)", ticket.getId());
            return;
        }
        try {
            restClient.post().uri(webhookUrl).contentType(MediaType.APPLICATION_JSON)
                    .body(Map.of("content", text)).retrieve().toBodilessEntity();
        } catch (RuntimeException e) {
            log.warn("handoff webhook failed for #{}: {}", ticket.getId(), e.toString());
        }
    }
}

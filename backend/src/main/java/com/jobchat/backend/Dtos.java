package com.jobchat.backend;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.time.Instant;
import java.util.List;
import java.util.Map;

/** API request/response records. */
public final class Dtos {

    private Dtos() {
    }

    public record ChatRequest(
            @NotBlank @Size(max = 20000) String message,
            @Size(max = 100) String sessionId) {
    }

    /** Mirrors the AI server response; unknown fields are kept as-is. */
    public record ChatResponse(
            String answer,
            String intent,
            List<Map<String, String>> sources,
            List<Map<String, String>> risks,
            boolean handoffSuggested,
            String attribution) {
    }

    public record HandoffRequest(@NotBlank @Size(max = 100) String sessionId, @Size(max = 20000) String lastMessage) {
    }

    public record HandoffTicket(long id, String sessionId, String lastMessage, Instant createdAt, String status) {
    }

    public record FeedbackRequest(
            @NotBlank @Size(max = 100) String sessionId,
            boolean helpful,
            @Size(max = 2000) String comment,
            @Size(max = 20000) String answer) {
    }
}

package com.jobchat.backend;

import com.jobchat.backend.Dtos.ChatRequest;
import com.jobchat.backend.Dtos.ChatResponse;
import com.jobchat.backend.Dtos.FeedbackRequest;
import com.jobchat.backend.Dtos.HandoffRequest;
import com.jobchat.backend.Dtos.HandoffTicket;
import jakarta.validation.Valid;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api")
public class ChatController {

    private static final Logger log = LoggerFactory.getLogger(ChatController.class);
    static final String FALLBACK =
            "지금 답변 서버에 문제가 있어요. 잠시 후 다시 시도하거나 '상담원 연결'을 눌러 주세요.";

    private final AiClient aiClient;
    private final HandoffService handoffService;

    public ChatController(AiClient aiClient, HandoffService handoffService) {
        this.aiClient = aiClient;
        this.handoffService = handoffService;
    }

    @PostMapping("/chat")
    public ChatResponse chat(@Valid @RequestBody ChatRequest req) {
        String session = req.sessionId() == null || req.sessionId().isBlank() ? "anonymous" : req.sessionId();
        try {
            return aiClient.chat(req.message(), session);
        } catch (RuntimeException e) {
            log.warn("ai server call failed session={}: {}", session, e.toString());
            return new ChatResponse(FALLBACK, "error", List.of(), List.of(), true, "");
        }
    }

    @PostMapping("/handoff")
    @ResponseStatus(HttpStatus.CREATED)
    public HandoffTicket handoff(@Valid @RequestBody HandoffRequest req) {
        return handoffService.open(req.sessionId(), req.lastMessage());
    }

    @GetMapping("/handoff")
    public List<HandoffTicket> handoffs() {
        return handoffService.list();
    }

    @PostMapping("/feedback")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public Map<String, String> feedback(@Valid @RequestBody FeedbackRequest req) {
        log.info("feedback session={} helpful={}", req.sessionId(), req.helpful());
        return Map.of("status", "received");
    }
}

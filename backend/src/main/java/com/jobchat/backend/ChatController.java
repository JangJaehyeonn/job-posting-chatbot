package com.jobchat.backend;

import com.jobchat.backend.Dtos.ChatRequest;
import com.jobchat.backend.Dtos.ChatResponse;
import com.jobchat.backend.Dtos.FeedbackRequest;
import com.jobchat.backend.Dtos.HandoffRequest;
import com.jobchat.backend.Dtos.HandoffView;
import jakarta.validation.Valid;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** Public API used by the widget. */
@RestController
@RequestMapping("/api")
public class ChatController {

    private static final Logger log = LoggerFactory.getLogger(ChatController.class);
    static final String FALLBACK =
            "지금 답변 서버에 문제가 있어요. 잠시 후 다시 시도하거나 '상담원 연결'을 눌러 주세요.";

    private final AiClient aiClient;
    private final SupportService support;

    public ChatController(AiClient aiClient, SupportService support) {
        this.aiClient = aiClient;
        this.support = support;
    }

    @PostMapping("/chat")
    public ChatResponse chat(@Valid @RequestBody ChatRequest req) {
        String session = req.sessionId() == null || req.sessionId().isBlank() ? "anonymous" : req.sessionId();
        ChatResponse response;
        try {
            response = aiClient.chat(req.message(), session);
        } catch (RuntimeException e) {
            log.warn("ai server call failed session={}: {}", session, e.toString());
            response = new ChatResponse(FALLBACK, "error", List.of(), List.of(), true, "");
        }
        try {
            support.logTurn(session, req.message(), response);
        } catch (RuntimeException e) {
            log.warn("chat log save failed session={}: {}", session, e.toString());
        }
        return response;
    }

    @PostMapping("/handoff")
    @ResponseStatus(HttpStatus.CREATED)
    public HandoffView handoff(@Valid @RequestBody HandoffRequest req) {
        return support.open(req.sessionId(), req.lastMessage());
    }

    /** The widget polls this to show the operator's reply. */
    @GetMapping("/handoff/{sessionId}")
    public List<HandoffView> handoffsForSession(@PathVariable String sessionId) {
        return support.forSession(sessionId);
    }

    @PostMapping("/feedback")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public Map<String, String> feedback(@Valid @RequestBody FeedbackRequest req) {
        support.feedback(req.sessionId(), req.helpful(), req.comment(), req.answer());
        return Map.of("status", "received");
    }
}

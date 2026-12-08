package com.jobchat.backend;

import com.jobchat.backend.Dtos.ChatResponse;
import com.jobchat.backend.Dtos.HandoffView;
import java.time.Clock;
import java.time.Instant;
import java.util.List;
import java.util.NoSuchElementException;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Chat logging, human handoff and feedback. */
@Service
public class SupportService {

    private final HandoffRepository handoffs;
    private final ChatLogRepository chatLogs;
    private final FeedbackRepository feedbacks;
    private final HandoffNotifier notifier;
    private final Clock clock;

    @Autowired
    public SupportService(
            HandoffRepository handoffs, ChatLogRepository chatLogs, FeedbackRepository feedbacks, HandoffNotifier notifier) {
        this(handoffs, chatLogs, feedbacks, notifier, Clock.systemUTC());
    }

    SupportService(
            HandoffRepository handoffs,
            ChatLogRepository chatLogs,
            FeedbackRepository feedbacks,
            HandoffNotifier notifier,
            Clock clock) {
        this.handoffs = handoffs;
        this.chatLogs = chatLogs;
        this.feedbacks = feedbacks;
        this.notifier = notifier;
        this.clock = clock;
    }

    @Transactional
    public void logTurn(String sessionId, String message, ChatResponse response) {
        chatLogs.save(new ChatLog(sessionId, message, response.intent(), response.answer(), Instant.now(clock)));
    }

    @Transactional
    public HandoffView open(String sessionId, String lastMessage) {
        HandoffTicket ticket = handoffs.save(new HandoffTicket(sessionId, lastMessage == null ? "" : lastMessage, Instant.now(clock)));
        notifier.notifyOpened(ticket);
        return HandoffView.of(ticket);
    }

    @Transactional(readOnly = true)
    public List<HandoffView> forSession(String sessionId) {
        return handoffs.findBySessionIdOrderByIdAsc(sessionId).stream().map(HandoffView::of).toList();
    }

    @Transactional(readOnly = true)
    public List<HandoffView> openTickets() {
        return handoffs.findByStatusOrderByIdAsc(HandoffTicket.Status.OPEN).stream().map(HandoffView::of).toList();
    }

    @Transactional
    public HandoffView reply(long id, String reply) {
        HandoffTicket ticket = handoffs.findById(id).orElseThrow(() -> new NoSuchElementException("ticket " + id));
        ticket.answer(reply, Instant.now(clock));
        return HandoffView.of(ticket);
    }

    @Transactional
    public void feedback(String sessionId, boolean helpful, String comment, String answer) {
        feedbacks.save(new Feedback(sessionId, helpful, comment, answer, Instant.now(clock)));
    }

    @Transactional(readOnly = true)
    public long wrongAnswerCount() {
        return feedbacks.findByHelpfulFalseOrderByIdDesc().size();
    }
}

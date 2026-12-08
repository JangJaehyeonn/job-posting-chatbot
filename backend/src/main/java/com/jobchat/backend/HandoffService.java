package com.jobchat.backend;

import com.jobchat.backend.Dtos.HandoffTicket;
import java.time.Clock;
import java.time.Instant;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicLong;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Hands a conversation over to a human operator.
 * In-memory for the MVP; replaced by PostgreSQL and a Discord/email notifier in WBS 3.4.
 */
@Service
public class HandoffService {

    private static final Logger log = LoggerFactory.getLogger(HandoffService.class);

    private final List<HandoffTicket> tickets = new CopyOnWriteArrayList<>();
    private final AtomicLong sequence = new AtomicLong();
    private final Clock clock;

    public HandoffService() {
        this(Clock.systemUTC());
    }

    HandoffService(Clock clock) {
        this.clock = clock;
    }

    public HandoffTicket open(String sessionId, String lastMessage) {
        HandoffTicket ticket = new HandoffTicket(
                sequence.incrementAndGet(), sessionId, lastMessage == null ? "" : lastMessage, Instant.now(clock), "OPEN");
        tickets.add(ticket);
        log.info("handoff opened id={} session={}", ticket.id(), sessionId);
        return ticket;
    }

    public List<HandoffTicket> list() {
        return List.copyOf(tickets);
    }
}

package com.jobchat.backend;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Index;
import jakarta.persistence.Table;
import java.time.Instant;

/** A conversation handed over to a human operator. */
@Entity
@Table(name = "handoff_ticket", indexes = @Index(name = "idx_handoff_session", columnList = "sessionId"))
public class HandoffTicket {

    public enum Status { OPEN, ANSWERED }

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, length = 100)
    private String sessionId;

    @Column(columnDefinition = "text")
    private String lastMessage;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private Status status = Status.OPEN;

    @Column(columnDefinition = "text")
    private String reply;

    @Column(nullable = false)
    private Instant createdAt;

    private Instant answeredAt;

    protected HandoffTicket() {
    }

    public HandoffTicket(String sessionId, String lastMessage, Instant createdAt) {
        this.sessionId = sessionId;
        this.lastMessage = lastMessage;
        this.createdAt = createdAt;
    }

    public void answer(String reply, Instant at) {
        this.reply = reply;
        this.answeredAt = at;
        this.status = Status.ANSWERED;
    }

    public Long getId() {
        return id;
    }

    public String getSessionId() {
        return sessionId;
    }

    public String getLastMessage() {
        return lastMessage;
    }

    public Status getStatus() {
        return status;
    }

    public String getReply() {
        return reply;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }

    public Instant getAnsweredAt() {
        return answeredAt;
    }
}

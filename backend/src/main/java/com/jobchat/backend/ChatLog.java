package com.jobchat.backend;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Index;
import jakarta.persistence.Table;
import java.time.Instant;

/** One question/answer turn, kept for quality review and error reports. */
@Entity
@Table(name = "chat_log", indexes = @Index(name = "idx_chat_session", columnList = "sessionId"))
public class ChatLog {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, length = 100)
    private String sessionId;

    @Column(columnDefinition = "text")
    private String message;

    @Column(length = 40)
    private String intent;

    @Column(columnDefinition = "text")
    private String answer;

    @Column(nullable = false)
    private Instant createdAt;

    protected ChatLog() {
    }

    public ChatLog(String sessionId, String message, String intent, String answer, Instant createdAt) {
        this.sessionId = sessionId;
        this.message = message;
        this.intent = intent;
        this.answer = answer;
        this.createdAt = createdAt;
    }

    public Long getId() {
        return id;
    }

    public String getSessionId() {
        return sessionId;
    }

    public String getIntent() {
        return intent;
    }
}

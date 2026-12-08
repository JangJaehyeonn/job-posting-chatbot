package com.jobchat.backend;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/** Thumbs up/down on an answer. Thumbs-down items feed the wrong-answer review queue. */
@Entity
@Table(name = "feedback")
public class Feedback {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, length = 100)
    private String sessionId;

    private boolean helpful;

    @Column(columnDefinition = "text")
    private String comment;

    @Column(columnDefinition = "text")
    private String answer;

    @Column(nullable = false)
    private Instant createdAt;

    protected Feedback() {
    }

    public Feedback(String sessionId, boolean helpful, String comment, String answer, Instant createdAt) {
        this.sessionId = sessionId;
        this.helpful = helpful;
        this.comment = comment;
        this.answer = answer;
        this.createdAt = createdAt;
    }

    public Long getId() {
        return id;
    }

    public boolean isHelpful() {
        return helpful;
    }
}

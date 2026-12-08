package com.jobchat.backend;

import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ChatLogRepository extends JpaRepository<ChatLog, Long> {

    List<ChatLog> findBySessionIdOrderByIdAsc(String sessionId);
}

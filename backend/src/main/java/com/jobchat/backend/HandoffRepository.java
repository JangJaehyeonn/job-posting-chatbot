package com.jobchat.backend;

import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;

public interface HandoffRepository extends JpaRepository<HandoffTicket, Long> {

    List<HandoffTicket> findBySessionIdOrderByIdAsc(String sessionId);
    List<HandoffTicket> findByStatusOrderByIdAsc(HandoffTicket.Status status);
}

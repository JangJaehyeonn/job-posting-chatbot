package com.jobchat.backend;

import com.jobchat.backend.Dtos.HandoffView;
import com.jobchat.backend.Dtos.ReplyRequest;
import jakarta.validation.Valid;
import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/** Operator API. Disabled unless ADMIN_TOKEN is set; every call needs the X-Admin-Token header. */
@RestController
@RequestMapping("/api/admin")
public class AdminController {

    private final SupportService support;
    private final String adminToken;

    public AdminController(SupportService support, @Value("${admin.token:}") String adminToken) {
        this.support = support;
        this.adminToken = adminToken;
    }

    @GetMapping("/handoffs")
    public List<HandoffView> open(@RequestHeader(value = "X-Admin-Token", required = false) String token) {
        authorize(token);
        return support.openTickets();
    }

    @PostMapping("/handoffs/{id}/reply")
    public HandoffView reply(
            @RequestHeader(value = "X-Admin-Token", required = false) String token,
            @PathVariable long id,
            @Valid @RequestBody ReplyRequest req) {
        authorize(token);
        return support.reply(id, req.reply());
    }

    @GetMapping("/stats")
    public Map<String, Long> stats(@RequestHeader(value = "X-Admin-Token", required = false) String token) {
        authorize(token);
        return Map.of("openHandoffs", (long) support.openTickets().size(), "wrongAnswerReports", support.wrongAnswerCount());
    }

    @ExceptionHandler(NoSuchElementException.class)
    @ResponseStatus(HttpStatus.NOT_FOUND)
    public Map<String, String> notFound(NoSuchElementException e) {
        return Map.of("error", e.getMessage());
    }

    private void authorize(String token) {
        if (adminToken == null || adminToken.isBlank()) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "admin API disabled");
        }
        byte[] expected = adminToken.getBytes(StandardCharsets.UTF_8);
        byte[] given = token == null ? new byte[0] : token.getBytes(StandardCharsets.UTF_8);
        if (!MessageDigest.isEqual(expected, given)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "invalid admin token");
        }
    }
}

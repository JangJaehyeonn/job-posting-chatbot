package com.jobchat.backend;

import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.jobchat.backend.Dtos.ChatResponse;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(ChatController.class)
@Import({HandoffService.class, CorsConfig.class})
class ChatControllerTest {

    @Autowired
    MockMvc mvc;

    @MockitoBean
    AiClient aiClient;

    @Test
    void chatReturnsAiAnswer() throws Exception {
        when(aiClient.chat(anyString(), anyString()))
                .thenReturn(new ChatResponse("답", "search", List.of(), List.of(), false, "Powered by 취업 사람인"));
        mvc.perform(post("/api/chat").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"message\":\"판교 AI\",\"sessionId\":\"s1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.intent").value("search"));
    }

    @Test
    void chatFallsBackWhenAiServerFails() throws Exception {
        when(aiClient.chat(anyString(), anyString())).thenThrow(new IllegalStateException("down"));
        mvc.perform(post("/api/chat").contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"hi\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.intent").value("error"))
                .andExpect(jsonPath("$.handoffSuggested").value(true));
    }

    @Test
    void blankMessageIsRejected() throws Exception {
        mvc.perform(post("/api/chat").contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void handoffIsQueued() throws Exception {
        mvc.perform(post("/api/handoff").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"sessionId\":\"s1\",\"lastMessage\":\"연봉이 궁금해요\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("OPEN"));
        mvc.perform(get("/api/handoff")).andExpect(jsonPath("$[0].sessionId").value("s1"));
    }

    @Test
    void feedbackIsAccepted() throws Exception {
        mvc.perform(post("/api/feedback").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"sessionId\":\"s1\",\"helpful\":false,\"comment\":\"마감일이 틀려요\"}"))
                .andExpect(status().isAccepted());
    }
}

package com.jobchat.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.jobchat.backend.Dtos.ChatResponse;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest(properties = "admin.token=test-admin-token")
@AutoConfigureMockMvc
class ChatControllerTest {

    @Autowired
    MockMvc mvc;

    @Autowired
    ChatLogRepository chatLogs;

    @Autowired
    FeedbackRepository feedbacks;

    @MockitoBean
    AiClient aiClient;

    @MockitoBean
    HandoffNotifier notifier;

    @Test
    void chatReturnsAiAnswerAndIsLogged() throws Exception {
        when(aiClient.chat(anyString(), anyString()))
                .thenReturn(new ChatResponse("답", "search", List.of(), List.of(), false, "Powered by 취업 사람인"));
        mvc.perform(post("/api/chat").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"message\":\"판교 AI\",\"sessionId\":\"log-1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.intent").value("search"));
        assertThat(chatLogs.findBySessionIdOrderByIdAsc("log-1")).hasSize(1);
    }

    @Test
    void chatFallsBackWhenAiServerFails() throws Exception {
        when(aiClient.chat(anyString(), anyString())).thenThrow(new IllegalStateException("down"));
        mvc.perform(post("/api/chat").contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"hi\",\"sessionId\":\"err-1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.intent").value("error"))
                .andExpect(jsonPath("$.handoffSuggested").value(true));
        assertThat(chatLogs.findBySessionIdOrderByIdAsc("err-1")).extracting(ChatLog::getIntent).containsExactly("error");
    }

    @Test
    void blankMessageIsRejected() throws Exception {
        mvc.perform(post("/api/chat").contentType(MediaType.APPLICATION_JSON).content("{\"message\":\"\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void handoffFlowOpenNotifyReplyAndPoll() throws Exception {
        mvc.perform(post("/api/handoff").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"sessionId\":\"ho-1\",\"lastMessage\":\"연봉이 궁금해요\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("OPEN"));
        verify(notifier).notifyOpened(any(HandoffTicket.class));

        String id = com.jayway.jsonpath.JsonPath.read(
                mvc.perform(get("/api/handoff/ho-1")).andReturn().getResponse().getContentAsString(), "$[0].id").toString();

        mvc.perform(post("/api/admin/handoffs/" + id + "/reply").header("X-Admin-Token", "test-admin-token")
                        .contentType(MediaType.APPLICATION_JSON).content("{\"reply\":\"공고에 연봉이 없어 담당자 문의가 필요해요\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("ANSWERED"));

        mvc.perform(get("/api/handoff/ho-1"))
                .andExpect(jsonPath("$[0].status").value("ANSWERED"))
                .andExpect(jsonPath("$[0].reply").value("공고에 연봉이 없어 담당자 문의가 필요해요"));
    }

    @Test
    void adminApiRequiresToken() throws Exception {
        mvc.perform(get("/api/admin/handoffs")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/admin/handoffs").header("X-Admin-Token", "wrong")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/admin/stats").header("X-Admin-Token", "test-admin-token")).andExpect(status().isOk());
    }

    @Test
    void replyToMissingTicketIs404() throws Exception {
        mvc.perform(post("/api/admin/handoffs/999999/reply").header("X-Admin-Token", "test-admin-token")
                        .contentType(MediaType.APPLICATION_JSON).content("{\"reply\":\"x\"}"))
                .andExpect(status().isNotFound());
    }

    @Test
    void feedbackIsStored() throws Exception {
        long before = feedbacks.count();
        mvc.perform(post("/api/feedback").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"sessionId\":\"fb-1\",\"helpful\":false,\"comment\":\"마감일이 틀려요\"}"))
                .andExpect(status().isAccepted());
        assertThat(feedbacks.count()).isEqualTo(before + 1);
    }
}

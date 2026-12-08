package com.jobchat.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import javax.sql.DataSource;
import org.junit.jupiter.api.Test;

class HealthMonitorTest {

    private final AiClient ai = mock(AiClient.class);
    private final DataSource ds = mock(DataSource.class);
    private final List<String> sent = new ArrayList<>();

    private HealthMonitor monitor() throws Exception {
        var conn = mock(java.sql.Connection.class);
        when(conn.isValid(2)).thenReturn(true);
        when(ds.getConnection()).thenReturn(conn);
        HealthMonitor m = new HealthMonitor(ai, ds, "");
        m.sender = sent::add;
        return m;
    }

    @Test
    void alertsOnceOnAiServerDownAndOnRecovery() throws Exception {
        HealthMonitor m = monitor();
        when(ai.health()).thenReturn(Map.of("status", "ok", "llm_failures", 0));
        m.check();
        when(ai.health()).thenThrow(new IllegalStateException("down"));
        m.check();
        m.check();
        assertThat(sent).hasSize(1);
        assertThat(sent.get(0)).contains("장애: ai-server");
        doReturn(Map.of("status", "ok", "llm_failures", 0)).when(ai).health();
        m.check();
        assertThat(sent).hasSize(2);
        assertThat(sent.get(1)).contains("복구: ai-server");
    }

    @Test
    void alertsWhenLlmFailuresIncrease() throws Exception {
        HealthMonitor m = monitor();
        when(ai.health()).thenReturn(Map.of("status", "ok", "llm_failures", 0));
        m.check();
        when(ai.health()).thenReturn(Map.of("status", "ok", "llm_failures", 3));
        m.check();
        assertThat(sent).hasSize(1);
        assertThat(sent.get(0)).contains("장애: llm").contains("3건");
        m.check(); // no new failures -> recovered
        assertThat(sent.get(1)).contains("복구: llm");
    }

    @Test
    void alertsOnDbFailure() throws Exception {
        HealthMonitor m = monitor();
        when(ai.health()).thenReturn(Map.of("status", "ok", "llm_failures", 0));
        m.check();
        when(ds.getConnection()).thenThrow(new java.sql.SQLException("db gone"));
        m.check();
        assertThat(sent).hasSize(1);
        assertThat(sent.get(0)).contains("장애: db");
    }
}

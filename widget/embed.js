/*
 * 채용공고 상담 챗봇 임베드 위젯.
 * 사용법: <script src="https://백엔드주소/widget/embed.js" defer></script>
 *   data-api 를 주지 않으면 스크립트를 받은 주소를 백엔드로 쓴다 (로컬 파일·localhost 는 http://localhost:8080).
 * 어느 웹사이트에나 붙으며, 화면 오른쪽 아래에 상담 버튼이 생긴다.
 */
(function () {
  "use strict";
  function defaultApi(el) {
    var local = "http://localhost:8080";
    if (!el || !el.src) return local;
    try {
      var u = new URL(el.src, location.href);
      if (u.protocol === "file:" || u.hostname === "localhost" || u.hostname === "127.0.0.1") return local;
      return u.origin;
    } catch (e) {
      return local;
    }
  }
  var script = document.currentScript;
  var API = (script && script.getAttribute("data-api")) || defaultApi(script);
  var TITLE = (script && script.getAttribute("data-title")) || "채용공고 상담";
  var sessionId = (function () {
    try {
      var saved = sessionStorage.getItem("jobchat-session");
      if (saved) return saved;
      var id = "s-" + Math.random().toString(36).slice(2, 10);
      sessionStorage.setItem("jobchat-session", id);
      return id;
    } catch (e) {
      return "s-" + Math.random().toString(36).slice(2, 10);
    }
  })();
  var lastUserMessage = "";

  var css =
    ".jc-btn{position:fixed;right:20px;bottom:20px;width:56px;height:56px;border-radius:50%;border:0;background:#2563eb;color:#fff;font-size:24px;cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.2);z-index:2147483000}" +
    ".jc-panel{position:fixed;right:20px;bottom:88px;width:360px;max-width:calc(100vw - 40px);height:520px;max-height:calc(100vh - 120px);background:#fff;border-radius:14px;box-shadow:0 8px 30px rgba(0,0,0,.2);display:none;flex-direction:column;overflow:hidden;font:14px/1.5 -apple-system,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;color:#111;z-index:2147483000}" +
    ".jc-panel.open{display:flex}" +
    ".jc-head{padding:12px 14px;background:#2563eb;color:#fff;font-weight:600;display:flex;justify-content:space-between;align-items:center}" +
    ".jc-head button{background:none;border:0;color:#fff;font-size:18px;cursor:pointer}" +
    ".jc-log{flex:1;overflow-y:auto;padding:12px;background:#f8fafc}" +
    ".jc-msg{margin:6px 0;padding:8px 10px;border-radius:10px;white-space:pre-wrap;max-width:88%}" +
    ".jc-user{background:#2563eb;color:#fff;margin-left:auto}" +
    ".jc-bot{background:#fff;border:1px solid #e2e8f0}" +
    ".jc-src a,.jc-src span{display:block;font-size:12px;color:#2563eb;margin-top:4px}.jc-src span{color:#64748b}" +
    ".jc-actions{display:flex;gap:6px;margin-top:6px}" +
    ".jc-actions button{font-size:12px;border:1px solid #cbd5e1;background:#fff;border-radius:6px;padding:2px 8px;cursor:pointer}" +
    ".jc-form{display:flex;border-top:1px solid #e2e8f0}" +
    ".jc-form textarea{flex:1;border:0;padding:10px;resize:none;font:inherit;height:44px}" +
    ".jc-form button{border:0;background:#2563eb;color:#fff;padding:0 14px;cursor:pointer}" +
    ".jc-foot{font-size:11px;color:#64748b;padding:6px 10px;border-top:1px solid #e2e8f0;display:flex;justify-content:space-between;gap:6px}" +
    ".jc-foot a{color:#64748b}";
  var style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  var btn = el("button", "jc-btn", "💬");
  btn.setAttribute("aria-label", TITLE + " 열기");
  var panel = el("div", "jc-panel");
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", TITLE);

  var head = el("div", "jc-head");
  head.appendChild(el("span", "", TITLE));
  var close = el("button", "", "×");
  close.setAttribute("aria-label", "닫기");
  head.appendChild(close);

  var log = el("div", "jc-log");
  log.setAttribute("aria-live", "polite");

  var form = el("form", "jc-form");
  var input = document.createElement("textarea");
  input.placeholder = "예: 판교 AI 신입 공고 있어? (공고 본문을 붙여 넣어도 돼요)";
  input.setAttribute("aria-label", "질문 입력");
  var send = el("button", "", "보내기");
  send.type = "submit";
  form.appendChild(input);
  form.appendChild(send);

  var foot = el("div", "jc-foot");
  var handoffBtn = el("button", "", "상담원 연결");
  handoffBtn.type = "button";
  handoffBtn.style.cssText = "font-size:11px;border:1px solid #cbd5e1;background:#fff;border-radius:6px;cursor:pointer";
  // 하단 표기는 실제로 쓴 공고 출처에 맞춘다. 사람인 공고가 한 번이라도 나오면 사람인 이용 조건의 표기를 띄운다.
  var attribution = document.createElement("span");
  attribution.textContent = "채용 사이트 공식 서비스가 아닙니다";
  foot.appendChild(attribution);
  function showAttribution(text) {
    if (!text || text.indexOf("사람인") === -1 || attribution.getAttribute("data-saramin")) return;
    attribution.setAttribute("data-saramin", "1");
    attribution.innerHTML =
      '사람인 공식 서비스가 아닙니다 · <a href="http://www.saramin.co.kr" target="_blank" rel="noopener">Powered by 취업 사람인</a>';
  }
  foot.appendChild(handoffBtn);

  panel.appendChild(head);
  panel.appendChild(log);
  panel.appendChild(form);
  panel.appendChild(foot);
  document.body.appendChild(btn);
  document.body.appendChild(panel);

  bot("안녕하세요! 채용공고를 찾아 드리거나, 붙여 주신 공고의 필수·우대 요건을 정리해 드려요.");

  btn.addEventListener("click", function () {
    btn.textContent = "💬";
    panel.classList.toggle("open");
    if (panel.classList.contains("open")) input.focus();
  });
  close.addEventListener("click", function () {
    panel.classList.remove("open");
  });
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      form.requestSubmit();
    }
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var text = input.value.trim();
    if (!text) return;
    input.value = "";
    lastUserMessage = text;
    add("jc-user", text);
    var waiting = bot("답변을 찾는 중…");
    post("/api/chat", { message: text, sessionId: sessionId })
      .then(function (res) {
        waiting.remove();
        var node = bot(res.answer || "답변을 받지 못했어요.");
        if (res.sources && res.sources.length) {
          var src = el("div", "jc-src");
          res.sources.forEach(function (s) {
            if (s.url) {
              var a = el("a", "", "🔗 " + s.title);
              a.href = s.url;
              a.target = "_blank";
              a.rel = "noopener";
              src.appendChild(a);
            } else {
              src.appendChild(el("span", "", "📄 " + s.title));
            }
          });
          node.appendChild(src);
        }
        showAttribution(res.attribution);
        node.appendChild(feedbackButtons(res.answer));
        if (res.handoffSuggested) handoff();
      })
      .catch(function () {
        waiting.remove();
        bot("연결에 실패했어요. 잠시 후 다시 시도하거나 '상담원 연결'을 눌러 주세요.");
      });
  });
  handoffBtn.addEventListener("click", handoff);

  var shownReplies = {};
  var pollTimer = null;

  function pollReplies() {
    fetch(API + "/api/handoff/" + encodeURIComponent(sessionId))
      .then(function (r) {
        return r.ok ? r.json() : [];
      })
      .then(function (tickets) {
        var pending = false;
        tickets.forEach(function (t) {
          if (t.status === "ANSWERED" && !shownReplies[t.id]) {
            shownReplies[t.id] = true;
            bot("💬 상담원 답변 (접수 " + t.id + ")\n" + t.reply);
            if (!panel.classList.contains("open")) btn.textContent = "🔔";
          }
          if (t.status === "OPEN") pending = true;
        });
        if (!pending && pollTimer) {
          clearInterval(pollTimer);
          pollTimer = null;
        }
      })
      .catch(function () {});
  }

  function handoff() {
    post("/api/handoff", { sessionId: sessionId, lastMessage: lastUserMessage })
      .then(function (t) {
        bot("상담원에게 전달했어요 (접수 번호 " + t.id + "). 답변이 오면 이 창에서 알려 드릴게요.");
        if (!pollTimer) pollTimer = setInterval(pollReplies, 15000);
      })
      .catch(function () {
        bot("상담원 연결에 실패했어요.");
      });
  }

  function feedbackButtons(answer) {
    var wrap = el("div", "jc-actions");
    [["👍 도움됨", true], ["👎 틀렸어요", false]].forEach(function (pair) {
      var b = el("button", "", pair[0]);
      b.type = "button";
      b.addEventListener("click", function () {
        post("/api/feedback", { sessionId: sessionId, helpful: pair[1], answer: answer, comment: "" });
        wrap.textContent = pair[1] ? "피드백 고마워요!" : "알려 줘서 고마워요. 확인 후 고칠게요.";
      });
      wrap.appendChild(b);
    });
    return wrap;
  }

  function post(path, body) {
    return fetch(API + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }

  function bot(text) {
    return add("jc-bot", text);
  }

  function add(cls, text) {
    var m = el("div", "jc-msg " + cls, text);
    log.appendChild(m);
    log.scrollTop = log.scrollHeight;
    return m;
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }
})();

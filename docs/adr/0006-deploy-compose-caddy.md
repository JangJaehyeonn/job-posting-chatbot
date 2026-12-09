# 0006. 배포는 서버 한 대에 docker compose, 앞단은 Caddy

- 상태: 확정 (배포할 서버는 #16에서 정한다)
- 날짜: 2026-12-10

## 결정

- AI 서버·백엔드·PostgreSQL·Caddy를 서버 한 대에서 `docker compose`로 띄운다. 운영 설정은 루트 compose 위에 `deploy/docker-compose.prod.yml`을 덮어쓰는 방식이다.
- 밖으로 여는 포트는 Caddy의 80·443뿐이다. Caddy가 Let's Encrypt 인증서를 자동으로 발급·갱신하고, `/api/*`는 백엔드로, `/widget/*`·`/demo/*`는 정적 파일로 보낸다. AI 서버와 DB는 내부 네트워크에서만 보인다.
- `/api/admin/*`은 Caddy에서 404로 막는다. 상담원 API는 서버 안이나 SSH 터널로만 쓴다.
- 위젯은 `data-api`가 없으면 스크립트를 받은 주소를 백엔드로 쓴다. 운영에서는 `<script src="https://도메인/widget/embed.js">` 한 줄이면 된다.
- CI가 로컬 구성과 운영 구성(DOMAIN=localhost, Caddy 내부 인증서)을 실제로 띄우고 `deploy/smoke.sh`로 채팅 응답·정적 파일·관리자 차단을 확인한다.

## 이유

- 사용자가 적은 개인 프로젝트라 쿠버네티스나 관리형 서비스는 비용과 관리 부담에 비해 얻는 게 없다. 무료·저가 서버 한 대로 충분하다.
- Nginx + certbot 조합보다 Caddy는 설정 20줄로 HTTPS 자동 갱신까지 끝나서 실수할 곳이 적다.
- 배포 설정을 CI에서 매번 띄워 보면, 서버에 올린 뒤에야 깨진 걸 아는 일을 줄일 수 있다.

## 대안

- Render·Railway 같은 PaaS: 서비스 3개 + DB를 무료로 유지하기 어렵고 잠들기(sleep) 정책이 있다.
- Nginx + certbot: 익숙하지만 인증서 갱신 크론과 설정이 늘어난다.

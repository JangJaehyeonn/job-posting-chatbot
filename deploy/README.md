# 배포

서버 한 대(리눅스, Docker 설치)에 올린다. 결정 배경은 `docs/adr/0006-deploy-compose-caddy.md`.

1. 도메인의 A 레코드를 서버 IP로 맞추고, 방화벽에서 80·443을 연다.
2. 저장소를 받고 환경 변수를 채운다.
   ```bash
   git clone https://github.com/JangJaehyeonn/job-posting-chatbot && cd job-posting-chatbot
   cp deploy/.env.example deploy/.env   # DOMAIN, DB_PASSWORD, ADMIN_TOKEN, ANTHROPIC_API_KEY ...
   ```
3. 띄운다.
   ```bash
   docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml --env-file deploy/.env up -d --build --wait
   BASE=https://$DOMAIN CHECK_STATIC=1 deploy/smoke.sh
   ```
4. 다른 사이트에 위젯을 붙일 때: `<script src="https://도메인/widget/embed.js" defer></script>` 그리고 그 사이트 주소를 `WIDGET_ALLOWED_ORIGINS`에 추가.

업데이트는 `git pull` 후 3번을 다시 실행한다. DB는 `db-data` 볼륨에 남는다.

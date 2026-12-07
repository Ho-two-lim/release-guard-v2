# ReleaseGuard Frontend 이미지. 기본 이미지는 CI fixture와 같은 nginx-unprivileged 1.27-alpine Digest입니다.
FROM docker.io/nginxinc/nginx-unprivileged:1.27-alpine@sha256:65e3e85dbaed8ba248841d9d58a899b6197106c23cb0ff1a132b7bfe0547e4c0

USER root
COPY src/ /usr/share/nginx/html/
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/18-release-guard-api.envsh /docker-entrypoint.d/18-release-guard-api.envsh
# OpenShift는 임의 UID와 그룹 0으로 실행하므로 시작 시 쓰는 경로를 그룹 0에 쓰기 가능하게 둡니다.
# 기본 server 설정은 시작할 때 템플릿에서 다시 만듭니다.
RUN rm -f /etc/nginx/conf.d/default.conf \
    && chmod 0755 /docker-entrypoint.d/18-release-guard-api.envsh \
    && chgrp -R 0 /usr/share/nginx/html /var/cache/nginx /var/log/nginx /etc/nginx/conf.d \
    && chmod -R g=u /usr/share/nginx/html /var/cache/nginx /var/log/nginx /etc/nginx/conf.d
USER 1001
EXPOSE 8080

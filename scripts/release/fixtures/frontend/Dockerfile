FROM docker.io/nginxinc/nginx-unprivileged:1.27-alpine@sha256:65e3e85dbaed8ba248841d9d58a899b6197106c23cb0ff1a132b7bfe0547e4c0

USER root
COPY index.html /usr/share/nginx/html/index.html
RUN chgrp -R 0 /usr/share/nginx/html /var/cache/nginx /var/log/nginx \
    && chmod -R g=u /usr/share/nginx/html /var/cache/nginx /var/log/nginx
USER 1001
EXPOSE 8080

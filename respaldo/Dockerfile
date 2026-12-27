# Trabajo de copias (ADR-039). Imagen oficial de Postgres 17 fijada por digest, con `age` y `rclone` de Alpine community.
FROM postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325

RUN apk add --no-cache age rclone curl jq \
  && adduser -D -h /home/respaldo respaldo

COPY --chmod=0755 respaldar.sh /usr/local/bin/respaldar.sh

USER respaldo
WORKDIR /home/respaldo
ENTRYPOINT ["/usr/local/bin/respaldar.sh"]

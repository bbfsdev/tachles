FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir cryptography==51.0.1 "psycopg[binary]==3.2.*" && \
    useradd -u 1000 -d /tmp -s /usr/sbin/nologin prod && mkdir /data && chown 1000:1000 /data
COPY prod.py sql.py kept.py look.sh /
USER 1000:1000
CMD ["python", "-u", "/prod.py"]

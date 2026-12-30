FROM python:3.13-slim-trixie AS service
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir cryptography==51.0.1 && \
    useradd -u 1000 -d /tmp -s /usr/sbin/nologin dev && mkdir /data && chown 1000:1000 /data
COPY dev.py kept.py /
USER 1000:1000
CMD ["python", "-u", "/dev.py"]

# test_dev.py plays the machine too, so it needs git: docker build --target test
FROM service AS test
USER root
RUN apt-get update && apt-get install -y --no-install-recommends git
USER 1000:1000

FROM service

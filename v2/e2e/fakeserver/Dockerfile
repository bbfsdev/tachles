FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends openssh-server nginx postgresql supervisor iproute2 procps curl && rm -rf /var/lib/apt/lists/* && mkdir -p /run/sshd /var/log/shop
COPY nginx.conf /etc/nginx/sites-enabled/default
COPY shop.conf /etc/supervisor/conf.d/
COPY app.py setup.sh /
CMD ["sh", "/setup.sh"]

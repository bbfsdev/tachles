FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends openssh-server git && rm -rf /var/lib/apt/lists/* && mkdir -p /run/sshd && \
    ln -s /usr/local/bin/python3 /usr/bin/python3 && useradd -m -s /bin/bash bob
CMD ["/usr/sbin/sshd", "-D", "-e"]

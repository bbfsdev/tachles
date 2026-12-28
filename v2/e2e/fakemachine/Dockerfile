FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends openssh-server git && rm -rf /var/lib/apt/lists/* && mkdir -p /run/sshd && \
    ln -s /usr/local/bin/python3 /usr/bin/python3 && useradd -m -s /bin/bash tachles-dev && touch /etc/ssh/tachles-dev.keys && \
    printf 'Match User tachles-dev\n  AuthorizedKeysFile /etc/ssh/tachles-dev.keys\n  AuthenticationMethods publickey\n  DisableForwarding yes\n' > /etc/ssh/sshd_config.d/90-tachles-dev.conf
CMD ["/usr/sbin/sshd", "-D", "-e"]

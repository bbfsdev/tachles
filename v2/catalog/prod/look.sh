# What runs on a server: only reads, installs nothing, never asks for environment variables; prod.py makes sense of it. Old servers too (CentOS 7).
export LC_ALL=C PATH="$PATH:/usr/sbin:/sbin:/usr/local/bin:/usr/local/sbin"
has() { command -v "$1" >/dev/null 2>&1; }
sites() { grep -E '^[[:space:]]*(server|upstream|location|listen|server_name|proxy_pass|fastcgi_pass|uwsgi_pass|grpc_pass|access_log|error_log)[[:space:]{]' | head -n 2000; }
echo "@system"
(. /etc/os-release; echo "os $PRETTY_NAME")
echo "up $(cut -d. -f1 /proc/uptime)"; echo "now $(date +%s)"; echo "load $(cut -d' ' -f1-3 /proc/loadavg), $(nproc) processors"; echo "ip $(hostname -I)"
awk '/^Mem(Total|Available):/ {print "mem", $2}' /proc/meminfo
df -Pk 2>/dev/null | awk 'NR > 1 && $1 ~ /^\// && $1 !~ /loop/ {print "disk", $5, $4, $6}'
if has docker; then
  echo "@docker"
  ids=$(docker ps -aq)
  [ -z "$ids" ] || docker inspect --format '{"id":{{json .Name}},"image":{{json .Config.Image}},"state":{{json .State.Status}},"since":{{json .State.StartedAt}},"ended":{{json .State.FinishedAt}},"exit":{{.State.ExitCode}},"oom":{{.State.OOMKilled}},"restarts":{{.RestartCount}},"health":{{if .State.Health}}{{json .State.Health.Status}}{{else}}""{{end}},"project":{{json (index .Config.Labels "com.docker.compose.project")}},"service":{{json (index .Config.Labels "com.docker.compose.service")}},"source":{{json (index .Config.Labels "org.opencontainers.image.source")}},"net":{{json .HostConfig.NetworkMode}},"nets":[{{range .NetworkSettings.Networks}}{{json .IPAddress}},{{end}}""],"ports":{{json .NetworkSettings.Ports}}}' $ids
  docker ps -q | xargs -r docker inspect --format '{{.Name}} {{.State.Pid}} {{.HostConfig.NetworkMode}}' | while read -r name pid net; do
    echo "@inside $name $(cat "/proc/$pid/comm")"
    [ "$net" = host ] || cat "/proc/$pid/net/tcp" "/proc/$pid/net/tcp6" 2>/dev/null | awk '$4 == "01" || $4 == "0A" {print $2, $3, $4}'
    if [ "$(cat "/proc/$pid/comm")" = nginx ]; then echo "@sites $name"; docker exec "${name#/}" nginx -T 2>/dev/null </dev/null | sites; fi
  done
fi
if has systemctl; then
  echo "@units"
  u=$(systemctl list-units --type=service --state=running,failed --no-legend --plain 2>/dev/null | awk '{print $1}')
  [ -z "$u" ] || systemctl show -p Id,SubState,ExecMainStartTimestamp,NRestarts,MainPID $u
fi
if has supervisorctl; then
  echo "@supervisor"; supervisorctl status </dev/null
  echo "@superlogs"; grep -hsE '^[[:space:]]*(\[program:|(stdout|stderr)_logfile[[:space:]]*=)' /etc/supervisord.conf /etc/supervisord.d/* /etc/supervisor/supervisord.conf /etc/supervisor/conf.d/*
fi
echo "@sockets"; ss -tanp 2>/dev/null | awk '$1 == "LISTEN" || $1 == "ESTAB" {print $1, $4, $5, $6}'
if has nginx; then echo "@sites"; nginx -T 2>/dev/null </dev/null | sites; fi
echo "@end"

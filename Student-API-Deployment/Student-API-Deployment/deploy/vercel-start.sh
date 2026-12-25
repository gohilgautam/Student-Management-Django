#!/bin/sh
set -eu
: "${TS_AUTHKEY:?Set a scoped ephemeral Tailscale key in Vercel}"
: "${MYSQL_TAILSCALE_IP:?Set the laptop tunnel node IPv4 address}"
python -c 'import ipaddress, os, sys
if ipaddress.ip_address(os.environ["MYSQL_TAILSCALE_IP"]) not in ipaddress.ip_network("100.64.0.0/10"):
    sys.exit("Expected a Tailscale IPv4 address")'
export APP_ENV=production DB_ENGINE=mysql VERCEL_CONTAINER=1
umask 077
export XDG_CACHE_HOME=/tmp
key=$(mktemp)
trap 'rm -f "$key"' EXIT
printf '%s' "$TS_AUTHKEY" > "$key"
unset TS_AUTHKEY
tailscaled --no-logs-no-support --tun=userspace-networking --state=mem: --socket=/tmp/ts.sock &
for attempt in $(seq 1 50); do
    [ -S /tmp/ts.sock ] && break
    sleep 0.1
done
timeout 15 tailscale --socket=/tmp/ts.sock up --auth-key="file:$key" --hostname=student-web --accept-dns=false --shields-up
rm -f "$key"
socat TCP4-LISTEN:3306,bind=127.0.0.1,reuseaddr,fork "EXEC:tailscale --socket=/tmp/ts.sock nc $MYSQL_TAILSCALE_IP 3306" &
python -c 'import socket,time
for i in range(5):
    try:
        with socket.create_connection(("127.0.0.1",3306), timeout=2) as s:
            if s.recv(1):
                break
    except OSError:
        pass
    time.sleep(1)
else:
    raise SystemExit("Laptop MySQL did not respond through Tailscale")'
exec gunicorn student_management.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 2 --timeout 60 --no-control-socket

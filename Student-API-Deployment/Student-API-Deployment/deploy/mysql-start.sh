#!/bin/sh
set -eu
: "${TS_AUTHKEY:?Set the Render-only Tailscale key}"
: "${MYSQL_TAILSCALE_IP:?Set the laptop tunnel node IPv4 address}"
python -c 'import ipaddress, os, sys
if ipaddress.ip_address(os.environ["MYSQL_TAILSCALE_IP"]) not in ipaddress.ip_network("100.64.0.0/10"):
    sys.exit("Expected a Tailscale IPv4 address")'
export DB_ENGINE=mysql DB_HOST=127.0.0.1 DB_PORT=3306
umask 077
key=$(mktemp)
trap 'rm -f "$key"' EXIT
printf '%s' "$TS_AUTHKEY" > "$key"
unset TS_AUTHKEY
tailscaled --tun=userspace-networking --state=mem: --socket=/tmp/ts.sock &
timeout 45 tailscale --socket=/tmp/ts.sock up --auth-key="file:$key" --hostname=student-web --accept-dns=false --shields-up
rm -f "$key"
socat TCP4-LISTEN:3306,bind=127.0.0.1,reuseaddr,fork "EXEC:tailscale --socket=/tmp/ts.sock nc $MYSQL_TAILSCALE_IP 3306" &
python -c 'import socket,time
for i in range(12):
    try:
        with socket.create_connection(("127.0.0.1",3306), timeout=5) as s:
            if s.recv(1):
                break
    except OSError:
        pass
    time.sleep(1)
else:
    raise SystemExit("Laptop MySQL did not respond through Tailscale")'
python manage.py migrate --noinput
exec gunicorn student_management.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 2 --timeout 60

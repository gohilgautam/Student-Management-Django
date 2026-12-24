# EC2 and RDS walkthrough

Use this optional exercise after [local practice](README.md). This is a single-server example with a short interruption possible during releases. It assumes a dedicated Ubuntu EC2 instance, a DNS name you control and a fresh RDS PostgreSQL 16 database cluster. AWS resources, storage, public IPv4 addresses and DNS can incur charges. Choose a budget and a cleanup plan first.

The public entry point is Nginx on ports 80 and 443. Only the EC2 host can reach the web container at `127.0.0.1:8000`. The app connects to the private RDS endpoint on 5432 with certificate and hostname verification. This configuration assumes Nginx terminates TLS directly. Review header trust and rate limiting again if you add a CDN or load balancer.

## 1 · Networking and prerequisites

1. Select one AWS region and VPC. Put EC2 in a subnet with internet access and RDS in a private DB subnet group. Set RDS public accessibility to No. Enable encryption, automatic backups, a suitable retention period and deletion protection for important data.
2. Allow inbound TCP 80 and 443 to the EC2 security group. Prefer Systems Manager Session Manager for administration. If you need SSH, restrict TCP 22 to a trusted address. Do not open 8000 or 5432 to the internet.
3. On the RDS security group allow inbound TCP 5432 from the EC2 security group only. Confirm outbound access and VPC DNS resolution from EC2.
4. Point a DNS A record such as `api.yourdomain.in` to the stable public IPv4 address of the EC2 host. Use an AAAA record only if the server is configured for IPv6. Wait for the record to resolve.
5. Install [Docker Engine and Compose for Ubuntu](https://docs.docker.com/engine/install/ubuntu/) and use a trusted operator account with Docker access. Docker access gives broad control over the machine. Use Compose 2.30+ to support the raw environment file.
6. Copy the clean project source to EC2 using a private repository or a trusted file transfer. Use a fresh directory with no local secrets. Open a shell there. Keep line endings as LF for shell scripts.

```bash
docker version
docker compose version
sudo apt-get update
sudo apt-get install -y nginx certbot python3 curl postgresql-client ca-certificates
curl --fail --silent --show-error --location \
  https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem \
  --output rds-ca.pem
chmod 644 rds-ca.pem
```

The RDS CA bundle is public. Refresh it using the [AWS certificate guidance](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html) before a CA rotation. The app's unprivileged container user must be able to read it.

## 2 · Create the application database

If the database and role already exist, verify ownership and permissions with your database administrator before proceeding. For a fresh RDS instance, connect once with the RDS administrator. Use the actual RDS DNS endpoint and administrative username.

```bash
export PGHOST='replace-with-your-rds-endpoint'
export PGSSLMODE=verify-full
export PGSSLROOTCERT="$PWD/rds-ca.pem"
psql -U your_rds_admin -d postgres -W
```

Inside psql, create a dedicated role and database. The password command prompts privately. This example uses a single database owner for migrations and runtime. A production team can split migration and runtime roles to reduce privileges.

```sql
CREATE ROLE student_app LOGIN;
\password student_app
GRANT student_app TO CURRENT_USER;
CREATE DATABASE student_db OWNER student_app;
\q
```

Check TLS and then generate the application environment on EC2. Use the RDS endpoint without a port and enter the application password when prompted. The generator creates independent Django and JWT keys.

```bash
psql -U student_app -d student_db -W -c '\conninfo'
python3 setup_env.py --production
chmod 600 .env.prod
docker compose -f compose.prod.yaml config --quiet
```

Keep `.env.prod` outside source control. Back it up securely. Treat Docker administrators as privileged because the container environment is visible to them. For managed secret rotation, use a secrets service such as AWS Secrets Manager with an instance role. The included example uses a protected host file. Avoid sharing output from `docker compose config` without `--quiet`.

## 3 · Provision HTTPS before allowing application traffic

Replace the example domain with the same hostname entered in the previous step. The bootstrap server exposes only the certificate challenge. These commands assume a dedicated host with no other configuration for this domain.

```bash
SITE=api.yourdomain.in
sudo mkdir -p /var/www/letsencrypt/.well-known/acme-challenge
sed "s/api[.]example[.]com/$SITE/g" deploy/nginx-bootstrap.conf \
  | sudo tee /etc/nginx/conf.d/student.conf >/dev/null
sudo nginx -t && sudo systemctl reload nginx
sudo certbot certonly --webroot -w /var/www/letsencrypt -d "$SITE"
```

Confirm Certbot reports the certificate directory used by the final template. If it has a suffix such as `-0001`, adjust both certificate paths. Keep port 80 open for HTTP-01 renewals.

```bash
sed "s/api[.]example[.]com/$SITE/g" deploy/nginx.conf \
  | sudo tee /etc/nginx/conf.d/student.conf >/dev/null
sudo nginx -t && sudo systemctl reload nginx
sudo install -d /etc/letsencrypt/renewal-hooks/deploy
printf '%s\n' '#!/bin/sh' 'systemctl reload nginx' \
  | sudo tee /etc/letsencrypt/renewal-hooks/deploy/student-nginx >/dev/null
sudo chmod 755 /etc/letsencrypt/renewal-hooks/deploy/student-nginx
sudo systemctl enable --now certbot.timer
sudo certbot renew --dry-run
```

Nginx will return 502 for application requests until Gunicorn starts. It replaces the forwarded protocol and IP headers and rate-limits sensitive authentication paths. Tune the limits for shared IPs. Protect the admin login with additional network restrictions or an identity-aware proxy before serving sensitive data. The example preserves the existing public registration endpoint. Decide whether registration should be restricted before launch.

## 4 · Release a reviewed version

CI runs tests in GitHub Actions when this project is the repository root. Production deployment is a manual action. Choose a unique image tag per reviewed release. The example below assumes your shell is in the directory containing `manage.py`.

For an existing production database, take a snapshot, verify the restore process and review the migration plan before changing the schema. A container rollback cannot reverse a destructive database migration. The following planning commands build a candidate without changing the schema.

```bash
export RELEASE_TAG=lesson19-v1
docker compose -f compose.prod.yaml build web
docker compose -f compose.prod.yaml run --rm web python manage.py check --deploy
docker compose -f compose.prod.yaml run --rm web python manage.py migrate --plan
```

Django may report `security.W005` and `security.W021`. The project starts with a five-minute HSTS policy for the API host only. Review all subdomains, certificate renewals and long-term HTTPS commitments before expanding the policy or requesting browser preload. Do not suppress unrelated warnings.

After the backup and migration review, release the same checkout.

```bash
bash deploy/release.sh "$RELEASE_TAG"
docker compose -f compose.prod.yaml ps
docker compose -f compose.prod.yaml exec web python manage.py createsuperuser
python3 deploy/smoke.py "https://$SITE"
```

Create the administrator only once. The release script builds the tagged image, checks the deployment settings, applies migrations once, waits for container health and exercises the public endpoint. It stops on error. A failed smoke check requires an operator to inspect the running version. Avoid loading demo records in a live database.

## 5 · Operate and recover

```bash
docker compose -f compose.prod.yaml logs --tail=100 web
sudo tail -n 50 /var/log/nginx/student-access.log
sudo tail -n 50 /var/log/nginx/error.log
docker compose -f compose.prod.yaml exec web python manage.py migrate --check
docker compose -f compose.prod.yaml exec web python manage.py flushexpiredtokens
```

Run `flushexpiredtokens` periodically to clear expired Simple JWT blacklist entries. Monitor HTTPS readiness, 5xx frequency, latency, certificate expiry, EC2 disk/memory, RDS storage and connection counts. Restrict log access and avoid logging authentication headers, request bodies or student data.

To revert the application when the database is compatible, select a previous local image tag and start it without rebuilding. Substitute the actual tag. Do not remove the previous image until the new version is stable.

```bash
export RELEASE_TAG=previous-known-good-tag
docker compose -f compose.prod.yaml up -d --no-build --wait web
python3 deploy/smoke.py "https://$SITE"
```

If the schema is incompatible, use a reviewed forward fix or a tested database recovery plan. Restoring an RDS snapshot creates a new instance and can lose writes after the snapshot. Validate data and the new endpoint before switching traffic.

After a temporary AWS exercise, review retained snapshots, storage, allocated IPs and any other billable services. Stopping Compose does not stop AWS billing.

## References

- [Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
- [Django with Gunicorn](https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/gunicorn/)
- [WhiteNoise with Django](https://whitenoise.readthedocs.io/en/stable/django.html)
- [Docker Compose service reference](https://docs.docker.com/reference/compose-file/services/)
- [PostgreSQL TLS on Amazon RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html)

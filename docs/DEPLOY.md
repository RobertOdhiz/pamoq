# Deploy pamoq.com on Ubuntu 24.04 LTS

## First deployment

1. Point the `pamoq.com` A record to the VPS IPv4 address. Add an AAAA record only if the VPS
   serves traffic over IPv6. Allow inbound TCP 80 and 443 for Caddy and keep SSH open for your
   deployment account. Caddy acquires and renews the HTTPS certificate. [Caddy HTTPS requirements](https://caddyserver.com/docs/automatic-https#hostname-requirements)
2. Put the project checkout on a fresh Ubuntu 24.04 LTS VPS. Use the VPS login account that will
   receive deployments, with sudo access for bootstrap. Allow about 4 GB of RAM or RAM plus swap
   for the first build, and disk space for images and your data.
3. On the VPS, copy `.env.prod.example` to `.env.prod`, set its permissions to `0600`, and fill in
   the production credentials from [INTEGRATIONS.md](../INTEGRATIONS.md). Leave the database
   password and master key blank for generation. Set `DATA_REGION` to the VPS region.

From the checkout on the VPS, run one command:

```bash
sudo ./scripts/bootstrap-vps.sh
```

Bootstrap installs Docker when needed, generates the internal secrets, builds the two images, and
starts PostgreSQL, the API, the web app, and Caddy. It verifies HTTPS, the sign-in page, Google sign-in
configuration, and the application and warehouse databases. Persistent data lives in Docker
volumes. Keep ports 80 and 443 free for Caddy.

Bootstrap uses `/opt/pamoq` and puts the invoking login account in the Docker group so it can apply
releases over SSH. Docker group access is equivalent to administrator access on the VPS. On a
rerun, the installed `/opt/pamoq/.env.prod` takes precedence over the checkout copy. [Docker Linux post-install setup](https://docs.docker.com/engine/install/linux-postinstall/)

On the current shared host, `/opt/pamoq/edge.compose.yml` replaces the Caddy overlay. The host
nginx proxy forwards `pamoq.com` to a private listener. New releases start a second web and API
pair on the alternate private port (3000 or 3001), check it, then reload nginx to switch traffic.
The old pair stays available for accepted requests and active jobs; a background retirement task
waits for them before stopping it. PostgreSQL remains running throughout the release. The candidate
skips startup recovery routines while the previous API still owns active work. A failed readiness
check leaves the old pair serving traffic. This overlap requires free memory and a free alternate
port. Database migrations must remain compatible with both application versions during the overlap.

## Deploy on pushes to main

The workflow runs API lint and the complete API suite against PostgreSQL, plus web lint, type checks,
and a production build. Pull requests to `main` run verification. After a push to `main` passes
verification, the workflow builds versioned images, starts them against a disposable PostgreSQL
database, and smoke-tests the built app. The next steps authenticate to the VPS, stage the verified
images, and check the candidate before switching traffic. On the shared host, failed candidates are removed
without switching; the previous containers remain live. Database migrations apply at startup and
are left in place after a failed candidate or rollback.

After bootstrap succeeds, install `scripts/ci-release-ssh.sh` on the VPS as
`/opt/pamoq/bin/ci-release-ssh` with mode `0700`, owned by the deployment user. Generate a
dedicated SSH key and put its public key in that user's `~/.ssh/authorized_keys` with the prefix
`restrict,command="/opt/pamoq/bin/ci-release-ssh"`. Verify that the key can run
`/opt/pamoq/bin/ci-release-ssh check` over SSH with the pinned host key. The runner needs SSH access
to the VPS and the deployment account needs access to the Docker daemon and release directories.

In the GitHub repository under **Settings → Secrets and variables → Actions**, enter:

| Name | Type | Value |
| --- | --- | --- |
| `VPS_SSH_HOST` | Variable | SSH login using the VPS address or origin hostname, such as `deploy@origin.example.com`. |
| `VPS_SSH_PORT` | Variable | Optional SSH port. Defaults to `22`. |
| `VPS_PLATFORM` | Variable | Optional image architecture. Defaults to `linux/amd64`. Set `linux/arm64` for an ARM VPS. |
| `VPS_SSH_PRIVATE_KEY` | Secret | Private key for the dedicated deploy identity. |
| `VPS_SSH_KNOWN_HOSTS` | Secret | The VPS host-key line for the SSH host and port. Verify its fingerprint against the server before saving it. |

Use the output of `sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the VPS to verify the
host key you put in `VPS_SSH_KNOWN_HOSTS`. For a custom port, the known-hosts entry starts with
`[host]:port`. Application credentials stay in `/opt/pamoq/.env.prod`. [GitHub Actions secret setup](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)

## Apply changes to the VPS env file

After editing `/opt/pamoq/.env.prod`, deploy a new release so the new API starts with the updated
environment. Reusing the current release name would collide with the active slot.

The health page reports platform AI availability at `https://pamoq.com/status`. To verify email
delivery after changing Brevo settings, request an email link from the sign-in page and complete it.

## Logs and backups

```bash
cd /opt/pamoq
docker compose --env-file .env.prod --env-file current/images.env \
  -f current/docker-compose.prod.yml -f current/docker-compose.vps.yml logs --tail=100
```

Back up `.env.prod` securely together with the PostgreSQL dump. The master key is needed to restore
encrypted workspace credentials.

```bash
cd /opt/pamoq
umask 077
docker compose --env-file .env.prod --env-file current/images.env \
  -f current/docker-compose.prod.yml -f current/docker-compose.vps.yml \
  exec -T postgres pg_dumpall -U pamoq | gzip > "pamoq-$(date +%F).sql.gz"
```

## Onboarding metrics

Product analytics are off by default. For visits that opt in, the web service logs the first
occurrence of each onboarding step per browser tab, elapsed seconds since the first measured step,
and whether the same tab has opened the demo. Logs contain no account or dataset identifiers,
questions, or answers.

From the repository, set `PAMOQ_WEB_CONTAINER` to the running web container name and pipe its logs to the report.

```sh
docker logs "$PAMOQ_WEB_CONTAINER" --since 7d 2>&1 | python3 scripts/onboarding-report.py
```

The report covers the visits sampled by consent in that log window. A visit that starts before the
window and finishes during it can contribute a later step without a matching visit count. Cross-tab
and cross-device activity is outside these measurements.

## Server-only workspace diagnostics

The app database keeps up to 30 days of workspace diagnostic events. The API deletes expired rows
on startup and hourly. Events include severity, category, a reference ID, and when available a
dataset or connection UUID. Requests are recorded using route templates. Logs omit request
bodies, query strings, credentials, SQL, and data values.

From the VPS, use the API container's database connection to look up a reference shown with a
dashboard error.

```bash
cd /opt/pamoq
docker compose --env-file .env.prod --env-file current/images.env \
  -f current/docker-compose.prod.yml -f current/docker-compose.vps.yml \
  exec -T api python -m pamoq.diagnostic_logs --reference "$PAMOQ_ERROR_REFERENCE"
```

Use `--category connection --level error --hours 24` for recent sync errors. Add
`--workspace UUID` or `--resource UUID` to narrow the results. Run with `--help` for all
categories and filters. Failures before sign-in do not have a verified workspace, so look for
their reference in the API container logs. Database snapshots taken before expiry may still
contain diagnostic rows until those snapshots expire.

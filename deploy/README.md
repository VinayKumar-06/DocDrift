# Run DocDrift on a single host

## Local use

Run `sh start.sh` in the extracted project and open [DocDrift](http://127.0.0.1:8766). The script creates an isolated Python environment and installs the API dependencies if needed. The release includes the web build. Building from Git also needs Node.js 22 and npm. Only source a trusted, locally authored .env file. Use one worker process per SQLite database.

The default installation uses your own computer. No hosting subscription or model key is needed for literal checks. Protect .data/local/master.key independently of database backups. Losing it makes saved keys inaccessible. Removing a connection does not revoke the provider's key.

## Persistent hosting

A single Linux machine with a local persistent volume can serve this app. The Dockerfile builds the client and API together. Use an HTTPS reverse proxy that preserves the incoming Host header. Pass the final public origin in DOCDRIFT_ORIGIN without a trailing slash. Do not expose the internal HTTP port directly. Keep one container and one Uvicorn process. Restrict traffic at the proxy, apply a body limit and set a timeout above 90 seconds. Use a trusted proxy configuration before relying on forwarded IP addresses.

Generate a random 32-byte master key using `openssl rand -base64 32` and put the result in the host secret manager as DOCDRIFT_MASTER_KEY. Keep it stable across restarts. Keep the key out of the volume and source control. Mount /data with write access for UID 10001. Use a public-read-only GitHub token only when higher GitHub request capacity is needed. Check /health after deployment and reopen a report after a restart to verify persistence.

For Docker on a host where DOCDRIFT_ORIGIN and DOCDRIFT_MASTER_KEY are already set, run these commands.

```sh
docker build -t docdrift .
docker volume create docdrift-data
docker run -d --name docdrift --restart unless-stopped -p 127.0.0.1:8766:8766 \
  -v docdrift-data:/data -e DOCDRIFT_ORIGIN -e DOCDRIFT_MASTER_KEY docdrift
```

## Managed hosting option

Render documents [750 free instance hours per workspace per calendar month](https://render.com/docs/free). Its free web services have an ephemeral filesystem and cannot attach a persistent disk. Use local hosting to keep SQLite history without a hosting bill. For a managed installation, use a paid [Render web service with a disk](https://render.com/docs/disks). Check the current price in the dashboard before creating any billable resource.

Connect a private copy of the source repository, choose Docker, use one instance, attach a disk at /data and configure the origin and secret above. Set the health path to /health. If the mount is root-owned, configure its ownership for UID 10001 before starting the service. Enforce request and budget limits at the edge. Neither the container nor a managed service was exercised during the local verification run.

## Model access

Keep LLM_API_KEY unset to allow only per-session provider credentials and rules. Setting a shared server key makes it available to anyone with access to the app. Set an account-side spending cap and restrict public access. DOCDRIFT_DAILY_CALLS limits accepted shared-model jobs, not money or token counts. Confirm the provider's retention terms before sending code. Only use an operator-controlled HTTPS destination for custom models. Permit egress only to GitHub and the selected providers.

# Security policy

Please report vulnerabilities privately through [GitHub security advisories](https://github.com/VinayKumar-06/DocDrift/security/advisories/new). Include the affected version, the smallest safe reproduction, expected behavior and impact. Please use invented credentials in reproductions. If the private form is unavailable, open an issue asking for a private contact channel with no vulnerability details.

Security fixes target the latest release and the main branch. Revoke exposed tokens at the provider immediately. Removing a connection from DocDrift only removes the local copy.

## Boundaries to preserve

- A PR link identifies a public GitHub pull request. Never run its contents or follow an arbitrary URL taken from a patch.
- Treat README text, patches and model output as untrusted. Keep citations tied to the fetched snapshot.
- Keep the publisher on a trusted default-branch commit. Restrict the GitHub environment to that branch. Keep model keys out of the notification workflow.
- Never commit the database, master key, environment file or browser session. Store backups and encryption keys separately.
- Model-assisted checks transmit repository content to the chosen provider. Use rules mode to avoid that transfer.

Read the [deployment guide](deploy/README.md) before allowing external access.

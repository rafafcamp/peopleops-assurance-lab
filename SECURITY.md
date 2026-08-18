# Security and privacy

PeopleOps Assurance Lab is a local portfolio demonstration, not a production security
product. Use synthetic data only. Do not enter real employee information, customer data,
credentials, or confidential business records.

## API keys

The offline demonstration works without an API key. Optional Groq and OpenAI keys belong in
`.streamlit/secrets.toml` or the local terminal environment. The secrets file, local database,
virtual environment, and common editor backups are excluded from Git. Never commit a real
key. Every person who tests a hosted provider should use their own account and key.

If a key is ever committed, revoke it at the provider immediately, create a replacement, and
remove the exposed value from the repository history before publishing.

## Reporting a problem

For a public repository, use a private GitHub security advisory rather than opening an issue
that contains secrets or sensitive details.

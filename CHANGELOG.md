# Changelog

## [Unreleased]

### Security
- **HTTP mode no longer listens on every network interface without a password.** The default address is
  `127.0.0.1`; any other address needs `MCP_AUTH_TOKEN` (or an explicit `MCP_ALLOW_UNAUTHENTICATED=true`).
  Docker and Cloud Run users must set one of them. Localhost mode also rejects foreign `Host` headers.
- **`MCP_READ_ONLY=true`** registers only tools that cannot change anything remotely.
- All tools carry MCP annotations (`readOnlyHint`, `destructiveHint`).
- Locked libraries with published security fixes were updated (checked with `deps-mcp`).
- These now return a preview until called with `confirm=true`: `github_delete_repo`, `github_delete_branch`, `github_delete_file`, `github_merge_pr`, `github_delete_release`, `github_delete_gist`.
- README install commands use this repository. `uvx github-mcp` installs an unrelated PyPI package.

### Fixed
- **`github_protect_branch` wiped existing protection.** It now reads the current rule and preserves required
  status checks, push restrictions, dismissal restrictions, linear history, and similar settings, changing only
  the review count and admin enforcement. Permission errors stop the update instead of overwriting.
- **GitHub Enterprise clone URLs pointed at github.com.** SSH and HTTPS clone URLs (and Actions run links) use the
  host of the configured API URL, including GHE Server (`/api/v3`) and GHE Cloud (`api.<org>.ghe.com`).
- File paths, branch names, tag names, and compare refs are URL-encoded (spaces, `#`, `%` etc. now work).
- `github_get_file` fetches files over 1 MB through the raw media type, summarises binary files instead of
  printing garbage, and truncates very large text with a clear marker.
- Rate limits: primary and secondary rate-limit rejections are retried once when the wait is 90 s or less;
  longer waits are reported instead of slept through.
- Author email typo in file headers.

### Added
- `tests/test_github_bugfixes.py`: 11 regression tests against a fake GitHub API.

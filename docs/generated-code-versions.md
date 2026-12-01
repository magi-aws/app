# Version control for generated Terraform

## Scope and flow

The Terraform output's **Version history** uses real Git commits and unified diffs.
It tracks code generated for a conversation, independently of the application source
repository. There are no Git remotes, pushes, deployments or cloud storage writes.

```mermaid
flowchart LR
  Success[Engine run succeeds] --> Sync[Assistant synchronizes completed run]
  Sync --> Capture[CodeVersions.capture_ready]
  Capture --> Filter[Allowlist + UTF-8 + size check]
  Filter --> Port[VersionStore.save]
  Port --> Git[LocalGitVersionStore]
  Git --> Equal{Source tree changed?}
  Equal -->|yes| Commit[Commit on main with Run-ID trailer]
  Equal -->|no| Existing[Return existing commit]
  Commit --> UI[History / source / diff]
  Existing --> UI
  Capture -->|storage failure| Notice[Keep successful output; explicit save can retry]
```

Automatic capture happens on application synchronization, including when a completed
conversation is reopened. It is not an engine completion event worker. It records
the current successful run; runs never observed by the application are not promised
to have been versioned. Saving unchanged bytes creates no extra commit, including
when an unchanged tree comes from a different run.

## Storage contract

`VersionStore` is the replacement boundary: `history`, `save`, `read`, `diff`.
`LocalGitVersionStore` defaults to `<conversation-database-directory>/code-versions`.
Override with `IAC_VERSION_DIRECTORY`. One private Git repository per conversation
uses a single `main` branch; commit messages include a `Run-ID` trailer.

Only `main.tf`, `main.tf.json` and `README.md` can be saved. At least one Terraform
source file is required, UTF-8 is validated and total source size is limited to
4 MiB. Engine bytes are stored unchanged. Switching EN/VI translates controls and
dates, never code, identifiers or diff contents. Generation templates use English.

Git runs as fixed argument arrays with a 10-second command timeout, global/system
Git config ignored, hooks/signing/external diff/text conversion disabled, fixed
identity and no line-ending conversion. Commit IDs must be 40 lowercase hex
characters and are resolved within that conversation's repository. Raw Git stderr
and host paths are not returned. Git CLI must be installed on the backend host.

The local adapter serializes operations per conversation within one process. Deploy
it with one application worker and persistent local storage. Multi-process/multi-host
coordination, remote durability, retention, encryption/backups and Supabase Storage
are not implemented. The conversation database (SQLite or PostgreSQL) and Git directories must be backed up
together. Replacing storage requires preserving commit/history semantics behind the
port; adding Supabase Auth does not require Supabase Storage.

## APIs

All routes require the application's configured authentication. Supabase mode checks
conversation ownership first; normal users can use code history for their own chats.

| Method and route | Result |
| --- | --- |
| `GET /api/v1/conversations/{id}/versions` | `branch`, `storage`, newest 100 version metadata records |
| `POST /api/v1/conversations/{id}/versions` | Explicit save, body `{ "expected_run_id": "<32-hex>" }`; result `version`, `created` |
| `GET /api/v1/conversations/{id}/versions/{commit}` | Saved `files` keyed by filename |
| `GET /api/v1/conversations/{id}/versions/diff?target=<sha>&base=<sha>` | Unified Git diff; omit base to compare with empty tree |

`CODE_NOT_READY` and `STALE_CONVERSATION` return 409; invalid/missing commits return
404; unavailable Git/storage returns a safe 503. Automatic capture failures do not
turn a successful generation into a failed run. The snapshot includes a safe
`code_version_error` when capture fails. A manual save validates the expected current
run, avoiding a stale browser saving a different run by accident.

The UI supports version/base selection, added/removed counts, line gutters, source
file selection and clear empty/loading/error states. History is inspection only:
restore, merge, branches, editing, collaboration and deployment are not implemented.
See [tests](testing.md) for real-Git, HTTP and browser coverage.

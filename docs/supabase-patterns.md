# Supabase patterns applied to this codebase

This records the adaptations from Supabase's public design-system documentation and
backend contracts. The application remains React/Vite + FastAPI with SQLite or PostgreSQL conversations and an
optional generation engine. No Supabase Database/Storage migration is part of this work.

| Public reference | Application adaptation |
| --- | --- |
| [Studio layout](https://supabase.com/design-system/docs/ui-patterns/layout) | Compact page/panel headers, content-appropriate widths, fewer nested card borders; code/cost use more space |
| [Navigation](https://supabase.com/design-system/docs/ui-patterns/navigation) | Output tabs/history have hash URLs, reload and Back/Forward behavior, and consistent localized browser titles |
| [Copywriting](https://supabase.com/design-system/docs/copywriting) | Visible Download Terraform ZIP action; Results / Kết quả on mobile; clear generated/pending labels |
| [Forms](https://supabase.com/design-system/docs/ui-patterns/forms) | Field-local validation, accessible error associations and focus; submission errors remain near actions |
| [Empty states](https://supabase.com/design-system/docs/ui-patterns/empty-states) | Zero-result telemetry keeps filters and provides a reset; obsolete trace details disappear |
| [Typography](https://supabase.com/design-system/docs/typography) | Self-hosted Inter for UI, readable monospace source, compact type hierarchy |
| [Color usage](https://supabase.com/design-system/docs/color-usage) | Shared semantic surface/border/focus/status roles with the requested blue accent and semantic dark/light theme tokens |
| [Cached JWT claims](https://supabase.com/docs/reference/javascript/auth-getclaims) | Optional RS256/ES256 public-key verification; bounded discovery/cache; live legacy/admin lookup |
| [Auth middleware source](https://github.com/supabase/auth/blob/master/internal/api/middleware.go) | Trusted request identity context and fresh privileged identity checks; subject consistency before granting access |
| [Row-level security](https://supabase.com/docs/guides/database/postgres/row-level-security) | Ownership predicates enforced at SQL read/write boundaries and owner-scoped engine-resource existence checks |

The SQL adaptation is application-level authorization in both SQLite and PostgreSQL,
with owner predicates at read/write boundaries. Database-native PostgreSQL RLS is
not enabled; direct client access to tables would need a separate RLS policy.
JWT verification uses the maintained PyJWT cryptography library rather than custom
signature code. Its optional configuration and revocation limits are documented in
[Auth](auth.md). The default remote mode remains available without the crypto extra.

Tracing remains admin-only with explicit sample layouts until a live data adapter is
connected. The public waterfall design is a reference for that later integration;
these changes do not fabricate engine spans or expose private model reasoning.

The access-error repair restores the application's backend for the Vite proxy and
adds a read-only foreground readiness check. It does not disable configured auth or
automatically replay generation/cost mutations. See [UI behavior](workspace-ui.md),
[system flows](system-flows.md) and [coverage](testing.md).

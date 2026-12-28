# Workspace UI and service states

Open `/` for the live assistant workspace. Use `npm run dev` and visit `/?demo=console` to view the sample Operations Console. Production builds exclude the demo and its styles. The console tests build a separate demo in a temporary directory.

Chat sends display the outgoing user message immediately and clear the composer
before waiting for the backend. A pending indicator and reply status distinguish
submission from the confirmed transcript. Server refreshes do not duplicate the
optimistic message; failed sends restore their text and attachments, retaining the
existing idempotency key for a manual retry. The compact composer grows with text,
and user bubbles omit the redundant visible speaker label.

## Operations Console components

The project-first Operations Console uses four free MIT components from
[Arc UI](https://uiarc.dev/): Command Palette, Dialog, Segmented Control and Toast.
Their local source and license are under `frontend/src/components/arc/`; the shipped
license is `public/assets/licenses/uiarc-MIT.txt`. See the component directory's
README for upstream registry links and local adaptations.

Ctrl/Cmd+K opens project, page and action search, including while a filter input is
focused. `/` opens it outside editable fields. Search uses grouped ranked results,
arrow keys, Home/End and Enter. Escape or clicking outside closes the modal and
restores focus. Project creation, resource addition, draft review and run details
use focus-trapped dialogs. Canvas/List uses a sliding selection with arrow-key
navigation. Toast feedback can be dismissed and expires after 4.5 seconds.

New controls use EN/VI labels, the console's light/dark colors and reduced-motion
preferences. Theme variables are scoped to the console. Project creation and
resource review retain the console's local demo behavior. Creating a project uses
the region selected in the dialog. `frontend/tests/console.test.mjs` covers these
interactions, modal focus, localized dark mode and widths from 320 to 1440px.

## Design and navigation

The UI keeps MAGI blue (`--primary: #0866ff`, hover `#0758d9`) over neutral gray
surfaces with locally served Inter, compact controls and shared semantic status colors.
The console layout references [Langfuse's trace explorer](https://langfuse.com/docs/observability/overview),
the public [Cloudflare Kumo sidebar](https://kumo-ui.com/components/sidebar/),
[command palette](https://kumo-ui.com/components/command-palette/) and
[Supabase layout](https://supabase.com/design-system/docs/ui-patterns/layout) /
[empty states](https://supabase.com/design-system/docs/ui-patterns/empty-states).
The live authenticated Cloudflare/Supabase dashboards were not available in this
workspace; public design-system documentation and dashboard examples informed the UI.

Conversation and Results share a bordered workspace with a single vertical divider
on desktop, giving diagrams and code more width. Panel headers distinguish planning
from reviewing outputs. Starter rows use small compute/storage/advice icons; choosing
one still only fills the composer. The empty architecture shows a decorative cloud
and two resource icons, with explicit not-generated copy and a focus action for chat.
Observability uses compact status badges, divided metric cells and consistent table
borders. Light/dark modes share geometry, and the mobile panel selector preserves drafts.

Desktop navigation collapses to an icon rail and peeks on hover/focus without moving
content. Mobile uses a navigation drawer and Conversation/Results selector. Hash
routes preserve output tabs and Observability subpages across reload/back/forward. `/` and Ctrl/Cmd+K
open local quick search; `t` then `s` toggles the sidebar. Plain shortcuts do not
interrupt input fields. Search supports arrows/Enter/Escape and restores focus.
View selectors support Left/Right/Home/End. Preferences use browser localStorage.
Output routes include `#/assistant/terraform`, `#/assistant/terraform/history`,
`#/assistant/checklist` and `#/assistant/cost`. Mobile adds `?panel=conversation`
when returning to chat. These routes select a view of the browser's current saved
conversation; they do not identify or grant access to another user's conversation.
Browser titles follow `<view> | <surface> | MAGI-AWS` and update with EN/VI.
The output panel retains its selected view across generation changes. Mobile calls
it Results / Kết quả. Page and panel headers are compact; dense code and cost views
receive more horizontal space. Surface, border, focus and status roles are shared
with a lighter blue accent on dark surfaces for contrast.

Appearance supports Light, Dark and System. The choice persists in `magi.theme`;
system mode follows operating-system changes. Theme tokens cover panels, inputs,
code/diffs, monitoring and service states. `index.html` applies the saved choice
before React mounts. Inter is self-hosted under its bundled OFL license and
includes Vietnamese; source/diffs retain monospace. Buttons have hover, focus and
pressed feedback; starter rows remain editable suggestions. Reduced-motion
preferences suppress animation. Narrow and short viewports keep the composer
reachable, and tables/source own their scrolling.

Auth validation uses translated field-level errors with `aria-invalid`, described-by
messages and focus on the first invalid field. Submission failures remain by the
action button. Filtered telemetry keeps its controls and offers Clear filters;
filtered-out trace details are cleared.

Starter prompts edit the composer rather than silently starting work. Buttons name
actual actions and outputs: describe requirements, review generated Terraform,
inspect Architecture/Checklist, calculate cost and compare generated-code versions.
Connections display actual server-managed configuration. Monitoring sample data is
explicitly labelled and never presented as live production activity.

## English and Vietnamese

`I18nProvider` stores `magi.language`, defaults from browser language and updates
`html.lang`. The topbar and auth page offer EN/VI. UI copy is translated through
`lib/i18n.tsx` and `locales/vi.ts`; dates/numbers use the selected locale. Unknown
messages fall back to English. User text, saved prompts, assistant free-form replies,
resource identifiers, Terraform and Git diffs are preserved verbatim; changing the
interface language does not translate past conversation content or invoke an LLM.
Structured progress, questions and known result/error copy use UI translations.

Add English source keys and Vietnamese translations together for new UI controls.
Keep select option values/API enum values stable when changing their visible labels.
Do not run translation on code, source filenames, user prompts or provider errors.

## Connection lifecycle

`AuthProvider` first loads public auth configuration. When Supabase is enabled it
restores a session or shows account flows. After that, `useBackendConnection` checks
`/api/v1/ready` with an eight-second timeout. Initial loading gets a dedicated screen;
after a successful connection, later failures use a banner and preserve the open
workspace and editable draft.

Healthy readiness repeats every 30 seconds. Transient failures back off from 5 to
30 seconds and honor `Retry-After` (API parsing caps it at five minutes). Access
errors do not repeat on a timer. Returning focus to a visible tab rechecks readiness,
allowing a stale access notice to recover after a corrected backend restart. This
rechecks the backend policy and grants no access on its own. Rate-limit cooldowns
are respected by focus/visibility checks. Online events and Try again trigger a
read-only check. Relevant API failures notify the connection hook; generation,
messages and pricing mutations are never automatically replayed. Auth configuration
fetch failures also receive a retry screen and a read-only retry.

`ServiceState` supports page/panel/banner variants for connecting, offline,
unavailable, not-ready, maintenance, unauthorized, forbidden, rate-limited, timeout,
missing-item, server and render failures. It shows safe HTTP/reference details rather
than upstream response bodies. `LoadingState` supplies accessible skeleton states.
`AppErrorBoundary` provides a reload action for React render failures.

Architecture/source/resources/cost and version history keep failure/retry local to
the affected output where possible. Switching run or artifact paths clears previous
source/diagram while the next one loads. An empty architecture explains what to do
next; it does not display an example as if it were a generated result.

## Hosting fallback and limits

`frontend/public/unavailable.html` is a standalone bilingual retry page with inline
styling and no application-bundle dependency. The build copies it to `dist`; FastAPI
serves it at `/unavailable.html`. A reverse proxy/CDN must be configured separately
to return this page on origin failure. Creating the file alone cannot configure that
hosting behavior. It has not been deployed.

Drafts live only in memory, separated per chat. Reload, logout and render recovery
can clear unsent drafts; saved server conversations remain available. The responsive
browser tests cover narrow, tablet, desktop and short screens, plus Vietnamese copy
and code diff overflow. See [testing](testing.md).

The shell owns the viewport; `#root` is positioned to contain absolute accessible
labels. The body cannot grow from labels in long admin pages. Overview, results and
chat each own their scrolling, with no blank document region beneath the app.
The Studio layout adaptation uses compact breadcrumb chrome, content-specific
widths, fewer nested frames and progressive disclosure for cost assumptions.

## Output navigation, diagrams and cost

Visited output tabs stay mounted for the current run. Switching between Architecture,
Terraform, Checklist and Monthly cost preserves each tab's scroll position, the
diagram selection and zoom, and unsaved usage fields. Selecting a different run
creates a new output workspace so artifacts and drafts cannot leak between runs.
Reload still discards unsaved usage; calculated scenarios remain on the server.
All output tabs use the same chat/results column proportions, including above
1250px. Selecting a tab changes its underline and color without changing the label
width. The diagram bridge handles resizing once: returning to a tab at the same
size preserves zoom; changing the available size fits the diagram again. The Fit
control explicitly resets zoom even when the container dimensions have not changed.
The viewer receives percentage dimensions explicitly so its own initialization
cannot replace the responsive canvas with a fixed desktop width. Fit is checked
against visible resources inside the iframe after shrinking from desktop to mobile.

The local Draw.io preview initially shows the cloud, VPC, subnets, compute, storage
and gateways. **Show configuration** reveals route tables, security groups and their
Terraform-reference arrows. All resources remain in the selector and inspector;
selecting a hidden configuration resource reveals it. The original `.drawio` download
retains the full editable hierarchy. New diagrams put container cells before
connectors and foreground resources so larger boundaries sit behind smaller shapes.

Choose PNG, SVG or Draw.io in **Export format**. PNG/SVG exports render the current
overview/configuration view locally, independent of preview zoom and highlights.
PNG uses up to 2× resolution with a 4096-pixel maximum side and a white background.
**Copy image** writes PNG through the browser clipboard API; a secure context and
browser permission are required. If copying is unavailable or denied, the interface
offers PNG download. No diagram is sent to an external conversion service.

Monthly cost uses a resource list instead of a horizontally scrolling spreadsheet.
Usage fields align within each row; narrow layouts stack prices under their resource.
**Refresh estimate** recalculates the current usage scenario. Price requests have
bounded waits and a local retry state; a pricing outage does not mark the whole
workspace disconnected. Retrying an uncertain request retains its idempotency key
and entered usage. Changing runs aborts the browser request and ignores stale replies.
The public provider caches catalogs for six hours and shares a catalog fetch across
resource lines, including failed fetches within one calculation. Partial estimates
explicitly point to excluded charges rather than presenting a complete bill.
Price availability notices are localized and leave backend configuration to the
administrator. Public AWS pricing does not require an AWS account login; the optional
Calculator provider has its own server-side account requirements.

Choice cards contain catalog facts such as region IDs and CPU/RAM. With an engine
model configured, clarification wording is generated from the actual request,
ordered answers, extracted facts and those choices. The model can change only
the prompt and explanation; field IDs, schemas, labels and answer values stay under
workflow control. This applies to website and generic infrastructure questions.
Fixture mode and model failures retain generic wording and expose
`presentation_source` as `fixture` or `fallback`. No workload-specific example or
fixed user count is inserted into all sizing questions.

The Inter font is preloaded. Identity/readiness checks reserve the workspace layout
without exposing saved conversation content before authentication. The canvas has a
stable responsive height, defers its first render while hidden, and coalesces resize
updates into animation frames. Output/chat scrolling reserves scrollbar space.
These changes reduce layout movement; they do not remove the network work required
on a full reload.

## Context and memory

The Assistant header opens Context. Users can inspect the owned conversation's
durable goal and decisions, then explicitly save account preferences in Saved for
you when signed in. It never shows internal reasoning. Input remains limited to
8,000 characters even while a generation question is pending, so a complete new
requirement is not silently cut to a short answer. See
[conversation and account memory](conversation-memory.md).

When an app model is connected, Context also shows the interpreted requirement and
details still to confirm. The original goal remains visible separately. Extracted
facts quote user messages, and the model's interpretation does not grant tool access.
Outside-topic messages receive a scope notice and preserve the existing project.
The offline fixture does not provide general semantic topic classification.

## Configured traffic paths

New public website diagrams show Internet/clients outside AWS, with blue arrows
through the Internet Gateway to EC2. Labels identify the ingress protocol/port;
arrowheads in both directions represent a request and its stateful reply.
These paths remain visible with configuration details hidden and in SVG/PNG exports.
Dashed configuration references still appear through Show configuration.

The exporter requires an explicit public IPv4 address, subnet/route-table
association, default route to an Internet Gateway in the same VPC, and an attached
security group allowing public TCP ingress. Evidence references are included in
`graph.json`. This is configuration inference, not a live connectivity check:
custom network ACLs, host firewalls and application listeners are not evaluated.
Isolated templates have no Internet traffic arrows. A co-located S3 bucket does
not imply an EC2/S3 data path. Internet is a diagram context node, not an AWS
resource that can be inspected through Resource details.

Stored historical runs retain their immutable diagrams and manifest hashes;
generate a new run to obtain the new traffic diagram.

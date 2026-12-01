import { useEffect, useState, type ReactNode } from 'react';
import { getOperations, type OperationsSnapshot } from './api';
import { Icon, type IconName } from './Icon';
import { errorMessage } from './run-state';
import { OperationsViews, type OperationsView } from './OperationsViews';

const actions: Record<string, string> = {
  advise: 'AWS advice', generate: 'Terraform generation', answer: 'Clarification answer',
  inspect: 'Terraform inspection', cost: 'Monthly cost', error: 'Assistant error',
};

function duration(value: number | null) {
  if (value === null) return '—';
  return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
}

function ServiceCard({ icon, title, subtitle, status, tone = 'neutral', description, href, children }: {
  icon: IconName; title: string; subtitle: string; status: string; tone?: 'neutral' | 'green' | 'amber';
  description: string; href?: string | null; children: ReactNode;
}) {
  return <article className="service-card">
    <header><span className={`service-symbol tone-${tone}`}><Icon name={icon} size={23} /></span>
      <div><h3>{title}</h3><p>{subtitle}</p></div><span className={`service-status tone-${tone}`}><i />{status}</span></header>
    <p className="service-description">{description}</p>
    <footer>{href ? <a href={href} target="_blank" rel="noreferrer" className="service-link">Open dashboard <Icon name="external" size={15} /></a>
      : <span className="service-no-link">Dashboard not linked</span>}
      <details><summary>Connection details</summary><div>{children}</div></details>
    </footer>
  </article>;
}

export function Observability({ onOpenConversation, onAssistant }: {
  onOpenConversation: (id: string) => void; onAssistant: () => void;
}) {
  const [data, setData] = useState<OperationsSnapshot>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const [expanded, setExpanded] = useState<string | null>(null);
  const [view, setView] = useState<OperationsView>('overview');
  const [preview, setPreview] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    void getOperations(controller.signal).then((value) => {
      if (!controller.signal.aborted) setData(value);
    }).catch((problem) => { if (!controller.signal.aborted) setError(errorMessage(problem)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [refresh]);
  const engine = data?.engine.report;
  const traces = engine?.langfuse;
  const events = data?.events.filter((event) => {
    const matches = `${event.conversation_id} ${event.run_id ?? ''} ${event.action} ${actions[event.action] ?? ''} ${event.error_code ?? ''} ${event.source}`
      .toLowerCase().includes(query.toLowerCase().trim());
    return matches && (filter === 'all' || (filter === 'errors' ? Boolean(event.error_code) : event.action === filter));
  }) ?? [];
  const unavailable = data?.engine.error?.code;

  return <main className="operations-page" aria-labelledby="operations-title">
    <header className="operations-heading">
      <div><p className="eyebrow"><span />WORKSPACE OPERATIONS</p><h1 id="operations-title">A clearer view of every run.</h1>
        <p>Follow the activity. Check your connections. Understand the result.</p></div>
      <button className="button secondary" disabled={loading} onClick={() => setRefresh((value) => value + 1)}>
        <Icon name="refresh" size={17} />{loading ? 'Refreshing…' : 'Refresh status'}</button>
    </header>
    <nav className="operations-tabs" aria-label="Observability views">{([
      ['overview', 'Overview', 'layers'], ['traces', 'Traces', 'traces'], ['metrics', 'Metrics', 'activity'],
      ['logs', 'Logs', 'terminal'], ['connections', 'Connections', 'server'],
    ] as const).map(([id, label, icon]) => <button key={id} aria-current={view === id ? 'page' : undefined} onClick={() => setView(id)}><Icon name={icon} size={17} />{label}</button>)}</nav>
    {view !== 'overview' && view !== 'connections' && <div className={`preview-banner ${preview ? 'is-preview' : ''}`}>
      <div><Icon name={preview ? 'layers' : 'activity'} size={19} /><p><strong>{preview ? 'Design preview · sample data' : 'Data source not connected'}</strong>
        <span>{preview ? 'Synthetic records for reviewing the screen. No live telemetry is displayed.' : 'The screen is ready for a future telemetry data source.'}</span></p></div>
      <button className="button secondary" onClick={() => setPreview((current) => !current)}>{preview ? 'Show empty state' : 'Preview sample data'}</button>
    </div>}
    {error && <p className="operations-error" role="alert">{error} {data && 'Showing the last loaded overview.'}</p>}
    {!data && loading && <div className="operations-loading" role="status"><Icon name="activity" />Loading workspace activity…</div>}
    {view !== 'overview' && <OperationsViews view={view} data={data} preview={preview} onPreview={() => setPreview(true)} />}
    {data && view === 'overview' && <>
      <section className="operations-stats" aria-label="Workspace activity summary">
        <article><span><Icon name="chat" size={17} />Conversations</span><strong>{data.summary.conversations.toLocaleString()}</strong><small>Saved in this app</small></article>
        <article><span><Icon name="traces" size={17} />Assistant decisions</span><strong>{data.summary.decisions.toLocaleString()}</strong><small>Recorded routing actions</small></article>
        <article><span><Icon name="shield" size={17} />Action errors</span><strong>{data.summary.errors.toLocaleString()}</strong><small>From saved decision records</small></article>
        <article><span><Icon name="activity" size={17} />Average action time</span><strong>{duration(data.summary.average_route_ms)}</strong><small>Routing and tool handoff</small></article>
      </section>

      <section className="connections-section" aria-labelledby="connections-title">
        <div className="operations-section-head"><div><h2 id="connections-title">Your observability stack</h2><p>Configuration reported by the app and generation engine.</p></div>
          <span className="observed-time">Updated {new Date(data.observed_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span></div>
        <div className="service-grid">
          <ServiceCard icon="traces" title="Langfuse" subtitle="Generation tracing"
            status={traces ? traces.configured ? 'Enabled' : 'Not configured' : 'Not reported'} tone={traces?.configured ? 'green' : 'neutral'}
            description={traces?.configured ? 'The engine exports run summaries. Delivery and per-model spans are not verified here.'
              : 'Connect Langfuse on the engine to review generation run summaries in your trace workspace.'} href={data.dashboards.langfuse}>
            <p>Enable the engine’s Langfuse adapter with its server-side keys. This adapter currently exports run summaries.</p>
            <p>Dashboard link: <code>IAC_LANGFUSE_DASHBOARD_URL</code> on the app backend.</p>
          </ServiceCard>
          <ServiceCard icon="activity" title="Metrics" subtitle="OpenTelemetry · Prometheus"
            status={engine?.metrics.configured ? 'Enabled' : 'Not instrumented'}
            description="Request, worker and model metrics need an exporter. The counters above come from saved app decisions."
            href={data.dashboards.metrics}>
            <p>No metrics exporter is included in the current engine. A dashboard link alone does not enable collection.</p>
            <p>Dashboard link: <code>IAC_METRICS_DASHBOARD_URL</code> on the app backend.</p>
          </ServiceCard>
          <ServiceCard icon="terminal" title="Logs" subtitle="Operational diagnostics" status={data.dashboards.logs ? 'Link configured' : 'Not linked'}
            description="Use your log viewer for service logs. Saved assistant decisions are available in the activity list below."
            href={data.dashboards.logs}>
            <p>Log streaming is not connected to this app. Link your existing log viewer with <code>IAC_LOGS_DASHBOARD_URL</code>.</p>
          </ServiceCard>
          <ServiceCard icon="database" title="Data storage" subtitle="Conversations & run context" status="SQLite · local"
            description="Conversations persist in the app database. PostgreSQL is planned for the production data layer.">
            <p>App storage: <strong>{data.app.storage}</strong>. Engine storage: <strong>{engine?.storage ?? 'Not reported'}</strong>.</p>
            <p>PostgreSQL migration has not been implemented. The app and engine retain separate ownership of their data.</p>
          </ServiceCard>
        </div>
      </section>

      <section className="engine-strip" aria-label="Generation engine status">
        <span className={`engine-symbol ${engine ? 'is-ready' : ''}`}><Icon name="server" size={23} /></span>
        <div className="engine-name"><h2>Generation engine</h2><p>{engine ? 'Reporting configuration' : data.engine.mode === 'disabled' ? 'Connect an engine to enable generation.'
          : unavailable === 'ROUTE_NOT_FOUND' ? 'This engine does not expose observability status yet.' : 'The engine could not report its status.'}</p></div>
        <dl><div><dt>Connection</dt><dd>{data.engine.mode === 'http' ? 'HTTP service' : data.engine.mode === 'embedded' ? 'Embedded' : 'Disabled'}</dd></div>
          <div><dt>Model</dt><dd>{engine?.provider ?? 'Not reported'}</dd></div>
          <div><dt>Validation</dt><dd>{engine?.validation ?? 'Not reported'}</dd></div></dl>
      </section>

      <section className="activity-section" aria-labelledby="activity-title">
        <div className="operations-section-head"><div><h2 id="activity-title">Assistant activity</h2><p>The latest {data.events.length} saved decisions. These are local records, not Langfuse traces.</p></div>
          <span className="activity-count">{data.summary.decisions} total</span></div>
        <div className="activity-toolbar">
          <label className="activity-search"><Icon name="search" size={18} /><span className="visually-hidden">Search activity</span>
            <input placeholder="Search action, ID or error…" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
          <label><span className="visually-hidden">Filter activity</span><select value={filter} onChange={(event) => setFilter(event.target.value)}>
            <option value="all">All activity</option><option value="errors">Errors only</option><option value="generate">Generation</option>
            <option value="advise">Advice</option><option value="inspect">Inspection</option><option value="cost">Monthly cost</option></select></label>
        </div>
        {events.length > 0 ? <div className="activity-list">{events.map((event, index) => {
          const key = `${event.conversation_id}:${event.at}:${index}`;
          const id = `activity-${index}`;
          const status = event.error_code ? 'Error' : event.warning_code ? 'Needs review' : 'Success';
          return <article className="activity-item" key={key}>
            <button className="activity-row" aria-expanded={expanded === key} aria-controls={id} onClick={() => setExpanded(expanded === key ? null : key)}>
              <span className={`activity-symbol ${event.error_code ? 'has-error' : ''}`}><Icon name={event.action === 'generate' ? 'layers' : event.action === 'cost' ? 'wallet' : 'chat'} size={18} /></span>
              <span className="activity-action"><strong>{actions[event.action] ?? event.action}</strong><small>{event.source} · {new Date(event.at).toLocaleString()}</small></span>
              <span className={`event-outcome ${event.error_code ? 'is-error' : event.warning_code ? 'is-warning' : ''}`}>{status}</span>
              <span className="activity-duration">{duration(event.elapsed_ms)}</span><Icon name="chevron" size={15} />
            </button>
            {expanded === key && <div className="activity-detail" id={id}>
              <dl><div><dt>Conversation</dt><dd><code>{event.conversation_id}</code></dd></div>
                {event.run_id && <div><dt>Generation run</dt><dd><code>{event.run_id}</code></dd></div>}
                {event.error_code && <div><dt>Error</dt><dd><code>{event.error_code}</code></dd></div>}
                {event.warning_code && <div><dt>Warning</dt><dd><code>{event.warning_code}</code></dd></div>}</dl>
              <button className="button secondary" onClick={() => onOpenConversation(event.conversation_id)}>Open conversation <Icon name="arrow" size={15} /></button>
            </div>}
          </article>;
        })}</div> : <div className="activity-empty"><span><Icon name="traces" size={28} /></span>
          <h3>{data.events.length ? 'No matching activity' : 'Your activity starts with a conversation.'}</h3>
          <p>{data.events.length ? 'Try another search or filter.' : 'Ask an AWS question or generate Terraform. Recorded decisions will appear here.'}</p>
          <button className="button secondary" onClick={() => data.events.length ? (setQuery(''), setFilter('all')) : onAssistant()}>
            {data.events.length ? 'Clear filters' : 'Go to assistant'}<Icon name="arrow" size={15} /></button></div>}
      </section>
      <p className="operations-footnote"><Icon name="shield" size={15} />This overview contains operational metadata. Provider keys and raw conversations are never included.</p>
    </>}
  </main>;
}

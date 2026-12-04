import { useI18n } from '../../lib/i18n';
import { useEffect, useState, type ReactNode } from 'react';
import { getOperations, getSystemStatus, type OperationsSnapshot, type SystemHealth } from '../../lib/api';
import { Icon, type IconName } from '../../components/Icon';
import { errorMessage } from '../../app/run-state';
import { OperationsViews, type OperationsView } from './OperationsViews';
import { navigateViewKeys, operationViews } from '../../app/navigation';
import { LoadingState, ServiceState } from '../../components/ServiceState';

const actions: Record<string, string> = {
  advise: 'AWS advice', generate: 'Terraform generation', answer: 'Clarification answer',
  inspect: 'Terraform inspection', cost: 'Monthly cost', error: 'Assistant error',
};

function duration(value: number | null) {
  if (value === null) return '—';
  return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
}

const healthLabels = { up: 'Operational', down: 'Unavailable', not_configured: 'Not configured', unverified: 'Not verified' };
const healthIcons: Record<string, IconName> = { backend: 'server', storage: 'database', engine: 'layers', model: 'sparkles', langfuse: 'traces', metrics: 'activity', logs: 'terminal' };

function SystemStatus({ health, stale }: { health: SystemHealth; stale: boolean }) {
  const { t, locale } = useI18n();
  return <section className="system-health" aria-label={t("Live system status")}>
    <header className="system-health-heading"><div><h2>{t("Live system status")}</h2>
      <p>{t("Backend checks refresh every 30 seconds while this page is visible.")}</p></div>
      <span className={`health-badge ${stale ? 'health-unverified' : `health-${health.status}`}`} role="status">
        {stale ? t("Status out of date") : health.status === 'healthy' ? t("Systems responding") : t("Needs attention")}</span>
    </header>
    <div className="system-checks">{health.checks.map((check) => <article key={check.id} className="system-check" data-system={check.id} data-status={check.status}>
      <strong><Icon name={healthIcons[check.id] ?? 'server'} size={18} />{t(check.name)}</strong>
      <span className={`health-badge health-${stale ? 'unverified' : check.status}`}>{stale ? t("Last known: ") : ''}{t(healthLabels[check.status])}</span>
      <p>{t(check.detail)}{check.error_code && <code>{check.error_code}</code>}</p>
      <span className="system-latency">{duration(check.latency_ms)}</span>
    </article>)}</div>
    <footer>{t("Last checked ")}{new Date(health.checked_at).toLocaleTimeString(locale)}{t(". Successful health checks do not verify telemetry delivery.")}</footer>
  </section>;
}

function ServiceCard({ icon, title, subtitle, status, tone = 'neutral', description, href, children }: {
  icon: IconName; title: string; subtitle: string; status: string; tone?: 'neutral' | 'green' | 'amber';
  description: string; href?: string | null; children: ReactNode;
}) {
  const { t, locale } = useI18n();
  return <article className="service-card">
    <header><span className={`service-symbol tone-${tone}`}><Icon name={icon} size={23} /></span>
      <div><h3>{t(title)}</h3><p>{t(subtitle)}</p></div><span className={`service-status tone-${tone}`}><i />{t(status)}</span></header>
    <p className="service-description">{t(description)}</p>
    <footer>{href ? <a href={href} target="_blank" rel="noreferrer" className="service-link">{t("Open dashboard ")}<Icon name="external" size={15} /></a>
      : <span className="service-no-link">{t("Dashboard not linked")}</span>}
      <details><summary>{t("Connection details")}</summary><div>{children}</div></details>
    </footer>
  </article>;
}

export function Observability({ onOpenConversation, onAssistant, view, onView }: {
  onOpenConversation: (id: string) => void; onAssistant: () => void;
  view: OperationsView; onView: (view: OperationsView) => void;
}) {
  const { t, locale } = useI18n();
  const [data, setData] = useState<OperationsSnapshot>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [healthError, setHealthError] = useState<unknown>(null);
  const [healthStale, setHealthStale] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const [expanded, setExpanded] = useState<string | null>(null);
  const [preview, setPreview] = useState(false);
  const hasData = Boolean(data);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    void getOperations(controller.signal).then((value) => {
      if (!controller.signal.aborted) { setData(value); setHealthError(null); setHealthStale(false); }
    }).catch((problem) => { if (!controller.signal.aborted) { setError(problem); setHealthStale(true); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [refresh]);
  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return;
      if (!hasData) {
        void getOperations(controller.signal).then((value) => {
          if (!controller.signal.aborted) { setData(value); setError(null); setHealthError(null); setHealthStale(false); }
        }).catch((problem) => { if (!controller.signal.aborted) setError(problem); });
        return;
      }
      void getSystemStatus(controller.signal).then((health) => {
        if (!controller.signal.aborted) {
          setData((current) => current ? { ...current, health } : current);
          setHealthError(null);
          setHealthStale(false);
        }
      }).catch((problem) => { if (!controller.signal.aborted) { setHealthError(problem); setHealthStale(true); } });
    }, 30_000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [hasData]);
  const engine = data?.engine.report;
  const traces = engine?.tracing ?? engine?.langfuse;
  const langsmith = engine?.tracing?.provider === 'langsmith';
  const traceDashboard = langsmith ? data?.dashboards.tracing : data?.dashboards.langfuse;
  const events = data?.events.filter((event) => {
    const matches = `${event.conversation_id} ${event.run_id ?? ''} ${event.action} ${actions[event.action] ?? ''} ${event.error_code ?? ''} ${event.source}`
      .toLowerCase().includes(query.toLowerCase().trim());
    return matches && (filter === 'all' || (filter === 'errors' ? Boolean(event.error_code) : event.action === filter));
  }) ?? [];
  const unavailable = data?.engine.error?.code;

  return <main className="operations-page" aria-labelledby="operations-title">
    <header className="operations-heading">
      <div><h1 id="operations-title">{view === 'overview' ? t("Observability") : t(operationViews.find((item) => item.id === view)?.label ?? 'Overview')}</h1>
        <p>{t("Check service health and review saved assistant activity.")}</p></div>
      <button className="button secondary" disabled={loading} onClick={() => setRefresh((value) => value + 1)}>
        <Icon name="refresh" size={17} />{loading ? t("Refreshing…") : t("Refresh status")}</button>
    </header>
    <nav className="operations-tabs" aria-label={t("Observability views")} onKeyDown={navigateViewKeys}>
      {operationViews.map(({ id, label, icon }) => <button key={id} tabIndex={view === id ? 0 : -1}
        aria-current={view === id ? 'page' : undefined} onClick={() => onView(id)}><Icon name={icon} size={17} />{t(label)}</button>)}
    </nav>
    {view !== 'overview' && view !== 'connections' && !(view === 'traces' && traceDashboard && !preview) && <div className={`preview-banner ${preview ? 'is-preview' : ''}`}>
      <div><Icon name={preview ? 'layers' : 'activity'} size={19} /><p><strong>{preview ? t("Design preview · sample data") : t("Data source not connected")}</strong>
        <span>{preview ? t("Synthetic records for reviewing the screen. No live telemetry is displayed.") : t("The screen is ready for a future telemetry data source.")}</span></p></div>
      <button className="button secondary" onClick={() => setPreview((current) => !current)}>{preview ? t("Show empty state") : t("Preview sample data")}</button>
    </div>}
    {error ? <ServiceState problem={error} variant={data ? 'banner' : 'panel'} onRetry={() => setRefresh((value) => value + 1)} busy={loading}
      onSecondary={data ? undefined : onAssistant} secondaryLabel={t("Open assistant")} /> : null}
    {healthError ? <ServiceState problem={healthError} variant="banner" onRetry={() => setRefresh((value) => value + 1)} /> : null}
    {!data && loading && <LoadingState label={t("Loading service status and activity…")} />}
    {data && (view === 'overview' || view === 'connections') && <SystemStatus health={data.health} stale={healthStale} />}
    {view !== 'overview' && <OperationsViews view={view} data={data} preview={preview} onPreview={() => setPreview(true)} />}
    {data && view === 'overview' && <>
      {data.activity_error ? <p className="operations-error" role="alert">{t("Saved activity is unavailable because the database could not be read.")}</p> : <section className="operations-stats" aria-label={t("Workspace activity summary")}>
        <article><span><Icon name="chat" size={17} />{t("Conversations")}</span><strong>{data.summary.conversations.toLocaleString(locale)}</strong><small>{t("Saved in this app")}</small></article>
        <article><span><Icon name="traces" size={17} />{t("Assistant decisions")}</span><strong>{data.summary.decisions.toLocaleString(locale)}</strong><small>{t("Recorded routing actions")}</small></article>
        <article><span><Icon name="shield" size={17} />{t("Action errors")}</span><strong>{data.summary.errors.toLocaleString(locale)}</strong><small>{t("From saved decision records")}</small></article>
        <article><span><Icon name="activity" size={17} />{t("Average action time")}</span><strong>{duration(data.summary.average_route_ms)}</strong><small>{t("Routing and tool handoff")}</small></article>
      </section>}

      <section className="connections-section" aria-labelledby="connections-title">
        <div className="operations-section-head"><div><h2 id="connections-title">{t("Your observability stack")}</h2><p>{t("Configuration reported by the app and generation engine.")}</p></div>
          <span className="observed-time">{t("Updated ")}{new Date(data.observed_at).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' })}</span></div>
        <div className="service-grid">
          <ServiceCard icon="traces" title={langsmith ? "LangSmith" : t("Langfuse")} subtitle="Generation tracing"
            status={traces ? traces.configured ? t("Enabled") : t("Not configured") : t("Not reported")} tone={traces?.configured ? 'green' : 'neutral'}
            description={langsmith ? traces?.configured ? t('Agents, model calls and tools export through OpenTelemetry to LangSmith.') : t('Configure LangSmith on the engine to review agent traces.') : traces?.configured && traces.coverage === 'agents-models-tools' ? t('Agents, model calls and tools are instrumented. Inspect delivery in Langfuse.') : traces?.configured ? t("The engine exports run summaries. Delivery and per-model spans are not verified here.")
              : t("Connect Langfuse on the engine to review generation run summaries in your trace workspace.")} href={traceDashboard}>
            <p>{traces?.coverage === 'agents-models-tools' ? t('Chat turns and engine work share session and trace identifiers.') : t("Enable the engine’s Langfuse adapter with its server-side keys. This adapter currently exports run summaries.")}</p>
            <p>{t("Dashboard link: ")}<code>{langsmith ? "IAC_LANGSMITH_DASHBOARD_URL" : t("IAC_LANGFUSE_DASHBOARD_URL")}</code>{t(" on the app backend.")}</p>
          </ServiceCard>
          <ServiceCard icon="activity" title={t("Metrics")} subtitle="OpenTelemetry · Prometheus"
            status={engine?.metrics.configured ? t("Enabled") : t("Not instrumented")}
            description="Request, worker and model metrics need an exporter. The counters above come from saved app decisions."
            href={data.dashboards.metrics}>
            <p>{t("No metrics exporter is included in the current engine. A dashboard link alone does not enable collection.")}</p>
            <p>{t("Dashboard link: ")}<code>{t("IAC_METRICS_DASHBOARD_URL")}</code>{t(" on the app backend.")}</p>
          </ServiceCard>
          <ServiceCard icon="terminal" title={t("Logs")} subtitle="Operational diagnostics" status={data.dashboards.logs ? t("Link configured") : t("Not linked")}
            description="Use your log viewer for service logs. Saved assistant decisions are available in the activity list below."
            href={data.dashboards.logs}>
            <p>{t("Log streaming is not connected to this app. Link your existing log viewer with ")}<code>{t("IAC_LOGS_DASHBOARD_URL")}</code>.</p>
          </ServiceCard>
          <ServiceCard icon="database" title={t("Data storage")} subtitle="Conversations & run context" status={data.app.storage}
            description="Conversations persist in the app database. Generated artifacts remain in engine storage.">
            <p>{t("App storage: ")}<strong>{data.app.storage}</strong>{t(". Engine storage: ")}<strong>{engine?.storage ?? t("Not reported")}</strong>.</p>
            <p>{t("The app and engine manage their own data. Code versions are saved in Git.")}</p>
          </ServiceCard>
        </div>
      </section>

      <section className="engine-strip" aria-label={t("Generation engine status")}>
        <span className={`engine-symbol ${engine ? 'is-ready' : ''}`}><Icon name="server" size={23} /></span>
        <div className="engine-name"><h2>{t("Generation engine")}</h2><p>{engine ? t("Reporting configuration") : data.engine.mode === 'disabled' ? t("Connect an engine to enable generation.")
          : unavailable === 'ROUTE_NOT_FOUND' ? t("This engine does not expose observability status yet.") : t("The engine could not report its status.")}</p></div>
        <dl><div><dt>{t("Connection")}</dt><dd>{data.engine.mode === 'http' ? t("HTTP service") : data.engine.mode === 'embedded' ? t("Embedded") : t("Disabled")}</dd></div>
          <div><dt>{t("Model")}</dt><dd>{engine?.provider ?? t("Not reported")}</dd></div>
          <div><dt>{t("Validation")}</dt><dd>{engine?.validation ?? t("Not reported")}</dd></div></dl>
      </section>

      <section className="activity-section" aria-labelledby="activity-title">
        <div className="operations-section-head"><div><h2 id="activity-title">{t("Assistant activity")}</h2><p>{t("The latest ")}{data.events.length}{t(" saved decisions. These are local records, not Langfuse traces.")}</p></div>
          <span className="activity-count">{data.summary.decisions}{t(" total")}</span></div>
        <div className="activity-toolbar">
          <label className="activity-search"><Icon name="search" size={18} /><span className="visually-hidden">{t("Search activity")}</span>
            <input placeholder={t("Search action, ID or error…")} value={query} onChange={(event) => setQuery(event.target.value)} /></label>
          <label><span className="visually-hidden">{t("Filter activity")}</span><select value={filter} onChange={(event) => setFilter(event.target.value)}>
            <option value="all">{t("All activity")}</option><option value="errors">{t("Errors only")}</option><option value="generate">{t("Generation")}</option>
            <option value="advise">{t("Advice")}</option><option value="inspect">{t("Inspection")}</option><option value="cost">{t("Monthly cost")}</option></select></label>
        </div>
        {events.length > 0 ? <div className="activity-list">{events.map((event, index) => {
          const key = `${event.conversation_id}:${event.at}:${index}`;
          const id = `activity-${index}`;
          const status = event.error_code ? t("Error") : event.warning_code ? t("Needs review") : t("Success");
          return <article className="activity-item" key={key}>
            <button className="activity-row" aria-expanded={expanded === key} aria-controls={id} onClick={() => setExpanded(expanded === key ? null : key)}>
              <span className={`activity-symbol ${event.error_code ? 'has-error' : ''}`}><Icon name={event.action === 'generate' ? 'layers' : event.action === 'cost' ? 'wallet' : 'chat'} size={18} /></span>
              <span className="activity-action"><strong>{t(actions[event.action] ?? event.action)}</strong><small>{event.source} · {new Date(event.at).toLocaleString(locale)}</small></span>
              <span className={`event-outcome ${event.error_code ? 'is-error' : event.warning_code ? 'is-warning' : ''}`}>{t(status)}</span>
              <span className="activity-duration">{duration(event.elapsed_ms)}</span><Icon name="chevron" size={15} />
            </button>
            {expanded === key && <div className="activity-detail" id={id}>
              <dl><div><dt>{t("Conversation")}</dt><dd><code>{event.conversation_id}</code></dd></div>
                {event.run_id && <div><dt>{t("Generation run")}</dt><dd><code>{event.run_id}</code></dd></div>}
                {event.error_code && <div><dt>{t("Error")}</dt><dd><code>{event.error_code}</code></dd></div>}
                {event.warning_code && <div><dt>{t("Warning")}</dt><dd><code>{event.warning_code}</code></dd></div>}</dl>
              <button className="button secondary" onClick={() => onOpenConversation(event.conversation_id)}>{t("Open conversation ")}<Icon name="arrow" size={15} /></button>
            </div>}
          </article>;
        })}</div> : <div className="activity-empty"><span><Icon name="traces" size={28} /></span>
          <h3>{data.events.length ? t("No matching activity") : t("Your activity starts with a conversation.")}</h3>
          <p>{data.events.length ? t("Try another search or filter.") : t("Ask an AWS question or generate Terraform. Recorded decisions will appear here.")}</p>
          <button className="button secondary" onClick={() => data.events.length ? (setQuery(''), setFilter('all')) : onAssistant()}>
            {data.events.length ? t("Clear filters") : t("Go to assistant")}<Icon name="arrow" size={15} /></button></div>}
      </section>
      <p className="operations-footnote"><Icon name="shield" size={15} />{t("This overview contains operational metadata. Provider keys and raw conversations are never included.")}</p>
    </>}
  </main>;
}

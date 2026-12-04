import { McpConnections } from './McpConnections';
import { useI18n } from '../../lib/i18n';
import { useState } from 'react';
import type { OperationsSnapshot } from '../../lib/api';
import { Icon } from '../../components/Icon';
import type { OperationsView } from '../../app/navigation';

export type { OperationsView } from '../../app/navigation';

// Synthetic records are opt-in UI previews, never presented as workspace telemetry.
const sampleTraces = [
  { id: 'preview-trace-01', name: 'Generate a private S3 bucket', status: 'Success', model: 'sample-model', duration: 4280, tokens: 1840, time: '10:42:18',
    spans: [{ name: 'Understand the request', ms: 620 }, { name: 'Plan the infrastructure', ms: 1420 }, { name: 'Generate Terraform', ms: 1840 }, { name: 'Verify the result', ms: 400 }] },
  { id: 'preview-trace-02', name: 'Explain EC2 and ECS', status: 'Success', model: 'sample-model', duration: 1280, tokens: 620, time: '10:39:06',
    spans: [{ name: 'Route the question', ms: 220 }, { name: 'Compose the answer', ms: 1060 }] },
  { id: 'preview-trace-03', name: 'Inspect a Terraform project', status: 'Error', model: 'sample-model', duration: 860, tokens: 420, time: '10:36:51',
    spans: [{ name: 'Read source files', ms: 240 }, { name: 'Inspect references', ms: 620 }] },
];
const sampleLogs = [
  { time: '10:42:22.280', level: 'INFO', service: 'engine', message: 'Generation completed', detail: { run_id: 'preview-run-01', status: 'SUCCEEDED', source: 'Design preview' } },
  { time: '10:42:21.880', level: 'INFO', service: 'verifier', message: 'Required checks completed', detail: { required: 8, passed: 8, source: 'Design preview' } },
  { time: '10:42:18.000', level: 'INFO', service: 'app', message: 'Request delegated to generation engine', detail: { conversation_id: 'preview-conversation-01', source: 'Design preview' } },
  { time: '10:39:07.280', level: 'WARN', service: 'telemetry', message: 'Sample exporter delivery delayed', detail: { retry: 1, source: 'Design preview' } },
  { time: '10:36:51.860', level: 'ERROR', service: 'inspector', message: 'Sample source could not be parsed', detail: { code: 'SAMPLE_PARSE_ERROR', file: 'example.tf', source: 'Design preview' } },
];

function EmptySource({ kind, onPreview }: { kind: string; onPreview: () => void }) {
  const { t, locale } = useI18n();
  return <div className="telemetry-empty"><span><Icon name={kind === 'trace' ? 'traces' : kind === 'log' ? 'terminal' : 'activity'} size={32} /></span>
    <h3>{kind === 'trace' ? t("No trace source connected") : kind === 'log' ? t("No log source connected") : t("No metrics source connected")}</h3>
    <p>{kind === 'trace' ? t("Connect a trace data source to explore model calls, tool steps and generation results.")
      : kind === 'log' ? t("Connect a log source to search service events and inspect their context.") : t("Connect a metrics source to follow requests, latency and errors over time.")}</p>
    <button className="button secondary" onClick={onPreview}>{t("View sample layout")}</button></div>;
}

function Traces({ preview, onPreview }: { preview: boolean; onPreview: () => void }) {
  const { t, locale } = useI18n();
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const [selected, setSelected] = useState(sampleTraces[0].id);
  const [detailTab, setDetailTab] = useState<'timeline' | 'metadata'>('timeline');
  const traces = sampleTraces.filter((trace) => `${trace.name} ${t(trace.name)}`.toLocaleLowerCase().includes(query.toLocaleLowerCase()) && (status === 'all' || trace.status === status));
  const current = traces.find((trace) => trace.id === selected) ?? traces[0];
  return <section className="telemetry-screen" aria-label={t("Trace explorer")}>
    <div className="operations-section-head"><div><h2>{t("Trace explorer")}</h2><p>{t("From the first request to the final result, one step at a time.")}</p></div><span className="source-label">{preview ? t("Sample traces") : t("No trace source")}</span></div>
    <div className="telemetry-split">
      <div className="trace-browser"><div className="activity-toolbar">
        <label className="activity-search"><Icon name="search" size={18} /><span className="visually-hidden">{t("Search traces")}</span><input value={query} placeholder={t("Search traces…")} onChange={(event) => setQuery(event.target.value)} /></label>
        <select aria-label={t("Filter traces")} value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">{t("All statuses")}</option><option value="Success">{t("Success")}</option><option value="Error">{t("Error")}</option></select>
      </div>
      {!preview ? <EmptySource kind="trace" onPreview={onPreview} /> : <div className="trace-list">{traces.length ? traces.map((trace) =>
        <button key={trace.id} className="trace-row" aria-pressed={trace.id === current?.id} onClick={() => setSelected(trace.id)}>
          <span className={`activity-symbol ${trace.status === 'Error' ? 'has-error' : ''}`}><Icon name="traces" size={20} /></span>
          <span><strong>{t(trace.name)}</strong><small>{trace.time} · {trace.model}</small></span>
          <span className="trace-row-metrics"><strong>{(trace.duration / 1000).toFixed(2)}{t(" s")}</strong><small>{trace.tokens.toLocaleString(locale)}{t(" tokens")}</small></span>
        </button>) : <div className="filtered-empty" role="status"><p>{t("No sample traces match this filter.")}</p><button type="button" className="button secondary" onClick={() => { setQuery(''); setStatus('all'); }}>{t("Clear filters")}</button></div>}</div>}
      </div>
      <aside className="trace-detail" aria-label={t("Trace details")}>
        <header><span className="eyebrow">{t("TRACE DETAIL")}</span><h3>{preview && current ? t(current.name) : t("Select a trace")}</h3>
          <p>{preview && current ? current.id : t("Timeline, model usage and metadata appear here.")}</p></header>
        <nav className="detail-tabs" aria-label={t("Trace detail views")}><button aria-current={detailTab === 'timeline'} onClick={() => setDetailTab('timeline')}>{t("Timeline")}</button>
          <button aria-current={detailTab === 'metadata'} onClick={() => setDetailTab('metadata')}>{t("Metadata")}</button></nav>
        {preview && current ? detailTab === 'timeline' ? <><div className="trace-totals"><div><span>{t("Duration")}</span><strong>{(current.duration / 1000).toFixed(2)}{t(" s")}</strong></div>
          <div><span>{t("Total tokens")}</span><strong>{current.tokens.toLocaleString(locale)}</strong></div><div><span>{t("Result")}</span><strong>{t(current.status)}</strong></div></div>
          <ol className="span-timeline">{current.spans.map((span, index) => <li key={t(span.name)}><span className="span-node">{index + 1}</span><div><header><strong>{t(span.name)}</strong><span>{span.ms}{t(" ms")}</span></header>
            <div className="span-track" aria-hidden="true"><i style={{ width: `${span.ms / current.duration * 100}%` }} /></div></div></li>)}</ol>
          <p className="trace-note">{t("Sample timeline for layout review. These spans were not collected from an engine.")}</p></>
          : <dl className="metadata-fields"><div><dt>{t("Trace ID")}</dt><dd>{current.id}</dd></div><div><dt>{t("Model")}</dt><dd>{current.model}</dd></div><div><dt>{t("Source")}</dt><dd>{t("Design preview")}</dd></div>
            <div><dt>{t("Input/output")}</dt><dd>{t("Content display will follow the workspace data policy.")}</dd></div></dl>
          : <div className="detail-placeholder"><Icon name="traces" size={36} /><p>{t(preview ? 'Choose a matching trace to inspect its details.' : 'Trace steps and usage will appear when a data source is connected.')}</p></div>}
      </aside>
    </div>
  </section>;
}

const requests = [12, 18, 15, 24, 21, 32, 29, 27, 42, 37, 46, 42, 58, 49, 55, 51, 67, 61, 70, 63, 58, 76, 71, 82];
const latency = [44, 38, 40, 36, 42, 31, 34, 41, 32, 30, 38, 33, 29, 36, 32, 28, 35, 30, 27, 32, 29, 26, 31, 28];

function MetricChart({ title, subtitle, values, preview, range }: { title: string; subtitle: string; values: number[]; preview: boolean; range: string }) {
  const { t, locale } = useI18n();
  const points = values.map((value, index) => `${index / (values.length - 1) * 600},${150 - value * 1.5}`).join(' ');
  return <article className="metric-chart"><header><div><h3>{t(title)}</h3><p>{t(subtitle)}</p></div><span className="chart-key"><i />{preview ? t("Sample series") : t("Awaiting data")}</span></header>
    <div className="chart-surface">{preview ? <svg viewBox="0 0 600 160" role="img" aria-label={`${title}, sample data`} preserveAspectRatio="none">
      {[30, 70, 110, 150].map((y) => <line x1="0" y1={y} x2="600" y2={y} key={y} stroke="var(--line)" strokeDasharray="4 5" />)}
      <polygon points={`0,160 ${points} 600,160`} fill="var(--accent-soft)" /><polyline points={points} stroke="var(--primary)" strokeWidth="2.5" fill="none" />
    </svg> : <div className="chart-awaiting"><Icon name="activity" size={25} /><span>{t("No samples received")}</span></div>}</div>
    <footer><span>{range === '15m' ? t("15 minutes ago") : range === '1h' ? t("1 hour ago") : t("24 hours ago")}</span><span>{t("Now")}</span></footer>
  </article>;
}

function Metrics({ preview, onPreview }: { preview: boolean; onPreview: () => void }) {
  const { t, locale } = useI18n();
  const [range, setRange] = useState('1h');
  return <section className="telemetry-screen" aria-label={t("Metrics dashboard")}>
    <div className="operations-section-head"><div><h2>{t("Service metrics")}</h2><p>{t("Request volume, response time and the health of your workers.")}</p></div>
      <select aria-label={t("Metrics time range")} value={range} onChange={(event) => setRange(event.target.value)}><option value="15m">{t("Last 15 minutes")}</option><option value="1h">{t("Last hour")}</option><option value="24h">{t("Last 24 hours")}</option></select></div>
    <div className="operations-stats"><article><span>{t("Requests")}</span><strong>{preview ? '1,284' : '—'}</strong><small>{preview ? t("Sample request count") : t("Waiting for metrics")}</small></article>
      <article><span>{t("Response time · p95")}</span><strong>{preview ? '820 ms' : '—'}</strong><small>{preview ? t("Sample latency") : t("Waiting for metrics")}</small></article>
      <article><span>{t("Error rate")}</span><strong>{preview ? '0.8%' : '—'}</strong><small>{preview ? t("Sample error rate") : t("Waiting for metrics")}</small></article>
      <article><span>{t("Active workers")}</span><strong>{preview ? '2' : '—'}</strong><small>{preview ? t("Sample worker count") : t("Waiting for metrics")}</small></article></div>
    <div className="metric-grid"><MetricChart title={t("Request volume")} subtitle="Requests per minute" values={requests} preview={preview} range={range} />
      <MetricChart title={t("Routing latency")} subtitle="Response time · milliseconds" values={latency} preview={preview} range={range} /></div>
    {!preview && <EmptySource kind="metric" onPreview={onPreview} />}
  </section>;
}

function Logs({ preview, onPreview }: { preview: boolean; onPreview: () => void }) {
  const { t, locale } = useI18n();
  const [level, setLevel] = useState('all');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<number | null>(null);
  const entries = sampleLogs.filter((entry) => (level === 'all' || entry.level === level) && `${entry.service} ${t(entry.message)}`.toLowerCase().includes(query.toLowerCase()));
  return <section className="telemetry-screen logs-screen" aria-label={t("Log explorer")}>
    <div className="operations-section-head"><div><h2>{t("Log explorer")}</h2><p>{t("Find an event, inspect its context and connect it to a run.")}</p></div><span className="source-label">{preview ? t("Sample log events") : t("No log source")}</span></div>
    <div className="activity-toolbar"><label className="activity-search"><Icon name="search" size={18} /><span className="visually-hidden">{t("Search logs")}</span><input value={query} placeholder={t("Search messages or service…")} onChange={(event) => setQuery(event.target.value)} /></label>
      <select aria-label={t("Log level")} value={level} onChange={(event) => setLevel(event.target.value)}><option value="all">{t("All levels")}</option><option value="INFO">{t("INFO")}</option><option value="WARN">{t("WARN")}</option><option value="ERROR">{t("ERROR")}</option></select></div>
    <div className="log-column-labels" aria-hidden="true"><span>{t("Time")}</span><span>{t("Level")}</span><span>{t("Service")}</span><span>{t("Message")}</span></div>
    {!preview ? <EmptySource kind="log" onPreview={onPreview} /> : <div className="log-list">{entries.length ? entries.map((entry, index) => <article key={entry.time}>
      <button className="log-row" aria-expanded={selected === index} onClick={() => setSelected(selected === index ? null : index)}>
        <time>{entry.time}</time><span className={`log-level level-${entry.level.toLowerCase()}`}>{entry.level}</span><span className="log-service">{entry.service}</span><strong>{t(entry.message)}</strong></button>
      {selected === index && <pre className="log-context">{JSON.stringify(entry.detail, null, 2)}</pre>}
    </article>) : <div className="filtered-empty" role="status"><p>{t("No sample logs match this filter.")}</p><button type="button" className="button secondary" onClick={() => { setQuery(''); setLevel('all'); setSelected(null); }}>{t("Clear filters")}</button></div>}</div>}
    <footer className="log-footer"><span>{preview ? t('{{count}} sample events', { count: entries.length }) : t("No events loaded")}</span><span>{t("Newest first · UTC")}</span></footer>
  </section>;
}

function Connections({ data }: { data?: OperationsSnapshot }) {
  const { t, locale } = useI18n();
  const connections = [
    { id: 'langfuse', name: data?.engine.report?.tracing?.provider === 'langsmith' ? 'LangSmith' : 'Langfuse', icon: 'traces' as const, description: 'Generation trace summaries' },
    { id: 'metrics', name: 'Metrics dashboard', icon: 'activity' as const, description: 'Service metrics and performance' },
    { id: 'logs', name: 'Log viewer', icon: 'terminal' as const, description: 'Operational diagnostics' },
  ];
  return <section className="telemetry-screen" aria-label={t("Observability connections")}>
    <div className="operations-section-head"><div><h2>{t("Connections")}</h2><p>{t("Monitoring services linked to this workspace.")}</p></div><span className="source-label">{t("Server-managed settings")}</span></div>
    <div className="connection-preview-note"><Icon name="shield" size={19} /><p>{t("Connection settings are managed by your workspace administrator. Dashboard links and health checks are configured separately.")}</p></div>
    <div className="connection-form-grid">{connections.map((connection) => {
      const href = connection.id === 'langfuse' && data?.engine.report?.tracing?.provider === 'langsmith'
        ? data.dashboards.tracing : data?.dashboards[connection.id as keyof OperationsSnapshot['dashboards']];
      return <article className="connection-form" key={connection.id}>
        <header><span className="service-symbol"><Icon name={connection.icon} size={23} /></span><div><h3>{t(connection.name)}</h3><p>{t(connection.description)}</p></div></header>
        <p className="connection-address">{href ?? t("Dashboard not linked")}</p>
        <footer><span>{href ? t("Dashboard linked") : t("Not configured")}</span>
          {href && <a className="button secondary" href={href} target="_blank" rel="noreferrer">{t("Open dashboard ")}<Icon name="external" size={14} /></a>}</footer>
      </article>;
    })}</div>
    <McpConnections />
    <div className="storage-roadmap"><Icon name="database" size={24} /><div><h3>{t("Workspace storage")}</h3><p>{t("Conversations and activity use the current workspace database.")}</p></div><span className="source-label">{data?.app.storage ?? t("Not reported")}</span></div>
  </section>;
}

export function OperationsViews({ view, data, preview, onPreview }: {
  view: Exclude<OperationsView, 'overview'>; data?: OperationsSnapshot; preview: boolean; onPreview: () => void;
}) {
  if (view === 'traces' && !preview && (data?.dashboards.tracing || data?.dashboards.langfuse)) return <LiveTraceLinks data={data} />;
  if (view === 'traces') return <Traces preview={preview} onPreview={onPreview} />;
  if (view === 'metrics') return <Metrics preview={preview} onPreview={onPreview} />;
  if (view === 'logs') return <Logs preview={preview} onPreview={onPreview} />;
  return <Connections data={data} />;
}

function LiveTraceLinks({ data }: { data: OperationsSnapshot }) {
  const { t } = useI18n();
  const langsmith = data.engine.report?.tracing?.provider === 'langsmith';
  const url = (langsmith ? data.dashboards.tracing : data.dashboards.langfuse)!;
  const events = data.events.filter(event => /^[a-f0-9]{32}$/.test(event.trace_id ?? ''));
  return <section className="telemetry-screen" aria-label={t('Trace explorer')}>
    <div className="operations-section-head"><div><h2>{langsmith ? t('LangSmith traces') : t('Langfuse traces')}</h2><p>{t('Open a recorded turn to inspect agents, model calls, tools and decisions.')}</p></div>
      <a className="button secondary" href={url} target="_blank" rel="noopener noreferrer">{langsmith ? t('Open LangSmith') : t('Open Langfuse')}</a></div>
    <p className="card-note">{langsmith ? t('Find these trace IDs in your LangSmith project. Delivery is verified in the tracing workspace.') : t('Trace links identify exported turns. Delivery and detailed spans are verified in Langfuse.')}</p>
    <div className="trace-list">{events.map(event => {
      const content = <><Icon name="traces" size={20} /><span><strong>{event.action} · {event.error_code ?? event.warning_code ?? event.source}</strong><small>{event.conversation_id}</small></span>
        <span><small>{event.trace_id}</small><small>{event.at}</small></span></>;
      return langsmith ? <div className="trace-row saved-trace-row" key={event.trace_id}>{content}</div>
        : <a className="trace-row saved-trace-row" key={event.trace_id} href={`${url.replace(/\/$/, '')}/traces/${event.trace_id}`} target="_blank" rel="noopener noreferrer">{content}</a>;
    })}</div>
    {!events.length && <p className="card-note">{t('Send a new chat message, then refresh to see its trace link.')}</p>}
  </section>;
}

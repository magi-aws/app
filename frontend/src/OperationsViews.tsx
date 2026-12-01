import { useState } from 'react';
import type { OperationsSnapshot } from './api';
import { Icon } from './Icon';

export type OperationsView = 'overview' | 'traces' | 'metrics' | 'logs' | 'connections';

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
  return <div className="telemetry-empty"><span><Icon name={kind === 'trace' ? 'traces' : kind === 'log' ? 'terminal' : 'activity'} size={32} /></span>
    <h3>{kind === 'trace' ? 'Your traces will live here.' : kind === 'log' ? 'A place for the full story.' : 'See the signals that matter.'}</h3>
    <p>{kind === 'trace' ? 'Connect a trace data source to explore model calls, tool steps and generation results.'
      : kind === 'log' ? 'Connect a log source to search service events and inspect their context.' : 'Connect a metrics source to follow requests, latency and errors over time.'}</p>
    <button className="button secondary" onClick={onPreview}>Preview this screen <Icon name="arrow" size={16} /></button></div>;
}

function Traces({ preview, onPreview }: { preview: boolean; onPreview: () => void }) {
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const [selected, setSelected] = useState(sampleTraces[0].id);
  const [detailTab, setDetailTab] = useState<'timeline' | 'metadata'>('timeline');
  const traces = sampleTraces.filter((trace) => trace.name.toLowerCase().includes(query.toLowerCase()) && (status === 'all' || trace.status === status));
  const current = sampleTraces.find((trace) => trace.id === selected)!;
  return <section className="telemetry-screen" aria-label="Trace explorer">
    <div className="operations-section-head"><div><h2>Trace explorer</h2><p>From the first request to the final result, one step at a time.</p></div><span className="source-label">{preview ? 'Sample traces' : 'No trace source'}</span></div>
    <div className="telemetry-split">
      <div className="trace-browser"><div className="activity-toolbar">
        <label className="activity-search"><Icon name="search" size={18} /><span className="visually-hidden">Search traces</span><input value={query} placeholder="Search traces…" onChange={(event) => setQuery(event.target.value)} /></label>
        <select aria-label="Filter traces" value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">All statuses</option><option>Success</option><option>Error</option></select>
      </div>
      {!preview ? <EmptySource kind="trace" onPreview={onPreview} /> : <div className="trace-list">{traces.length ? traces.map((trace) =>
        <button key={trace.id} className="trace-row" aria-pressed={trace.id === selected} onClick={() => setSelected(trace.id)}>
          <span className={`activity-symbol ${trace.status === 'Error' ? 'has-error' : ''}`}><Icon name="traces" size={20} /></span>
          <span><strong>{trace.name}</strong><small>{trace.time} · {trace.model}</small></span>
          <span className="trace-row-metrics"><strong>{(trace.duration / 1000).toFixed(2)} s</strong><small>{trace.tokens.toLocaleString()} tokens</small></span>
        </button>) : <p className="card-note muted">No sample traces match this filter.</p>}</div>}
      </div>
      <aside className="trace-detail" aria-label="Trace details">
        <header><span className="eyebrow">TRACE DETAIL</span><h3>{preview ? current.name : 'Select a trace'}</h3>
          <p>{preview ? current.id : 'Timeline, model usage and metadata appear here.'}</p></header>
        <nav className="detail-tabs" aria-label="Trace detail views"><button aria-current={detailTab === 'timeline'} onClick={() => setDetailTab('timeline')}>Timeline</button>
          <button aria-current={detailTab === 'metadata'} onClick={() => setDetailTab('metadata')}>Metadata</button></nav>
        {preview ? detailTab === 'timeline' ? <><div className="trace-totals"><div><span>Duration</span><strong>{(current.duration / 1000).toFixed(2)} s</strong></div>
          <div><span>Total tokens</span><strong>{current.tokens.toLocaleString()}</strong></div><div><span>Result</span><strong>{current.status}</strong></div></div>
          <ol className="span-timeline">{current.spans.map((span, index) => <li key={span.name}><span className="span-node">{index + 1}</span><div><header><strong>{span.name}</strong><span>{span.ms} ms</span></header>
            <div className="span-track" aria-hidden="true"><i style={{ width: `${span.ms / current.duration * 100}%` }} /></div></div></li>)}</ol>
          <p className="trace-note">Sample timeline for layout review. These spans were not collected from an engine.</p></>
          : <dl className="metadata-fields"><div><dt>Trace ID</dt><dd>{current.id}</dd></div><div><dt>Model</dt><dd>{current.model}</dd></div><div><dt>Source</dt><dd>Design preview</dd></div>
            <div><dt>Input/output</dt><dd>Content display will follow the workspace data policy.</dd></div></dl>
          : <div className="detail-placeholder"><Icon name="traces" size={36} /><p>Trace steps and usage will appear when a data source is connected.</p></div>}
      </aside>
    </div>
  </section>;
}

const requests = [12, 18, 15, 24, 21, 32, 29, 27, 42, 37, 46, 42, 58, 49, 55, 51, 67, 61, 70, 63, 58, 76, 71, 82];
const latency = [44, 38, 40, 36, 42, 31, 34, 41, 32, 30, 38, 33, 29, 36, 32, 28, 35, 30, 27, 32, 29, 26, 31, 28];

function MetricChart({ title, subtitle, values, preview, range }: { title: string; subtitle: string; values: number[]; preview: boolean; range: string }) {
  const points = values.map((value, index) => `${index / (values.length - 1) * 600},${150 - value * 1.5}`).join(' ');
  return <article className="metric-chart"><header><div><h3>{title}</h3><p>{subtitle}</p></div><span className="chart-key"><i />{preview ? 'Sample series' : 'Awaiting data'}</span></header>
    <div className="chart-surface">{preview ? <svg viewBox="0 0 600 160" role="img" aria-label={`${title}, sample data`} preserveAspectRatio="none">
      {[30, 70, 110, 150].map((y) => <line x1="0" y1={y} x2="600" y2={y} key={y} stroke="#e6edf6" strokeDasharray="4 5" />)}
      <polygon points={`0,160 ${points} 600,160`} fill="#e5effd" /><polyline points={points} stroke="#5487d0" strokeWidth="2.5" fill="none" />
    </svg> : <div className="chart-awaiting"><Icon name="activity" size={25} /><span>No samples received</span></div>}</div>
    <footer><span>{range === '15m' ? '15 minutes ago' : range === '1h' ? '1 hour ago' : '24 hours ago'}</span><span>Now</span></footer>
  </article>;
}

function Metrics({ preview, onPreview }: { preview: boolean; onPreview: () => void }) {
  const [range, setRange] = useState('1h');
  return <section className="telemetry-screen" aria-label="Metrics dashboard">
    <div className="operations-section-head"><div><h2>Service metrics</h2><p>Request volume, response time and the health of your workers.</p></div>
      <select aria-label="Metrics time range" value={range} onChange={(event) => setRange(event.target.value)}><option value="15m">Last 15 minutes</option><option value="1h">Last hour</option><option value="24h">Last 24 hours</option></select></div>
    <div className="operations-stats"><article><span>Requests</span><strong>{preview ? '1,284' : '—'}</strong><small>{preview ? 'Sample request count' : 'Waiting for metrics'}</small></article>
      <article><span>Response time · p95</span><strong>{preview ? '820 ms' : '—'}</strong><small>{preview ? 'Sample latency' : 'Waiting for metrics'}</small></article>
      <article><span>Error rate</span><strong>{preview ? '0.8%' : '—'}</strong><small>{preview ? 'Sample error rate' : 'Waiting for metrics'}</small></article>
      <article><span>Active workers</span><strong>{preview ? '2' : '—'}</strong><small>{preview ? 'Sample worker count' : 'Waiting for metrics'}</small></article></div>
    <div className="metric-grid"><MetricChart title="Request volume" subtitle="Requests per minute" values={requests} preview={preview} range={range} />
      <MetricChart title="Routing latency" subtitle="Response time · milliseconds" values={latency} preview={preview} range={range} /></div>
    {!preview && <EmptySource kind="metric" onPreview={onPreview} />}
  </section>;
}

function Logs({ preview, onPreview }: { preview: boolean; onPreview: () => void }) {
  const [level, setLevel] = useState('all');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<number | null>(null);
  const entries = sampleLogs.filter((entry) => (level === 'all' || entry.level === level) && `${entry.service} ${entry.message}`.toLowerCase().includes(query.toLowerCase()));
  return <section className="telemetry-screen logs-screen" aria-label="Log explorer">
    <div className="operations-section-head"><div><h2>Log explorer</h2><p>Find an event, inspect its context and connect it to a run.</p></div><span className="source-label">{preview ? 'Sample log events' : 'No log source'}</span></div>
    <div className="activity-toolbar"><label className="activity-search"><Icon name="search" size={18} /><span className="visually-hidden">Search logs</span><input value={query} placeholder="Search messages or service…" onChange={(event) => setQuery(event.target.value)} /></label>
      <select aria-label="Log level" value={level} onChange={(event) => setLevel(event.target.value)}><option value="all">All levels</option><option>INFO</option><option>WARN</option><option>ERROR</option></select></div>
    <div className="log-column-labels" aria-hidden="true"><span>Time</span><span>Level</span><span>Service</span><span>Message</span></div>
    {!preview ? <EmptySource kind="log" onPreview={onPreview} /> : <div className="log-list">{entries.length ? entries.map((entry, index) => <article key={entry.time}>
      <button className="log-row" aria-expanded={selected === index} onClick={() => setSelected(selected === index ? null : index)}>
        <time>{entry.time}</time><span className={`log-level level-${entry.level.toLowerCase()}`}>{entry.level}</span><span className="log-service">{entry.service}</span><strong>{entry.message}</strong></button>
      {selected === index && <pre className="log-context">{JSON.stringify(entry.detail, null, 2)}</pre>}
    </article>) : <p className="card-note muted">No sample logs match this filter.</p>}</div>}
    <footer className="log-footer"><span>{preview ? `${entries.length} sample events` : 'No events loaded'}</span><span>Newest first · UTC</span></footer>
  </section>;
}

function Connections({ data }: { data?: OperationsSnapshot }) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const connections = [
    { id: 'langfuse', name: 'Langfuse', icon: 'traces' as const, description: 'Trace workspace', placeholder: 'https://your-langfuse-host/project/…' },
    { id: 'metrics', name: 'Metrics dashboard', icon: 'activity' as const, description: 'Grafana / Prometheus', placeholder: 'https://your-metrics-dashboard/…' },
    { id: 'logs', name: 'Log viewer', icon: 'terminal' as const, description: 'Service event search', placeholder: 'https://your-log-viewer/…' },
  ];
  return <section className="telemetry-screen" aria-label="Observability connections"><div className="operations-section-head"><div><h2>Connections</h2><p>A home for the tools that help you operate your workspace.</p></div><span className="source-label">Configuration preview</span></div>
    <div className="connection-preview-note"><Icon name="help" size={19} /><p>These forms preview the connection settings. Changes stay on this screen and are not saved. Active dashboard links are configured on the backend.</p></div>
    <div className="connection-form-grid">{connections.map((connection) => <article className="connection-form" key={connection.id}>
      <header><span className="service-symbol"><Icon name={connection.icon} size={23} /></span><div><h3>{connection.name}</h3><p>{connection.description}</p></div></header>
      <label>Dashboard URL<input type="url" placeholder={connection.placeholder} value={drafts[connection.id] ?? data?.dashboards[connection.id as keyof OperationsSnapshot['dashboards']] ?? ''}
        onChange={(event) => setDrafts((current) => ({ ...current, [connection.id]: event.target.value }))} /></label>
      <label>Environment<select defaultValue="local"><option value="local">Local workspace</option><option value="staging">Staging</option><option value="production">Production</option></select></label>
      <footer><span>Preview only</span><button className="button secondary" onClick={() => setDrafts((current) => ({ ...current, [connection.id]: '' }))}>Clear draft</button></footer>
    </article>)}</div>
    <div className="storage-roadmap"><Icon name="database" size={24} /><div><h3>PostgreSQL data layer</h3><p>Planned for production. The current app uses SQLite; migration and database connection settings will be added with the storage backend.</p></div><span className="source-label">Planned</span></div>
  </section>;
}

export function OperationsViews({ view, data, preview, onPreview }: {
  view: Exclude<OperationsView, 'overview'>; data?: OperationsSnapshot; preview: boolean; onPreview: () => void;
}) {
  if (view === 'traces') return <Traces preview={preview} onPreview={onPreview} />;
  if (view === 'metrics') return <Metrics preview={preview} onPreview={onPreview} />;
  if (view === 'logs') return <Logs preview={preview} onPreview={onPreview} />;
  return <Connections data={data} />;
}

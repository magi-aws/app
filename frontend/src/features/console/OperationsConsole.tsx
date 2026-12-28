import { useCallback, useEffect, useMemo, useState } from 'react';
import { CommandPalette, type CommandItem } from '../../components/arc/command-palette/command-palette';
import SegmentedControl from '../../components/arc/segmented-control/segmented-control';
import Toast from '../../components/arc/toast/toast';
import { ConsoleDialog } from './ConsoleDialog';
import { ReactFlow, Background, Controls, MiniMap, Position, Handle, type Node, type Edge, type NodeProps } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import '../../styles/operations-console.css';
import '../../styles/arc.css';
import { Activity, ArrowLeft, ArrowRight, Box, Check, ChevronDown, CircleHelp, Cloud, Database, FolderKanban, GitBranch, Layers, List, Menu, Moon, MoreHorizontal, Network, Plus, Search, Server, Settings, ShieldCheck, Sun, TerminalSquare, X, ZoomIn } from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useI18n } from '../../lib/i18n';

type Page = 'Projects' | 'Overview' | 'Architecture' | 'Services' | 'Pipelines' | 'Deployments' | 'Logs' | 'Metrics' | 'Members' | 'Groups' | 'Integrations' | 'Settings';
type Resource = { id: string; name: string; type: string; status: string; detail: string };
const projects = [
  { name: 'Storefront Platform', slug: 'storefront-prod', description: 'Customer facing commerce stack', region: 'us-east-1', services: 8, icon: '🛍️', updated: '2 min ago' },
  { name: 'Payments API', slug: 'payments-api', description: 'Payment processing services', region: 'us-west-2', services: 5, icon: '💳', updated: '18 min ago' },
  { name: 'Data Pipeline', slug: 'data-pipeline', description: 'Event ingestion and analytics', region: 'eu-west-1', services: 6, icon: '📊', updated: '1 hour ago' },
];
const resources: Resource[] = [
  { id: 'gateway', name: 'API Gateway', type: 'Gateway', status: 'Healthy', detail: 'Public HTTP ingress · TLS enabled' },
  { id: 'web', name: 'Web Frontend', type: 'Web service', status: 'Healthy', detail: '2 replicas · Node.js 20' },
  { id: 'api', name: 'Core API', type: 'API service', status: 'Healthy', detail: '3 replicas · Python 3.12' },
  { id: 'postgres', name: 'PostgreSQL', type: 'Database', status: 'Healthy', detail: 'db.t4g.medium · Multi-AZ' },
];
const logRows = [
  ['14:32:08.442', 'INFO', 'api', 'GET /v1/catalog 200 · 18ms'], ['14:32:07.091', 'INFO', 'web', 'SSR request complete · 32ms'],
  ['14:32:05.813', 'INFO', 'gateway', 'upstream health check passed'], ['14:32:04.120', 'WARN', 'api', 'cache miss for catalog:featured'],
  ['14:32:02.807', 'INFO', 'postgres', 'connection pool 8/30 active'], ['14:31:59.443', 'INFO', 'api', 'GET /v1/cart 200 · 42ms'],
];
const metricData = Array.from({ length: 24 }, (_, i) => ({ time: `${String(i).padStart(2, '0')}:00`, cpu: 24 + Math.sin(i * .7) * 10 + (i % 5) * 2, memory: 52 + Math.cos(i * .45) * 6, latency: 80 + Math.cos(i * .8) * 18 + i % 3 * 5 }));
const pipelineRows = [
  { name: 'storefront-ci', branch: 'main', lastRun: '3 min ago', status: 'Succeeded', detail: 'Build, test and publish container image · 2m 14s' },
  { name: 'api-test-suite', branch: 'main', lastRun: '18 min ago', status: 'Running', detail: 'Unit and integration tests · 1m 08s elapsed' },
  { name: 'dependency-audit', branch: 'release/2.8', lastRun: '1 hour ago', status: 'Succeeded', detail: 'Dependency and vulnerability scan · 48s' },
];
const deploymentRows = [
  { name: 'v2.8.4', target: 'Core API · Production', time: '14 min ago', status: 'Succeeded', detail: 'Commit 8fe21b4 · deployed by Minh Tran · 3 replicas healthy' },
  { name: 'v2.8.3', target: 'Web Frontend · Production', time: '2 hours ago', status: 'Succeeded', detail: 'Commit 72c54a1 · deployed by CI pipeline · 2 replicas healthy' },
  { name: 'v2.8.2', target: 'Core API · Staging', time: 'Yesterday', status: 'Rolled back', detail: 'Health check failed · automatically rolled back to v2.8.1' },
];

function ResourceNode({ data, selected }: NodeProps) {
  const resource = data.resource as Resource;
  const Icon = resource.type === 'Database' ? Database : resource.type === 'Gateway' ? Cloud : Server;
  return <div className={`resource-node ${selected ? 'selected' : ''}`}>
    <Handle type="target" position={Position.Left} />
    <span className="resource-node-icon"><Icon size={18} /></span>
    <span className="resource-node-copy"><strong>{resource.name}</strong><small><i />{resource.status}</small></span>
    <Handle type="source" position={Position.Right} />
  </div>;
}
const nodeTypes = { resource: ResourceNode };

export function OperationsConsole() {
  const { language, setLanguage, t } = useI18n();
  const [page, setPage] = useState<Page>('Projects');
  const [project, setProject] = useState<typeof projects[number] | null>(null);
  const [projectList, setProjectList] = useState(projects);
  const [environment, setEnvironment] = useState('Production');
  const [projectSearch, setProjectSearch] = useState('');
  const [serviceFilter, setServiceFilter] = useState('All services');
  const [levelFilter, setLevelFilter] = useState('All levels');
  const [logsOpen, setLogsOpen] = useState(false);
  const [logsExpanded, setLogsExpanded] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const [viewMode, setViewMode] = useState<'Canvas' | 'List'>('Canvas');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draftOpen, setDraftOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [newProjectName, setNewProjectName] = useState('');
  const [newProjectRegion, setNewProjectRegion] = useState('us-east-1');
  const [searchOpen, setSearchOpen] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);
  const [contextSearch, setContextSearch] = useState('');
  const [draft, setDraft] = useState<Resource[]>([]);
  const [theme, setTheme] = useState<'light' | 'dark'>(() => { try { return localStorage.getItem('magi.theme') === 'dark' ? 'dark' : 'light'; } catch { return 'light'; } });
  const [toast, setToast] = useState<{ id: string; message: string; open: boolean } | null>(null);
  const dismissToast = useCallback((open: boolean) => { setToast(current => current ? { ...current, open } : null); }, []);
  const [rowDetail, setRowDetail] = useState<{ title: string; subtitle: string; status: string; detail: string } | null>(null);
  const shownProjects = useMemo(() => projectList.filter(p => `${p.name} ${p.slug}`.toLowerCase().includes(projectSearch.toLowerCase())), [projectList, projectSearch]);
  const allResources = [...resources, ...draft];
  const selected = allResources.find(r => r.id === selectedId) ?? null;
  const nodes: Node[] = allResources.map((resource, index) => ({ id: resource.id, type: 'resource', position: { x: 100 + index * 270, y: index === 0 || index === 3 ? 145 : 245 }, data: { resource }, selected: resource.id === selectedId }));
  const edges: Edge[] = [{ id: 'gateway-web', source: 'gateway', target: 'web', animated: true, style: { stroke: 'var(--accent)', strokeWidth: 1.8 } }, { id: 'web-api', source: 'web', target: 'api', animated: true, style: { stroke: 'var(--accent)', strokeWidth: 1.8 } }, { id: 'api-db', source: 'api', target: 'postgres', animated: true, style: { stroke: 'var(--accent)', strokeWidth: 1.8 } }, ...draft.map((r, i) => ({ id: `draft-${r.id}`, source: i % 2 ? 'api' : 'web', target: r.id, style: { stroke: 'var(--accent)', strokeWidth: 1.5, strokeDasharray: '6 5' } }))];
  function notify(message: string) { setToast({ id: crypto.randomUUID(), message, open: true }); }
  function openSearch() { setMobileNav(false); setContextOpen(false); setSearchOpen(true); }
  function openCreateProject() { setNewProjectName(''); setNewProjectRegion('us-east-1'); setCreateOpen(true); }
  function openProject(item: typeof projects[number]) { setProject(item); setPage('Overview'); setMobileNav(false); }
  function addResource(type: string) { const name = type === 'Cache' ? 'Redis Cache' : type === 'Queue' ? 'Event Queue' : 'Worker Service'; const resource = { id: `draft-${Date.now()}`, name, type, status: 'Draft', detail: 'New resource · not deployed' }; setDraft(current => [...current, resource]); setSelectedId(resource.id); setDraftOpen(false); setPage('Architecture'); }
  function toggleTheme() { const next = theme === 'light' ? 'dark' : 'light'; setTheme(next); document.documentElement.dataset.theme = next; try { localStorage.setItem('magi.theme', next); } catch { /* theme remains active for this session */ } }
  const workspaceItems: { label: Page; icon: typeof Layers }[] = [
    { label: 'Overview', icon: Activity }, { label: 'Architecture', icon: Network }, { label: 'Services', icon: Box }, { label: 'Pipelines', icon: GitBranch }, { label: 'Deployments', icon: Layers }, { label: 'Logs', icon: TerminalSquare }, { label: 'Metrics', icon: Activity },
  ];
  const adminItems: { label: Page; icon: typeof Layers }[] = [{ label: 'Members', icon: ShieldCheck }, { label: 'Groups', icon: FolderKanban }, { label: 'Integrations', icon: Settings }];
  const commandItems: (CommandItem & { run: () => void })[] = [
    ...projectList.map(item => ({ id: `project-${item.slug}`, label: item.name, description: `${item.slug} · ${item.region}`,
      group: t('Projects'), keywords: [item.description], icon: <FolderKanban size={16} />, run: () => openProject(item) })),
    ...(project ? workspaceItems.map(item => ({ id: `page-${item.label}`, label: t(item.label), description: project.name,
      group: t('Pages'), keywords: [item.label], icon: <item.icon size={16} />, run: () => { setPage(item.label); if (item.label === 'Logs') setLogsOpen(true); } })) : []),
    { id: 'all-projects', label: t('All projects'), group: t('Pages'), keywords: ['projects', 'workspace'], icon: <FolderKanban size={16} />,
      run: () => { setProject(null); setPage('Projects'); } },
    { id: 'create-project', label: t('Create project'), description: t('Start a new cloud project'), group: t('Actions'),
      keywords: ['create', 'new', 'project'], icon: <Plus size={16} />, run: openCreateProject },
    { id: 'theme', label: t(theme === 'light' ? 'Switch to dark mode' : 'Switch to light mode'), group: t('Actions'),
      keywords: ['theme', 'appearance', 'dark', 'light'], icon: theme === 'light' ? <Moon size={16} /> : <Sun size={16} />, run: toggleTheme },
  ];
  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (event.isComposing || event.repeat || document.querySelector('[role="dialog"][data-state="open"]')) return;
      const editing = event.target instanceof HTMLElement && event.target.closest('input, textarea, select, [contenteditable="true"]');
      if (((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') ||
        (event.key === '/' && !editing && !event.ctrlKey && !event.metaKey && !event.altKey)) {
        event.preventDefault();
        setMobileNav(false); setContextOpen(false); setSearchOpen(true);
      }
    }
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);
  const title = page === 'Projects' ? 'Projects' : page;
  const logs = logRows.filter(row => (serviceFilter === 'All services' || row[2] === serviceFilter.toLowerCase()) && (levelFilter === 'All levels' || row[1] === levelFilter.toUpperCase()));

  return <div className="ops-app" data-theme={theme}>
    <header className="ops-topbar">
      <button className="ops-icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open navigation"><Menu size={19} /></button>
      <button className="ops-brand" onClick={() => { setProject(null); setPage('Projects'); }}><span className="ops-brand-mark"><Layers size={18} /></span><strong>MAGI<span>·</span>Cloud</strong></button>
      <div className="ops-context"><button className="context-select"><span className="context-label">Organization</span><strong>Acme Inc.</strong><ChevronDown size={14} /></button><span className="context-divider" />
        <button className="context-select" onClick={() => { setContextOpen(value => !value); setContextSearch(''); }} aria-expanded={contextOpen}><span className="context-label">Project</span><strong>{project?.name ?? 'All projects'}</strong><ChevronDown size={14} /></button><span className="context-divider" />
        <label className="context-select environment-select"><span className="context-label">Environment</span><select aria-label="Environment" value={environment} onChange={e => { setEnvironment(e.target.value); notify(t("Environment changed to {{environment}}", { environment: t(e.target.value) })); }}><option>Production</option><option>Staging</option><option>Development</option></select><ChevronDown size={14} /></label></div>
      <div className="ops-top-actions"><button type="button" className="ops-icon-button console-top-search" aria-label={t("Quick search")} onClick={openSearch}><Search size={17} /></button><span className="demo-pill"><i /> Demo data</span><button className="ops-language" onClick={() => setLanguage(language === 'en' ? 'vi' : 'en')}>{language.toUpperCase()}</button><button className="ops-icon-button" onClick={toggleTheme} aria-label="Toggle theme">{theme === 'light' ? <Moon size={17} /> : <Sun size={17} />}</button><button className="ops-avatar" aria-label="Account menu">M</button></div>
    </header>
    {contextOpen && <div className="context-popover"><label className="search-input"><Search size={15} /><input autoFocus placeholder="Search projects..." value={contextSearch} onChange={e => setContextSearch(e.target.value)} /></label><button className="context-project-option" onClick={() => { setProject(null); setPage('Projects'); setContextOpen(false); }}><span className="project-mini-icon">⌂</span><span><strong>All projects</strong><small>Acme Inc.</small></span></button>{projectList.filter(item => `${item.name} ${item.slug}`.toLowerCase().includes(contextSearch.toLowerCase())).map(item => <button className="context-project-option" key={item.slug} onClick={() => { openProject(item); setContextOpen(false); }}><span className="project-mini-icon">{item.icon}</span><span><strong>{item.name}</strong><small>{item.slug}</small></span>{item.slug === project?.slug && <Check size={15} />}</button>)}</div>}
    {mobileNav && <button className="ops-backdrop" aria-label="Close navigation" onClick={() => setMobileNav(false)} />}
    <aside className={`ops-sidebar ${mobileNav ? 'open' : ''}`}>
      <button type="button" className="console-search-trigger" onClick={openSearch} aria-label={t("Quick search")}><Search size={15} /><span>{t("Quick search")}</span><kbd>⌘ K</kbd></button>
      {project ? <><button className="back-workspace" onClick={() => { setProject(null); setPage('Projects'); setMobileNav(false); }}><ArrowLeft size={15} /> Back to workspace</button><div className="sidebar-project"><span className="project-mini-icon">{project.icon}</span><span><strong>{project.name}</strong><small>{project.slug}</small></span><MoreHorizontal size={17} /></div><div className="nav-caption">PROJECT</div>{workspaceItems.slice(0, 1).map(item => <NavButton key={item.label} {...item} active={page === item.label} onClick={() => { setPage(item.label); setMobileNav(false); }} />)}<div className="nav-caption">INFRASTRUCTURE</div>{workspaceItems.slice(1, 2).map(item => <NavButton key={item.label} {...item} active={page === item.label} onClick={() => { setPage(item.label); setMobileNav(false); }} />)}<div className="nav-caption">DELIVERY</div>{workspaceItems.slice(2, 5).map(item => <NavButton key={item.label} {...item} active={page === item.label} onClick={() => { setPage(item.label); setMobileNav(false); }} />)}<div className="nav-caption">OBSERVABILITY</div>{workspaceItems.slice(5).map(item => <NavButton key={item.label} {...item} active={page === item.label} onClick={() => { setPage(item.label); setMobileNav(false); if (item.label === 'Logs') setLogsOpen(true); }} />)}<div className="nav-caption">CONFIGURATION</div><NavButton label="Settings" icon={Settings} active={page === 'Settings'} onClick={() => setPage('Settings')} />
      </> : <><div className="nav-caption workspace-caption">WORKSPACE</div><NavButton label="Projects" icon={FolderKanban} active={page === 'Projects'} onClick={() => { setPage('Projects'); setMobileNav(false); }} />{adminItems.map(item => <NavButton key={item.label} {...item} active={page === item.label} onClick={() => { setPage(item.label); setMobileNav(false); }} />)}</>}
      <div className="sidebar-bottom"><div className="sidebar-user"><span className="ops-avatar small">M</span><span><strong>Minh Tran</strong><small>Workspace admin</small></span><MoreHorizontal size={17} /></div></div>
    </aside>
    <main className={`ops-main ${logsOpen ? 'has-logs' : ''}`}>
      <div className="ops-content">
        {page === 'Projects' ? <>
          <div className="page-heading"><div><div className="eyebrow">WORKSPACE</div><h1>{t('Projects')}</h1><p>Manage your cloud projects and infrastructure.</p></div><button className="primary-button" onClick={openCreateProject}><Plus size={16} /> {t('Create project')}</button></div>
          <div className="project-toolbar"><label className="search-input"><Search size={17} /><input placeholder="Search projects..." value={projectSearch} onChange={e => setProjectSearch(e.target.value)} /><button type="button" className="search-shortcut" onClick={openSearch} aria-label={t("Open quick search")}><kbd>⌘ K</kbd></button></label><button className="filter-button"><span>All projects</span><ChevronDown size={14} /></button></div>
          {shownProjects.length ? <div className="project-grid">{shownProjects.map(item => <article className="project-card" key={item.slug}><div className="project-card-top"><span className="project-emoji">{item.icon}</span><button className="plain-icon" aria-label="Project options"><MoreHorizontal size={18} /></button></div><h2>{item.name}</h2><p>{item.description}</p><div className="project-slug"><code>{item.slug}</code><span>{item.region}</span></div><div className="project-card-footer"><span><i className="health-dot" />{item.services} services <small>· Updated {item.updated}</small></span><button className="text-button" onClick={() => openProject(item)}>Open project <ArrowRight size={14} /></button></div></article>)}</div> : <div className="empty-state"><FolderKanban size={25} /><h2>No projects found</h2><p>Try another search term.</p></div>}
          <div className="sample-note"><CircleHelp size={15} /> This workspace uses consistent sample data for preview.</div>
        </> : <>
          <div className="page-heading project-heading"><div><div className="eyebrow"><button onClick={() => { setProject(null); setPage('Projects'); }}>{t('Projects')}</button><span>/</span>{project?.name ?? 'Storefront Platform'}</div><h1>{t(title)}</h1><p>{page === 'Architecture' ? 'Explore and review your service topology.' : page === 'Overview' ? 'Your project at a glance.' : `${title} for ${project?.name ?? 'Storefront Platform'}.`}</p></div><div className="heading-actions"><span className="healthy-chip"><i /> All systems operational</span><button className="secondary-button" onClick={() => { setLogsOpen(true); setPage('Logs'); }}><TerminalSquare size={15} /> {t('View logs')}</button><button className="primary-button" onClick={() => setDraftOpen(true)}><Plus size={16} /> {t('Add resource')}</button></div></div>
          {page === 'Overview' && <><div className="stat-grid"><Stat icon={Activity} label="Service health" value="8 / 8" suffix="All healthy" good /><Stat icon={GitBranch} label="Running tasks" value="12" suffix="Across 4 services" /><Stat icon={Layers} label="Current release" value="v2.8.4" suffix="Deployed 14 min ago" /><Stat icon={Activity} label="Request latency" value="42 ms" suffix="p95 · last 1 hour" good /></div><div className="overview-grid"><div className="panel"><PanelHeading title="Services" link="View all" onClick={() => setPage('Services')} /><ServiceTable resources={resources.slice(0, 3)} onSelect={r => { setSelectedId(r.id); setPage('Architecture'); }} /></div><div className="panel activity-panel"><PanelHeading title="Recent deployments" link="View all" onClick={() => setPage('Deployments')} /><div className="deployment-row"><span className="deployment-check"><Check size={13} /></span><span><strong>Release v2.8.4</strong><small>Core API · main · 14 min ago</small></span><span className="status-tag">Succeeded</span></div><div className="deployment-row"><span className="deployment-check"><Check size={13} /></span><span><strong>Release v2.8.3</strong><small>Web Frontend · main · 2 hours ago</small></span><span className="status-tag">Succeeded</span></div><div className="deployment-row"><span className="deployment-check"><Check size={13} /></span><span><strong>Release v2.8.2</strong><small>Core API · main · yesterday</small></span><span className="status-tag">Succeeded</span></div></div></div></>}
          {page === 'Architecture' && <div className="architecture-layout"><section className="architecture-panel"><div className="architecture-toolbar"><SegmentedControl className="console-view-mode" label={t("Architecture view")} value={viewMode} onValueChange={value => { if (value === 'Canvas' || value === 'List') setViewMode(value); }} options={[{ value: 'Canvas', label: <><Network size={14} aria-hidden="true" />{t("Canvas")}</> }, { value: 'List', label: <><List size={14} aria-hidden="true" />{t("List")}</> }]} /><span className="canvas-hint">{resources.length} resources · {draft.length} draft changes</span><button className="secondary-button small" onClick={() => notify('Canvas fitted to view')}><ZoomIn size={15} /> Fit view</button></div>
              {viewMode === 'Canvas' ? <div className="flow-wrap"><ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodeClick={(_event: import('react').MouseEvent, node: Node) => setSelectedId(node.id)} fitView fitViewOptions={{ padding: .3 }} minZoom={.35} maxZoom={1.6} proOptions={{ hideAttribution: true }}><Background color="var(--dot)" gap={20} size={1} /><Controls position="bottom-left" showInteractive={false} /><MiniMap position="bottom-right" nodeColor="var(--accent-soft)" maskColor="var(--minimap-mask)" /></ReactFlow></div> : <div className="resource-list">{allResources.map(r => <button key={r.id} className="resource-list-row" onClick={() => setSelectedId(r.id)}><span className="resource-node-icon">{r.type === 'Database' ? <Database size={17} /> : <Server size={17} />}</span><span><strong>{r.name}</strong><small>{r.type}</small></span><span className={r.status === 'Draft' ? 'status-tag draft' : 'status-tag'}>{r.status}</span><ArrowRight size={15} /></button>)}</div>}
              <div className="canvas-footer"><span><span className="legend-line" /> Dependency</span><span><span className="legend-line dashed" /> Draft connection</span><span>Drag to pan · Scroll to zoom</span></div>
            </section>{selected && <aside className="inspector"><div className="inspector-heading"><div><span className="eyebrow">RESOURCE INSPECTOR</span><h2>{selected.name}</h2></div><button className="plain-icon" onClick={() => setSelectedId(null)} aria-label="Close inspector"><X size={17} /></button></div><div className="inspector-kind"><span className="resource-node-icon">{selected.type === 'Database' ? <Database size={18} /> : selected.type === 'Gateway' ? <Cloud size={18} /> : <Server size={18} />}</span><span><strong>{selected.type}</strong><small>{selected.id.startsWith('draft') ? 'Draft resource' : 'AWS resource'}</small></span></div><div className="inspector-status"><span>Status</span><span className={selected.status === 'Draft' ? 'status-tag draft' : 'status-tag'}><i />{selected.status}</span></div><div className="inspector-field"><span>Resource ID</span><code>{selected.id}</code></div><div className="inspector-field"><span>Configuration</span><p>{selected.detail}</p></div><div className="inspector-actions"><button className="secondary-button" onClick={() => { setLogsOpen(true); setServiceFilter(selected.id === 'postgres' ? 'postgres' : selected.id === 'gateway' ? 'gateway' : selected.id); }}><TerminalSquare size={15} /> View logs</button><button className="secondary-button" onClick={() => setDraftOpen(true)}>Edit resource</button></div></aside>}</div>}
          {page === 'Services' && <div className="panel full-panel"><PanelHeading title="Services" link={`${resources.length} services`} /><ServiceTable resources={resources} onSelect={r => { setSelectedId(r.id); setPage('Architecture'); }} /></div>}
          {page === 'Logs' && <div className="logs-page panel"><div className="log-controls"><label className="search-input"><Search size={16} /><input placeholder="Search logs..." /></label><select value={serviceFilter} onChange={e => setServiceFilter(e.target.value)}><option>All services</option><option>api</option><option>web</option><option>gateway</option><option>postgres</option></select><select value={levelFilter} onChange={e => setLevelFilter(e.target.value)}><option>All levels</option><option>INFO</option><option>WARN</option><option>ERROR</option></select><span className="live-label"><i /> Live tail</span></div><LogRows rows={logs} /></div>}
          {page === 'Metrics' && <div className="metrics-grid">{(['CPU utilization', 'Memory usage', 'Request latency'] as const).map((metric, index) => <div className="panel metric-panel" key={metric}><div className="metric-title"><div><span className="eyebrow">LAST 24 HOURS</span><h2>{metric}</h2></div><select><option>All services</option><option>Core API</option></select></div><strong className="metric-value">{index === 0 ? '34%' : index === 1 ? '58%' : '42 ms'} <small>↓ 4.2%</small></strong><div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><AreaChart data={metricData}><defs><linearGradient id={`chart-fill-${index}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--accent)" stopOpacity={.2} /><stop offset="95%" stopColor="var(--accent)" stopOpacity={0} /></linearGradient></defs><CartesianGrid stroke="var(--line)" strokeDasharray="3 3" vertical={false} /><XAxis dataKey="time" tick={{ fill: 'var(--muted)', fontSize: 10 }} tickLine={false} axisLine={false} interval={5} /><YAxis tick={{ fill: 'var(--muted)', fontSize: 10 }} tickLine={false} axisLine={false} width={32} /><Tooltip contentStyle={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, color: 'var(--ink)' }} /><Area type="monotone" dataKey={index === 0 ? 'cpu' : index === 1 ? 'memory' : 'latency'} stroke="var(--accent)" strokeWidth={2} fill={`url(#chart-fill-${index})`} /></AreaChart></ResponsiveContainer></div></div>)}</div>}
          {page === 'Pipelines' && <div className="panel full-panel"><PanelHeading title="Pipelines" link="3 pipelines" /><div className="table-scroll"><table><thead><tr><th>Pipeline</th><th>Branch</th><th>Last run</th><th>Status</th><th /></tr></thead><tbody>{pipelineRows.map(row => <tr key={row.name} onClick={() => setRowDetail({ title: row.name, subtitle: row.branch, status: row.status, detail: row.detail })} tabIndex={0}><td><span className="table-service"><span className="resource-node-icon"><GitBranch size={15} /></span><strong>{row.name}</strong></span></td><td>{row.branch}</td><td>{row.lastRun}</td><td><OperationStatus status={row.status} /></td><td><ArrowRight size={14} /></td></tr>)}</tbody></table></div></div>}
          {page === 'Deployments' && <div className="panel full-panel"><PanelHeading title="Deployments" link="3 recent releases" /><div className="table-scroll"><table><thead><tr><th>Release</th><th>Target</th><th>Time</th><th>Status</th><th /></tr></thead><tbody>{deploymentRows.map(row => <tr key={row.name + row.target} onClick={() => setRowDetail({ title: row.name, subtitle: row.target, status: row.status, detail: row.detail })} tabIndex={0}><td><strong>{row.name}</strong></td><td>{row.target}</td><td>{row.time}</td><td><OperationStatus status={row.status} /></td><td><ArrowRight size={14} /></td></tr>)}</tbody></table></div></div>}
          {['Members', 'Groups', 'Integrations', 'Settings'].includes(page) && <div className="panel full-panel"><PanelHeading title={title} /><div className="placeholder-state"><div className="placeholder-icon"><Layers size={21} /></div><h2>{t(title)}</h2><p>Sample {title.toLowerCase()} data for {project?.name ?? 'Storefront Platform'} will appear here.</p><button className="secondary-button" onClick={() => setPage('Overview')}>Back to overview</button></div></div>}
        </>}
      </div>
      {project && <button className={`logs-dock ${logsOpen ? 'active' : ''}`} onClick={() => setLogsOpen(value => !value)}><TerminalSquare size={16} /><strong>Logs</strong><span className="logs-dock-status"><i /> Live</span><span className="logs-dock-spacer" /><span>{logsOpen ? 'Close' : 'Open'} terminal</span><ChevronDown className={logsOpen ? 'rotated' : ''} size={15} /></button>}
      {project && logsOpen && <section className={`terminal-panel ${logsExpanded ? 'expanded' : ''}`}><header><div><TerminalSquare size={15} /><strong>Live logs</strong><span className="live-label"><i /> Streaming</span></div><div className="terminal-controls"><select value={serviceFilter} onChange={e => setServiceFilter(e.target.value)}><option>All services</option><option>api</option><option>web</option><option>gateway</option><option>postgres</option></select><select value={levelFilter} onChange={e => setLevelFilter(e.target.value)}><option>All levels</option><option>INFO</option><option>WARN</option><option>ERROR</option></select><button onClick={() => setLogsExpanded(value => !value)} aria-label={logsExpanded ? 'Collapse logs' : 'Expand logs'}><ZoomIn size={15} /></button><button onClick={() => setLogsOpen(false)} aria-label="Close logs"><X size={16} /></button></div></header><LogRows rows={logs} terminal /></section>}
    </main>
    <ConsoleDialog open={draftOpen} onOpenChange={setDraftOpen} title={t('Add a resource')} description={t('New resources stay in draft until reviewed.')}>
      {['Cache', 'Queue', 'Worker'].map((type, i) => <button className="resource-choice" key={type} onClick={() => addResource(type)}><span className="resource-node-icon">{i === 0 ? <Database size={17} /> : i === 1 ? <Activity size={17} /> : <Server size={17} />}</span><span><strong>{t(type === 'Cache' ? 'Redis cache' : type === 'Queue' ? 'Message queue' : 'Worker service')}</strong><small>{t(type === 'Cache' ? 'Low-latency in-memory storage' : type === 'Queue' ? 'Asynchronous event processing' : 'Background job processing')}</small></span><Plus size={16} /></button>)}
      <div className="modal-footer"><button className="secondary-button" onClick={() => setDraftOpen(false)}>{t('Cancel')}</button></div>
    </ConsoleDialog>
    <ConsoleDialog open={createOpen} onOpenChange={setCreateOpen} title={t('Create project')} description={t('Start a new cloud project in Acme Inc.')}>
      <form onSubmit={event => {
        event.preventDefault();
        const name = newProjectName.trim();
        if (!name) return;
        const base = name.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/g, 'd').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'project';
        const slug = projectList.some(item => item.slug === base) ? `${base}-${crypto.randomUUID().slice(0, 8)}` : base;
        const item = { name, slug, description: 'New cloud project', region: newProjectRegion, services: 0, icon: '📦', updated: 'just now' };
        setProjectList(current => [item, ...current]); openProject(item); setCreateOpen(false); notify('Project created in demo workspace');
      }}>
        <label className="form-field"><span>{t('Project name')}</span><input autoFocus required maxLength={48} placeholder={t('e.g. Customer portal')} value={newProjectName} onChange={event => setNewProjectName(event.target.value)} /></label>
        <label className="form-field"><span>{t('Default region')}</span><select value={newProjectRegion} onChange={event => setNewProjectRegion(event.target.value)}><option>us-east-1</option><option>us-west-2</option><option>eu-west-1</option></select></label>
        <div className="modal-footer"><button type="button" className="secondary-button" onClick={() => setCreateOpen(false)}>{t('Cancel')}</button><button type="submit" className="primary-button"><Plus size={15} />{t('Create project')}</button></div>
      </form>
    </ConsoleDialog>
    {draft.length > 0 && <button className="review-draft" onClick={() => setReviewOpen(true)}><span className="draft-count">{draft.length}</span> Review draft <ArrowRight size={15} /></button>}
    <ConsoleDialog open={reviewOpen} onOpenChange={setReviewOpen} title={t('Review draft')} description={t('{{count}} resource changes in {{environment}}.', { count: draft.length, environment: t(environment) })}>
      <div className="review-summary"><span className="draft-change-icon"><Plus size={15} /></span><span><strong>{t('Add resource')}</strong><small>{t('Connected to application services · dashed line on canvas')}</small></span></div>
      {draft.map(resource => <div className="review-change" key={resource.id}><span className="status-tag draft">{t('Added')}</span><span><strong>{resource.name}</strong><small>{resource.type} · {resource.detail}</small></span></div>)}
      <div className="review-note">{t('Changes remain a local draft in this demo. No infrastructure has been deployed.')}</div>
      <div className="modal-footer"><button className="secondary-button" onClick={() => setReviewOpen(false)}>{t('Continue editing')}</button><button className="primary-button" onClick={() => { setReviewOpen(false); notify('Draft reviewed. No deployment was started.'); }}>{t('Mark reviewed')}</button></div>
    </ConsoleDialog>
    <ConsoleDialog open={Boolean(rowDetail)} onOpenChange={open => { if (!open) setRowDetail(null); }} title={rowDetail?.title ?? ''} description={rowDetail?.subtitle}>
      {rowDetail && <><div className="detail-status-row"><span>{t('Status')}</span><OperationStatus status={rowDetail.status} /></div><div className="review-note">{rowDetail.detail}</div><div className="modal-footer"><button className="secondary-button" onClick={() => setRowDetail(null)}>{t('Close details')}</button></div></>}
    </ConsoleDialog>
    <ConsoleDialog open={searchOpen} onOpenChange={setSearchOpen} title={t('Quick search')} className="console-search-dialog">
      {searchOpen && <CommandPalette className="console-command-palette" autoFocus items={commandItems} label={t('Search projects, pages and actions')} placeholder={t('Search projects, pages and actions…')}
        onClose={() => setSearchOpen(false)} onSelect={item => { setSearchOpen(false); commandItems.find(command => command.id === item.id)?.run(); }} />}
      <footer className="console-command-hints"><span><kbd>↑</kbd><kbd>↓</kbd>{t('Navigate')}</span><span><kbd>Enter</kbd>{t('Open')}</span><span><kbd>Esc</kbd>{t('Close')}</span></footer>
    </ConsoleDialog>
    <div className="console-toast-region">{toast && <Toast key={toast.id} title={t(toast.message)} open={toast.open} onOpenChange={dismissToast} />}</div>
  </div>;
}

function NavButton({ label, icon: Icon, active, onClick }: { label: Page; icon: typeof Layers; active: boolean; onClick: () => void }) { const { t } = useI18n(); return <button className={`ops-nav-item ${active ? 'active' : ''}`} aria-current={active ? 'page' : undefined} onClick={onClick}><Icon size={17} /><span>{t(label)}</span></button>; }
function Stat({ icon: Icon, label, value, suffix, good }: { icon: typeof Layers; label: string; value: string; suffix: string; good?: boolean }) { return <div className="stat-card"><span className="stat-icon"><Icon size={18} /></span><span className="stat-label">{label}</span><strong>{value}</strong><small className={good ? 'good-copy' : ''}>{good && <i />}{suffix}</small></div>; }
function PanelHeading({ title, link, onClick }: { title: string; link?: string; onClick?: () => void }) { return <header className="panel-heading"><h2>{title}</h2>{link && <button className="text-button" onClick={onClick}>{link} <ArrowRight size={14} /></button>}</header>; }
function ServiceTable({ resources, onSelect }: { resources: Resource[]; onSelect: (resource: Resource) => void }) { return <div className="table-scroll"><table><thead><tr><th>Service</th><th>Type</th><th>Status</th><th>Region</th><th /></tr></thead><tbody>{resources.map((r, i) => <tr key={r.id} onClick={() => onSelect(r)} tabIndex={0}><td><span className="table-service"><span className="resource-node-icon">{r.type === 'Database' ? <Database size={15} /> : r.type === 'Gateway' ? <Cloud size={15} /> : <Server size={15} />}</span><strong>{r.name}</strong></span></td><td>{r.type}</td><td><span className="status-tag"><i />{r.status}</span></td><td>{['us-east-1a', 'us-east-1b', 'us-east-1'][i % 3]}</td><td><ArrowRight size={14} /></td></tr>)}</tbody></table></div>; }
function LogRows({ rows, terminal = false }: { rows: string[][]; terminal?: boolean }) { return <div className={`log-rows ${terminal ? 'terminal-rows' : ''}`}>{rows.length ? rows.map((row, i) => <div className="log-row" key={`${row[0]}-${i}`}><time>{row[0]}</time><span className={`log-level level-${row[1].toLowerCase()}`}>{row[1]}</span><span className="log-service">{row[2]}</span><code>{row[3]}</code></div>) : <div className="log-empty">No logs match these filters.</div>}</div>; }
function OperationStatus({ status }: { status: string }) { const className = status === 'Running' ? 'running' : status === 'Rolled back' ? 'rolled-back' : 'success'; return <span className={`operation-status ${className}`}><i />{status}</span>; }

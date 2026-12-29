import { OutputFormat } from '../features/outputs/Format';
import { MemoryDialog } from '../features/memory/MemoryDialog';
import { ThemePicker } from './theme';
import { Composer, Turn, Progress, emptyDraft, progressText, type Draft } from '../features/assistant/Conversation';
import { Download } from '../components/Download';
import { LanguagePicker, translate, useI18n } from '../lib/i18n';
import { useAuth } from '../features/auth/AuthProvider';
import { AccountControl } from '../features/auth/AccountControl';
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, listConversations, createConversation, sendConversationMessage, type ChatMessage, type ContextRef } from '../lib/api';
import { Results } from '../features/outputs/Results';
import { errorMessage, isRunning, readHistory, STORAGE_KEY, useRun, useConversation } from './run-state';
import { Icon } from '../components/Icon';
import { BrandMark } from '../components/BrandMark';
import { QuickGuide } from '../components/QuickGuide';
import { Sidebar, statusLabel, Welcome } from '../components/WorkspaceChrome';
import { Observability } from '../features/operations/Observability';
import { QuickSearch } from '../components/QuickSearch';
import { navigateViewKeys, operationViews, outputViews, useNavigation } from './navigation';
import { useBackendConnection } from './connection';
import { LoadingState, ServiceState } from '../components/ServiceState';
import { WorkspaceLoading } from '../components/WorkspaceLoading';

const DemoConsole = import.meta.env.DEV || import.meta.env.MODE === 'demo'
  ? lazy(async () => ({ default: (await import('../features/console/OperationsConsole')).OperationsConsole }))
  : null;

function AssistantWorkspace() {
  const { t, language } = useI18n();
  const { user } = useAuth();
  const historyKey = user ? STORAGE_KEY + '.' + user.id : STORAGE_KEY;
  const [history, setHistory] = useState(() => readHistory(historyKey));
  const [message, setMessage] = useState<string | ApiError>('');
  const connection = useBackendConnection();
  const [busy, setBusy] = useState(false);
  const [outgoing, setOutgoing] = useState<{ scope: string; before: number; draft: Draft } | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [focusVersion, setFocusVersion] = useState(0);
  const draftKey = history.active ?? 'new';
  const { text: draftText, attachments } = drafts[draftKey] ?? emptyDraft;
  const [navigationOpen, setNavigationOpen] = useState(false);
  const [destination, navigate] = useNavigation();
  const { page, view: observabilityView } = destination;
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try { return localStorage.getItem('magi.sidebar.collapsed') === 'true'; } catch { return false; }
  });
  const [searchOpen, setSearchOpen] = useState(false);
  const [memoryView, setMemoryView] = useState<'conversation' | 'account' | null>(null);
  const closeSearch = useCallback(() => setSearchOpen(false), []);
  const [chatHidden, setChatHidden] = useState(false);
  const [width, setWidth] = useState(() => {
    try { return Number(localStorage.getItem('magi.chat.width')) || 360; }
    catch { return 360; }
  });
  function resizeChat(next: number) {
    const size = Math.round(Math.min(640, Math.max(280, next)));
    setWidth(size);
    try { localStorage.setItem('magi.chat.width', String(size)); } catch { /* Session only. */ }
  }
  const [mobilePanel, setMobilePanel] = useState<'conversation' | 'workspace'>('conversation');
  const closeNavigation = useCallback(() => setNavigationOpen(false), []);
  const guide = useRef<HTMLDialogElement>(null);
  const activeMutation = useRef(false);
  const pending = useRef<{ signature: string; key: string } | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const entry = history.runs.find((run) => run.id === history.active);
  const legacy = useRun(entry?.kind !== 'conversation' ? history.active : null);
  const assistant = useConversation(entry?.kind === 'conversation' ? history.active : null);
  const conversation = assistant.conversation;
  const snapshot = conversation?.run ?? (entry?.kind !== 'conversation' ? legacy.snapshot : null);
  const error = entry?.kind === 'conversation' ? assistant.error : legacy.error;
  const loadProblem = entry?.kind === 'conversation' ? assistant.problem : legacy.problem;
  const reload = entry?.kind === 'conversation' ? assistant.reload : legacy.reload;
  const status = snapshot?.status;
  const questionSet = status === 'WAITING_FOR_INPUT' ? snapshot?.question_set : undefined;
  const turns: ChatMessage[] = conversation?.messages ?? snapshot?.messages ?? (entry ? [{ role: 'user', text: entry.prompt }] : []);
  const outgoingVisible = outgoing?.scope === draftKey && !turns.slice(outgoing.before).some(turn =>
    turn.role === 'user' && turn.text === outgoing.draft.text);
  const questionId = questionSet?.questions[0]?.id ?? conversation?.intake?.readiness.question?.id;
  const activeQuestionIndex = questionId ? turns.map((turn) =>
    turn.role === 'assistant' && turn.kind === 'question' ? turn.question.id : null).lastIndexOf(questionId) : -1;
  const processing = Boolean(conversation?.busy || (!conversation?.engine_error && status && isRunning(status)) || (entry && !snapshot && !conversation));
  const followUp = Boolean(conversation) || status === 'SUCCEEDED' || status === 'FAILED';
  const formatKey = historyKey + '.cloudformation';
  const [cloud, setCloud] = useState(() => {
    try { return localStorage.getItem(formatKey) === 'true'; } catch { return false; }
  });
  function choose(value: boolean) {
    setCloud(value);
    try { localStorage.setItem(formatKey, String(value)); } catch { /* Session only. */ }
  }
  const zip = snapshot?.artifacts?.[cloud ? 'cloudformation.zip' : 'terraform.zip'];
  const zipLabel = t(cloud ? 'Download CloudFormation ZIP' : 'Download Terraform ZIP');
  const serviceGate = !connection.hasConnected && !connection.available;
  const canObserve = connection.role === 'admin';
  const loadingConversation = Boolean(entry && !snapshot && !conversation && !error);

  function setPage(next: 'assistant' | 'observability') { navigate({ page: next, view: observabilityView, ...(next === 'assistant' ? { panel: 'conversation' as const } : {}) }); }
  useEffect(() => { if (destination.page === 'assistant' && destination.panel) setMobilePanel(destination.panel); }, [destination.page, destination.panel]);
  useEffect(() => {
    const section = page === 'observability'
      ? `${t(operationViews.find((item) => item.id === observabilityView)?.label ?? 'Overview')} | ${t('Observability')}`
      : `${t(destination.output === 'terraform' && destination.codeHistory ? 'Version history' : outputViews.find((item) => item.id === destination.output)?.label ?? 'Assistant')} | ${t(entry ? 'Conversation' : 'New conversation')}`;
    document.title = `${section} | MAGI-AWS`;
  }, [page, observabilityView, destination.output, destination.codeHistory, entry?.id, t]);
  useEffect(() => {
    try { localStorage.setItem('magi.sidebar.collapsed', String(sidebarCollapsed)); } catch { /* Navigation still works. */ }
  }, [sidebarCollapsed]);
  useEffect(() => {
    let sequence = 0;
    function shortcuts(event: KeyboardEvent) {
      const target = event.target as HTMLElement;
      const editing = target.closest('input, textarea, select, [role=combobox], [contenteditable="true"]');
      if (event.isComposing || event.repeat || document.querySelector('dialog[open]')) return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault(); setNavigationOpen(false); setSearchOpen(true); return;
      }
      if (editing || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === '/') { event.preventDefault(); setNavigationOpen(false); setSearchOpen(true); }
      if (event.key.toLowerCase() === 's' && Date.now() - sequence < 1000) {
        event.preventDefault();
        if (innerWidth > 1050) setSidebarCollapsed((current) => !current);
        else setNavigationOpen((current) => !current);
        sequence = 0;
      } else sequence = event.key.toLowerCase() === 't' ? Date.now() : 0;
    }
    window.addEventListener('keydown', shortcuts);
    return () => window.removeEventListener('keydown', shortcuts);
  }, []);

  useEffect(() => {
    try { localStorage.setItem(historyKey, JSON.stringify(history)); } catch { /* The current session still works. */ }
  }, [history, historyKey]);

  useEffect(() => {
    if (!user || !connection.available) return;
    const controller = new AbortController();
    void listConversations(controller.signal).then((runs) => {
      if (!controller.signal.aborted) setHistory((current) => ({ ...current,
        runs: [...current.runs, ...runs.filter((item) => !current.runs.some((saved) => saved.id === item.id))].slice(0, 20),
      }));
    }).catch(() => { /* Existing chats remain available; readiness handles connection errors. */ });
    return () => controller.abort();
  }, [user?.id, connection.available]);

  useEffect(() => {
    const sessionStatus = status ?? (conversation ? 'READY' : undefined);
    if (entry && sessionStatus) setHistory((current) => {
      if (!current.runs.some((item) => item.id === entry.id && item.status !== sessionStatus)) return current;
      return { ...current, runs: current.runs.map((item) => item.id === entry.id ? { ...item, status: sessionStatus } : item) };
    });
  }, [entry?.id, status, conversation?.conversation_id]);

  useEffect(() => {
    if (log.current) log.current.scrollTop = turns.length || outgoingVisible || processing || busy ? log.current.scrollHeight : 0;
  }, [history.active, turns.length, processing, busy, outgoingVisible]);

  function selectRun(id: string | null) {
    setPage('assistant');
    setMessage('');
    setProposal(undefined);
    pending.current = null;
    setNavigationOpen(false);
    setChatHidden(false);
    setMobilePanel('conversation');
    setHistory((current) => ({ ...current, active: id }));
  }

  function updateDraft(update: (draft: Draft) => Draft) {
    setDrafts((current) => ({ ...current, [draftKey]: update(current[draftKey] ?? emptyDraft) }));
  }

  function openSavedConversation(id: string) {
    setHistory((current) => current.runs.some((item) => item.id === id) ? current : {
      ...current, runs: [{ id, prompt: 'Saved conversation', status: 'READY' as const, kind: 'conversation' as const }, ...current.runs].slice(0, 20),
    });
    selectRun(id);
  }

  async function submit<T>(signature: string, operation: (key: string) => Promise<T>): Promise<T | null> {
    if (activeMutation.current) return null;
    if (pending.current?.signature !== signature) pending.current = { signature, key: crypto.randomUUID() };
    activeMutation.current = true;
    setBusy(true);
    setMessage('');
    try {
      const result = await operation(pending.current.key);
      pending.current = null;
      return result;
    } catch (problem) {
      if (problem instanceof ApiError && problem.status >= 400 && problem.status < 500 && ![408, 429].includes(problem.status)) pending.current = null;
      setMessage(problem instanceof ApiError ? problem : errorMessage(problem));
      if (problem instanceof ApiError && ['STALE_QUESTIONS', 'STALE_CONVERSATION'].includes(problem.code)) reload();
      return null;
    } finally {
      activeMutation.current = false;
      setBusy(false);
    }
  }

  const [proposal, setProposal] = useState<import('../lib/api').ConversationSnapshot['proposal']>();
  function reviewProposal(result: import('../lib/api').ConversationSnapshot) {
    setProposal(result.proposal);
    if (result.proposal) navigate({ ...destination, panel: 'workspace', output: 'architecture' });
  }

  async function send(text: string) {
    if (!connection.available || activeMutation.current) return;
    if (/^(?:xuất|give me|export)\s+cloudformation[.!?]?$/i.test(text.trim())) {
      choose(true);
      setDrafts(current => ({ ...current, [draftKey]: emptyDraft }));
      navigate({ ...destination, output: 'terraform', panel: 'workspace', codeHistory: false });
      return;
    }
    const scope = draftKey;
    const sent: Draft = { text, attachments: [...attachments] };
    setOutgoing({ scope, before: turns.length, draft: sent });
    setDrafts(current => ({ ...current, [scope]: emptyDraft }));
    let succeeded = false;
    try {
      if (conversation) {
        const signature = JSON.stringify([conversation.conversation_id, conversation.version, text, attachments]);
        const result = await submit(signature, (key) => sendConversationMessage(conversation, text, attachments, key));
        if (result) {
          succeeded = true;
          assistant.accept(result); reviewProposal(result);
          assistant.reload();
        }
        return;
      }
      const result = await submit(JSON.stringify([text, snapshot?.run_id, attachments]),
        (key) => createConversation(text, attachments, key, snapshot?.run_id));
      if (!result) return;
      succeeded = true;
      setHistory((current) => ({
        active: result.conversation_id,
        runs: [{ id: result.conversation_id, prompt: entry?.prompt ?? text, status: result.run?.status ?? 'READY', kind: 'conversation' as const },
          ...current.runs.filter((run) => run.id !== entry?.id && run.id !== result.conversation_id)].slice(0, 20),
      }));
      assistant.accept(result); reviewProposal(result);
    } finally {
      setOutgoing(null);
      if (!succeeded) setDrafts(current => ({ ...current, [scope]: sent }));
    }
  }

  function attach(reference: ContextRef) {
    if (busy || !followUp) return;
    if (!attachments.some((item) => item.kind === reference.kind && item.id === reference.id)) {
      if (attachments.length === 3) {
        setMessage('Remove an attachment before adding another.');
      } else {
        setMessage('');
        updateDraft((current) => ({ ...current, attachments: [...current.attachments, reference] }));
      }
    }
    setChatHidden(false);
    setMobilePanel('conversation');
    window.requestAnimationFrame(() => document.getElementById('message')?.focus());
  }

  function askResource(reference: ContextRef, question: string) {
    if (busy || processing || !followUp) return;
    // Each suggested question must resolve against its own selected resource.
    updateDraft(() => ({ text: question, attachments: [reference] }));
    setFocusVersion((version) => version + 1);
    setMessage('');
    setChatHidden(false);
    setMobilePanel('conversation');
  }

  return (
    <div className="layout" data-sidebar-collapsed={sidebarCollapsed} data-connection={connection.phase}>
      <Sidebar history={history} busy={busy} open={navigationOpen} onClose={closeNavigation} onSelect={selectRun}
        page={page} onPage={(next) => { setPage(next); setNavigationOpen(false); }}
        view={observabilityView} onView={(view) => { navigate({ page: 'observability', view }); setNavigationOpen(false); }}
        collapsed={sidebarCollapsed} onCollapse={() => setSidebarCollapsed((current) => !current)}
        canObserve={canObserve}
        onSearch={() => { setNavigationOpen(false); setSearchOpen(true); }}
        onGuide={() => { setNavigationOpen(false); guide.current?.showModal(); }} />

      <div className="shell">
        <header className="topbar">
          <div className="topbar-start"><button type="button" className="icon-button menu-toggle" aria-label={t("Open navigation")}
            aria-expanded={navigationOpen} onClick={() => setNavigationOpen(true)}><Icon name="menu" /></button>
            <div className="breadcrumb"><Icon name="layers" size={17} /><button type="button" className="breadcrumb-root" onClick={() => setPage('assistant')}>{t("Personal workspace")}</button><Icon name="chevron" size={12} />
              {page === 'observability' && <><button type="button" className="breadcrumb-parent" onClick={() => navigate({ page: 'observability', view: 'overview' })}>{t("Observability")}</button><Icon name="chevron" size={12} /></>}
              {page === 'observability' ? <strong>{t(operationViews.find((item) => item.id === observabilityView)?.label ?? 'Overview')}</strong> : <h1 title={entry?.prompt}>{entry?.prompt || t("Infrastructure")}</h1>}</div></div>
          <div className="topbar-actions"><button type="button" className="icon-button topbar-search" aria-label={t("Open quick search")} title={t("Quick search (/)")} onClick={() => setSearchOpen(true)}><Icon name="search" size={18} /></button>
            <LanguagePicker /><ThemePicker /><AccountControl onMemory={() => setMemoryView('account')} />
            <span className={`badge connection-status status-${!connection.available ? 'failed' : status?.toLowerCase() ?? 'idle'}`} role="status"><i />
              {!connection.available ? connection.checking ? t("Connecting…") : t("Disconnected") : error ? t("Connection error") : loadingConversation ? t("Loading chat") : t(statusLabel(status))}</span>
            <button type="button" className="icon-button guide-toggle" aria-label={t("Open quick guide")} onClick={() => guide.current?.showModal()}><Icon name="help" /></button>
          </div>
        </header>

        {serviceGate && (connection.phase === 'checking' ? <WorkspaceLoading /> : <main className="service-gate"><ServiceState variant="page" problem={connection.problem}
          busy={connection.checking} retryAt={connection.retryAt}
          onRetry={connection.retry} onSecondary={() => guide.current?.showModal()} /></main>)}
        {!serviceGate && page === 'observability' && !canObserve && <main className="service-gate"><ServiceState kind="forbidden" variant="page"
          onRetry={connection.retry} onSecondary={() => setPage('assistant')} secondaryLabel={t("Return to assistant")} /></main>}
        {!serviceGate && !connection.available && page === 'assistant' && <ServiceState variant="banner" problem={connection.problem}
          busy={connection.checking} retryAt={connection.retryAt} onRetry={connection.retry} />}
        <main className="workspace" data-panel={mobilePanel} data-output={destination.output ?? 'architecture'} hidden={page !== 'assistant' || serviceGate}>
          <nav className="mobile-panels" aria-label={t("Main panels")} onKeyDown={navigateViewKeys}>
            <button type="button" aria-pressed={mobilePanel === 'conversation'} onClick={() => { setMobilePanel('conversation'); navigate({ ...destination, panel: 'conversation' }); }}><Icon name="chat" size={17} />{t("Conversation")}</button>
            <button type="button" aria-pressed={mobilePanel === 'workspace'} onClick={() => { setMobilePanel('workspace'); navigate({ ...destination, output: destination.output ?? 'architecture', panel: 'workspace' }); }}><Icon name="layers" size={17} />{t("Results")}{zip && <span className="artifact-dot" />}</button>
          </nav>
          <div className="workspace-panels" data-chat-hidden={chatHidden} style={{ '--chat-width': width + 'px' } as React.CSSProperties}>
          <button type="button" className="icon-button chat-toggle" aria-label={t("Toggle chat")} title={t("Toggle chat")}
            aria-expanded={!chatHidden} onClick={() => setChatHidden(!chatHidden)}><Icon name="sidebar" size={16} /></button>
          <div className="chat-resize" role="separator" tabIndex={0} aria-label={t("Chat width")} aria-orientation="vertical"
            aria-valuemin={280} aria-valuemax={640} aria-valuenow={width}
            onPointerDown={event => event.currentTarget.setPointerCapture(event.pointerId)}
            onPointerMove={event => {
              if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                resizeChat(event.clientX - event.currentTarget.parentElement!.getBoundingClientRect().left);
              }
            }}
            onKeyDown={event => {
              if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
                event.preventDefault();
                resizeChat(width + (event.key === 'ArrowLeft' ? -16 : 16));
              }
            }} />
          <section className="assistant" aria-labelledby="assistant-title">
            <header className="section-header"><h2 id="assistant-title">{t("Assistant")}</h2>
              <button type="button" className="button secondary context-control" aria-label={t("Conversation context")} onClick={() => { assistant.reload(); setMemoryView('conversation'); }}><Icon name="book" size={15} />{t("Context")}</button></header>
            <div className="chat-log" ref={log} role="log" aria-label={t("Conversation")}>
              {!entry && !outgoingVisible && <Welcome disabled={busy} onChoose={(text) => {
                updateDraft((current) => ({ ...current, text }));
                setFocusVersion((version) => version + 1);
              }} />}
              {turns.map((turn, index) => <Turn key={index} message={turn}
                onReply={index === activeQuestionIndex && !busy && !processing && !error && connection.available ? (text) => { void send(text); } : undefined} />)}
              {outgoingVisible && outgoing && <Turn pending message={{ role: 'user', text: outgoing.draft.text, context: outgoing.draft.attachments }} />}
              {loadingConversation && <LoadingState label={t("Loading conversation…")} />}
              {(processing || busy) && !error && !loadingConversation && <div className="chat-turn assistant-turn">
                <span className="assistant-avatar"><BrandMark size={18} /></span>
                <div className="turn-content"><strong className="speaker">MAGI-AWS</strong>
                  <div className="working" role="status"><span className="thinking-dots" aria-hidden="true"><i /><i /><i /></span>
                    {busy ? t('Preparing a reply…') : t(progressText[status ?? 'RECEIVED'] ?? 'Processing…')}
                  </div>
                </div>
              </div>}
            </div>
            {message && (typeof message === 'string' ? <p className="notice" role="alert">{t(message)}</p>
              : message.language && ['INPUT_BLOCKED', 'INVALID_INPUT'].includes(message.code)
                ? <p className="notice" role="alert" lang={message.language}>{translate(errorMessage(message), message.language)}</p>
                : <ServiceState problem={message}
              onRetry={draftText.trim() && connection.available ? () => { void send(draftText); } : undefined} />)}
            {conversation?.engine_error && <div className="notice" role="status">
              <p>{translate(errorMessage(new ApiError(503, conversation.engine_error.code, '')), conversation.brief?.language ?? language)}</p>
              <button className="button secondary" type="button" onClick={reload}>{t("Retry engine connection")}</button>
            </div>}
            {error && <ServiceState problem={loadProblem} onRetry={reload} onSecondary={() => selectRun(null)} secondaryLabel={t("New chat")} />}
            <Composer key={draftKey} onSend={send}
              waiting={!!questionSet} followUp={followUp} busy={busy} processing={processing || !!error}
              unavailable={!connection.available} text={draftText} focusVersion={focusVersion} onChange={(text) => updateDraft((current) => ({ ...current, text }))}
              attachments={attachments} onRemove={(index) => updateDraft((current) => ({
                ...current, attachments: current.attachments.filter((_, position) => position !== index),
              }))} />
          </section>

          <section className="result" aria-labelledby="result-title">
            <h2 className="visually-hidden" id="result-title">{t("Results")}</h2>
            <div className="result-download">
              {zip && <Download className="export-button" href={zip} label={zipLabel}><Icon name="download" size={15} /><span>{zipLabel}</span></Download>}
            </div>
            {snapshot && isRunning(snapshot.status) && <Progress run={snapshot} />}
            {snapshot && isRunning(snapshot.status) && <p className="run-stage-summary" role="status"><Icon name="refresh" size={15} />{t(progressText[snapshot.stage ?? snapshot.status] ?? 'Processing…')}</p>}
            {conversation?.project && <section className="card" aria-label={t("Imported Terraform project")}>
              <header className="card-head"><h3>{t("Imported project · revision ")}{conversation.project.revision}</h3></header>
              <p className="card-note">{conversation.project.nodes.length}{t(conversation.project.nodes.length === 1 ? " node · " : " nodes · ")}{conversation.project.parsed ? t("Parsed") : t("Partial inspection")}{t(" · Terraform validation not run.")}</p>
              <div className="actions card-note">{Object.entries(conversation.project.artifacts).map(([name, href]) =>
                <Download key={name} href={href}>{name}</Download>)}</div>
            </section>}
            {conversation?.output_scope_mismatch && <p className="notice" role="status">{t("Current artifacts cover a smaller scope. They do not complete the goal saved in this conversation.")}</p>}
            <OutputFormat.Provider value={{ cloud, choose }}><Results proposal={proposal} onEdited={() => { setProposal(undefined); reload(); }} key={history.active ?? 'new'} run={snapshot} engineUnavailable={!!conversation?.engine_error} conversationId={entry?.kind === 'conversation' ? entry.id : undefined}
              view={destination.output ?? 'architecture'} onView={(output) => navigate({ ...destination, output, codeHistory: false, panel: 'workspace' })}
              showHistory={destination.codeHistory ?? false} onHistory={(codeHistory) => navigate({ ...destination, output: 'terraform', codeHistory, panel: 'workspace' })} onAttach={attach} onAsk={askResource}
              onStart={() => { setChatHidden(false); setMobilePanel('conversation'); navigate({ ...destination, panel: 'conversation' }); requestAnimationFrame(() => document.getElementById('message')?.focus()); }} /></OutputFormat.Provider>
          </section>
          </div>
        </main>
        {page === 'observability' && !serviceGate && canObserve && <Observability onOpenConversation={openSavedConversation} onAssistant={() => setPage('assistant')}
          view={observabilityView} onView={(view) => navigate({ page: 'observability', view })} />}
      </div>
      {memoryView && <MemoryDialog brief={conversation?.brief} conversationId={conversation?.conversation_id} view={memoryView} onClose={() => setMemoryView(null)} />}
      <QuickGuide ref={guide} />
      <QuickSearch open={searchOpen} onClose={closeSearch} history={history} busy={busy}
        canObserve={canObserve}
        onNavigate={(next) => navigate(next.page === 'assistant' ? { ...next, panel: 'conversation' } : next)} onSelectRun={selectRun} onGuide={() => guide.current?.showModal()} />
    </div>
  );
}

export default function App() {
  if (DemoConsole && new URLSearchParams(window.location.search).get('demo') === 'console') {
    return <Suspense fallback={<WorkspaceLoading />}><DemoConsole /></Suspense>;
  }
  return <AssistantWorkspace />;
}

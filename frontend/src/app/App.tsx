import { HelpDialog, NotificationBell } from '../features/support/WorkspaceSupport';
import { Suggestions, SuggestionContext } from '../features/assistant/Suggestions';
import type { FormAnswer } from '../lib/api';
import { AppQuestions } from '../features/assistant/AppQuestions';
import { DesignCard, StartSurvey, answeredQuestions } from '../features/assistant/StartSurvey';
import { OutputFormat } from '../features/outputs/Format';
import { MemoryDialog } from '../features/memory/MemoryDialog';
import { Composer, Turn, askedQuestions, emptyDraft, progressText, type Draft } from '../features/assistant/Conversation';
import { Download } from '../components/Download';
import { ChatLanguage, translate, useI18n } from '../lib/i18n';
import { useAuth } from '../features/auth/AuthProvider';
import { AccountPage } from '../features/auth/AccountPage';
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, listConversations, deleteConversation, renameConversation, createConversation, sendConversationMessage, type ChatMessage, type ContextRef } from '../lib/api';
import { availableViews, Results } from '../features/outputs/Results';
import { AgentProgress } from '../features/outputs/AgentProgress';
import { errorMessage, isRunning, readHistory, STORAGE_KEY, useRun, useConversation } from './run-state';
import { Icon } from '../components/Icon';
import { BrandMark } from '../components/BrandMark';
import { QuickGuide } from '../components/QuickGuide';
import { Sidebar, statusLabel, Welcome } from '../components/WorkspaceChrome';
import { chatTitle } from '../lib/chat-list';
import { QuickSearch } from '../components/QuickSearch';
import { navigateViewKeys, outputViews, useNavigation } from './navigation';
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
  const addressId = () => location.pathname.match(/^\/c\/([^/]+)/)?.[1] ?? null;
  const [history, setHistory] = useState(() => {
    const saved = readHistory(historyKey);
    const runs = saved.runs.filter(row => row.kind !== 'conversation');
    const legacyLink = location.hash.startsWith('#/assistant') || location.search === '?demo=console';
    const active = legacyLink || runs.some(row => row.id === saved.active) ? saved.active : null;
    return { active: addressId() ?? active, runs };
  });
  // The address the settings page was opened from: going back there keeps what was on screen.
  const beforeAccount = useRef<string | null>(null);
  const [accountOpen, setAccountOpen] = useState(location.pathname === '/account');
  useEffect(() => {
    const restore = () => {
      setAccountOpen(location.pathname === '/account');
      setHistory(current => location.hash || location.pathname === '/account' || location.pathname === beforeAccount.current ? current : ({ ...current, active: addressId() }));
    };
    window.addEventListener('popstate', restore);
    return () => window.removeEventListener('popstate', restore);
  }, []);
  const [message, setMessage] = useState<string | ApiError>('');
  const connection = useBackendConnection();
  const [busy, setBusy] = useState(false);
  const [outgoing, setOutgoing] = useState<{ scope: string; before: number; draft: Draft; answers?: FormAnswer[] } | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [focusVersion, setFocusVersion] = useState(0);
  const draftKey = history.active ?? 'new';
  const { text: draftText, attachments } = drafts[draftKey] ?? emptyDraft;
  const [navigationOpen, setNavigationOpen] = useState(false);
  const [destination, navigate] = useNavigation();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try { return localStorage.getItem('magi.sidebar.collapsed') === 'true'; } catch { return false; }
  });
  const [searchOpen, setSearchOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  function openHelp() { setNavigationOpen(false); setHelpOpen(true); }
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
  const deletion = useRef<HTMLDialogElement>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const deletingEntry = history.runs.find(run => run.id === deleting);
  const guide = useRef<HTMLDialogElement>(null);
  const activeMutation = useRef(false);
  const pending = useRef<{ signature: string; key: string } | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const entry = history.runs.find((run) => run.id === history.active) ?? (history.active
    ? { id: history.active, kind: 'conversation', prompt: '' } : undefined);
  const legacy = useRun(entry?.kind !== 'conversation' ? history.active : null);
  const assistant = useConversation(entry?.kind === 'conversation' ? history.active : null);
  const conversation = assistant.conversation;
  const [skipped, setSkipped] = useState(false);
  const [surveyKey, resetSurvey] = useState(0);
  const survey = conversation?.intake?.steps?.survey;
  const snapshot = conversation?.run ?? (entry?.kind !== 'conversation' ? legacy.snapshot : null);
  const error = entry?.kind === 'conversation' ? assistant.error : legacy.error;
  const loadProblem = entry?.kind === 'conversation' ? assistant.problem : legacy.problem;
  const reload = entry?.kind === 'conversation' ? assistant.reload : legacy.reload;
  const status = snapshot?.status;
  const questionSet = status === 'WAITING_FOR_INPUT' ? snapshot?.question_set : undefined;
  const turns: ChatMessage[] = conversation?.messages ?? snapshot?.messages ?? (entry ? [{ role: 'user', text: entry.prompt }] : []);
  const outgoingVisible = outgoing?.scope === draftKey && !turns.slice(outgoing.before).some(turn =>
    turn.role === 'user' && turn.text === outgoing.draft.text);
  const pendingText = outgoingVisible ? outgoing?.draft.text ?? '' : '';
  const chatLanguage = conversation?.brief?.language ?? (
    /[à-ãè-êìíò-õùúýăđĩũơưạ-ỹ]|\b(toi|minh|tao|cho|can|muon|dung|lam|chay)\b/i.test(pendingText) ? 'vi'
      : /\b(build|create|use|want|need|run|my|for|the)\b/i.test(pendingText) ? 'en' : language);
  const chatText = (value: string) => translate(value, chatLanguage);
  const sentTurn: ChatMessage | undefined = outgoing ? { role: 'user', text: outgoing.draft.text, context: outgoing.draft.attachments,
    answers: outgoing.answers?.map(row => ({ ...row, question: '' })) } : undefined;
  /** The question already stands above this reply, so the reply only repeats the answer. */
  const shortAnswers = (turn: ChatMessage, before: ChatMessage[]) => {
    const previous = before.at(-1);
    const rows = answeredQuestions(turn, before, chatLanguage === 'vi');
    if (turn.role !== 'user' || !turn.answers || previous?.role !== 'assistant' || previous.kind !== 'question' || !previous.question.fields) return rows;
    return turn.answers.map(row => {
      const options = previous.question.fields?.find(field => field.id === row.field)?.options ?? [];
      return { question: '', answer: row.custom || row.ids.map((id, i) => options.find(option => option.value === id)?.label ?? row.labels?.[i] ?? id).join(', ') };
    });
  };
  const onboarding = !entry && !skipped && !outgoingVisible;
  const form = conversation?.intake?.readiness.question?.fields;
  const questionId = questionSet?.questions[0]?.id ?? conversation?.intake?.readiness.question?.id;
  const activeQuestionIndex = questionId ? turns.map((turn) =>
    turn.role === 'assistant' && turn.kind === 'question' ? turn.question.id : null).lastIndexOf(questionId) : -1;
  const running = !!status && isRunning(status) && !conversation?.engine_error;
  const processing = Boolean(conversation?.busy || running || (entry && !snapshot && !conversation));
  const followUp = Boolean(conversation) || status === 'SUCCEEDED' || status === 'FAILED';
  const formatKey = historyKey + '.cloudformation';
  const llmops = snapshot?.requirements?.profile === 'llmops';
  const [preferredCloud, setCloud] = useState(() => {
    try { return !!entry && localStorage.getItem(formatKey) === 'true'; } catch { return false; }
  });
  const cloud = !llmops && preferredCloud;
  function choose(value: boolean) {
    setCloud(value);
    try { localStorage.setItem(formatKey, String(value)); } catch { /* Session only. */ }
  }
  const zip = snapshot?.artifacts?.[cloud ? 'cloudformation.zip' : 'terraform.zip'];
  const hasResult = Boolean(running || conversation?.project || availableViews(snapshot).length);
  const settings = useRef<HTMLDivElement>(null);
  function openMemory(view: 'conversation' | 'account') {
    settings.current?.hidePopover();
    if (view === 'conversation') assistant.reload();
    setMemoryView(view);
  }
  const serviceGate = !connection.hasConnected && !connection.available;
  const loadingConversation = Boolean(entry && !snapshot && !conversation && !error);

  function showConversation() { navigate({ panel: 'conversation' }); }
  useEffect(() => { if (destination.panel) setMobilePanel(destination.panel); }, [destination.panel]);
  useEffect(() => {
    const section = `${t(destination.output === 'terraform' && destination.codeHistory ? 'Version history' : outputViews.find((item) => item.id === destination.output)?.label ?? 'Assistant')} | ${t(entry ? 'Conversation' : 'New conversation')}`;
    document.title = `MAGI · ${section}`;
  }, [destination.output, destination.codeHistory, entry?.id, t]);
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
    if (!connection.available) return;
    let controller: AbortController;
    function refresh() {
      controller?.abort();
      controller = new AbortController();
      const { signal } = controller;
      void listConversations(signal).then(runs => {
        if (signal.aborted) return;
        if (addressId() && !runs.some(row => row.id === addressId())) assistant.reload();
        setHistory(current => ({ ...current, runs: [...runs,
          ...current.runs.filter(row => (row.kind !== 'conversation' || row.id === current.active) && !runs.some(item => item.id === row.id))] }));
      }).catch(() => { /* Keep the current list on connection errors. */ });
    }
    refresh();
    window.addEventListener('focus', refresh);
    return () => { controller.abort(); window.removeEventListener('focus', refresh); };
  }, [user?.id, connection.available]);

  useEffect(() => {
    const sessionStatus = status ?? (conversation ? 'READY' : undefined);
    if (entry && sessionStatus) setHistory((current) => {
      if (!current.runs.some((item) => item.id === entry.id && item.status !== sessionStatus)) return current;
      return { ...current, runs: current.runs.map((item) => item.id === entry.id ? { ...item, status: sessionStatus } : item) };
    });
  }, [entry?.id, status, conversation?.conversation_id]);

  useEffect(() => {
    const form = log.current?.querySelector('.survey');
    if (form && turns.length) {
      form.scrollIntoView({ block: 'start' });
      return;
    }
    if (log.current) log.current.scrollTop = turns.length || outgoingVisible || processing || busy ? log.current.scrollHeight : 0;
  }, [history.active, turns.length, processing, busy, outgoingVisible, hasResult, mobilePanel, chatHidden]);

  function askToDelete(id: string) {
    setDeleting(id);
    deletion.current?.showModal();
  }

  async function renameChat(id: string, title: string) {
    const before = history.runs.find(run => run.id === id)?.title;
    const apply = (value?: string) => setHistory(current => ({ ...current, runs: current.runs.map(run => run.id === id ? { ...run, title: value } : run) }));
    apply(title);
    try {
      await renameConversation(id, title);
    } catch (problem) {
      apply(before);
      setMessage(problem instanceof ApiError ? problem : errorMessage(problem));
    }
  }

  async function removeConversation() {
    if (!deleting) return;
    try {
      await deleteConversation(deleting);
      try { localStorage.removeItem('magi.events.' + deleting); } catch { /* Optional. */ }
      // Deleting another chat keeps the open one on screen.
      if (deleting === history.active) selectRun(null);
      setHistory(current => ({ ...current, runs: current.runs.filter(item => item.id !== deleting) }));
    } catch (problem) {
      setMessage(problem instanceof ApiError ? problem : errorMessage(problem));
    }
  }

  function clearSurvey() {
    try { sessionStorage.removeItem('magi.survey.' + historyKey + '.new'); } catch { /* Storage can be disabled. */ }
  }

  function openAccount() {
    settings.current?.hidePopover();
    setNavigationOpen(false);
    if (location.pathname !== '/account') {
      beforeAccount.current = location.pathname;
      window.history.pushState(null, '', '/account');
    }
    setAccountOpen(true);
  }

  function closeAccount() {
    if (beforeAccount.current === null) return selectRun(history.active);
    window.history.pushState(null, '', beforeAccount.current);
    setAccountOpen(false);
  }

  function selectRun(id: string | null) {
    beforeAccount.current = null;
    setAccountOpen(false);
    const saved = history.runs.find(row => row.id === id);
    window.history.pushState(null, '', id && saved?.kind === 'conversation' ? '/c/' + id : '/');
    window.dispatchEvent(new Event('hashchange'));
    setSkipped(false);
    if (!id) {
      clearSurvey();
      resetSurvey(value => value + 1);
      choose(false);
    }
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
      if (problem instanceof ApiError && ['STALE_QUESTIONS', 'STALE_CONVERSATION', 'TURN_IN_PROGRESS'].includes(problem.code)) reload();
      return null;
    } finally {
      activeMutation.current = false;
      setBusy(false);
    }
  }

  const [proposal, setProposal] = useState<import('../lib/api').ConversationSnapshot['proposal']>();
  function reviewProposal(result: import('../lib/api').ConversationSnapshot) {
    setProposal(result.proposal);
    if (result.proposal) navigate({ ...destination, codeHistory: false, panel: 'workspace', output: 'architecture' });
  }

  async function send(text: string, answers?: FormAnswer[], context = attachments) {
    if (!connection.available || activeMutation.current) return;
    if (conversation?.card && !conversation.card.cloudformation) choose(false);
    if ((conversation || snapshot) && /^(?:xuất|give me|export)\s+cloudformation[.!?]?$/i.test(text.trim())) {
      choose(true);
      setDrafts(current => ({ ...current, [draftKey]: emptyDraft }));
      navigate({ ...destination, output: 'terraform', panel: 'workspace', codeHistory: false });
      return;
    }
    const scope = draftKey;
    const sent: Draft = { text, attachments: [...context] };
    setOutgoing({ scope, before: turns.length, draft: sent, answers });
    if (context === attachments) setDrafts(current => ({ ...current, [scope]: emptyDraft }));
    let succeeded = false;
    try {
      if (conversation) {
        const signature = JSON.stringify([conversation.conversation_id, conversation.version, text, context, answers]);
        const result = await submit(signature, (key) => sendConversationMessage(conversation, text, context, key, answers));
        if (result) {
          succeeded = true;
          setHistory(current => ({ ...current, runs: [...current.runs].sort((a, b) =>
            Number(b.id === result.conversation_id) - Number(a.id === result.conversation_id)) }));
          assistant.accept(result); reviewProposal(result);
          assistant.reload();
        }
        return;
      }
      const result = await submit(JSON.stringify([text, snapshot?.run_id, context, answers]),
        (key) => createConversation(text, context, key, snapshot?.run_id, answers));
      if (!result) return;
      succeeded = true;
      clearSurvey();
      window.history.replaceState(null, '', '/c/' + result.conversation_id);
      setHistory((current) => ({
        active: result.conversation_id,
        runs: [{ id: result.conversation_id, prompt: entry?.prompt || text, status: result.run?.status ?? 'READY', kind: 'conversation' as const },
          ...current.runs.filter((run) => run.id !== entry?.id && run.id !== result.conversation_id)],
      }));
      assistant.accept(result); reviewProposal(result);
    } finally {
      setOutgoing(null);
      if (!succeeded) setDrafts(current => ({ ...current, [scope]: sent }));
    }
  }

  function attach(reference: ContextRef) {
    if (!followUp) return;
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
    if (conversation?.suggestions?.some(row => row.label === question || row.labels?.[language] === question)) {
      void send(question, undefined, [reference]);
      setMobilePanel('conversation');
      return;
    }
    // Each suggested question must resolve against its own selected resource.
    updateDraft(() => ({ text: question, attachments: reference.id === "region" ? [] : [reference] }));
    setFocusVersion((version) => version + 1);
    setMessage('');
    setChatHidden(false);
    setMobilePanel('conversation');
  }

  return (
    <div className="layout" data-sidebar-collapsed={sidebarCollapsed} data-connection={connection.phase}>
      <Sidebar history={history} busy={busy} open={navigationOpen} onClose={closeNavigation} onSelect={selectRun}
        account={user?.email} onAccount={openAccount} onHelp={accountOpen ? undefined : openHelp} onGuide={() => { setNavigationOpen(false); guide.current?.showModal(); }}
        collapsed={sidebarCollapsed} onCollapse={() => setSidebarCollapsed((current) => !current)}
        onSearch={() => { setNavigationOpen(false); setSearchOpen(true); }}
        onRename={renameChat} onDelete={askToDelete} />

      {accountOpen && <div className="shell">
        <button type="button" className="icon-button menu-toggle account-menu-toggle" aria-label={t("Open navigation")} onClick={() => setNavigationOpen(true)}><Icon name="menu" /></button>
        <AccountPage onHelp={openHelp} chats={history.runs.filter(run => run.kind === 'conversation').map(run => run.id)} onBack={closeAccount} onMemory={() => openMemory('account')}
          onDeleted={ids => setHistory(current => ({ active: current.active && ids.includes(current.active) ? null : current.active, runs: current.runs.filter(run => !ids.includes(run.id)) }))} /></div>}
      <div className="shell" hidden={accountOpen}>
        <header className="topbar">
          <div className="topbar-start"><button type="button" className="icon-button menu-toggle" aria-label={t("Open navigation")}
            aria-expanded={navigationOpen} onClick={() => setNavigationOpen(true)}><Icon name="menu" /></button>
            <div className="breadcrumb">
              <h1 title={entry?.prompt}>{entry?.prompt ? chatTitle(entry) : t("New chat")}</h1></div></div>
          <div className="topbar-actions">
            {(!connection.available || error || loadingConversation || running || status === 'FAILED' || conversation?.engine_error) && <span className={`badge connection-status status-${!connection.available ? 'failed' : status?.toLowerCase() ?? 'idle'}`} role="status"><i />
              {!connection.available ? connection.checking ? t("Connecting…") : t("Disconnected") : error || conversation?.engine_error ? t("Connection error") : loadingConversation ? t("Loading chat") : t(statusLabel(status))}</span>}
            <NotificationBell />
            <button className="icon-button" popoverTarget="settings" aria-label={t("Chat options")} title={t("Chat options")}><Icon name="more" /></button>
            <div popover="auto" id="settings" className="action-menu" ref={settings}>
              <button className="button secondary" onClick={() => openMemory('conversation')}>{t("Conversation context")}</button>
              {conversation && <button className="button secondary" disabled={processing || busy} onClick={() => { settings.current?.hidePopover(); askToDelete(conversation.conversation_id); }}>{t("Delete conversation")}</button>}
            </div>
          </div>
        </header>

        {serviceGate && (connection.phase === 'checking' ? <WorkspaceLoading /> : <main className="service-gate"><ServiceState variant="page" problem={connection.problem}
          busy={connection.checking} retryAt={connection.retryAt}
          onRetry={connection.retry} onSecondary={() => guide.current?.showModal()} /></main>)}
        {!serviceGate && !connection.available && <ServiceState variant="banner" problem={connection.problem}
          busy={connection.checking} retryAt={connection.retryAt} onRetry={connection.retry} />}
        <SuggestionContext.Provider value={busy || processing || error || questionId || survey?.next ? null : conversation}>
        <main className="workspace" data-panel={hasResult ? mobilePanel : 'conversation'} data-output={destination.output ?? 'architecture'} hidden={serviceGate}>
          {hasResult && <nav className="mobile-panels" aria-label={t("Main panels")} onKeyDown={navigateViewKeys}>
            <button type="button" aria-pressed={mobilePanel === 'conversation'} onClick={() => { setMobilePanel('conversation'); navigate({ ...destination, panel: 'conversation' }); }}><Icon name="chat" size={17} />{t("Conversation")}</button>
            <button type="button" aria-pressed={mobilePanel === 'workspace'} onClick={() => { setMobilePanel('workspace'); navigate({ ...destination, output: destination.output ?? 'architecture', panel: 'workspace' }); }}><Icon name="layers" size={17} />{t("Results")}{zip && <span className="artifact-dot" />}</button>
          </nav>}
          <div className="workspace-panels" data-results={hasResult} data-chat-hidden={hasResult && chatHidden} style={{ '--chat-width': width + 'px' } as React.CSSProperties}>
          {hasResult && <>
          <button type="button" className="icon-button chat-toggle" aria-label={t("Toggle chat")} title={t("Toggle chat")}
            aria-expanded={!chatHidden} onClick={() => setChatHidden(!chatHidden)}><Icon name="chat" size={16} /></button>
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
          </>}
          <ChatLanguage language={chatLanguage}>
          <section className="assistant" aria-labelledby="assistant-title">
            <h2 className={hasResult ? 'section-header' : 'visually-hidden'} id="assistant-title">{chatText("Assistant")}</h2>
            <div className="chat-log" ref={log} role="log" aria-label={chatText("Conversation")}>
              {onboarding && !serviceGate && <StartSurvey key={surveyKey} initial storageKey={historyKey + '.new'} send={send}
                skip={() => { setSkipped(true); requestAnimationFrame(() => document.getElementById('message')?.focus()); }} />}
              {!entry && !outgoingVisible && skipped && <Welcome disabled={busy} onChoose={(text) => {
                updateDraft((current) => ({ ...current, text }));
                setFocusVersion((version) => version + 1);
              }} />}
              {turns.map((turn, index) => (form && index === activeQuestionIndex && !busy && !processing && !error) ? null : <Turn key={index}
                message={turn} answers={shortAnswers(turn, turns.slice(0, index))}
                asked={askedQuestions(turn, turns[index + 1] ?? (outgoingVisible ? sentTurn : undefined))}
                onReply={index === activeQuestionIndex && !busy && !processing && !error && connection.available ? (text) => { void send(text); } : undefined} />)}
              {!busy && !processing && !error && conversation?.card && <DesignCard key={conversation.version}
                card={conversation.card} storageKey={draftKey} survey={survey} send={send} cloud={cloud} choose={choose} />}
              {!busy && !processing && !error && form && (form[0]?.selected || form[0]?.id === 'plan'
                ? <AppQuestions key={conversation?.version} fields={form} storageKey={draftKey + '.' + conversation?.version} send={send} />
                : <StartSurvey key={conversation?.version} catalog={form} storageKey={draftKey} send={send} />)}
              {!busy && !processing && !error && survey?.next && <StartSurvey key={conversation?.version} survey={survey} storageKey={draftKey}
                send={send} skip={() => void send(chatLanguage === 'vi' ? 'Bỏ qua, để mình gõ' : "Skip, I'll type")} />}
              <Suggestions group="chat" send={label => void send(label, undefined, [])} />
              {outgoingVisible && sentTurn && <Turn pending message={sentTurn} answers={shortAnswers(sentTurn, turns)} />}
              {loadingConversation && <LoadingState label={chatText("Loading conversation…")} />}
              {!running && (processing || busy) && !error && !loadingConversation && <div className="chat-turn assistant-turn">
                <span className="assistant-avatar"><BrandMark size={18} /></span>
                <div className="turn-content"><strong className="visually-hidden">{chatText("Assistant")}</strong>
                  <div className="working" role="status"><span className="thinking-dots" aria-hidden="true"><i /><i /><i /></span>
                    {busy ? <PlanningStatus /> : chatText(progressText[status ?? 'RECEIVED'] ?? 'Processing…')}
                  </div>
                </div>
              </div>}
            </div>
            {message && (typeof message === 'string' ? <p className="notice" role="alert">{chatText(message)}</p>
              : message.language && ['INPUT_BLOCKED', 'INVALID_INPUT'].includes(message.code)
                ? <p className="notice" role="alert" lang={message.language}>{translate(errorMessage(message), message.language)}</p>
                : <ServiceState problem={message}
              onRetry={draftText.trim() && connection.available ? () => { void send(draftText); } : undefined} />)}
            {conversation?.code_version_error?.code === 'HISTORY_MISSING' && <p role="alert" className="notice">{chatText("Code history is missing. Restore the matching backup.")}</p>}
            {conversation?.engine_error && <div className="notice" role="status">
              <p>{translate(errorMessage(new ApiError(503, conversation.engine_error.code, '')), conversation.brief?.language ?? language)}</p>
              <button className="button secondary" type="button" onClick={reload}>{chatText("Retry engine connection")}</button>
            </div>}
            {error && loadProblem instanceof ApiError && [404, 422].includes(loadProblem.status)
              ? <p role="alert">{chatLanguage === 'vi' ? 'Không tìm thấy đoạn chat này' : 'Chat not found'} <button onClick={() => selectRun(null)}>{chatText('New chat')}</button></p>
              : error && <ServiceState problem={loadProblem} onRetry={reload} onSecondary={() => selectRun(null)} secondaryLabel={chatText("New chat")} />}
            {!onboarding && <Composer key={draftKey} onSend={send}
              waiting={!!questionId} followUp={followUp} busy={busy} processing={processing || !!error}
              unavailable={!connection.available} text={draftText} focusVersion={focusVersion} onChange={(text) => updateDraft((current) => ({ ...current, text }))}
              attachments={attachments} onRemove={(index) => updateDraft((current) => ({
                ...current, attachments: current.attachments.filter((_, position) => position !== index),
              }))} />}
          </section>
          </ChatLanguage>

          {hasResult && <section className="result" data-status={status} aria-labelledby="result-title">
            <h2 className="visually-hidden" id="result-title">{t("Results")}</h2>
            {snapshot && running && <AgentProgress key={snapshot.run_id} stage={snapshot.stage ?? snapshot.status} activity={snapshot.activity} source={snapshot.draft_source} />}
            {conversation?.project && <section className="card" aria-label={t("Imported Terraform project")}>
              <header className="card-head"><h3>{t("Imported project · revision ")}{conversation.project.revision}</h3></header>
              <p className="card-note">{conversation.project.nodes.length}{t(conversation.project.nodes.length === 1 ? " node · " : " nodes · ")}{conversation.project.parsed ? t("Parsed") : t("Partial inspection")}{t(" · Terraform validation not run.")}</p>
              <div className="actions card-note">{Object.entries(conversation.project.artifacts).map(([name, href]) =>
                <Download key={name} href={href}>{name}</Download>)}</div>
            </section>}
            {conversation?.output_scope_mismatch && <p className="notice" role="status">{t("Current artifacts cover a smaller scope. They do not complete the goal saved in this conversation.")}</p>}
            <OutputFormat.Provider value={{ cloud, choose, terraformOnly: llmops }}><Results proposal={proposal} onEdited={() => { setProposal(undefined); reload(); }} key={history.active ?? 'new'} run={snapshot} engineUnavailable={!!conversation?.engine_error} conversationId={entry?.kind === 'conversation' ? entry.id : undefined}
              view={destination.output ?? 'architecture'} onView={(output) => navigate({ ...destination, output, codeHistory: false, panel: 'workspace' })}
              showHistory={destination.codeHistory ?? false} onHistory={(codeHistory) => navigate({ ...destination, output: 'terraform', codeHistory, panel: 'workspace' })} onAttach={attach} onAsk={askResource}
            /></OutputFormat.Provider>
          </section>}
          </div>
        </main></SuggestionContext.Provider>
      </div>
      {helpOpen && <HelpDialog conversationId={conversation?.conversation_id} close={() => setHelpOpen(false)} />}
      {memoryView && <MemoryDialog brief={conversation?.brief} conversationId={conversation?.conversation_id} view={memoryView} onClose={() => setMemoryView(null)} />}
      <dialog className="memory-dialog" ref={deletion} aria-label={t("Delete conversation")}>
        {deletingEntry && <strong>{chatTitle(deletingEntry)}</strong>}
        <p>{t("Delete this conversation, its runs, costs and code history? Existing backups retain copies until expiry.")}</p>
        <form method="dialog" className="actions">
          <button className="button secondary" autoFocus>{t("Cancel")}</button>
          <button className="button primary" onClick={() => void removeConversation()}>{t("Delete conversation")}</button>
        </form>
      </dialog>
      <QuickGuide ref={guide} />
      <QuickSearch open={searchOpen} onClose={closeSearch} history={history} busy={busy}
        onAssistant={showConversation} onSelectRun={selectRun} onGuide={() => guide.current?.showModal()} />
    </div>
  );
}

export default function App() {
  if (DemoConsole && new URLSearchParams(window.location.search).get('demo') === 'console') {
    return <Suspense fallback={<WorkspaceLoading />}><DemoConsole /></Suspense>;
  }
  return <AssistantWorkspace />;
}

function PlanningStatus() {
  const { language } = useI18n();
  return language === 'vi' ? 'Đang đọc yêu cầu…' : 'Reading your request…';
}

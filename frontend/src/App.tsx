import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, createConversation, sendConversationMessage, type ChatMessage, type ContextRef, type Snapshot, type Status } from './api';
import { attachmentLabel, messageCopy } from './copy';
import { Results } from './Results';
import { errorMessage, isRunning, readHistory, STORAGE_KEY, useRun, useConversation } from './run-state';
import { Icon } from './Icon';
import { MessageBody } from './MessageBody';
import { QuickGuide } from './QuickGuide';
import { Sidebar, statusLabel, Welcome } from './WorkspaceChrome';
import { Observability } from './Observability';

const stages = ['Requirements', 'Design', 'Terraform', 'Verification'];
const stageIndex: Partial<Record<Status, number>> = {
  RECEIVED: 0, REQUIREMENTS: 0, WAITING_FOR_INPUT: 0, DESIGN: 1, GENERATING: 2,
  VALIDATING: 3, REPAIRING: 3, FINALIZING: 3, SUCCEEDED: 3,
};
const progressText: Partial<Record<Status, string>> = {
  RECEIVED: 'Preparing your request…', REQUIREMENTS: 'Reading your requirements…', DESIGN: 'Planning the architecture…',
  GENERATING: 'Writing the Terraform configuration…', VALIDATING: 'Checking the configuration…',
  REPAIRING: 'Revising the configuration…', FINALIZING: 'Preparing the architecture and files…',
};

function Progress({ run }: { run: Snapshot | null }) {
  const current = run ? stageIndex[run.stage ?? run.status] ?? 0 : -1;
  return (
    <ol className="progress" aria-label="Run progress">
      {stages.map((stage, index) => {
        const completed = run?.status === 'SUCCEEDED' || index < current;
        const active = !completed && index === current;
        const state = completed ? 'complete' : active ? run?.status === 'FAILED' ? 'stopped' : 'active' : '';
        return <li key={stage} className={state} aria-current={active ? 'step' : undefined}>
          <span aria-hidden="true">{completed ? '✓' : index + 1}</span>{stage}
        </li>;
      })}
    </ol>
  );
}

function Chip({ reference, onRemove }: { reference: ContextRef; onRemove?: () => void }) {
  const label = attachmentLabel(reference);
  return <span className="context-chip" title={label}>
    <span>{label}</span>
    {onRemove && <button type="button" aria-label={`Remove ${label}`} onClick={onRemove}>×</button>}
  </span>;
}

interface Draft {
  text: string;
  attachments: ContextRef[];
}

const emptyDraft: Draft = { text: '', attachments: [] };

function Composer({ onSend, waiting, followUp, busy, processing, attachments, onRemove, text, onChange, focusVersion }: {
  onSend: (text: string) => void;
  waiting: boolean;
  followUp: boolean;
  busy: boolean;
  processing: boolean;
  attachments: ContextRef[];
  onRemove: (index: number) => void;
  text: string;
  onChange: (text: string) => void;
  focusVersion: number;
}) {
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (text) input.current?.focus({ preventScroll: true }); }, [focusVersion]);
  const disabled = busy || processing;
  const valid = text.trim().length > 0;
  return (
    <form className="composer" onSubmit={(event) => {
      event.preventDefault();
      if (valid && !disabled) onSend(text.trim());
    }}>
      <div className="prompt-form">
        <label className="visually-hidden" htmlFor="message">{waiting ? 'Your answer' : 'Message MAGI-AWS'}</label>
        {attachments.length > 0 && <div className="context-chips" aria-label="Attached context">
          {attachments.map((reference, index) => <Chip key={`${reference.kind}:${reference.id}`} reference={reference}
            onRemove={disabled ? undefined : () => onRemove(index)} />)}
        </div>}
        <textarea ref={input} id="message" rows={2} maxLength={waiting ? 1000 : 8000} value={text} disabled={disabled}
          placeholder={processing ? 'Waiting for the current step…' : waiting ? 'Answer or ask about your options…' : followUp ? 'Ask or describe the next task…' : 'Message MAGI-AWS…'}
          onChange={(event) => onChange(event.currentTarget.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }} />
        <footer className="composer-footer">
          <span className="composer-label"><Icon name="sparkles" size={14} /> Ask MAGI</span>
          <small><kbd>↵</kbd> to send</small>
          <button type="submit" className="button primary send-button" disabled={!valid || disabled}>{busy ? 'Sending…' : 'Send'}<Icon name="send" size={17} /></button>
        </footer>
      </div>
      <p className="composer-hint">A little context goes a long way. <span><kbd>Shift</kbd> + <kbd>Enter</kbd> for a new line</span></p>
    </form>
  );
}

function Turn({ message, onReply }: { message: ChatMessage; onReply?: (text: string) => void }) {
  const assistant = message.role === 'assistant';
  return (
    <article className={assistant ? 'chat-turn assistant-turn' : 'chat-turn user-turn'}>
      {assistant && <span className="assistant-avatar"><Icon name="logo" size={18} /></span>}
      <div className="turn-content">
        <strong className="speaker">{assistant ? 'MAGI-AWS' : 'You'}</strong>
        {message.role === 'user' && !!message.context?.length && <div className="context-chips" aria-label="Message attachments">
          {message.context.map((reference) => <Chip key={`${reference.kind}:${reference.id}`} reference={reference} />)}
        </div>}
        <MessageBody text={messageCopy(message)} />
        {assistant && message.kind === 'question' && onReply && !!message.question.options?.length &&
          <div className="actions question-options" aria-label="Suggested answers">
            {message.question.options.map((option) => <button key={option.value} className="button secondary" type="button"
              onClick={() => onReply(option.value)}>{option.label}</button>)}
          </div>}
        {assistant && message.kind === 'error' && <code className="error-code">{message.error.code}</code>}
      </div>
    </article>
  );
}

export default function App() {
  const [history, setHistory] = useState(readHistory);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [focusVersion, setFocusVersion] = useState(0);
  const draftKey = history.active ?? 'new';
  const { text: draftText, attachments } = drafts[draftKey] ?? emptyDraft;
  const [navigationOpen, setNavigationOpen] = useState(false);
  const [page, setPage] = useState<'assistant' | 'observability'>('assistant');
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
  const reload = entry?.kind === 'conversation' ? assistant.reload : legacy.reload;
  const status = snapshot?.status;
  const questionSet = status === 'WAITING_FOR_INPUT' ? snapshot?.question_set : undefined;
  const turns: ChatMessage[] = conversation?.messages ?? snapshot?.messages ?? (entry ? [{ role: 'user', text: entry.prompt }] : []);
  const questionId = questionSet?.questions[0]?.id;
  const activeQuestionIndex = questionId ? turns.map((turn) =>
    turn.role === 'assistant' && turn.kind === 'question' ? turn.question.id : null).lastIndexOf(questionId) : -1;
  const processing = Boolean(conversation?.busy || (!conversation?.engine_error && status && isRunning(status)) || (entry && !snapshot && !conversation));
  const followUp = Boolean(conversation) || status === 'SUCCEEDED' || status === 'FAILED';
  const zip = snapshot?.artifacts?.['terraform.zip'];

  useEffect(() => {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(history)); } catch { /* The current session still works. */ }
  }, [history]);

  useEffect(() => {
    const sessionStatus = status ?? (conversation ? 'READY' : undefined);
    if (entry && sessionStatus) setHistory((current) => {
      if (!current.runs.some((item) => item.id === entry.id && item.status !== sessionStatus)) return current;
      return { ...current, runs: current.runs.map((item) => item.id === entry.id ? { ...item, status: sessionStatus } : item) };
    });
  }, [entry?.id, status, conversation?.conversation_id]);

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [history.active, turns.length, processing]);

  function selectRun(id: string | null) {
    setPage('assistant');
    setMessage('');
    pending.current = null;
    setNavigationOpen(false);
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
      if (problem instanceof ApiError && problem.status < 500) pending.current = null;
      setMessage(errorMessage(problem));
      if (problem instanceof ApiError && ['STALE_QUESTIONS', 'STALE_CONVERSATION'].includes(problem.code)) reload();
      return null;
    } finally {
      activeMutation.current = false;
      setBusy(false);
    }
  }

  async function send(text: string) {
    if (conversation) {
      const signature = JSON.stringify([conversation.conversation_id, conversation.version, text, attachments]);
      const result = await submit(signature, (key) => sendConversationMessage(conversation, text, attachments, key));
      if (result) {
        updateDraft(() => emptyDraft);
        assistant.accept(result);
        assistant.reload();
      }
      return;
    }
    const result = await submit(JSON.stringify([text, snapshot?.run_id, attachments]),
      (key) => createConversation(text, attachments, key, snapshot?.run_id));
    if (!result) return;
    updateDraft(() => emptyDraft);
    setHistory((current) => ({
      active: result.conversation_id,
      runs: [{ id: result.conversation_id, prompt: entry?.prompt ?? text, status: result.run?.status ?? 'READY', kind: 'conversation' as const },
        ...current.runs.filter((run) => run.id !== entry?.id && run.id !== result.conversation_id)].slice(0, 20),
    }));
    assistant.accept(result);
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
    setMobilePanel('conversation');
    window.requestAnimationFrame(() => document.getElementById('message')?.focus());
  }

  function askResource(reference: ContextRef, question: string) {
    if (busy || processing || !followUp) return;
    // Each suggested question must resolve against its own selected resource.
    updateDraft(() => ({ text: question, attachments: [reference] }));
    setFocusVersion((version) => version + 1);
    setMessage('');
    setMobilePanel('conversation');
  }

  return (
    <div className="layout">
      <Sidebar history={history} busy={busy} open={navigationOpen} onClose={closeNavigation} onSelect={selectRun}
        page={page} onPage={(next) => { setPage(next); setNavigationOpen(false); }}
        onGuide={() => { setNavigationOpen(false); guide.current?.showModal(); }} />

      <div className="shell">
        <header className="topbar">
          <div className="topbar-start"><button type="button" className="icon-button menu-toggle" aria-label="Open navigation"
            aria-expanded={navigationOpen} onClick={() => setNavigationOpen(true)}><Icon name="menu" /></button>
            <div className="breadcrumb"><Icon name="layers" size={17} /><span>Personal workspace</span><Icon name="chevron" size={12} /><strong>{page === 'observability' ? 'Observability' : entry ? 'Conversation' : 'New conversation'}</strong></div></div>
          <div className="topbar-actions"><span className="cloud-chip"><Icon name="cloud" size={17} />AWS</span>
            <span className={`badge connection-status status-${status?.toLowerCase() ?? 'idle'}`} role="status"><i />
              {error ? 'Connection error' : entry && !snapshot && !conversation ? 'Loading chat' : statusLabel(status)}</span>
            <button type="button" className="icon-button guide-toggle" aria-label="Open quick guide" onClick={() => guide.current?.showModal()}><Icon name="help" /></button>
          </div>
        </header>

        <main className="workspace" data-panel={mobilePanel} hidden={page !== 'assistant'}>
          <header className="workspace-heading"><div><p className="eyebrow"><span />YOUR CLOUD, A LITTLE CLEARER</p>
            <h1>{entry ? 'From conversation to cloud.' : 'Good ideas need a solid foundation.'}</h1>
            <p>Plan your AWS infrastructure. Understand the choices. Make it yours.</p></div>
            <span className="workspace-heading-note"><Icon name="shield" size={15} />Designed with clarity.</span>
          </header>
          <nav className="mobile-panels" aria-label="Main panels">
            <button type="button" aria-pressed={mobilePanel === 'conversation'} onClick={() => setMobilePanel('conversation')}><Icon name="chat" size={17} />Conversation</button>
            <button type="button" aria-pressed={mobilePanel === 'workspace'} onClick={() => setMobilePanel('workspace')}><Icon name="layers" size={17} />Workspace{zip && <span className="artifact-dot" />}</button>
          </nav>
          <div className="workspace-panels">
          <section className="assistant" aria-labelledby="assistant-title">
            <header className="section-header"><div className="panel-title"><span className="panel-icon"><Icon name="sparkles" size={19} /></span>
              <div><h2 id="assistant-title">Infrastructure assistant</h2><p>A conversation. A clear next step.</p></div></div></header>
            <div className="chat-log" ref={log} role="log" aria-label="Conversation">
              {!entry && <Welcome disabled={busy} onChoose={(text) => {
                updateDraft((current) => ({ ...current, text }));
                setFocusVersion((version) => version + 1);
              }} />}
              {turns.map((turn, index) => <Turn key={index} message={turn}
                onReply={index === activeQuestionIndex && !busy && !processing && !error ? (text) => { void send(text); } : undefined} />)}
              {(processing || busy) && !error && <div className="chat-turn assistant-turn">
                <span className="assistant-avatar"><Icon name="logo" size={18} /></span>
                <div className="working"><span className="thinking-dots" aria-hidden="true"><i /><i /><i /></span>
                  {busy && followUp ? 'Reading the context…' : progressText[status ?? 'RECEIVED']}
                </div>
              </div>}
            </div>
            {message && <p className="notice" role="alert">{message}</p>}
            {conversation?.engine_error && <div className="notice" role="status">
              <p>{errorMessage(new ApiError(503, conversation.engine_error.code, conversation.engine_error.message ?? ''))}</p>
              <button className="button secondary" type="button" onClick={reload}>Retry engine connection</button>
            </div>}
            {error && <div className="notice" role="alert"><p>{error}</p><button className="button secondary" type="button" onClick={reload}>Retry</button></div>}
            <Composer key={draftKey} onSend={send}
              waiting={!!questionSet} followUp={followUp} busy={busy} processing={processing || !!error}
              text={draftText} focusVersion={focusVersion} onChange={(text) => updateDraft((current) => ({ ...current, text }))}
              attachments={attachments} onRemove={(index) => updateDraft((current) => ({
                ...current, attachments: current.attachments.filter((_, position) => position !== index),
              }))} />
          </section>

          <section className="result" aria-labelledby="result-title">
            <header className="result-heading">
              <div className="panel-title"><span className="panel-icon neutral"><Icon name="layers" size={19} /></span>
                <div><h2 id="result-title">Your workspace</h2><p>The bigger picture, and every detail.</p></div></div>
              {zip && <a className="button secondary export-button" href={zip} download aria-label="Download Terraform ZIP"><Icon name="download" size={15} /><span>Export ZIP</span></a>}
            </header>
            {snapshot && <Progress run={snapshot} />}
            {conversation?.project && <section className="card" aria-label="Imported Terraform project">
              <header className="card-head"><h3>Imported project · revision {conversation.project.revision}</h3></header>
              <p className="card-note">{conversation.project.nodes.length} nodes · {conversation.project.parsed ? 'Parsed' : 'Partial inspection'} · Terraform validation not run.</p>
              <div className="actions card-note">{Object.entries(conversation.project.artifacts).map(([name, href]) =>
                <a key={name} className="button secondary" href={href} download>{name}</a>)}</div>
            </section>}
            <Results key={snapshot?.run_id ?? history.active ?? 'new'} run={snapshot} onAttach={attach} onAsk={askResource} />
          </section>
          </div>
        </main>
        {page === 'observability' && <Observability onOpenConversation={openSavedConversation} onAssistant={() => setPage('assistant')} />}
      </div>
      <QuickGuide ref={guide} />
    </div>
  );
}

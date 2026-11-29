import { useEffect, useRef, useState } from 'react';
import { answerRun, ApiError, askAboutRun, createRun, type ChatMessage, type ContextRef, type RunState, type Snapshot, type Status } from './api';
import { attachmentLabel, messageCopy } from './copy';
import { Results } from './Results';
import { errorMessage, isRunning, readHistory, STORAGE_KEY, useRun } from './run-state';

function statusLabel(status?: Status) {
  if (!status) return 'Ready';
  if (status === 'WAITING_FOR_INPUT') return 'Waiting for input';
  if (status === 'SUCCEEDED') return 'Complete';
  if (status === 'FAILED') return 'Run failed';
  return 'In progress';
}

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

function Composer({ onSend, waiting, followUp, busy, processing, attachments, onRemove }: {
  onSend: (text: string) => void;
  waiting: boolean;
  followUp: boolean;
  busy: boolean;
  processing: boolean;
  attachments: ContextRef[];
  onRemove: (index: number) => void;
}) {
  const [text, setText] = useState('');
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
        <textarea id="message" rows={2} maxLength={waiting ? 1000 : 8000} value={text} disabled={disabled}
          placeholder={processing ? 'Waiting for the current step…' : waiting ? 'Type your answer…' : followUp ? 'Ask about this run…' : 'Message MAGI-AWS…'}
          onChange={(event) => setText(event.currentTarget.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }} />
        <footer className="composer-footer">
          <small>Enter to send · Shift+Enter for a new line</small>
          <button type="submit" className="button primary" disabled={!valid || disabled}>{busy ? 'Sending…' : 'Send'}</button>
        </footer>
      </div>
    </form>
  );
}

function Turn({ message }: { message: ChatMessage }) {
  const assistant = message.role === 'assistant';
  return (
    <article className={assistant ? 'chat-turn assistant-turn' : 'chat-turn user-turn'}>
      {assistant && <span className="assistant-avatar" aria-hidden="true">M</span>}
      <div className="turn-content">
        <strong className="speaker">{assistant ? 'MAGI-AWS' : 'You'}</strong>
        {message.role === 'user' && !!message.context?.length && <div className="context-chips" aria-label="Message attachments">
          {message.context.map((reference) => <Chip key={`${reference.kind}:${reference.id}`} reference={reference} />)}
        </div>}
        <p>{messageCopy(message)}</p>
        {assistant && message.kind === 'error' && <code className="error-code">{message.error.code}</code>}
      </div>
    </article>
  );
}

export default function App() {
  const [history, setHistory] = useState(readHistory);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [draftVersion, setDraftVersion] = useState(0);
  const [attachments, setAttachments] = useState<ContextRef[]>([]);
  const activeMutation = useRef(false);
  const pending = useRef<{ signature: string; key: string } | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const { snapshot, error, reload, accept } = useRun(history.active);
  const entry = history.runs.find((run) => run.id === history.active);
  const runId = snapshot?.run_id;
  const status = snapshot?.status;
  const questionSet = status === 'WAITING_FOR_INPUT' ? snapshot?.question_set : undefined;
  const turns: ChatMessage[] = snapshot?.messages ?? (entry ? [{ role: 'user', text: entry.prompt }] : []);
  const processing = Boolean((status && isRunning(status)) || (entry && !snapshot));
  const followUp = status === 'SUCCEEDED' || status === 'FAILED';
  const zip = snapshot?.artifacts?.['terraform.zip'];

  useEffect(() => {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(history)); } catch { /* The current session still works. */ }
  }, [history]);

  useEffect(() => {
    if (runId && status) setHistory((current) => {
      if (!current.runs.some((item) => item.id === runId && item.status !== status)) return current;
      return { ...current, runs: current.runs.map((item) => item.id === runId ? { ...item, status } : item) };
    });
  }, [runId, status]);

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [history.active, turns.length, processing]);

  function selectRun(id: string | null) {
    setMessage('');
    setAttachments([]);
    setDraftVersion((version) => version + 1);
    pending.current = null;
    setHistory((current) => ({ ...current, active: id }));
  }

  async function submit<T extends RunState>(signature: string, operation: (key: string) => Promise<T>): Promise<T | null> {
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
    const userMessage: ChatMessage = { role: 'user', text };
    const question = questionSet?.questions[0];
    if (snapshot && questionSet && question) {
      const answers = [{ question_id: question.id, value: text }];
      const signature = JSON.stringify([snapshot.run_id, questionSet.id, snapshot.run_version, answers]);
      const result = await submit(signature, (key) => answerRun(snapshot, questionSet.id, answers, key));
      if (result) accept({ ...result, messages: [...turns, userMessage] });
      return;
    }
    if (snapshot && followUp) {
      const signature = JSON.stringify([snapshot.run_id, snapshot.run_version, text, attachments]);
      const result = await submit(signature, (key) => askAboutRun(snapshot, text, attachments, key));
      if (result) {
        setAttachments([]);
        setDraftVersion((version) => version + 1);
        accept(result);
      }
      return;
    }
    const result = await submit(JSON.stringify(text), (key) => createRun(text, key));
    if (!result) return;
    setHistory((current) => ({
      active: result.run_id,
      runs: [{ id: result.run_id, prompt: text, status: result.status }, ...current.runs.filter((run) => run.id !== result.run_id)].slice(0, 20),
    }));
    accept({ ...result, messages: [userMessage] });
  }

  function attach(reference: ContextRef) {
    if (busy || !followUp) return;
    if (!attachments.some((item) => item.kind === reference.kind && item.id === reference.id)) {
      if (attachments.length === 3) {
        setMessage('Remove an attachment before adding another.');
      } else {
        setMessage('');
        setAttachments((current) => [...current, reference]);
      }
    }
    window.requestAnimationFrame(() => document.getElementById('message')?.focus());
  }

  return (
    <div className="layout">
      <aside className="sidebar" aria-label="Recent chats">
        <div className="brand"><span aria-hidden="true" className="brand-mark">M</span><div><strong>MAGI-AWS</strong><small>Multi-Agent-Generation-IaC-for-AWS</small></div></div>
        <button className="button new-run" type="button" onClick={() => selectRun(null)} disabled={busy}><span aria-hidden="true">+</span> New chat</button>
        <nav aria-label="Chat history" className="recent">
          <h2>Recent chats</h2>
          {history.runs.length === 0 && <p>No chats yet.</p>}
          {history.runs.map((run) => (
            <button key={run.id} type="button" className="recent-run" aria-current={run.id === history.active ? 'page' : undefined}
              title={run.prompt} onClick={() => selectRun(run.id)} disabled={busy}>
              <span>{run.prompt}</span><small>{statusLabel(run.status)}</small>
            </button>
          ))}
        </nav>
      </aside>

      <div className="shell">
        <header className="topbar">
          <div className="breadcrumb"><span>MAGI-AWS</span><span aria-hidden="true">/</span><strong>{entry ? 'Conversation' : 'New chat'}</strong></div>
          <span className={`badge status-${status?.toLowerCase() ?? 'idle'}`} role="status">
            {error ? 'Connection error' : entry && !status ? 'Loading chat' : statusLabel(status)}
          </span>
        </header>

        <main className="workspace">
          <section className="assistant" aria-labelledby="assistant-title">
            <header className="section-header"><h1 id="assistant-title">Infrastructure assistant</h1></header>
            <div className="chat-log" ref={log} role="log" aria-label="Conversation">
              {!entry && <div className="chat-empty"><h2>What would you like to build?</h2><p>Describe your AWS infrastructure to get started.</p></div>}
              {turns.map((turn, index) => <Turn key={index} message={turn} />)}
              {(processing || busy) && !error && <div className="chat-turn assistant-turn">
                <span className="assistant-avatar" aria-hidden="true">M</span>
                <div className="working"><span className="thinking-dots" aria-hidden="true"><i /><i /><i /></span>
                  {busy && followUp ? 'Reading the context…' : progressText[status ?? 'RECEIVED']}
                </div>
              </div>}
            </div>
            {message && <p className="notice" role="alert">{message}</p>}
            {error && <div className="notice" role="alert"><p>{error}</p><button className="button secondary" type="button" onClick={reload}>Retry</button></div>}
            <Composer key={`${questionSet?.id ?? history.active ?? 'new'}-${draftVersion}`} onSend={send}
              waiting={!!questionSet} followUp={followUp} busy={busy} processing={processing || !!error}
              attachments={attachments} onRemove={(index) => setAttachments((current) => current.filter((_, position) => position !== index))} />
          </section>

          <section className="result" aria-labelledby="result-title">
            <header className="result-heading">
              <h2 id="result-title">Workspace</h2>
              {zip && <a className="button primary" href={zip} download>Download Terraform ZIP</a>}
            </header>
            <Progress run={snapshot} />
            <Results key={history.active ?? 'new'} run={snapshot} onAttach={attach} />
          </section>
        </main>
      </div>
    </div>
  );
}

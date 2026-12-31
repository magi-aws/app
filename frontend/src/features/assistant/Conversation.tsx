import { useEffect, useLayoutEffect, useRef } from 'react';
import { translate, useI18n, type Translate } from '../../lib/i18n';
import type { ChatMessage, ContextRef, Status, Thinking } from '../../lib/api';
import { attachmentLabel, messageCopy } from '../../lib/copy';
import { Icon } from '../../components/Icon';
import { BrandMark } from '../../components/BrandMark';
import { MessageBody } from '../../components/MessageBody';

export const progressText: Partial<Record<Status, string>> = {
  RECEIVED: 'Preparing your request…', REQUIREMENTS: 'Reading your requirements…', DESIGN: 'Planning the architecture…',
  GENERATING: 'Writing the Terraform configuration…', WAITING_TERRAFORM: 'Waiting for Terraform validation…', VALIDATING: 'Checking the configuration…',
  REPAIRING: 'Revising the configuration…', FINALIZING: 'Preparing the architecture and files…',
};

function Chip({ reference, onRemove }: { reference: ContextRef; onRemove?: () => void }) {
  const { t } = useI18n();
  const label = t(attachmentLabel(reference));
  return <span className="context-chip" title={label}>
    <span>{label}</span>
    {onRemove && <button type="button" aria-label={t('Remove {{name}}', { name: label })} onClick={onRemove}>×</button>}
  </span>;
}

export interface Draft {
  text: string;
  attachments: ContextRef[];
}

export const emptyDraft: Draft = { text: '', attachments: [] };

export function Composer({ onSend, waiting, followUp, busy, processing, attachments, onRemove, text, onChange, focusVersion, unavailable }: {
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
  unavailable: boolean;
}) {
  const { t } = useI18n();
  const input = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    function resize() {
      const element = input.current;
      if (!element) return;
      element.style.height = 'auto';
      if (!element.value) return;
      const maximum = parseFloat(getComputedStyle(element).maxHeight) || 140;
      element.style.height = `${Math.min(element.scrollHeight, maximum)}px`;
    }
    resize();
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, [text]);
  useEffect(() => { if (text) input.current?.focus({ preventScroll: true }); }, [focusVersion]);
  const disabled = busy || processing || unavailable;
  const excess = Array.from(text).length - 8000;
  const valid = excess <= 0 && text.trim().length > 0;
  return (
    <form className="composer" onSubmit={(event) => {
      event.preventDefault();
      if (valid && !disabled) onSend(text.trim());
    }}>
      <div className="prompt-form">
        <label className="visually-hidden" htmlFor="message">{waiting ? t("Your answer") : t("Write a message")}</label>
        {attachments.length > 0 && <div className="context-chips" aria-label={t("Attached context")}>
          {attachments.map((reference, index) => <Chip key={`${reference.kind}:${reference.id}`} reference={reference}
            onRemove={disabled ? undefined : () => onRemove(index)} />)}
        </div>}
        {excess > 0 && <div role="alert">{t('Your message is {{count}} characters over the 8,000 character limit.', { count: String(excess) })}</div>}
        <textarea ref={input} id="message" rows={1} value={text} disabled={busy}
          placeholder={waiting ? t("Your answer") : processing || followUp ? t("Write a message") : t("Describe infrastructure or ask an AWS question…")}
          onChange={(event) => onChange(event.currentTarget.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }} />
        <footer className="composer-footer">
          <small><kbd>↵</kbd>{t(" to send")}<span> · <kbd>{t('Shift')}</kbd> + <kbd>{t('Enter')}</kbd>{t(' for a new line')}</span></small>
          <button type="submit" className="button primary send-button" disabled={!valid || disabled} aria-label={busy ? t("Sending…") : t("Send")}><Icon name="send" size={17} /></button>
        </footer>
      </div>
    </form>
  );
}

export interface Asked { prompt: string; options: { label: string; chosen: boolean }[] }

/** What the assistant asked, with every option it offered and the ones the person picked. */
export function askedQuestions(turn: ChatMessage, reply?: ChatMessage): Asked[] | undefined {
  if (turn.role !== 'assistant' || turn.kind !== 'question') return;
  const rows = reply?.role === 'user' ? reply.answers : undefined;
  const same = (value: string, option: { label: string; value: string }) =>
    [option.value, option.label].some(text => text.toLowerCase() === value.trim().toLowerCase());
  if (turn.question.fields?.length) {
    const fields = turn.question.fields.filter(field => rows?.length
      ? rows.some(row => row.field === field.id) : !field.confirmed && field.id !== 'priorities');
    return fields.map(field => {
      const row = rows?.find(item => item.field === field.id);
      return { prompt: field.prompt, options: (field.options ?? []).map(option => ({ label: option.label,
        chosen: !!row && [...row.ids, ...(row.labels ?? [])].some(value => same(value, option)) })) };
    });
  }
  if (!turn.question.options?.length || reply?.role !== 'user') return;
  return [{ prompt: turn.question.prompt, options: turn.question.options.map(option => ({ label: option.label, chosen: same(reply.text, option) })) }];
}

export function Turn({ message, onReply, answers, asked, pending = false }: { message: ChatMessage; asked?: Asked[]; answers?: { question: string; answer: string }[]; onReply?: (text: string) => void; pending?: boolean }) {
  const { t, language } = useI18n();
  const assistant = message.role === 'assistant';
  const replyLanguage = assistant ? message.language ?? language : language;
  const reply: Translate = (key, values) => translate(key, replyLanguage, values);
  return (
    <article lang={replyLanguage} className={assistant ? 'chat-turn assistant-turn' : 'chat-turn user-turn'} data-pending={pending || undefined}>
      {assistant && <span className="assistant-avatar"><BrandMark size={18} /></span>}
      <div className="turn-content">
        <strong className="visually-hidden">{t(assistant ? 'Assistant' : 'You')}</strong>
        {message.role === 'user' && !!message.context?.length && <div className="context-chips" aria-label={t("Message attachments")}>
          {message.context.map((reference) => <Chip key={`${reference.kind}:${reference.id}`} reference={reference} />)}
        </div>}
        {assistant && message.thinking && <Thought value={message.thinking} reply={reply} />}
        {assistant && message.overview?.map(line => <p key={line}>{line}</p>)}
        {answers ? <dl className="message-body answered">{answers.map((row, index) => <div key={index}>
          {row.question && <dt>{row.question}</dt>}<dd>{row.answer}</dd></div>)}</dl>
        : asked ? asked.map(row => <div className="message-body asked" key={row.prompt}>
          <p>{reply(row.prompt)}</p>
          {row.options.length > 0 && <ul>{row.options.map(option => <li key={option.label} data-chosen={option.chosen || undefined}>
            {option.chosen && <Icon name="check" size={14} />}{reply(option.label)}
            {option.chosen && <span className="visually-hidden"> ({reply('Your choice')})</span>}</li>)}</ul>}
        </div>)
        : <MessageBody summary={assistant && !!message.language} text={messageCopy(message, reply, replyLanguage)} />}
        {pending && <small className="message-delivery" role="status">{t('Sending…')}</small>}
        {assistant && message.kind === 'question' && onReply && !!message.question.options?.length &&
          <div className={`actions question-options${message.question.options.some(option => option.description) ? ' has-details' : ''}`} aria-label={t("Suggested answers")}>
            {message.question.options.map((option) => <button key={option.value} className="button secondary" type="button"
              aria-label={[reply(option.label), option.recommended && reply('Default')].filter(Boolean).join(', ')}
              aria-description={option.description ? reply(option.description) : undefined}
              onClick={() => onReply(option.value)}><span>{reply(option.label)}{option.recommended && <strong className="default-badge">{reply('Default')}</strong>}</span>{option.description && <small>{reply(option.description)}</small>}</button>)}
            {message.question.id !== 'model_source' && message.question.options.some(option => option.recommended || option.fallback) &&
              ['Choose for me', 'Use defaults for the rest'].map(action =>
                <button className="delegate" type="button" key={action}
                  onClick={() => onReply(reply(action))}>{reply(action)}</button>)}
          </div>}
        {assistant && message.kind === 'error' && <code className="error-code">{message.error.code}</code>}
      </div>
    </article>
  );
}


function Thought({ value, reply }: { value: Thinking; reply: Translate }) {
  return <details className="thought">
    <summary>{reply('How I chose')}<Icon name="chevron" size={14} /></summary>
    <dl>
      <div><dt>{reply('Goal')}</dt><dd>{value.goal}</dd></div>
      {value.known.length > 0 && <div><dt>{reply('Known')}</dt><dd><ul>{value.known.map(row =>
        <li key={row.text}>{row.text}{row.assumed && <em>{reply('Assumed')}</em>}</li>)}</ul></dd></div>}
      {value.needs.length > 0 && <div><dt>{reply('Needs')}</dt><dd><ul>{value.needs.map(row =>
        <li key={row.name}><strong>{row.name}</strong> {row.why}</li>)}</ul></dd></div>}
      {value.options.length > 0 && <div><dt>{reply(value.options.length > 1 ? 'Compared' : 'Chosen')}</dt><dd><ul>{value.options.map(row =>
        <li key={row.name}><strong>{row.name}</strong> {row.why}</li>)}</ul></dd></div>}
      {value.missing.length > 0 && <div><dt>{reply('Missing')}</dt><dd>{value.missing.join(', ')}</dd></div>}
    </dl>
  </details>;
}

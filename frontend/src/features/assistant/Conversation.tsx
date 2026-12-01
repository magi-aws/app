import { useEffect, useRef } from 'react';
import { useI18n } from '../../lib/i18n';
import type { ChatMessage, ContextRef, Snapshot, Status } from '../../lib/api';
import { attachmentLabel, messageCopy } from '../../lib/copy';
import { Icon } from '../../components/Icon';
import { MessageBody } from '../../components/MessageBody';

const stages = ['Requirements', 'Design', 'Terraform', 'Verification'];
const stageIndex: Partial<Record<Status, number>> = {
  RECEIVED: 0, REQUIREMENTS: 0, WAITING_FOR_INPUT: 0, DESIGN: 1, GENERATING: 2,
  VALIDATING: 3, REPAIRING: 3, FINALIZING: 3, SUCCEEDED: 3,
};
export const progressText: Partial<Record<Status, string>> = {
  RECEIVED: 'Preparing your request…', REQUIREMENTS: 'Reading your requirements…', DESIGN: 'Planning the architecture…',
  GENERATING: 'Writing the Terraform configuration…', VALIDATING: 'Checking the configuration…',
  REPAIRING: 'Revising the configuration…', FINALIZING: 'Preparing the architecture and files…',
};

export function Progress({ run }: { run: Snapshot | null }) {
  const { t, locale } = useI18n();
  const current = run ? stageIndex[run.stage ?? run.status] ?? 0 : -1;
  return (
    <ol className="progress" aria-label={t("Run progress")}>
      {stages.map((stage, index) => {
        const completed = run?.status === 'SUCCEEDED' || index < current;
        const active = !completed && index === current;
        const state = completed ? 'complete' : active ? run?.status === 'FAILED' ? 'stopped' : 'active' : '';
        return <li key={t(stage)} className={state} aria-current={active ? 'step' : undefined}>
          <span aria-hidden="true">{completed ? '✓' : index + 1}</span>{t(stage)}
        </li>;
      })}
    </ol>
  );
}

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
  const { t, locale } = useI18n();
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (text) input.current?.focus({ preventScroll: true }); }, [focusVersion]);
  const disabled = busy || processing || unavailable;
  const valid = text.trim().length > 0;
  return (
    <form className="composer" onSubmit={(event) => {
      event.preventDefault();
      if (valid && !disabled) onSend(text.trim());
    }}>
      <div className="prompt-form">
        <label className="visually-hidden" htmlFor="message">{waiting ? t("Your answer") : t("Message MAGI-AWS")}</label>
        {attachments.length > 0 && <div className="context-chips" aria-label={t("Attached context")}>
          {attachments.map((reference, index) => <Chip key={`${reference.kind}:${reference.id}`} reference={reference}
            onRemove={disabled ? undefined : () => onRemove(index)} />)}
        </div>}
        <textarea ref={input} id="message" rows={2} maxLength={8000} value={text} disabled={busy}
          placeholder={processing ? t("Write your next message while this run finishes…") : waiting ? t("Answer or ask about your options…") : followUp ? t("Ask a follow-up or describe another task…") : t("Describe infrastructure or ask an AWS question…")}
          onChange={(event) => onChange(event.currentTarget.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }} />
        <footer className="composer-footer">
          <span className="composer-label"><Icon name="sparkles" size={14} />{t(" Ask MAGI")}</span>
          <small><kbd>↵</kbd>{t(" to send")}</small>
          <button type="submit" className="button primary send-button" disabled={!valid || disabled}>{busy ? t("Sending…") : t("Send")}<Icon name="send" size={17} /></button>
        </footer>
      </div>
      <p className="composer-hint">{t("Review generated files before deployment.")}<span><kbd>{t("Shift")}</kbd> + <kbd>{t("Enter")}</kbd>{t(" for a new line")}</span></p>
    </form>
  );
}

export function Turn({ message, onReply }: { message: ChatMessage; onReply?: (text: string) => void }) {
  const { t, locale } = useI18n();
  const assistant = message.role === 'assistant';
  return (
    <article className={assistant ? 'chat-turn assistant-turn' : 'chat-turn user-turn'}>
      {assistant && <span className="assistant-avatar"><Icon name="logo" size={18} /></span>}
      <div className="turn-content">
        <strong className="speaker">{assistant ? 'MAGI-AWS' : t("You")}</strong>
        {message.role === 'user' && !!message.context?.length && <div className="context-chips" aria-label={t("Message attachments")}>
          {message.context.map((reference) => <Chip key={`${reference.kind}:${reference.id}`} reference={reference} />)}
        </div>}
        <MessageBody text={messageCopy(message, t, locale)} />
        {assistant && message.kind === 'question' && onReply && !!message.question.options?.length &&
          <div className="actions question-options" aria-label={t("Suggested answers")}>
            {message.question.options.map((option) => <button key={option.value} className="button secondary" type="button"
              onClick={() => onReply(option.value)}>{t(option.label)}</button>)}
          </div>}
        {assistant && message.kind === 'error' && <code className="error-code">{message.error.code}</code>}
      </div>
    </article>
  );
}


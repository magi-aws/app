import { useEffect, useRef, useState } from 'react';
import { useAuth } from '../auth/AuthProvider';
import { useI18n } from '../../lib/i18n';
import { Icon } from '../../components/Icon';
import { getUserMemory, saveUserMemory, clearUserMemory, type ConversationBrief, type UserMemory } from '../../lib/api';

export function MemoryDialog({ brief, conversationId, view, onClose }: { brief?: ConversationBrief; conversationId?: string; view: 'conversation' | 'account'; onClose: () => void }) {
  const { t } = useI18n();
  const { user } = useAuth();
  const dialog = useRef<HTMLDialogElement>(null);
  const [tab, setTab] = useState(view);
  const [profile, setProfile] = useState<UserMemory>();
  const [enabled, setEnabled] = useState(true);
  const [language, setLanguage] = useState('');
  const [style, setStyle] = useState('');
  const [regions, setRegions] = useState('');
  const [project, setProject] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [saved, setSaved] = useState(false);
  const [reload, setReload] = useState(0);
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>('idle');
  const intake = brief?.intake;
  const statuses: Record<string, string> = { READY: 'Ready to hand off', NEEDS_INPUT: 'Waiting for an answer',
    CAPABILITY_GAP: 'Design guidance · generator does not support this scope', RESPOND: 'Answering without running tools',
    ENGINE_INTAKE: 'Engine will collect remaining inputs', ENGINE_INPUT: 'Sending an answer to the engine',
    SCOPE_UNRESOLVED: 'Clarifying the topic or scope' };
  const steps: Record<string, string> = { interpret: 'Understand the message', update_spec: 'Update sourced requirements',
    select_action: 'Propose the next action', assess: 'Check handoff conditions', clarify: 'Ask for missing information',
    design: 'Explain generation limits', handoff: 'Hand off to the engine', respond: 'Respond in the conversation' };
  async function copySessionId() {
    if (!conversationId) return;
    try { await navigator.clipboard.writeText(conversationId); setCopyState('copied'); }
    catch { setCopyState('failed'); }
  }
  function accept(value: UserMemory) {
    setProfile(value); setEnabled(value.enabled);
    setLanguage(value.preferences.preferred_language ?? ''); setStyle(value.preferences.communication_style ?? '');
    setRegions((value.preferences.preferred_regions ?? []).join(', ')); setProject(value.preferences.project_context ?? '');
  }
  useEffect(() => {
    const element = dialog.current!; element.showModal();
    return () => { if (element.open) element.close(); };
  }, []);
  useEffect(() => {
    if (!user) return;
    const controller = new AbortController();
    setFailed(false);
    getUserMemory(controller.signal).then(accept).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [user?.id, reload]);
  async function save(clear = false) {
    if (!profile || busy) return;
    setBusy(true); setFailed(false); setSaved(false);
    try {
      const value = clear ? await clearUserMemory(profile.version) : await saveUserMemory({ version: profile.version, enabled,
        preferences: { ...(language ? { preferred_language: language as 'en' | 'vi' } : {}),
          ...(style ? { communication_style: style as 'concise' | 'detailed' } : {}),
          preferred_regions: regions.split(',').map(value => value.trim()).filter(Boolean), project_context: project } });
      accept(value); setSaved(true);
    } catch { setFailed(true); }
    finally { setBusy(false); }
  }
  return <dialog ref={dialog} className="memory-dialog" aria-labelledby="memory-title" onCancel={onClose} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <header><div><h2 id="memory-title">{t('Context and memory')}</h2><p>{t('See what the assistant uses to continue your work.')}</p></div>
      <button type="button" className="icon-button" aria-label={t('Close memory')} onClick={onClose}><Icon name="close" size={18} /></button></header>
    <nav className="memory-tabs" aria-label={t('Memory views')}>
      <button aria-current={tab === 'conversation'} onClick={() => setTab('conversation')}>{t('This conversation')}</button>
      <button aria-current={tab === 'account'} onClick={() => setTab('account')}>{t('Saved for you')}</button></nav>
    {tab === 'conversation' ? <section className="memory-content">
      {conversationId ? <div className="conversation-session">
        <span>{t('Chat session ID')}</span>
        <code>{conversationId}</code>
        <button type="button" className="button secondary" onClick={() => void copySessionId()}>{t('Copy session ID')}</button>
        <p role="status">{copyState === 'copied' ? t('Session ID copied.') : copyState === 'failed' ? t('Could not copy. Select the ID above to copy it manually.') : t('Use this ID to find this conversation in the API and logs.')}</p>
      </div> : <p>{t('A chat session ID is created when you send the first message.')}</p>}
      <p>{t('This brief stays with the conversation after reloads and restarts. It is separate from saved account preferences.')}</p>
      {intake && <section className="intake-readiness" aria-label={t('Request readiness')}>
        <dl className="memory-facts">
          <div><dt>{t('Next step')}</dt><dd>{t(statuses[intake.readiness.status] ?? intake.readiness.status)}</dd></div>
          {intake.spec.workload && <div><dt>{t('Workload')}</dt><dd>{intake.spec.workload}</dd></div>}
          <div><dt>{t('Requirement version')}</dt><dd>{intake.spec.revision}</dd></div>
        </dl>
        {!!intake.readiness.blocking_questions.length && <div><strong>{t('Blocking questions')}</strong><ul>{intake.readiness.blocking_questions.map((question, i) => <li key={i}>{question}</li>)}</ul></div>}
        {!!intake.readiness.capability_gaps.length && <div><strong>{t('Generation limits')}</strong><ul>{intake.readiness.capability_gaps.map((gap, i) => <li key={i}>{gap}</li>)}</ul></div>}
        {!!intake.readiness.design_questions?.length && <details><summary>{t('Questions for later design')}</summary><ul>{intake.readiness.design_questions.map((question, i) => <li key={i}>{question}</li>)}</ul></details>}
        {!!intake.spec.assumptions.length && <details><summary>{t('Unconfirmed assumptions')}</summary><ul>{intake.spec.assumptions.map((value, i) => <li key={i}>{value}</li>)}</ul></details>}
        <details><summary>{t('Processing steps')} · LangGraph</summary>
          <ol>{intake.path.map((step, i) => <li key={i}>{t(steps[step] ?? step)}</li>)}</ol>
          <p>{t('Requirements are saved with this conversation. An interrupted turn is not automatically resumed mid-step.')}</p>
        </details>
      </section>}
      {brief?.objective ? <><dl className="memory-facts"><div><dt>{t('Current goal')}</dt><dd className="memory-goal">{brief.objective}</dd></div>
        {brief.interpreted_request && <div><dt>{t('Interpreted request')}</dt><dd>{brief.interpreted_request}</dd></div>}
        <div><dt>{t('Work mode')}</dt><dd>{t(brief.mode === 'design_only' ? 'Design planning · full code generation is not supported for this scope' : 'Supported generation')}</dd></div>
        {!!brief.regions?.length && <div><dt>{t('Regions')}</dt><dd>{brief.regions.join(', ')}</dd></div>}
        {Object.entries(brief.decisions ?? {}).map(([name, decision]) => <div key={name}><dt>{t(({audience:'Audience',dr_mode:'DR mode',network_ranges:'Network ranges',rto:'RTO target',rpo:'RPO target'} as Record<string,string>)[name] ?? name.replaceAll('_', ' '))}</dt><dd>{decision.value}</dd></div>)}
      </dl>
        {!!brief.missing_information?.length && <details><summary>{t('Details to confirm')}</summary><ul>{brief.missing_information.map((value, index) => <li key={index}>{value}</li>)}</ul></details>}
        {!!brief.updates?.length && <details><summary>{t('Requested corrections')}</summary><ul>{brief.updates.map((value,index) => <li key={index}>{value}</li>)}</ul></details>}
        <button type="button" className="button secondary" disabled={!user || !profile} onClick={() => { setProject(brief.objective!); setSaved(false); setTab('account'); }}>{t('Use this goal in saved preferences')}</button>
      </> : <p className="memory-empty">{t('Your goal and explicit decisions will appear here as the conversation develops.')}</p>}
      <p className="memory-note">{t('Internal model reasoning is not stored or shown here.')}</p>
    </section> : <section className="memory-content">
      {!user ? <p>{t('Sign in to save preferences across conversations. This conversation is still remembered.')}</p> : <>
        <p>{t('Only preferences you save here are used in other conversations. Current instructions take priority.')}</p>
        {profile && <form className="memory-form" onSubmit={event => { event.preventDefault(); void save(); }}>
          <label className="memory-toggle"><input type="checkbox" checked={enabled} disabled={busy} onChange={event => { setEnabled(event.target.checked); setSaved(false); }} />{t('Use saved preferences')}</label>
          <label>{t('Preferred reply language')}<select aria-label={t('Preferred reply language')} value={language} disabled={busy} onChange={event => { setLanguage(event.target.value); setSaved(false); }}><option value="">{t('Follow the conversation')}</option><option value="en">English</option><option value="vi">Tiếng Việt</option></select></label>
          <label>{t('Reply detail')}<select aria-label={t('Reply detail')} value={style} disabled={busy} onChange={event => { setStyle(event.target.value); setSaved(false); }}><option value="">{t('Follow the conversation')}</option><option value="concise">{t('Concise')}</option><option value="detailed">{t('Detailed')}</option></select></label>
          <label>{t('Preferred AWS regions')}<input aria-label={t('Preferred AWS regions')} value={regions} maxLength={120} disabled={busy} placeholder="ap-southeast-1, eu-central-1" onChange={event => { setRegions(event.target.value); setSaved(false); }} /></label>
          <label>{t('Project context to remember')}<textarea aria-label={t('Project context to remember')} rows={6} value={project} maxLength={8000} disabled={busy} onChange={event => { setProject(event.target.value); setSaved(false); }} /></label>
          <p className="memory-note">{t('Save project context explicitly. Ask to continue your saved project in a new conversation to resume it. Do not include credentials.')}</p>
          <div className="actions"><button className="button primary" disabled={busy}>{t(busy ? 'Saving…' : 'Save preferences')}</button>
            <button type="button" className="button secondary" disabled={busy} onClick={() => void save(true)}>{t('Clear saved memory')}</button></div>
        </form>}
        <p className="memory-note">{t('Clearing saved preferences does not delete existing conversations.')}</p>
        {!profile && !failed && <p role="status">{t('Loading saved preferences…')}</p>}
        {failed && <div role="alert"><p>{t('Preferences could not be saved or loaded. Reload the latest version before trying again.')}</p><button className="button secondary" disabled={busy} onClick={() => { setSaved(false); setReload(value => value + 1); }}>{t('Reload preferences')}</button></div>}
        {saved && <p role="status">{t('Saved preferences updated.')}</p>}
      </>}
    </section>}
  </dialog>;
}

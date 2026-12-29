import { ThemePicker } from '../../app/theme';
import { useState, type FormEvent } from 'react';
import type { SupabaseClient } from '@supabase/supabase-js';
import { useI18n, LanguagePicker } from '../../lib/i18n';
import { BrandMark } from '../../components/BrandMark';

export function AuthForm({ client, recovery, expired, invalidLink, onRecovered }: {
  client: SupabaseClient; recovery: boolean; expired: boolean; invalidLink: boolean; onRecovered: () => void;
}) {
  const { t } = useI18n();
  const [view, setView] = useState<'login' | 'register' | 'forgot'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [fields, setFields] = useState<Record<string, string>>({});
  const title = recovery ? 'Choose a new password' : view === 'register' ? 'Create your account' : view === 'forgot' ? 'Reset your password' : 'Sign in to MAGI-AWS';
  const go = (next: typeof view) => { setView(next); setError(''); setNotice(''); setFields({}); setPassword(''); setConfirmation(''); };
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(''); setNotice('');
    const invalid: Record<string, string> = {};
    if (!recovery) {
      if (!email.trim()) invalid.email = 'Enter your email address.';
      else if (event.currentTarget.querySelector<HTMLInputElement>('#auth-email')?.validity.typeMismatch) invalid.email = 'Enter a valid email address.';
    }
    if (recovery || view !== 'forgot') {
      if (!password) invalid.password = 'Enter your password.';
      else if ((recovery || view === 'register') && password.length < 8) invalid.password = 'Use at least 8 characters.';
    }
    if (recovery || view === 'register') {
      if (!confirmation) invalid.confirm = 'Confirm your new password.';
      else if (password !== confirmation) invalid.confirm = 'Passwords do not match.';
    }
    setFields(invalid);
    if (Object.keys(invalid).length) {
      document.getElementById('auth-' + Object.keys(invalid)[0])?.focus();
      return;
    }
    setBusy(true);
    const redirect = window.location.origin + '/';
    try {
      if (recovery) {
        const result = await client.auth.updateUser({ password });
        if (result.error) throw result.error;
        setPassword(''); setConfirmation(''); onRecovered();
      } else if (view === 'login') {
        const result = await client.auth.signInWithPassword({ email: email.trim(), password });
        if (result.error) throw result.error;
      } else if (view === 'register') {
        const result = await client.auth.signUp({ email: email.trim(), password, options: { emailRedirectTo: redirect } });
        if (result.error) throw result.error;
        setPassword(''); setConfirmation('');
        setNotice('Check your email to confirm your account, then sign in.');
      } else {
        const result = await client.auth.resetPasswordForEmail(email.trim(), { redirectTo: redirect });
        if (result.error) throw result.error;
        setNotice('If an account exists for this email, you will receive a password reset link.');
      }
    } catch (problem) {
      const code = (problem as { code?: string; status?: number })?.code;
      const status = (problem as { status?: number })?.status;
      setError(status === 429 ? 'Too many attempts. Please wait before trying again.'
        : code === 'invalid_credentials' ? 'The email or password is incorrect.'
        : code === 'email_not_confirmed' ? 'Confirm your email before signing in.'
        : code === 'weak_password' ? 'Choose a stronger password and try again.'
        : status && status >= 500 || !status ? 'Authentication is temporarily unavailable. Please try again.'
        : 'Could not complete this request. Check your details or request a new link.');
    } finally { setBusy(false); }
  }
  return <main className="auth-shell"><header className="auth-header"><a href="/" className="auth-brand"><BrandMark />MAGI-AWS</a><div className="auth-preferences"><LanguagePicker /><ThemePicker /></div></header>
    <section className="auth-card" aria-labelledby="auth-title"><span className="auth-eyebrow">{t('AWS infrastructure workspace')}</span>
      <h1 id="auth-title">{t(title)}</h1><p>{t(recovery ? 'Set a new password to return to your workspace.' : view === 'forgot' ? 'We will email you a link to reset your password.' : 'Plan infrastructure, review Terraform and track code changes.')}</p>
      {expired && !recovery && <p className="auth-notice" role="status">{t('Your session expired. Sign in again to continue.')}</p>}
      {invalidLink && !recovery && <p className="auth-error" role="alert">{t('This sign-in link is invalid or expired. Request a new reset link or sign in.')}</p>}
      <form onSubmit={submit} aria-busy={busy} noValidate>
        {!recovery && <div className="auth-field"><label htmlFor="auth-email">{t('Email')}</label>
          <input id="auth-email" type="email" autoComplete="email" required maxLength={254} value={email} disabled={busy}
            aria-invalid={!!fields.email} aria-describedby={fields.email ? 'auth-email-error' : undefined}
            onChange={(event) => { setEmail(event.currentTarget.value); setFields((value) => ({ ...value, email: '' })); }} />
          {fields.email && <p id="auth-email-error" className="field-error" role="alert">{t(fields.email)}</p>}</div>}
        {(recovery || view !== 'forgot') && <><div className="auth-field"><label htmlFor="auth-password">{t(recovery ? 'New password' : 'Password')}</label>
          <input id="auth-password" type={visible ? 'text' : 'password'} autoComplete={recovery || view === 'register' ? 'new-password' : 'current-password'} required minLength={recovery || view === 'register' ? 8 : 1} maxLength={128} value={password} disabled={busy}
            aria-invalid={!!fields.password} aria-describedby={[recovery || view === 'register' ? 'auth-password-hint' : '', fields.password ? 'auth-password-error' : ''].filter(Boolean).join(' ') || undefined}
            onChange={(event) => { setPassword(event.currentTarget.value); setFields((value) => ({ ...value, password: '', confirm: '' })); }} />
          {(recovery || view === 'register') && <small id="auth-password-hint">{t('Use at least 8 characters. Your workspace may require a stronger password.')}</small>}
          {fields.password && <p id="auth-password-error" className="field-error" role="alert">{t(fields.password)}</p>}</div>
          {(recovery || view === 'register') && <div className="auth-field"><label htmlFor="auth-confirm">{t('Confirm password')}</label><input id="auth-confirm" type={visible ? 'text' : 'password'} autoComplete="new-password" required value={confirmation} disabled={busy}
            aria-invalid={!!fields.confirm} aria-describedby={fields.confirm ? 'auth-confirm-error' : undefined}
            onChange={(event) => { setConfirmation(event.currentTarget.value); setFields((value) => ({ ...value, confirm: '' })); }} />
            {fields.confirm && <p id="auth-confirm-error" className="field-error" role="alert">{t(fields.confirm)}</p>}</div>}
          <label className="auth-show"><input type="checkbox" checked={visible} onChange={(event) => setVisible(event.currentTarget.checked)} />{t('Show password')}</label></>}
        {error && <p className="auth-error" role="alert">{t(error)}</p>}{notice && <p className="auth-notice" role="status">{t(notice)}</p>}
        <button className="button primary" type="submit" disabled={busy}>{t(busy ? 'Please wait…' : recovery ? 'Save new password' : view === 'register' ? 'Create account' : view === 'forgot' ? 'Send reset link' : 'Sign in')}</button>
      </form>
      {!recovery && <nav className="auth-links" aria-label={t('Account options')}>
        {view === 'login' ? <><button className="text-button" type="button" disabled={busy} onClick={() => go('forgot')}>{t('Forgot password?')}</button><span>{t('New to MAGI-AWS?')} <button className="text-button" type="button" disabled={busy} onClick={() => go('register')}>{t('Create account')}</button></span></>
          : <button className="text-button" type="button" disabled={busy} onClick={() => go('login')}>{t('Back to sign in')}</button>}
      </nav>}
    </section><p className="auth-footnote">{t('Review generated files before deployment.')}</p></main>;
}


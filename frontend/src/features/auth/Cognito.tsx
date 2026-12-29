import { UserManager, WebStorageStateStore, type User } from 'oidc-client-ts';
import { useEffect, useState, type ReactNode } from 'react';
import { BrandMark } from '../../components/BrandMark';
import { WorkspaceLoading } from '../../components/WorkspaceLoading';
import { setAccessToken } from '../../lib/api';
import { useI18n } from '../../lib/i18n';
import { AuthContext } from './AuthProvider';

export type CognitoConfig = { provider: 'cognito'; issuer: string; domain: string; client_id: string; scope: string };

export function cognitoSession(config: CognitoConfig) {
  const { issuer, domain, client_id, scope } = config;
  const region = /^https:\/\/cognito-idp\.([a-z]{2}-[a-z]+-\d+)\.amazonaws\.com\/[a-z0-9-]+_[a-zA-Z0-9]+$/.exec(issuer)?.[1];
  if (!region || !/^https:\/\/[a-z0-9-]+\.auth\.[a-z0-9-]+\.amazoncognito\.com$/.test(domain)
      || !domain.endsWith('.auth.' + region + '.amazoncognito.com') || !client_id || scope !== 'magi/api') {
    throw new Error('Invalid Cognito settings');
  }
  const redirect_uri = window.location.origin + '/';
  const manager = new UserManager({
    authority: issuer, client_id, redirect_uri, response_type: 'code', scope: 'openid email ' + scope,
    disablePKCE: false, automaticSilentRenew: true, loadUserInfo: false,
    stateStore: new WebStorageStateStore({ store: window.sessionStorage }),
    userStore: new WebStorageStateStore({ store: window.sessionStorage }),
    metadata: { issuer, authorization_endpoint: domain + '/oauth2/authorize',
      token_endpoint: domain + '/oauth2/token', revocation_endpoint: domain + '/oauth2/revoke' },
  });
  const url = new URL(window.location.href);
  const restore = async () => {
    if (url.searchParams.has('code') || url.searchParams.has('error')) {
      // Remove the single-use code before loading application resources or allowing a reload.
      window.history.replaceState(null, '', '/');
      return manager.signinRedirectCallback(url.href);
    }
    const user = await manager.getUser();
    return user?.expired ? (user.refresh_token ? manager.signinSilent() : null) : user;
  };
  const signOut = async () => {
    setAccessToken(null);
    try { await manager.revokeTokens(['refresh_token']); } catch { /* Always clear the local session. */ }
    await manager.removeUser();
    window.location.assign(domain + '/logout?' + new URLSearchParams({ client_id, logout_uri: redirect_uri }));
  };
  return { manager, restore, signOut };
}

export function Cognito({ auth, children }: { auth: ReturnType<typeof cognitoSession>; children: ReactNode }) {
  const { t } = useI18n();
  const [user, setUser] = useState<User | null>();
  const [expired, setExpired] = useState(false);
  useEffect(() => {
    let active = true;
    function accept(value: User | null) {
      if (!active) return;
      const valid = value && !value.expired && value.profile.sub && value.access_token ? value : null;
      setAccessToken(valid?.access_token ?? null);
      setUser(valid);
    }
    function invalidate() {
      if (!active) return;
      accept(null);
      setExpired(true);
      void auth.manager.removeUser();
    }
    const cleanups = [auth.manager.events.addUserLoaded(accept), auth.manager.events.addAccessTokenExpired(invalidate),
      auth.manager.events.addSilentRenewError(invalidate), auth.manager.events.addUserUnloaded(() => accept(null))];
    window.addEventListener('magi:session-invalid', invalidate);
    // StrictMode can mount and immediately unmount the callback page.
    void Promise.resolve().then(() => { if (active) void auth.restore().then(accept, invalidate); });
    return () => {
      active = false;
      cleanups.forEach(remove => remove());
      window.removeEventListener('magi:session-invalid', invalidate);
    };
  }, [auth]);
  if (user === undefined) return <WorkspaceLoading chrome />;
  if (user) return <AuthContext.Provider value={{ client: null, user: { id: user.profile.sub,
    email: user.profile.email ?? user.profile.sub }, signOut: auth.signOut }}>{children}</AuthContext.Provider>;
  return <main className="auth-shell">
    <header className="auth-header"><a className="auth-brand" href="/"><BrandMark />MAGI-AWS</a></header>
    <section className="auth-card"><span className="auth-eyebrow">{t('AWS infrastructure workspace')}</span>
      <h1>{t('Sign in to MAGI-AWS')}</h1>
      <p>{t('Plan infrastructure, review Terraform and track code changes.')}</p>
      {expired && <p role="alert" className="auth-error">{t('Your session expired. Sign in again to continue.')}</p>}
      <button className="button primary" onClick={() => void auth.manager.signinRedirect().catch(() => setExpired(true))}>
        {t('Sign in')}</button>
    </section>
  </main>;
}

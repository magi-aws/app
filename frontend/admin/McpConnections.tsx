import { useEffect, useState } from 'react';
import { getMcpStatus, verifyAwsIdentity, type McpStatus } from '../src/lib/api';
import { useI18n } from '../src/lib/i18n';

const names: Record<string, string> = { terraform: 'Terraform MCP', 'aws-knowledge': 'AWS Knowledge', 'aws-api': 'AWS API MCP' };
export function McpConnections() {
  const { t } = useI18n();
  const [data, setData] = useState<McpStatus>();
  const [error, setError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [identity, setIdentity] = useState<{ account?: string; failed?: boolean }>();
  useEffect(() => {
    const controller = new AbortController();
    setData(undefined); setError(false);
    getMcpStatus(controller.signal).then(setData).catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [refresh]);
  async function verify() {
    setBusy(true); setIdentity(undefined);
    try { const value = await verifyAwsIdentity(); setIdentity({ account: value.identity.Account }); }
    catch { setIdentity({ failed: true }); }
    finally { setBusy(false); }
  }
  return <section className="mcp-connections" aria-label={t('MCP connections')}>
    <div className="operations-section-head"><div><h2>{t('MCP connections')}</h2><p>{t('Documentation sources and read-only AWS account checks.')}</p></div>
      <button className="button secondary" disabled={!data && !error} onClick={() => setRefresh(value => value + 1)}>{t('Check connections')}</button></div>
    {!data && <p role="status">{t(error ? 'Connections could not be checked. Try again.' : 'Checking connections…')}</p>}
    {data && <div className="connection-form-grid">{data.checks.map(check => <article className="connection-form" key={check.id}>
      <header><div><h3>{names[check.id] ?? check.id}</h3><p>{t(check.id === 'terraform' ? 'Terraform provider documentation' : check.id === 'aws-knowledge' ? 'Official AWS documentation' : 'AWS account identity')}</p></div></header>
      <p className="connection-address">{t(check.status === 'up' ? 'Connected' : check.status === 'down' ? 'Connection unavailable' : 'Not configured')}</p>
      {check.id === 'aws-api' ? <><p>{t('Account access is checked only when you request it.')}</p>
        <button className="button secondary" disabled={busy || check.status !== 'up'} onClick={verify}>{t(busy ? 'Verifying…' : 'Verify AWS identity')}</button>
        {identity && <p role="status">{identity.failed ? t('Account could not be verified. Ask your administrator to check AWS credentials.') : t('Verified account: {{account}}', { account: identity.account ?? '' })}</p>}</>
        : <p>{t('Used as reference material during generation.')}</p>}
    </article>)}</div>}
  </section>;
}

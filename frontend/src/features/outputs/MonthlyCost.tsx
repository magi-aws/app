import { useI18n } from '../../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import { ApiError, estimateMonthlyCost, getMonthlyCost, type MonthlyCost as Cost, type MonthlyUsage, type Snapshot } from '../../lib/api';
import { LoadingState, ServiceState } from '../../components/ServiceState';
import { placeName } from '../../lib/words';
import { Icon } from '../../components/Icon';

function dollars(value: string, locale: string) {
  return new Intl.NumberFormat(locale, { style: 'currency', currency: 'USD', maximumFractionDigits: Number(value) >= 1 ? 2 : 4 }).format(Number(value));
}

const lineNames: Record<string, string> = {
  'EBS root disk (gp3)': 'Root disk (EBS gp3)', 'S3 Standard storage': 'Files stored (S3 Standard)',
};
const units: Record<string, string> = { Hrs: 'hours', 'GB-Mo': 'GB per month', Requests: 'requests' };
function lineName(label: string) {
  if (label.startsWith('S3 PUT/')) return 'Uploads and listings (S3)';
  if (label.startsWith('S3 GET')) return 'Downloads and reads (S3)';
  return lineNames[label] ?? label;
}

const estimateNotice: Record<Cost['status'], string> = {
  NOT_ESTIMATED: 'Adjust the usage below, then calculate an estimate.',
  NOT_CONFIGURED: 'Price lookup is not configured. You can still edit usage and download the scenario.',
  UNAVAILABLE: 'AWS prices are temporarily unavailable. Try calculating again shortly.',
  PARTIAL: 'Some resources could not be priced. Review the breakdown and exclusions.',
};

export function MonthlyCost({ run }: { run: Snapshot | null }) {
  const { t, locale, language } = useI18n();
  const [cost, setCost] = useState<Cost>();
  const [usage, setUsage] = useState<MonthlyUsage>();
  const [error, setError] = useState<unknown>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const estimate = useRef<AbortController | null>(null);
  const pending = useRef<{ signature: string; key: string } | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const id = run?.status === 'SUCCEEDED' ? run.run_id : undefined;

  useEffect(() => {
    const controller = new AbortController();
    setCost(undefined);
    setUsage(undefined);
    setError(null);
    setDirty(false);
    setBusy(false);
    estimate.current?.abort();
    estimate.current = null;
    pending.current = null;
    if (id) void getMonthlyCost(id, controller.signal).then((value) => {
      if (!controller.signal.aborted) { setCost(value); setUsage(value.usage); }
    }).catch((problem) => { if (!controller.signal.aborted) setError(problem); });
    return () => { controller.abort(); estimate.current?.abort(); };
  }, [id, refresh]);

  function numberField(key: Exclude<keyof MonthlyUsage, 'operating_system'>, label: string, caption: string, max: number, min = 0) {
    return <label className="cost-field"><span>{t(caption)}</span><input aria-label={t(label)} type="number" min={min} max={max}
      step={key.endsWith('requests') ? '1' : 'any'} required disabled={busy}
      value={usage && Number.isFinite(usage[key]) ? usage[key] : ''} onChange={(event) => {
        setUsage((current) => current ? { ...current, [key]: event.target.value === '' ? NaN : Number(event.target.value) } : current);
        setDirty(true);
      }} /></label>;
  }

  async function calculate() {
    if (!id || !usage || estimate.current || !form.current?.reportValidity()) return;
    const controller = new AbortController();
    estimate.current = controller;
    const signature = JSON.stringify([id, usage]);
    if (pending.current?.signature !== signature) pending.current = { signature, key: crypto.randomUUID() };
    setBusy(true);
    setError(null);
    try {
      const value = await estimateMonthlyCost(id, usage, pending.current.key, controller.signal);
      if (controller.signal.aborted) return;
      setCost(value);
      pending.current = null;
      setDirty(false);
    } catch (problem) {
      if (!controller.signal.aborted) {
        setError(problem);
        if (problem instanceof ApiError && problem.status >= 400 && problem.status < 500 && ![408, 429].includes(problem.status)) pending.current = null;
      }
    } finally {
      if (estimate.current === controller) { estimate.current = null; setBusy(false); }
    }
  }

  function download() {
    if (!cost) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(cost, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'monthly-cost.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const unpriced = [...new Set((cost?.lines ?? []).filter(line => line.monthly_cost == null).map(line => t(lineName(line.label))))];

  return <section className="card monthly-cost" aria-label={t("Monthly cost estimate")}>
    <header className="card-head"><h3>{t("Monthly cost estimate")}</h3>
      <div className="actions"><span className="badge">USD</span>{cost && <button className="icon-button" type="button" aria-label={t("Refresh estimate")} disabled={busy}
        onClick={() => void calculate()}><Icon name="refresh" size={16} /></button>}</div>
    </header>
    {!id && <p className="card-note muted">{t("Complete an infrastructure run to estimate its monthly cost.")}</p>}
    {id && !cost && !error && <LoadingState label={t("Loading cost scenario…")} />}
    {error ? <ServiceState problem={error} onRetry={() => cost ? void calculate() : setRefresh((value) => value + 1)} busy={busy} /> : null}
    {cost && usage && <>
      <div className="cost-summary" aria-live="polite">
        <strong>{cost.monthly_subtotal !== null ? t('{{amount}} / month', { amount: dollars(cost.monthly_subtotal, locale) }) : t("Monthly cost not yet available")}</strong>
        <p>{cost.monthly_subtotal !== null ? t(cost.provider === 'aws-public' ? 'Public AWS On-Demand prices · USD · No AWS sign-in required' : 'Partial subtotal from AWS Pricing Calculator · public On-Demand rates · USD') : t(estimateNotice[cost.status])}</p>
        <p>{t("Region: ")}{cost.region ? placeName(cost.region, language) : t("Unresolved")}{cost.estimated_at && ` · ${t('Calculated {{date}}', { date: new Date(cost.estimated_at).toLocaleString(locale) })}`}</p>
        {cost.monthly_subtotal !== null && unpriced.length > 0 && <p className="cost-missing">{t('Not included yet: {{items}}. AWS prices were not found.', { items: unpriced.join(', ') })}</p>}
        {cost.monthly_subtotal !== null && <p>{t('Partial estimate for priced resources. Review excluded charges below.')}</p>}
        {dirty && <p role="status">{t("Usage changed. Recalculate to update the estimate below.")}</p>}
      </div>
      <form ref={form} className="cost-form" onSubmit={(event) => { event.preventDefault(); void calculate(); }}>
        <p>{t("Starting values are assumptions you can change. They do not change your Terraform.")}</p>
        <div className="cost-fields">
          {cost.has_ec2 && <>
            {numberField('monthly_hours', 'Running hours per instance / month', 'Compute hours / month', 744)}
            <label className="cost-field"><span>{t("EC2 operating system")}</span><select value={usage.operating_system} disabled={busy} onChange={(event) => {
              setUsage({ ...usage, operating_system: event.target.value as MonthlyUsage['operating_system'] }); setDirty(true);
            }}><option value="Linux">{t("Linux")}</option><option value="Windows">{t("Windows")}</option></select></label>
            {numberField('root_disk_gb', 'Root disk GiB per instance (if undeclared)', 'Root disk / instance (GiB)', 16384, 1)}
          </>}
          {cost.has_s3 && <>
            {numberField('s3_storage_gb', 'Average S3 Standard storage GiB per bucket', 'S3 storage / bucket (GiB)', 1e9)}
            {numberField('s3_put_requests', 'S3 PUT/COPY/POST/LIST requests per bucket / month', 'S3 writes / month / bucket', 1e12)}
            {numberField('s3_get_requests', 'S3 GET and tier-2 requests per bucket / month', 'S3 reads / month / bucket', 1e12)}
          </>}
        </div>
        <div className="actions"><button type="submit" className="button primary" disabled={busy || !cost.lines.length}>
          {busy ? t("Estimating…") : t("Estimate monthly cost")}</button>
          <button type="button" className="button secondary" onClick={download}>{t("Download estimate")}</button></div>
      </form>
      {!!cost.lines.length && <section className="cost-breakdown" aria-label={t("Cost breakdown")}>
        <h4>{t("Cost breakdown")}</h4>
        <ul>{cost.lines.map((line) => <li key={line.key}>
          <div className="cost-line-resource"><strong>{t(lineName(line.label))}</strong><code>{line.address}</code>
            <span>{line.amount.toLocaleString(locale)} {t(units[line.unit] ?? line.unit)}</span></div>
          <div className="cost-line-price">{line.monthly_cost != null ? <>
            <strong>{dollars(line.monthly_cost, locale)}</strong>
            {line.price_source && <a href={line.price_source} target="_blank" rel="noreferrer">{t("AWS price source")}</a>}
          </> : <span title={line.reason}>{t("Not priced")}</span>}</div>
        </li>)}</ul>
      </section>}
      <details className="cost-notes"><summary>{t("Assumptions and costs not included")}</summary>
        <ul>{[...cost.assumptions, ...cost.exclusions].map((text) => <li key={text}>{t(text)}</li>)}</ul>
        <p>{t("The Calculator link opens a blank calculator; it is not a saved or prefilled estimate. Download this scenario to enter the same usage there.")}</p>
      </details>
      <a className="cost-calculator-link" href="https://calculator.aws/#/" target="_blank" rel="noreferrer">{t("Open AWS Calculator")}</a>
    </>}
  </section>;
}

import { createPortal } from 'react-dom';
import { useI18n } from '../../lib/i18n';
import { useEffect, useRef, useState } from 'react';
import { ApiError, estimateMonthlyCost, getMonthlyCost, type MonthlyCost as Cost, type MonthlyUsage, type Snapshot } from '../../lib/api';
import { LoadingState, ServiceState } from '../../components/ServiceState';
import { placeName, resourceLabels } from '../../lib/words';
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

export function MonthlyCost({ nameOf, run, menu }: { nameOf: (address: string) => string; menu: HTMLDivElement | null; run: Snapshot | null }) {
  const { t, locale, language } = useI18n();
  const [cost, setCost] = useState<Cost>();
  const [usage, setUsage] = useState<MonthlyUsage>();
  const [error, setError] = useState<unknown>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [editing, setEditing] = useState<string>();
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
    setEditing(undefined);
    setBusy(false);
    estimate.current?.abort();
    estimate.current = null;
    pending.current = null;
    if (id) void getMonthlyCost(id, controller.signal).then((value) => {
      if (!controller.signal.aborted) { setCost(value); setUsage(value.usage); }
    }).catch((problem) => { if (!controller.signal.aborted) setError(problem); });
    return () => { controller.abort(); estimate.current?.abort(); };
  }, [id, refresh]);

  function change(values: Partial<MonthlyUsage>) {
    setUsage((current) => current ? { ...current, ...values } : current);
    setDirty(true);
  }

  function closeEditor() {
    if (cost) setUsage(cost.usage);
    setDirty(false);
    setEditing(undefined);
  }

  function numberField(key: Exclude<keyof MonthlyUsage, 'operating_system'>, label: string, caption: string, max: number, min = 0) {
    return <label className="cost-field"><span>{t(caption)}</span><input aria-label={t(label)} type="number" min={min} max={max}
      step={key.endsWith('requests') ? '1' : 'any'} required disabled={busy}
      value={usage && Number.isFinite(usage[key]) ? usage[key] : ''} onChange={(event) => {
        change({ [key]: event.target.value === '' ? NaN : Number(event.target.value) });
      }} /></label>;
  }

  async function calculate() {
    if (!id || !usage || estimate.current || (form.current && !form.current.reportValidity())) return;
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
      setUsage(value.usage);
      pending.current = null;
      setDirty(false);
      setEditing(undefined);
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

  const groups = [...new Set((cost?.lines ?? []).map(line => line.address))].map(address => ({
    address, kind: (address.startsWith('aws_instance.') || address.startsWith('aws_autoscaling_group.')) ? 'ec2' as const : 's3' as const, lines: cost!.lines.filter(line => line.address === address),
  }));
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
        {run?.requirements?.profile === "llmops" && <p>{t("Model inference and any training are excluded. The cost depends on usage.")}</p>}
        <strong>{cost.monthly_subtotal !== null ? t('{{amount}} / month', { amount: dollars(cost.monthly_subtotal, locale) }) : t("Monthly cost not yet available")}</strong>
        {cost.monthly_subtotal !== null && <p className="cost-year">{t('{{amount}} for 12 months', { amount: dollars(String(Number(cost.monthly_subtotal) * 12), locale) })}</p>}
        <p>{cost.monthly_subtotal !== null ? t(cost.provider === 'aws-public' ? 'Public AWS On-Demand prices · USD · No AWS sign-in required' : 'Partial subtotal from AWS Pricing Calculator · public On-Demand rates · USD') : t(estimateNotice[cost.status])}</p>
        <p>{t("Region: ")}{cost.region ? placeName(cost.region, language) : t("Unresolved")}{cost.estimated_at && ` · ${t('Calculated {{date}}', { date: new Date(cost.estimated_at).toLocaleString(locale) })}`}</p>
        {cost.monthly_subtotal !== null && unpriced.length > 0 && <p className="cost-missing">{t('Not included yet: {{items}}. AWS prices were not found.', { items: unpriced.join(', ') })}</p>}
        {cost.monthly_subtotal !== null && <p>{t('Partial estimate for priced resources. Review excluded charges below.')}</p>}
        {dirty && <p role="status">{t("Usage changed. Recalculate to update the estimate below.")}</p>}
      </div>
      {!!groups.length && <form ref={form} className="cost-breakdown" onSubmit={(event) => { event.preventDefault(); void calculate(); }}>
        <section aria-label={t("Cost breakdown")}>
        <table>
          <caption>{t("Cost breakdown")}<small>{t("Usage is assumed. Choose Edit to match your own; your code does not change.")}</small></caption>
          <thead><tr><th scope="col">{t("Service")}</th><th scope="col">{t("Assumed usage")}</th><th scope="col">{t("Cost per month")}</th></tr></thead>
          {groups.map(({ address, kind, lines }) => {
            const priced = lines.filter(line => line.monthly_cost != null);
            const open = editing === address;
            const logs = address.startsWith('aws_cloudwatch_log_group.');
            const name = logs ? 'CloudWatch Logs' : t(resourceLabels[kind]);
            return <tbody key={address}>
              <tr className="cost-service">
                <th scope="row">{name}<code>{nameOf(address)}</code></th>
                <td>{!logs && <button type="button" className="button secondary" aria-expanded={open} disabled={busy}
                  aria-label={t('Edit usage: {{name}}', { name: nameOf(address) })}
                  onClick={() => open ? closeEditor() : setEditing(address)}>{t(open ? "Close" : "Edit")}</button>}</td>
                <td>{priced.length ? <strong>{dollars(String(priced.reduce((sum, line) => sum + Number(line.monthly_cost), 0)), locale)}</strong>
                  : <span>{t("Not priced yet")}</span>}</td>
              </tr>
              {open && <tr className="cost-editor"><td colSpan={3}>
                <div className="cost-fields">{kind === 'ec2' ? <>
                  {numberField('monthly_hours', 'Running hours per instance / month', 'Compute hours / month', 744)}
                  <label className="cost-field"><span>{t("EC2 operating system")}</span><select value={usage.operating_system} disabled={busy}
                    onChange={(event) => change({ operating_system: event.target.value as MonthlyUsage['operating_system'] })}>
                    <option value="Linux">{t("Linux")}</option><option value="Windows">{t("Windows")}</option></select></label>
                  {cost.root_disk_editable !== false && numberField('root_disk_gb', 'Root disk GiB per instance (if undeclared)', 'Root disk / instance (GiB)', 16384, 1)}
                </> : <>
                  {numberField('s3_storage_gb', 'Average S3 Standard storage GiB per bucket', 'S3 storage / bucket (GiB)', 1e9)}
                  {numberField('s3_put_requests', 'S3 PUT/COPY/POST/LIST requests per bucket / month', 'S3 writes / month / bucket', 1e12)}
                  {numberField('s3_get_requests', 'S3 GET and tier-2 requests per bucket / month', 'S3 reads / month / bucket', 1e12)}
                </>}</div>
                {kind === 'ec2' && <div className="cost-presets"><span>{t("Quick choices")}</span>
                  <button type="button" className="button secondary" disabled={busy} aria-pressed={usage.monthly_hours === 730} onClick={() => change({ monthly_hours: 730 })}>{t("All day, every day (730 hours)")}</button>
                  <button type="button" className="button secondary" disabled={busy} aria-pressed={usage.monthly_hours === 176} onClick={() => change({ monthly_hours: 176 })}>{t("Office hours (176 hours)")}</button></div>}
                {kind === 'ec2' && cost.root_disk_editable === false && <p>{t("Disk size comes from your code. Change it in Architecture.")}</p>}
                {groups.filter(group => group.kind === kind).length > 1 && <p>{t("These values apply to every service of this type.")}</p>}
                <div className="actions"><button type="submit" className="button primary" disabled={busy}>{busy ? t("Estimating…") : t("Save and recalculate")}</button>
                  <button type="button" className="button secondary" disabled={busy} onClick={closeEditor}>{t("Cancel")}</button></div>
              </td></tr>}
              {lines.map((line) => <tr key={line.key}>
                <th scope="row">{t(lineName(line.label))}</th>
                <td>{line.amount.toLocaleString(locale)} {t(units[line.unit] ?? line.unit)}</td>
                <td>{line.monthly_cost != null ? <>{dollars(line.monthly_cost, locale)}
                  {line.price_source && <a href={line.price_source} target="_blank" rel="noreferrer">{t("AWS price source")}</a>}
                </> : <span title={line.reason}>{t("Not priced")}</span>}</td>
              </tr>)}
            </tbody>;
          })}
          {cost.monthly_subtotal !== null && <tfoot><tr><th scope="row" colSpan={2}>{t("Total of priced items")}</th>
            <td><strong>{dollars(cost.monthly_subtotal, locale)}</strong></td></tr></tfoot>}
        </table>
        </section>
      </form>}
      {menu && createPortal(<button type="button" className="button secondary" onClick={download}>{t("Download estimate")}</button>, menu)}
      <div className="cost-actions">
        <a className="button secondary" href="https://calculator.aws/#/" target="_blank" rel="noreferrer">{t("Open AWS Calculator")}</a></div>
      <details className="cost-notes"><summary>{t("Assumptions and costs not included")}</summary>
        <ul>{[...cost.assumptions, ...cost.exclusions].map((text) => <li key={text}>{t(text)}</li>)}</ul>
        <p>{t("The Calculator link opens a blank calculator; it is not a saved or prefilled estimate. Download this scenario to enter the same usage there.")}</p>
      </details>
    </>}
  </section>;
}

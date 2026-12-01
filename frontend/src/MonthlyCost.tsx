import { useEffect, useState } from 'react';
import { estimateMonthlyCost, getMonthlyCost, type MonthlyCost as Cost, type MonthlyUsage, type Snapshot } from './api';
import { errorMessage } from './run-state';

function dollars(value: string) {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 4 }).format(Number(value));
}

export function MonthlyCost({ run }: { run: Snapshot | null }) {
  const [cost, setCost] = useState<Cost>();
  const [usage, setUsage] = useState<MonthlyUsage>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const id = run?.status === 'SUCCEEDED' ? run.run_id : undefined;

  useEffect(() => {
    const controller = new AbortController();
    setCost(undefined);
    setUsage(undefined);
    setError('');
    setDirty(false);
    if (id) void getMonthlyCost(id, controller.signal).then((value) => {
      if (!controller.signal.aborted) { setCost(value); setUsage(value.usage); }
    }).catch((problem) => { if (!controller.signal.aborted) setError(errorMessage(problem)); });
    return () => controller.abort();
  }, [id]);

  function numberField(key: Exclude<keyof MonthlyUsage, 'operating_system'>, label: string, max: number, min = 0) {
    return <label className="cost-field">{label}<input type="number" min={min} max={max}
      step={key.endsWith('requests') ? '1' : 'any'} required disabled={busy}
      value={usage && Number.isFinite(usage[key]) ? usage[key] : ''} onChange={(event) => {
        setUsage((current) => current ? { ...current, [key]: event.target.value === '' ? NaN : Number(event.target.value) } : current);
        setDirty(true);
      }} /></label>;
  }

  async function calculate() {
    if (!id || !usage || busy) return;
    setBusy(true);
    setError('');
    try {
      setCost(await estimateMonthlyCost(id, usage, crypto.randomUUID()));
      setDirty(false);
    } catch (problem) { setError(errorMessage(problem)); }
    finally { setBusy(false); }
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

  return <section className="card monthly-cost" aria-label="Monthly cost estimate">
    <header className="card-head"><h3>Monthly cost estimate</h3>
      <a className="button secondary" href="https://calculator.aws/#/" target="_blank" rel="noreferrer">Open AWS Calculator</a>
    </header>
    {!id && <p className="card-note muted">Complete an infrastructure run to estimate its monthly cost.</p>}
    {id && !cost && !error && <p className="card-note muted">Loading cost scenario…</p>}
    {error && <p className="card-note" role="alert">{error}</p>}
    {cost && usage && <>
      <div className="cost-summary" aria-live="polite">
        <strong>{cost.monthly_subtotal !== null ? `${dollars(cost.monthly_subtotal)} / month` : 'Monthly cost not yet available'}</strong>
        <p>{cost.monthly_subtotal !== null ? 'Partial subtotal from AWS Pricing Calculator · public On-Demand rates · USD' : cost.message ?? 'Review the usage scenario, then estimate with AWS Pricing Calculator.'}</p>
        <p>Region: {cost.region ?? 'Unresolved'}{cost.estimated_at && ` · Calculated ${new Date(cost.estimated_at).toLocaleString()}`}</p>
        {dirty && <p role="status">Usage changed. Recalculate to update the estimate below.</p>}
      </div>
      <form className="cost-form" onSubmit={(event) => { event.preventDefault(); void calculate(); }}>
        <p>Starting values are assumptions you can change. They do not change your Terraform.</p>
        <div className="cost-fields">
          {cost.has_ec2 && <>
            {numberField('monthly_hours', 'Running hours per instance / month', 744)}
            <label className="cost-field">EC2 operating system<select value={usage.operating_system} disabled={busy} onChange={(event) => {
              setUsage({ ...usage, operating_system: event.target.value as MonthlyUsage['operating_system'] }); setDirty(true);
            }}><option>Linux</option><option>Windows</option></select></label>
            {numberField('root_disk_gb', 'Root disk GiB per instance (if undeclared)', 16384, 1)}
          </>}
          {cost.has_s3 && <>
            {numberField('s3_storage_gb', 'Average S3 Standard storage GiB per bucket', 1e9)}
            {numberField('s3_put_requests', 'S3 PUT/COPY/POST/LIST requests per bucket / month', 1e12)}
            {numberField('s3_get_requests', 'S3 GET and tier-2 requests per bucket / month', 1e12)}
          </>}
        </div>
        <div className="actions"><button type="submit" className="button primary" disabled={busy || !cost.lines.length}>
          {busy ? 'Estimating…' : 'Estimate monthly cost'}</button>
          <button type="button" className="button secondary" onClick={download}>Download estimate</button></div>
      </form>
      {!!cost.lines.length && <div className="cost-table-wrap"><table className="cost-table">
        <thead><tr><th>Resource / usage</th><th>Monthly usage</th><th>Cost (USD)</th></tr></thead>
        <tbody>{cost.lines.map((line) => <tr key={line.key}><td><strong>{line.label}</strong><small>{line.address}</small></td>
          <td>{line.amount.toLocaleString()} {line.unit}</td>
          <td>{line.monthly_cost != null ? dollars(line.monthly_cost) : <span title={line.reason}>Not priced</span>}</td></tr>)}</tbody>
      </table></div>}
      <details className="cost-notes" open><summary>Assumptions and costs not included</summary>
        <ul>{[...cost.assumptions, ...cost.exclusions].map((text) => <li key={text}>{text}</li>)}</ul>
      </details>
      <p className="card-note muted">The Calculator link opens a blank calculator; it is not a saved or prefilled estimate. Download this scenario to enter the same usage there.</p>
    </>}
  </section>;
}

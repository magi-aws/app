import { useEffect, useState, type FormEvent } from 'react';
import { useI18n } from '../../lib/i18n';
import {
  approveDeployment, createDeployment, getDeployment, getDeploymentSettings,
  type DeploymentSnapshot, type DeploymentSettings, type Snapshot,
} from '../../lib/api';

const activeStatuses = new Set(['PLANNING', 'APPLYING']);

export function DeploymentPanel({ run }: { run: Snapshot | null }) {
  const { t, locale } = useI18n();
  const [settings, setSettings] = useState<DeploymentSettings | null>(null);
  const [settingsError, setSettingsError] = useState(false);
  const [accountId, setAccountId] = useState('');
  const [variablesText, setVariablesText] = useState('{}');
  const [confirmation, setConfirmation] = useState('');
  const [deployment, setDeployment] = useState<DeploymentSnapshot | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    void getDeploymentSettings(controller.signal).then(setSettings).catch(() => {
      if (!controller.signal.aborted) setSettingsError(true);
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    setDeployment(null);
    setProblem('');
    setConfirmation('');
  }, [run?.run_id]);

  useEffect(() => {
    if (!deployment || !activeStatuses.has(deployment.status)) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void getDeployment(deployment.deployment_id, controller.signal).then(setDeployment).catch(() => {
        if (!controller.signal.aborted) setProblem(t('Could not refresh deployment status. Try again.'));
      });
    }, 1500);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [deployment, t]);

  const deployable = !!run && run.status === 'SUCCEEDED' && run.report?.profile === 'terraform'
    && (run.report.checks ?? []).some((check) => check.id === 'terraform.validate' && check.status === 'PASS' && check.required)
    && (run.report.checks ?? []).every((check) => !check.required || check.status === 'PASS');

  async function plan(event: FormEvent) {
    event.preventDefault();
    if (!run) return;
    setProblem('');
    let variables: unknown;
    try { variables = JSON.parse(variablesText); }
    catch { setProblem(t('Variables must be valid JSON.')); return; }
    if (!variables || Array.isArray(variables) || typeof variables !== 'object'
      || Object.values(variables).some((value) => typeof value !== 'string')) {
      setProblem(t('Variables must be a JSON object whose values are strings.'));
      return;
    }
    setBusy(true);
    setDeployment(null);
    setConfirmation('');
    try {
      setDeployment(await createDeployment(run.run_id, run.run_version, accountId.trim(), variables as Record<string, string>));
    } catch (error) {
      setProblem(error instanceof Error ? error.message : t('Could not create the Terraform plan.'));
    } finally { setBusy(false); }
  }

  async function apply() {
    if (!deployment) return;
    setBusy(true);
    setProblem('');
    try { setDeployment(await approveDeployment(deployment)); }
    catch (error) {
      setProblem(error instanceof Error ? error.message : t('Could not approve the Terraform plan.'));
      try { setDeployment(await getDeployment(deployment.deployment_id, new AbortController().signal)); } catch { /* keep the last snapshot */ }
    }
    finally { setBusy(false); }
  }

  return <section className="card deployment-panel" aria-label={t('AWS deployment')}>
    <header className="card-head"><h3>{t('Deploy to AWS')}</h3>
      {deployment && <span className={`badge deployment-status status-${deployment.status.toLowerCase()}`}>{t(deployment.status)}</span>}
    </header>
    {settingsError ? <p className="card-note muted" role="alert">{t('Deployment settings could not be loaded.')}</p>
      : settings && !settings.enabled ? <p className="card-note muted">{t('AWS deployment is disabled on the connected engine.')}</p>
        : !settings ? <p className="card-note muted">{t('Checking AWS deployment settings…')}</p>
          : <>
            <p className="card-note muted">{t('Terraform is checked before planning. Review the saved plan actions before approving AWS changes.')}</p>
            {!deployable && <p className="card-note muted">{t('A completed run with all required Terraform checks passing is needed before deployment.')}</p>}
            {!deployment && <form className="deployment-form" onSubmit={(event) => void plan(event)}>
              <label className="form-field"><span>{t('Expected AWS account ID')}</span>
                <input inputMode="numeric" pattern="[0-9]{12}" minLength={12} maxLength={12} required value={accountId}
                  onChange={(event) => setAccountId(event.target.value)} placeholder="123456789012" autoComplete="off" />
              </label>
              <label className="form-field"><span>{t('Terraform variables (JSON)')}</span>
                <textarea rows={3} value={variablesText} onChange={(event) => setVariablesText(event.target.value)} spellCheck={false} />
              </label>
              <p className="card-note muted">{t('Variable values are sent to the engine for planning and are not shown in the action summary.')}</p>
              {problem && <p className="card-note muted" role="alert">{problem}</p>}
              <div className="actions"><button className="button primary" type="submit"
                disabled={!deployable || busy || accountId.trim().length !== 12}>
                {busy ? t('Starting plan…') : t('Create Terraform plan')}
              </button></div>
            </form>}
            {deployment && <div className="deployment-details" aria-live="polite">
              <p><strong>{t('Target account')}</strong> <code>{deployment.expected_account_id}</code>
                {deployment.region && <> · {t('Region')} <code>{deployment.region}</code></>}</p>
              {deployment.status === 'AWAITING_APPROVAL' && <>
                <p><strong>{t('Plan summary')}</strong></p>
                <ul className="deployment-plan-list">
                  {(deployment.actions ?? []).map((action, index) => <li key={`${action.address}-${index}`}>
                    <code>{action.address}</code><span>{action.actions.map((item) => t(item)).join(', ')}</span>
                  </li>)}
                  {!deployment.actions?.length && <li>{t('No resource changes.')}</li>}
                </ul>
                {deployment.action_counts && <p className="muted small">{t('Changes')}: {deployment.action_counts.create} {t('create')}, {deployment.action_counts.update} {t('update')}, {deployment.action_counts.delete} {t('delete')}, {deployment.action_counts.replace} {t('replace')}</p>}
                {deployment.plan_expires_at && <p className="muted small">{t('Plan expires')}: {new Date(deployment.plan_expires_at).toLocaleString(locale)}</p>}
                <label className="form-field deployment-confirm"><span>{t('Type APPLY to approve these exact saved changes')}</span>
                  <input value={confirmation} onChange={(event) => setConfirmation(event.target.value)} autoComplete="off" />
                </label>
                <div className="actions"><button className="button primary" type="button" disabled={busy || confirmation !== 'APPLY'} onClick={() => void apply()}>
                  {busy ? t('Submitting approval…') : t('Apply saved plan')}
                </button></div>
              </>}
              {deployment.error && <p className="card-note muted" role="alert">{t(deployment.error.message)}</p>}
              {deployment.status === 'APPLIED' && <p className="card-note muted" role="status">{t('Terraform apply completed.')}</p>}
              {deployment.status === 'NO_CHANGES' && <p className="card-note muted" role="status">{t('The plan contains no resource changes.')}</p>}
              {problem && <p className="card-note muted" role="alert">{problem}</p>}
            </div>}
          </>}
  </section>;
}

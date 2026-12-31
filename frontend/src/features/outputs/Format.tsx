import { createContext, useContext } from 'react';
import { useI18n } from '../../lib/i18n';

export const OutputFormat = createContext({ cloud: false, terraformOnly: false, choose: (_value: boolean) => {} });

export function FormatPicker() {
  const { t } = useI18n();
  const { cloud, choose, terraformOnly } = useContext(OutputFormat);
  if (terraformOnly) return <span>{t('This run has no saved CloudFormation template. Only Terraform is available.')}</span>;
  return <label className="output-format">{t('Format')}
    <select value={cloud ? 'CloudFormation' : 'Terraform'} onChange={event => choose(event.target.value === 'CloudFormation')}>
      <option>Terraform</option><option>CloudFormation</option>
    </select>
  </label>;
}

export function Validation({ status }: { status?: string }) {
  const { t } = useI18n();
  return <span role="status">cfn-lint · {t(status === 'passed' ? 'Passed' : status === 'failed' ? 'Failed' : 'not validated')}</span>;
}

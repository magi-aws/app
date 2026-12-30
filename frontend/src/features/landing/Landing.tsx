import { useState } from 'react';
import { BrandMark } from '../../components/BrandMark';
import { LanguagePicker, useI18n } from '../../lib/i18n';
import { ThemePicker } from '../../app/theme';
import { Architecture, designs } from './Architecture';
import './landing.css';

const features = [
  ['Know the price first', 'Compare designs by monthly cost, then pick one.'],
  ['Click the diagram to edit', 'Change the server size or location and the code follows.'],
  ['Code you can use', 'Terraform or CloudFormation, checked before you get it.'],
  ['Bring your Terraform', 'Paste existing code and see it as a diagram.'],
  ['Go back any time', 'Every edit is a version you can compare and restore.'],
  ['Keep your AWS keys', 'You run the code yourself, on your own account, when you are ready.'],
];

export default function Landing({ expired, signIn, signUp, google, enter }: {
  expired: boolean; signIn: () => void; signUp: () => void; google: (() => void) | null; enter?: () => void;
}) {
  const { t } = useI18n();
  const [chosen, setChosen] = useState(designs[0]);
  return <div className="landing">
    <header className="landing-bar"><a className="landing-brand" href="/"><BrandMark />MAGI</a>
      <nav aria-label={t('Account')}><LanguagePicker /><ThemePicker />
        {enter ? <button type="button" className="landing-solid landing-enter" onClick={enter}>{t('Open my chats')}</button> : <>
          {google && <button type="button" className="landing-plain landing-google" onClick={google}>{t('Continue with Google')}</button>}
          <button type="button" className="landing-plain" onClick={signIn}>{t('Sign in')}</button>
          <button type="button" className="landing-solid" onClick={signUp}>{t('Create account')}</button></>}</nav></header>
    <main>
      {expired && <p role="alert" className="landing-alert">{t('Your session expired. Sign in again to continue.')}</p>}
      <section className="landing-hero">
        <h1>{t('Type one sentence. Get AWS infrastructure.')}</h1>
      </section>
      <section className="landing-stage" aria-label={t('Example designs')}>
        <div className="landing-tools">
          <div role="group" aria-label={t('Example designs')}>{designs.map(design => <button key={design.id} type="button"
            aria-pressed={design === chosen} onClick={() => setChosen(design)}>{t(design.title)}</button>)}</div>
        </div>
        <Architecture key={chosen.id} design={chosen} />
      </section>
      <section className="landing-features"><h2>{t('More than a diagram')}</h2>
        <dl>{features.map(([title, text]) => <div key={title}><dt>{t(title)}</dt><dd>{t(text)}</dd></div>)}</dl>
      </section>
    </main>
  </div>;
}

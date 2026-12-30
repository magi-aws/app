import { useRef, useState } from 'react';
import { Icon } from '../../components/Icon';
import { BrandMark } from '../../components/BrandMark';
import { LanguagePicker, useI18n } from '../../lib/i18n';
import { ThemePicker } from '../../app/theme';
import shop from './shop.arch.txt?raw';
import llmops from './llmops.arch.txt?raw';
import shopCode from './shop.tf.txt?raw';
import llmopsCode from './llmops.tf.txt?raw';
import { keepPrompt } from '../../lib/firstPrompt';
import './landing.css';

// Drawn by the MAGI engine from the Terraform beside each one, and checked with terraform validate.
const designs = [
  { id: 'shop', title: 'Online shop in 3 Availability Zones', drawing: shop, code: shopCode, box: '4 4 1964 1020',
    services: 'Load balancer, Amazon ECS, Amazon RDS, Amazon SQS, NAT gateway, Amazon CloudWatch' },
  { id: 'llmops', title: 'LLMOps pipeline', drawing: llmops, code: llmopsCode, box: '-12 -12 1249 454',
    services: 'Amazon SageMaker AI, Amazon Bedrock, AWS Lambda, Amazon ECR, Amazon S3, EventBridge' },
];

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
  const [view, setView] = useState<'diagram' | 'code'>('diagram');
  const [prompt, setPrompt] = useState('');
  const box = useRef<HTMLTextAreaElement>(null);
  function start(next: () => void) {
    keepPrompt(prompt);
    next();
  }
  function submit() {
    if (prompt.trim()) start(signUp); else box.current?.focus();
  }
  return <div className="landing">
    <header className="landing-bar"><a className="landing-brand" href="/"><BrandMark />MAGI</a>
      <nav aria-label={t('Account')}><LanguagePicker /><ThemePicker />
        {enter ? <button type="button" className="landing-solid landing-enter" onClick={() => start(enter)}>{t('Open my chats')}</button> : <>
          <button type="button" className="landing-plain" onClick={() => start(signIn)}>{t('Sign in')}</button>
          <button type="button" className="landing-solid" onClick={() => start(signUp)}>{t('Create account')}</button></>}</nav></header>
    <main>
      {expired && <p role="alert" className="landing-alert">{t('Your session expired. Sign in again to continue.')}</p>}
      <section className="landing-hero">
        <h1>{t('Type one sentence. Get AWS infrastructure.')}</h1>
        <form className="landing-prompt" onSubmit={event => { event.preventDefault(); submit(); }}>
          <textarea ref={box} rows={2} maxLength={2000} value={prompt} aria-label={t('What do you want to build on AWS?')}
            placeholder={t('I have a bakery and want customers to order cakes online…')}
            onChange={event => setPrompt(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }} />
          <div>{google && <button type="button" className="landing-plain" onClick={() => start(google)}>{t('Continue with Google')}</button>}
            <button className="landing-solid">{t('Build it')}<Icon name="arrow" size={16} /></button></div>
        </form>
      </section>
      <section className="landing-stage" aria-label={t('Example designs')}>
        <div className="landing-tools">
          <div role="group" aria-label={t('Example designs')}>{designs.map(design => <button key={design.id} type="button"
            aria-pressed={design === chosen} onClick={() => setChosen(design)}>{t(design.title)}</button>)}</div>
          <div role="group" aria-label={t('View')}>
            <button type="button" aria-pressed={view === 'diagram'} onClick={() => setView('diagram')}>{t('Diagram')}</button>
            <button type="button" aria-pressed={view === 'code'} onClick={() => setView('code')}>Terraform</button>
            <a download={chosen.id + '.tf'} href={'data:text/plain;charset=utf-8,' + encodeURIComponent(chosen.code)}><Icon name="download" size={16} />{t('Download Terraform')}</a></div>
        </div>
        {view === 'diagram'
          ? <div className="landing-canvas" tabIndex={0} role="group" aria-label={t('Diagram')}>
            <svg key={chosen.id} viewBox={chosen.box} role="img" aria-label={t('Architecture diagram: {{services}}', { services: chosen.services })}
              dangerouslySetInnerHTML={{ __html: chosen.drawing }} /></div>
          : <pre tabIndex={0} aria-label={t('Terraform code')}><code>{chosen.code}</code></pre>}
      </section>
      <section className="landing-features"><h2>{t('More than a diagram')}</h2>
        <dl>{features.map(([title, text]) => <div key={title}><dt>{t(title)}</dt><dd>{t(text)}</dd></div>)}</dl>
      </section>
    </main>
  </div>;
}

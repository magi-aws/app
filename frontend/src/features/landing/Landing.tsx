import { useRef, useState } from 'react';
import { Icon } from '../../components/Icon';
import { BrandMark } from '../../components/BrandMark';
import { LanguagePicker, useI18n } from '../../lib/i18n';
import { ThemePicker } from '../../app/theme';
import shop from './shop.svg';
import site from './site.svg';
import files from './files.svg';
import shopCode from './shop.tf.txt?raw';
import siteCode from './site.tf.txt?raw';
import filesCode from './files.tf.txt?raw';
import shopDark from './shop-dark.svg';
import siteDark from './site-dark.svg';
import filesDark from './files-dark.svg';
import { keepPrompt } from '../../lib/firstPrompt';
import './landing.css';

// Real output from 30 December 2026: diagram, estimate and part of the Terraform file.
const samples = [
  { id: 'shop', diagram: shop, dark: shopDark, code: shopCode, price: 'Estimated from 56 USD a month',
    title: 'Online shop', ask: 'My fashion shop: customers choose items and pay on the website',
    services: 'Load balancer, Amazon EC2, Amazon RDS' },
  { id: 'site', diagram: site, dark: siteDark, code: siteCode, price: 'About 2.5 USD a month for 100 GB',
    title: 'Company website', ask: 'A website about my company, just a few pages for visitors to read',
    services: 'Amazon CloudFront, Amazon S3' },
  { id: 'files', diagram: files, dark: filesDark, code: filesCode, price: 'About 2.5 USD a month for 100 GB',
    title: 'Private file storage', ask: 'A private S3 bucket in Singapore that keeps old versions of files',
    services: 'Amazon S3' },
];

const features = [
  ['Know the price first', 'Compare designs by monthly cost, then pick one.'],
  ['Click the diagram to edit', 'Change the server size or location and the code follows.'],
  ['Code you can use', 'Terraform or CloudFormation, checked before you get it.'],
  ['Bring your Terraform', 'Paste existing code and see it as a diagram.'],
  ['Go back any time', 'Every edit is a version you can compare and restore.'],
  ['Keep your AWS keys', 'You run the code yourself, on your own account, when you are ready.'],
];

export default function Landing({ expired, signIn, signUp, google }: {
  expired: boolean; signIn: () => void; signUp: () => void; google: (() => void) | null;
}) {
  const { t } = useI18n();
  const [chosen, setChosen] = useState(samples[0]);
  const [view, setView] = useState<'diagram' | 'code'>('diagram');
  const [prompt, setPrompt] = useState('');
  const box = useRef<HTMLTextAreaElement>(null);
  function start(next: () => void, example = false) {
    // Looking at an example is not a request. Sending it is.
    keepPrompt(example || !samples.some(sample => t(sample.ask) === prompt) ? prompt : '');
    next();
  }
  function submit() {
    if (prompt.trim()) start(signUp, true); else box.current?.focus();
  }
  return <div className="landing">
    <header className="landing-bar"><a className="landing-brand" href="/"><BrandMark />MAGI</a>
      <nav aria-label={t('Account')}><LanguagePicker /><ThemePicker />
        <button type="button" className="landing-plain" onClick={() => start(signIn)}>{t('Sign in')}</button>
        <button type="button" className="landing-solid" onClick={() => start(signUp)}>{t('Create account')}</button></nav></header>
    <main>
      {/* The cloud and spark of the logo, wide enough to carry the page. */}
      <svg className="landing-cloud" viewBox="0 0 1440 146" aria-hidden="true">
        <defs><mask id="landing-gap"><rect width="1440" height="170" fill="#fff" /><circle cx="1142" cy="58" r="50" fill="#000" /></mask>
          <linearGradient id="landing-spark" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#8b5cf6" /><stop offset="1" stopColor="#22b8e0" /></linearGradient></defs>
        <path mask="url(#landing-gap)" d="M0 147V104A190 190 0 0 1 230 100A270 270 0 0 1 600 88A230 230 0 0 1 930 98A150 150 0 0 1 1160 104A200 200 0 0 1 1440 104V147Z" />
        <path className="landing-spark" fill="url(#landing-spark)" d="M1142 18Q1149.5 50.5 1182 58Q1149.5 65.5 1142 98Q1134.5 65.5 1102 58Q1134.5 50.5 1142 18Z" />
      </svg>
      <section className="landing-hero">
        {expired && <p role="alert" className="landing-alert">{t('Your session expired. Sign in again to continue.')}</p>}
        <h1>{t('Type one sentence. Get AWS infrastructure.')}</h1>
        <p>{t('Diagram, price and checked Terraform code. No AWS experience needed.')}</p>
        <form className="landing-prompt" onSubmit={event => { event.preventDefault(); submit(); }}>
          <textarea ref={box} rows={2} maxLength={2000} value={prompt} aria-label={t('What do you want to build on AWS?')}
            placeholder={t('I have a bakery and want customers to order cakes online…')}
            onChange={event => setPrompt(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }} />
          <div>{google && <button type="button" className="landing-plain" onClick={() => start(google, true)}>{t('Continue with Google')}</button>}
            <button className="landing-solid">{t('Build it')}<Icon name="arrow" size={16} /></button></div>
        </form>
        <div className="landing-examples" role="group" aria-label={t('Try an example')}>
          {samples.map(sample => <button key={sample.id} type="button" aria-pressed={sample === chosen}
            onClick={() => { setChosen(sample); setPrompt(t(sample.ask)); }}>{t(sample.title)}</button>)}</div>
      </section>
      <section className="landing-result" aria-label={t('Example designs')} aria-live="polite">
        <div className="landing-views"><p><strong>{t(chosen.title)}</strong> “{t(chosen.ask)}”</p>
          <div role="group" aria-label={t('View')}>
            <button type="button" aria-pressed={view === 'diagram'} onClick={() => setView('diagram')}>{t('Diagram')}</button>
            <button type="button" aria-pressed={view === 'code'} onClick={() => setView('code')}>{t('Terraform code')}</button></div></div>
        {view === 'diagram'
          ? <div className="landing-diagram">{[chosen.diagram, chosen.dark].map(image => <img key={image} src={image}
              alt={t('Architecture diagram: {{services}}', { services: t(chosen.services) })} />)}</div>
          : <pre tabIndex={0} aria-label={t('Terraform code')}><code>{chosen.code}</code></pre>}
        <div className="landing-price"><strong>{t(chosen.price)}</strong>
          <span>{t(chosen.services)}</span></div>
      </section>
      <section className="landing-features"><h2>{t('More than a diagram')}</h2>
        {features.map(([title, text]) => <div key={title}><h3>{t(title)}</h3><p>{t(text)}</p></div>)}
        <button type="button" className="landing-solid" onClick={() => { box.current?.focus(); box.current?.scrollIntoView({ block: 'center', behavior: 'smooth' }); }}>{t('Try your idea')}</button>
      </section>
    </main>
  </div>;
}

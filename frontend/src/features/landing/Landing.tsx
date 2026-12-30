import { useState } from 'react';
import { BrandMark } from '../../components/BrandMark';
import { LanguagePicker, useI18n } from '../../lib/i18n';
import { ThemePicker } from '../../app/theme';
import shop from './shop.svg';
import site from './site.svg';
import files from './files.svg';
import shopCode from './shop.tf.txt?raw';
import siteCode from './site.tf.txt?raw';
import filesCode from './files.tf.txt?raw';
import './landing.css';

// Real MAGI output from 30 December 2026: diagram, estimate and part of the Terraform file.
const samples = [
  { id: 'shop', diagram: shop, code: shopCode, price: 'About 56 USD a month',
    title: 'Online shop', ask: 'My fashion shop: customers choose items and pay on the website',
    services: 'Load balancer, Amazon EC2, Amazon RDS', note: 'Small size, before storage and traffic' },
  { id: 'site', diagram: site, code: siteCode, price: 'About 2.5 USD a month',
    title: 'Company website', ask: 'A website about my company, just a few pages for visitors to read',
    services: 'Amazon CloudFront, Amazon S3', note: 'For 100 GB stored, before traffic' },
  { id: 'files', diagram: files, code: filesCode, price: 'About 2.5 USD a month',
    title: 'Private file storage', ask: 'A private S3 bucket in Singapore that keeps old versions of files',
    services: 'Amazon S3', note: 'For 100 GB stored, before traffic' },
];

export default function Landing({ expired, signIn, signUp, google }: {
  expired: boolean; signIn: () => void; signUp: () => void; google: (() => void) | null;
}) {
  const { t } = useI18n();
  const [chosen, setChosen] = useState(samples[0]);
  const [view, setView] = useState<'diagram' | 'code'>('diagram');
  return <div className="landing">
    <header className="landing-bar"><a className="landing-brand" href="/"><BrandMark />MAGI</a>
      <nav aria-label={t('Account')}><LanguagePicker /><ThemePicker />
        <button type="button" className="landing-plain" onClick={signIn}>{t('Sign in')}</button>
        <button type="button" className="landing-solid" onClick={signUp}>{t('Create account')}</button></nav></header>
    <main>
      <section className="landing-hero">
        {expired && <p role="alert" className="landing-alert">{t('Your session expired. Sign in again to continue.')}</p>}
        <h1>{t('Describe your app. Get its AWS design, price and code.')}</h1>
        <div className="landing-lead">
          <p>{t('No AWS knowledge needed. MAGI asks a question or two, then draws the design and writes Terraform or CloudFormation for you to download.')}</p>
          <div className="landing-actions"><button type="button" className="landing-solid" onClick={signUp}>{t('Start for free')}</button>
            {google && <button type="button" className="landing-plain" onClick={google}>{t('Continue with Google')}</button>}</div>
        </div>
      </section>
      <section className="landing-stage" aria-label={t('Examples made by MAGI')}>
        <div className="landing-asks">
          <h2>{t('Try an example')}</h2>
          {samples.map(sample => <button key={sample.id} type="button" aria-pressed={sample === chosen} onClick={() => setChosen(sample)}>
            <strong>{t(sample.title)}</strong><span>“{t(sample.ask)}”</span></button>)}
        </div>
        <div className="landing-result" aria-live="polite">
          <div className="landing-views" role="group" aria-label={t('View')}>
            <button type="button" aria-pressed={view === 'diagram'} onClick={() => setView('diagram')}>{t('Diagram')}</button>
            <button type="button" aria-pressed={view === 'code'} onClick={() => setView('code')}>{t('Terraform code')}</button></div>
          {view === 'diagram'
            ? <img src={chosen.diagram} alt={t('Architecture diagram: {{services}}', { services: t(chosen.services) })} />
            : <pre tabIndex={0} aria-label={t('Terraform code')}><code>{chosen.code}</code></pre>}
          <div className="landing-price"><strong>{t(chosen.price)}</strong>
            <span>{t(chosen.services)}<br />{t(chosen.note)}. {t('Estimate from AWS public prices, 30 December 2026.')}</span></div>
        </div>
      </section>
      <section className="landing-steps"><h2>{t('How it works')}</h2>
        <div><h3>{t('Say what you need')}</h3><p>{t('A shop, a booking page, a place for files. Use your own words.')}</p></div>
        <div><h3>{t('Choose a design')}</h3><p>{t('Compare the monthly price and what happens when a server fails. Click any part of the diagram to change it.')}</p></div>
        <div><h3>{t('Take the code')}</h3><p>{t('Each file is checked with Terraform first. You run it in your own AWS account when you are ready.')}</p></div>
      </section>
      <section className="landing-close"><div><h2>{t('Nothing is created on AWS by itself')}</h2>
        <p>{t('MAGI never asks for AWS access keys. It is a trial, so review the code before you use it for real customers.')}</p></div>
        <button type="button" className="landing-solid" onClick={signUp}>{t('Create account')}</button></section>
    </main>
  </div>;
}

import { useI18n } from '../lib/i18n';
import { forwardRef } from 'react';
import { Icon, type IconName } from './Icon';

const steps: { icon: IconName; title: string; text: string }[] = [
  { icon: 'chat', title: 'Start with your idea', text: 'Describe your app, ask an AWS question, or paste Terraform you want to understand.' },
  { icon: 'compass', title: 'Work through the choices', text: 'Answer a few questions. You can ask what an option means before choosing it.' },
  { icon: 'layers', title: 'Explore your workspace', text: 'Inspect the diagram, review Terraform and checks, or explore the monthly cost scenario.' },
];

export const QuickGuide = forwardRef<HTMLDialogElement>(function QuickGuide(_, ref) {
  const { t, locale } = useI18n();
  return <dialog ref={ref} className="quick-guide" aria-labelledby="guide-title"
    onClick={(event) => { if (event.target === event.currentTarget) event.currentTarget.close(); }}>
    <div className="guide-content">
      <header><span className="eyebrow">{t("A LITTLE GUIDANCE")}</span>
        <form method="dialog"><button className="icon-button" aria-label={t("Close quick guide")}><Icon name="close" /></button></form>
      </header>
      <h2 id="guide-title">{t("How the workspace works")}</h2>
      <p>{t("Describe requirements, answer clarifying questions, and review the generated files.")}</p>
      <ol>{steps.map((step) => <li key={t(step.title)}><span className="guide-icon"><Icon name={step.icon} /></span>
        <div><h3>{t(step.title)}</h3><p>{t(step.text)}</p></div></li>)}</ol>
      <footer><span><kbd>/</kbd>{t(" Quick search")}</span><span><kbd>{t("t")}</kbd> <kbd>{t("s")}</kbd>{t(" Toggle sidebar")}</span>
        <span><kbd>←</kbd> <kbd>→</kbd>{t(" Switch focused views")}</span><span><kbd>{t("Esc")}</kbd>{t(" Close menus")}</span>
        <span><kbd>{t("Enter")}</kbd>{t(" to send")}</span><span><kbd>{t("Shift")}</kbd> + <kbd>{t("Enter")}</kbd>{t(" for a new line")}</span></footer>
    </div>
  </dialog>;
});

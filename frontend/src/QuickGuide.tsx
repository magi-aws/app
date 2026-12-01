import { forwardRef } from 'react';
import { Icon, type IconName } from './Icon';

const steps: { icon: IconName; title: string; text: string }[] = [
  { icon: 'chat', title: 'Start with your idea', text: 'Describe your app, ask an AWS question, or paste Terraform you want to understand.' },
  { icon: 'compass', title: 'Work through the choices', text: 'Answer a few questions. You can ask what an option means before choosing it.' },
  { icon: 'layers', title: 'Explore your workspace', text: 'Inspect the diagram, review Terraform and checks, or explore the monthly cost scenario.' },
];

export const QuickGuide = forwardRef<HTMLDialogElement>(function QuickGuide(_, ref) {
  return <dialog ref={ref} className="quick-guide" aria-labelledby="guide-title"
    onClick={(event) => { if (event.target === event.currentTarget) event.currentTarget.close(); }}>
    <div className="guide-content">
      <header><span className="eyebrow">A LITTLE GUIDANCE</span>
        <form method="dialog"><button className="icon-button" aria-label="Close quick guide"><Icon name="close" /></button></form>
      </header>
      <h2 id="guide-title">A good place to start.</h2>
      <p>You bring the idea. We’ll work through the infrastructure together.</p>
      <ol>{steps.map((step) => <li key={step.title}><span className="guide-icon"><Icon name={step.icon} /></span>
        <div><h3>{step.title}</h3><p>{step.text}</p></div></li>)}</ol>
      <footer><span><kbd>Enter</kbd> to send</span><span><kbd>Shift</kbd> + <kbd>Enter</kbd> for a new line</span></footer>
    </div>
  </dialog>;
});

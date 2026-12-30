import { useEffect, useMemo, useRef, useState, type SyntheticEvent } from 'react';
import { Icon } from '../../components/Icon';
import { useI18n } from '../../lib/i18n';
import { Source } from '../outputs/Source';
import shop from './shop.arch.txt?raw';
import llmops from './llmops.arch.txt?raw';
import shopParts from './shop.parts.json';
import llmopsParts from './llmops.parts.json';

type Code = { terraform: string; cloudformation?: string };
type Design = { id: string; title: string; drawing: string; parts: Record<string, Code>; box: string; services: string; tour: string[] };

// Drawn by the MAGI engine. The code under each service is cut from the same design, after terraform validate and cfn-lint.
export const designs: Design[] = [
  { id: 'shop', title: 'Online shop in 3 Availability Zones', drawing: shop, parts: shopParts, box: '4 4 1964 1020',
    services: 'Load balancer, Amazon ECS, Amazon RDS, Amazon SQS, NAT gateway, Amazon CloudWatch', tour: ['Shop Front', 'Store', 'Amazon RDS', 'New Orders'] },
  { id: 'llmops', title: 'LLMOps pipeline', drawing: llmops, parts: llmopsParts, box: '-12 -12 1249 454',
    services: 'Amazon SageMaker AI, Amazon Bedrock, AWS Lambda, Amazon ECR, Amazon S3, EventBridge', tour: ['Amazon S3', 'Model Registry', 'AWS Lambda'] },
];

const CARD = 440;
type Open = { name: string; left: number; top: number; height: number; side: 'left' | 'right' };

export function Architecture({ design }: { design: Design }) {
  const { t } = useI18n();
  const stage = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const timers = useRef<number[]>([]);
  const [open, setOpen] = useState<Open | null>(null);
  const [format, setFormat] = useState<keyof Code>('terraform');
  const markup = useMemo(() => ({ __html: design.drawing }), [design]);

  function stop() { timers.current.forEach(clearTimeout); timers.current = []; }
  function close() { stop(); setOpen(null); }

  /** Put the card beside the service, on the side with more room. */
  function show(part: Element) {
    const area = stage.current!.getBoundingClientRect();
    const icon = part.getBoundingClientRect();
    const right = area.right - icon.right > icon.left - area.left;
    const height = Math.min(420, area.height - 24);
    const width = Math.min(CARD, area.width - 24);
    const left = right ? icon.right - area.left + 16 : icon.left - area.left - width - 16;
    setOpen({ name: part.getAttribute('data-part')!, side: right ? 'left' : 'right', height,
      left: Math.max(12, Math.min(left, area.width - width - 12)),
      top: Math.max(12, Math.min(icon.top - area.top - 40, area.height - height - 12)) });
  }

  // Once the drawing is done, open a few services to show that each one is code. Any pointer or key stops it.
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce), (max-width: 900px)').matches) return;
    design.tour.forEach((name, index) => timers.current.push(window.setTimeout(() => {
      const part = svg.current?.querySelector(`[data-part="${name}"]`);
      if (part) show(part);
    }, 3200 + index * 3400)));
    timers.current.push(window.setTimeout(() => setOpen(null), 3200 + design.tour.length * 3400));
    return stop;
  }, [design]);

  useEffect(() => {
    svg.current?.toggleAttribute('data-open', !!open);
    svg.current?.querySelectorAll('.part').forEach(part => {
      const active = part.getAttribute('data-part') === open?.name;
      part.toggleAttribute('data-active', active);
      part.setAttribute('aria-expanded', String(active));
    });
  }, [open]);

  function choose(event: SyntheticEvent) {
    stop();
    const part = (event.target as Element).closest('.part');
    if (!part || part.getAttribute('data-part') === open?.name) setOpen(null); else show(part);
  }

  const code = open && design.parts[open.name];
  const shown = code?.[format] ? format : 'terraform';
  return <div className="landing-arch" ref={stage} onPointerDown={stop}
    onKeyDown={event => {
      if (event.key === 'Escape' && open) {
        const name = open.name;
        close();
        svg.current?.querySelector<SVGElement>(`[data-part="${name}"]`)?.focus();
      } else stop();
    }}>
    <div className="landing-canvas" onScroll={() => open && close()}>
      <svg ref={svg} viewBox={design.box} role="group" aria-label={t('Architecture diagram: {{services}}', { services: design.services })}
        onClick={choose} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); choose(event); } }}
        dangerouslySetInnerHTML={markup} /></div>
    {open && code && <section key={open.name} className="landing-code" data-side={open.side} aria-label={t('Code of {{service}}', { service: open.name })}
      style={{ left: open.left, top: open.top, maxHeight: open.height }}>
      <header><strong>{open.name}</strong>
        <button type="button" aria-label={t('Close')} onClick={close}><Icon name="close" size={16} /></button></header>
      <div role="group" aria-label={t('Code format')}>
        <button type="button" aria-pressed={shown === 'terraform'} onClick={() => setFormat('terraform')}>Terraform</button>
        {code.cloudformation && <button type="button" aria-pressed={shown === 'cloudformation'} onClick={() => setFormat('cloudformation')}>CloudFormation</button>}
      </div>
      <Source key={shown} text={code[shown]!} label={shown === 'terraform' ? t('Terraform code') : t('CloudFormation code')} yaml={shown === 'cloudformation'} />
    </section>}
  </div>;
}

import { useEffect, useRef, useState } from 'react';
import { Icon, type IconName } from '../../components/Icon';
import { progressText } from '../assistant/Conversation';
import { useI18n } from '../../lib/i18n';
import type { Activity, Status } from '../../lib/api';

const agents: { name: Activity['agent']; icon: IconName; stages: Status[] }[] = [
  { name: 'Planner', icon: 'compass', stages: ['RECEIVED', 'REQUIREMENTS', 'DESIGN'] },
  { name: 'Writer', icon: 'code', stages: ['GENERATING', 'REPAIRING'] },
  { name: 'Reviewer', icon: 'shield', stages: ['WAITING_TERRAFORM', 'VALIDATING'] },
  { name: 'Draw', icon: 'layers', stages: ['FINALIZING'] },
];

const kinds: Record<Activity['kind'], { label: string; icon: IconName }> = {
  reason: { label: 'Reasoning', icon: 'sparkles' }, model: { label: 'Reasoning', icon: 'sparkles' },
  tool: { label: 'Tool call', icon: 'terminal' }, code: { label: 'Writing code', icon: 'code' },
  check: { label: 'Checking', icon: 'shield' }, draw: { label: 'Drawing', icon: 'layers' },
};

/** One finished or running step in plain words. Every number comes from the run. */
function sentence(row: Activity, vi: boolean) {
  const d = row.data ?? {};
  const servers = d.low === d.high ? `${d.low}` : `${d.low}–${d.high}`;
  const size = d.size ? ` ${d.size}` : '';
  const say: Record<string, [string, string]> = {
    network: Number(d.zones) > 1 ? [`VPC riêng, chia ở ${d.zones} Availability Zone`, `Private VPC across ${d.zones} Availability Zones`]
      : ['VPC riêng cho hệ thống này', 'A private VPC for this system'],
    entry: ['Khách đi qua Load Balancer, server không lộ ra Internet', 'Visitors go through the load balancer, servers stay private'],
    servers: [`${servers} server EC2${size}`, `${servers} EC2${size} ${d.high === 1 ? 'server' : 'servers'}`],
    database: d.open ? ['RDS mở ra Internet theo yêu cầu', 'RDS open to the Internet as requested']
      : d.standby ? ['RDS trong mạng riêng, có bản dự phòng', 'RDS in the private network with a standby']
        : ['RDS trong mạng riêng', 'RDS in the private network'],
    bucket: ['S3 chỉ cho đúng người được mở', 'S3 opened only to the right people'],
    queue: ['SQS giữ việc nền để xử lý dần', 'SQS holds background jobs until they are processed'],
    cdn: ['CloudFront đưa trang tới gần người xem', 'CloudFront serves pages close to visitors'],
    containers: ['Chạy container bằng ECS', 'Run the containers on ECS'],
    function: ['Lambda xử lý, không cần server bật cả ngày', 'Lambda does the work with no always-on server'],
    training: ['SageMaker huấn luyện model', 'SageMaker trains the model'],
    think: ['Model đang suy luận', 'The model is thinking'],
    'main.tf': [`main.tf · ${d.resources} resource, ${d.lines} dòng`, `main.tf · ${d.resources} resources, ${d.lines} lines`],
    design: [`So ${d.resources} resource với thiết kế`, `Compare ${d.resources} resources with the design`],
    'architecture.drawio': d.nodes ? [`architecture.drawio · ${d.nodes} thành phần, ${d.links} liên kết`, `architecture.drawio · ${d.nodes} parts, ${d.links} links`]
      : ['architecture.drawio', 'architecture.drawio'],
    'AWS pricing': ['Lấy bảng giá AWS', 'Read AWS prices'],
    'AWS documentation': ['Đọc tài liệu AWS', 'Read AWS documentation'],
  };
  return say[row.name]?.[vi ? 0 : 1] ?? row.name;
}

function Typing({ source, live }: { source: string; live: boolean }) {
  const [shown, setShown] = useState(0);
  const box = useRef<HTMLPreElement>(null);
  const lines = source.split('\n');
  const still = !live || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  useEffect(() => { setShown(0); }, [source]);
  useEffect(() => {
    if (still || shown >= lines.length) return;
    const timer = window.setTimeout(() => setShown(shown + 2), 45);
    return () => window.clearTimeout(timer);
  }, [shown, still, lines.length]);
  useEffect(() => { if (!still && box.current) box.current.scrollTop = box.current.scrollHeight; }, [shown, still]);
  return <pre className="agent-code" ref={box} aria-hidden="true"><code>{(still ? lines : lines.slice(0, shown)).map((line, index) =>
    <span key={index} data-block={/^(resource|data|variable|provider|terraform|locals)\b/.test(line) || undefined}>{line}{'\n'}</span>)}
    {!still && shown < lines.length && <i className="agent-caret" />}</code></pre>;
}

/** The agents, what each one reasoned, called, wrote and checked. The run reports every step itself. */
export function AgentProgress({ stage, activity = [], source, live = true }: {
  stage: Status; activity?: Activity[]; source?: string; live?: boolean;
}) {
  const { t, language } = useI18n();
  const vi = language === 'vi';
  const feed = useRef<HTMLOListElement>(null);
  const failed = stage === 'FAILED';
  const last = activity.at(-1)?.agent;
  const active = Math.max(agents.findIndex(agent => agent.stages.includes(stage)), agents.findIndex(agent => agent.name === last && live), 0);
  useEffect(() => {
    if (live && feed.current) feed.current.scrollTo({ top: feed.current.scrollHeight, behavior: 'smooth' });
  }, [activity.length, live]);
  return <div className="agents" data-live={live || undefined}>
    <ol className="agent-flow" aria-label={t(live ? 'Agents at work' : 'Agents')}>{agents.map((agent, index) => {
      const worked = activity.some(row => row.agent === agent.name);
      const state = live ? index < active ? 'done' : index === active ? 'active' : 'waiting' : worked ? failed && agent.name === last ? 'failed' : 'done' : 'waiting';
      return <li key={agent.name} data-state={state} aria-current={state === 'active' ? 'step' : undefined}>
        <span className="agent-mark"><Icon name={state === 'done' ? 'check' : agent.icon} size={22} /></span>
        <strong>{agent.name}</strong></li>;
    })}</ol>
    {live && <p className="agent-now" role="status">{t(progressText[stage] ?? 'Processing…')}</p>}
    <div className="agent-work" data-code={!!source || undefined}>
      {activity.length > 0 && <ol className="agent-feed" ref={feed}>{activity.map((row, index) =>
        <li key={row.id} data-kind={row.kind} data-status={row.status} style={live ? { animationDelay: `${Math.min(index, 8) * 70}ms` } : undefined}>
          <span className="agent-step"><Icon name={kinds[row.kind].icon} size={15} /></span>
          <div><small>{row.agent} · {t(kinds[row.kind].label)}</small>
            {row.kind === 'tool' ? <code>{sentence(row, vi)}</code> : <p>{sentence(row, vi)}</p>}</div>
          <span className="agent-result">{row.status === 'running' ? <span className="thinking-dots" aria-label={t('Running')}><i /><i /><i /></span>
            : row.status === 'failed' ? <b>{t('Failed')}</b> : row.status === 'skipped' ? <small>{t('Skipped')}</small>
              : <>{(row.ms ?? 0) >= 100 && <small>{(row.ms! / 1000).toFixed(1)}s</small>}<Icon name="check" size={15} /></>}</span>
        </li>)}</ol>}
      {source && <Typing source={source} live={live} />}
    </div>
  </div>;
}

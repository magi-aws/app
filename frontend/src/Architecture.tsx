import { useEffect, useRef, useState } from 'react';
import type { ContextRef, DiagramGraph } from './api';
import { ResourceInspector } from './ResourceInspector';
import ec2Icon from './assets/aws-ec2.png';
import s3Icon from './assets/aws-s3.png';
import cloudIcon from './assets/aws-cloud.png';
import regionIcon from './assets/aws-region.png';
import subnetIcon from './assets/aws-subnet.png';
import vpcGroupIcon from './assets/aws-vpc-group.png';
import { Icon } from './Icon';

export function ArchitectureCanvas({ runId, xml, download, graph, onAttach, onAsk }: {
  runId: string; xml: string; download: string; graph?: DiagramGraph; onAttach: (ref: ContextRef) => void;
  onAsk: (ref: ContextRef, question: string) => void;
}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [size, setSize] = useState<{ width: number; height: number }>();
  const [viewportWidth, setViewportWidth] = useState(0);
  const [error, setError] = useState(false);
  const [selection, setSelection] = useState('');
  const selected = graph?.nodes.find((node) => node.id === selection);
  const hasConnectors = graph?.edges?.some((edge) => edge.kind !== 'contains');
  useEffect(() => {
    frame.current?.contentWindow?.postMessage({ type: 'magi.drawio.select', id: selection }, location.origin);
  }, [selection]);

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow || !event.data) return;
      if (event.data.type === 'magi.drawio.rendered' && event.data.width > 0 && event.data.height > 0) {
        setSize({ width: event.data.width, height: event.data.height });
      }
      if (event.data.type === 'magi.drawio.error') setError(true);
      if (event.data.type === 'magi.drawio.cell' && typeof event.data.id === 'string') {
        setSelection(event.data.id === 'vpc-icon' ? 'aws_vpc.app' : event.data.id.replace(/:cidr$/, ''));
      }
    }
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, []);

  useEffect(() => {
    if (!frame.current) return;
    const observer = new ResizeObserver(([entry]) => setViewportWidth(entry.contentRect.width));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);

  function send(data: object) {
    frame.current?.contentWindow?.postMessage(data, location.origin);
  }

  const height = size && viewportWidth
    ? Math.max(184, Math.ceil(size.height * Math.min(1, (viewportWidth - 36) / size.width) + 48))
    : undefined;

  return (
    <>
      <div className="canvas-tools" aria-label="Architecture controls">
        {graph?.nodes.length ? <select aria-label="Select resource" value={selected?.id ?? ''} onChange={(event) => setSelection(event.target.value)}>
          <option value="">Select resource</option>
          {graph.nodes.map((node) => <option key={node.id} value={node.id}>{node.id}</option>)}
        </select> : null}
        <div className="zoom-controls">
          <button type="button" aria-label="Zoom out" disabled={!size} onClick={() => send({ type: 'magi.drawio.zoom', action: 'out' })}>−</button>
          <button type="button" aria-label="Zoom in" disabled={!size} onClick={() => send({ type: 'magi.drawio.zoom', action: 'in' })}>+</button>
          <button type="button" disabled={!size} onClick={() => send({ type: 'magi.drawio.zoom', action: 'fit' })}>Fit</button>
        </div>
        <a href={download} download className="button secondary diagram-download">Download .drawio</a>
      </div>
      {error && <p className="card-note muted" role="alert">The preview could not load. You can download the original Draw.io file.</p>}
      <iframe ref={frame} className="drawio-frame" title="AWS architecture canvas" src="/assets/drawio/viewer.html" style={{ height }}
        onLoad={() => send({ type: 'magi.drawio.open', xml })} />
      <p className="diagram-legend"><Icon name="chat" size={14} />Click a resource, then <strong>Ask MAGI</strong> to explore it.{hasConnectors && ' Dashed arrows show Terraform references.'}</p>
      {selected && <ResourceInspector key={`${runId}:${selected.id}`} runId={runId} node={selected}
        onSelect={setSelection} onAttach={onAttach} onAsk={onAsk} onClose={() => setSelection('')} />}
      <details className="xml-source"><summary>Draw.io XML</summary><pre className="code" tabIndex={0}><code>{xml}</code></pre></details>
    </>
  );
}

export function ArchitecturePlaceholder({ failed }: { failed: boolean }) {
  return <div className="blueprint empty-result">
    <div className="example-drawing" aria-hidden="true">
      <div className="example-cloud-label"><img src={cloudIcon} alt="" /><strong>AWS Cloud</strong><span>EXAMPLE</span></div>
      <div className="example-region"><span><img src={regionIcon} alt="" />Region</span><div className="example-resources">
        <div className="example-vpc">
          <span><img src={vpcGroupIcon} alt="" />VPC</span>
          <div className="example-subnet"><span><img src={subnetIcon} alt="" />Private subnet</span>
            <div className="example-compute"><img src={ec2Icon} alt="" /><div><strong>EC2</strong><small>Compute</small></div></div></div>
        </div>
        <span className="example-connector" />
        <div className="example-s3"><img src={s3Icon} alt="" /><strong>S3</strong><small>Object storage</small></div>
      </div></div>
    </div>
    <div className="empty-caption"><span><Icon name="layers" size={17} /></span>
      <strong>{failed ? 'No architecture generated' : 'Your architecture, at a glance.'}</strong>
      <p>{failed ? 'See the reason in the conversation.' : 'Start a conversation to turn your idea into a diagram.'}</p>
    </div>
  </div>;
}

import { useEffect, useRef, useState } from 'react';
import { BrandMark } from '../../components/BrandMark';
import { Icon } from '../../components/Icon';
import type { ConversationSnapshot, Survey } from '../../lib/api';
import { useI18n } from '../../lib/i18n';

const questions = {
  start: ['Bạn đang muốn đưa thứ gì lên mạng?', 'What would you like to put online?',
    ['Trang giới thiệu (quán, công ty, cá nhân)', 'App hoặc cửa hàng online', 'Chỗ cất file', 'Máy chủ để tự cài phần mềm', 'Mới có ý tưởng thôi'],
    ['An information site for a cafe, business or myself', 'An app or online store', 'A place to store files', 'A server for installing my own software', 'Just an idea so far']],
  idea: ['Kể mình nghe ý tưởng trong một câu nhé?', 'Can you describe your idea in one sentence?', [], []],
  visitors: ['Một người khách ghé vào, họ sẽ làm gì?', 'What will visitors do when they arrive?',
    ['Xem thông tin rồi đi', 'Để lại lời nhắn, số điện thoại', 'Có tài khoản riêng', 'Đặt hàng, đặt lịch', 'Gửi ảnh hoặc file lên'],
    ['Read the information and leave', 'Leave a message or phone number', 'Have their own account', 'Place orders or make bookings', 'Upload photos or files']],
  access: ['Ai được mở những file này?', 'Who should be able to open these files?',
    ['Chỉ mình tôi', 'Đồng nghiệp', 'Ai có link cũng mở được'], ['Just me', 'Colleagues', 'Anyone with the link']],
  recovery: ['Lỡ xoá nhầm thì sao?', 'What if something gets deleted by mistake?',
    ['Không sao, làm lại được', 'Hơi phiền', 'Không được phép mất'], ['No problem, I can recreate it', 'A bit inconvenient', 'I can’t lose it']],
  region: ['Khách của bạn chủ yếu ở đâu?', 'Where are most of your visitors?',
    ['Việt Nam, Đông Nam Á', 'Nhật Bản', 'Châu Âu', 'Nơi khác'], ['Vietnam or Southeast Asia', 'Japan', 'Europe', 'Somewhere else']],
  traffic: ['Lúc đông nhất, khoảng bao nhiêu người vào cùng lúc?', 'At the busiest time, how many people might visit at once?',
    ['Vài người', 'Vài chục', 'Vài trăm trở lên', 'Chưa đoán được'], ['A few people', 'A few dozen', 'A few hundred or more', 'Not sure yet']],
} as const;
const icons = ['monitor', 'layers', 'bucket', 'server', 'sparkles'] as const;

export function StartSurvey({ survey, send, skip, initial }: {
  survey?: Survey; send: (text: string) => void; skip: () => void; initial?: boolean;
}) {
  const { language } = useI18n();
  const vi = language === 'vi';
  const [back, setBack] = useState<number>();
  const [moreRegions, setMoreRegions] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const history = survey?.history ?? [];
  const index = back ?? history.length;
  const name = (history[index] ?? survey?.next ?? 'start') as keyof typeof questions;
  const question = questions[name];
  const multi = name === 'visitors';
  const title = name === 'region' && survey?.goal === 'files'
    ? (vi ? 'Người dùng file chủ yếu ở đâu?' : 'Where are most people who use the files?') : question[vi ? 0 : 1];
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (!initial || back !== undefined) heading.current?.focus();
    setSelected([]);
    setMoreRegions(false);
  }, [name]);
  useEffect(() => { if (moreRegions) heading.current?.focus(); }, [moreRegions]);
  function answer(label: string) {
    if (name === 'region' && label === question[vi ? 2 : 3][3]) {
      setMoreRegions(true);
      return;
    }
    if (!multi) return send(label);
    setSelected(old => old.includes(label) ? old.filter(item => item !== label) : [...old, label]);
  }
  return <section className={initial ? 'chat-empty survey' : 'survey'} aria-labelledby="survey-title">
    {name === 'start' && <>
      <div className="welcome-mark"><BrandMark size={46} /></div>
      <p>{vi ? 'Trả lời vài câu, mình chọn hạ tầng giúp bạn. Muốn gõ thẳng cũng được.' :
        'Answer a few questions and I’ll help you choose the infrastructure. Or just type what you need.'}</p>
    </>}
    {survey?.access === 'shared' && <p>{vi ? 'MAGI chưa hỗ trợ chia sẻ hoặc mở công khai. File vẫn riêng tư.' :
      'Sharing and public links aren’t supported yet. Your files will stay private.'}</p>}
    <h2 tabIndex={-1} ref={heading} id="survey-title">{title}</h2>
    {multi && <p>{vi ? 'Chọn tất cả mục phù hợp.' : 'Choose all that apply.'}</p>}
    <div className="survey-options">
      {(moreRegions && name === 'region' ? ['N. Virginia', 'Oregon', 'Ireland'] : question[vi ? 2 : 3]).map((label, i) => <button type="button" key={label}
        className="starter-prompt" aria-pressed={multi ? selected.includes(label) : undefined} onClick={() => answer(label)}>
        {name === 'start' && <Icon name={icons[i]} size={17} />}
        {label}
        {multi && selected.includes(label) && <Icon name="check" size={16} />}
      </button>)}
    </div>
    <div className="survey-actions">
      <button className="delegate" disabled={!index} onClick={() => moreRegions ? setMoreRegions(false) : setBack(index - 1)}>{vi ? 'Quay lại' : 'Back'}</button>
      <button className="delegate" onClick={skip}>{vi ? 'Bỏ qua, để mình gõ' : "Skip, I'll type"}</button>
      {multi && <button className="button primary" disabled={!selected.length} onClick={() => send(selected.join(' · '))}>
        {vi ? 'Tiếp tục' : 'Continue'}</button>}
    </div>
  </section>;
}

export function DesignCard({ card, survey, send, cloud, choose }: {
  card: NonNullable<ConversationSnapshot['card']>; survey?: Survey; send: (text: string) => void;
  cloud: boolean; choose: (value: boolean) => void;
}) {
  const { language } = useI18n();
  const vi = language === 'vi';
  const [editing, setEditing] = useState(false);
  if (editing && survey) return <StartSurvey survey={{ ...survey, next: survey.history.at(-1), history: survey.history.slice(0, -1) }}
    send={send} skip={() => { setEditing(false); document.getElementById('message')?.focus(); }} />;
  return <section className="design-card" aria-labelledby="design-title">
    <h2 id="design-title">{card.services.join(' + ')}</h2>
    <p>{card.reason}</p>
    <dl>
      <dt>{vi ? 'Khu vực' : 'Region'}</dt><dd>{card.region}</dd>
      <dt>{vi ? 'Cấu hình' : 'Settings'}</dt><dd>{card.settings.join(' · ')}</dd>
      <dt>{vi ? 'Định dạng' : 'Format'}</dt><dd>{card.cloudformation ?
        <select aria-label={vi ? 'Định dạng mã' : 'Code format'} value={cloud ? 'CloudFormation' : 'Terraform'}
          onChange={event => choose(event.target.value === 'CloudFormation')}>
          <option>Terraform</option><option>CloudFormation</option>
        </select> : 'Terraform'}</dd>
    </dl>
    {card.notice && <p>{card.notice}</p>}
    <div className="survey-actions">
      <button className="button primary" onClick={() => send(vi ? 'Tạo code' : 'Create the code')}>
        <Icon name="code" size={16} />{vi ? 'Tạo code' : 'Create the code'}</button>
      <button className="button secondary" onClick={() => {
        setEditing(true);
        if (!survey) document.getElementById('message')?.focus();
      }}>{vi ? 'Sửa' : 'Edit'}</button>
    </div>
    {editing && <p role="status">{vi ? 'Gõ điều bạn muốn sửa bên dưới.' : 'Type what you’d like to change below.'}</p>}
  </section>;
}

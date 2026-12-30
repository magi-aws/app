import { useEffect, useRef, useState } from 'react';
import { Icon } from '../../components/Icon';
import { getUserMemory, type ConversationSnapshot, type Question, type Survey } from '../../lib/api';
import { useAuth } from '../auth/AuthProvider';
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
    ['Việt Nam, Đông Nam Á', 'Nhật Bản', 'Châu Âu'], ['Vietnam or Southeast Asia', 'Japan', 'Europe']],
  traffic: ['Lúc đông nhất, khoảng bao nhiêu người vào cùng lúc?', 'At the busiest time, how many people might visit at once?',
    ['Vài người', 'Vài chục', 'Vài trăm trở lên', 'Chưa đoán được'], ['A few people', 'A few dozen', 'A few hundred or more', 'Not sure yet']],
} as const;
export function surveySummary(text: string) {
  const [goal, ...answers] = text.split(' · ');
  if (answers.length && [...questions.start[2], ...questions.start[3]].some(label => label === goal)) {
    return goal + ' · ' + answers[0].replace(/ \(MAGI (chọn|default)\)$/, '');
  }
  return text;
}

const icons = ['monitor', 'layers', 'bucket', 'server', 'sparkles'] as const;

type Field = keyof typeof questions | `website_${string}`;
type Answers = Partial<Record<Field, string[]>>;
const paths: Field[][] = [['visitors', 'region'], ['visitors', 'region'], ['access', 'recovery', 'region'],
  ['recovery', 'region', 'traffic'], ['idea']];
const regionCodes = ['ap-southeast-1', 'ap-northeast-1', 'eu-central-1'];
const why = {
  access: ['Để kiểm tra yêu cầu chia sẻ file.', 'Access determines whether the files can stay private.'],
  recovery: ['Để chọn có giữ phiên bản cũ của file hay không.', 'This determines whether to keep previous file versions.'],
  region: ['Để chọn khu vực AWS gần người dùng.', 'This helps choose an AWS region near the users.'],
  traffic: ['Để chọn cỡ máy ban đầu.', 'This determines the starting server size.'],
  visitors: ['Để biết có cần xử lý dữ liệu trên máy chủ.', 'This tells us whether the site needs server-side processing.'],
};
const reasons = {
  access: ['Giữ file riêng tư', 'Keep files private'],
  recovery: ['Có thể lấy lại bản cũ', 'Keep previous versions'],
  region: ['Gần Việt Nam', 'Close to Vietnam'],
  traffic: ['Bắt đầu nhỏ', 'Start small'],
  visitors: ['Không cần máy chủ', 'No server needed'],
};

export function StartSurvey({ survey, send, skip, initial, catalog, storageKey = 'new' }: {
  catalog?: Question[]; survey?: Survey; send: (text: string) => void; skip?: () => void; initial?: boolean; storageKey?: string;
}) {
  const { language } = useI18n();
  const vi = language === 'vi';
  const { user } = useAuth();
  const key = 'magi.survey.' + storageKey;
  const heading = useRef<HTMLHeadingElement>(null);
  const other = vi ? 'Khác' : 'Other';
  const unsure = vi ? 'Chưa biết, chọn giúp mình' : 'Not sure, choose for me';
  const question = (field: Field) => catalog?.find(item => item.id === field);
  const labels = (field: Field): readonly string[] => question(field)?.options?.map(option => option.label)
    ?? questions[field as keyof typeof questions][vi ? 2 : 3];
  const regionAnswer = (code: string) => {
    const i = regionCodes.indexOf(code);
    return i < 0 ? [other, code] : [labels('region')[i]];
  };
  const [answers, setAnswers] = useState<Answers>(() => {
    try {
      const stored = sessionStorage.getItem(key);
      if (stored) return JSON.parse(stored);
    } catch { /* Storage can be disabled. */ }
    if (!survey || survey.next) return {};
    const values: Answers = {};
    if (survey.access) values.access = [labels('access')[survey.link ? 2 : survey.access === 'shared' ? 1 : 0]];
    if (survey.recovery) values.recovery = [labels('recovery')[['optional', 'prefer', 'required'].indexOf(survey.recovery)]];
    if (survey.region) values.region = regionAnswer(survey.region);
    if (survey.traffic) values.traffic = [labels('traffic')[['t3.micro', 't3.small', 't3.medium', 'unknown'].indexOf(survey.traffic)]];
    return values;
  });
  const goal = answers.start?.[0];
  const index = Math.max(...[questions.start[2], questions.start[3]].map(options =>
    options.findIndex(label => label === goal)));
  const fields = (catalog?.map(item => item.id) ?? survey?.missing?.slice()
    ?? (survey?.next ? [survey.next] : paths[index]?.slice() ?? ['start'])) as Field[];
  if (fields.includes('visitors') && !fields.includes('recovery') && !survey?.recovery && answers.visitors?.some(value => labels('visitors').indexOf(value) > 0)) {
    fields.splice(1, 0, 'recovery');
  }
  const start = fields[0] === 'start';
  const recommended = (field: Field) => catalog ? question(field)?.options?.find(item => item.recommended)?.label
    : labels(field)[field === 'recovery' ? 1 : 0];
  const prompt = (field: Field) => field === 'region' && (index === 2 || survey?.goal === 'files')
    ? (vi ? 'Người dùng file chủ yếu ở đâu?' : 'Where are most people who use the files?') : question(field)?.prompt ?? questions[field as keyof typeof questions][vi ? 0 : 1];
  useEffect(() => {
    heading.current?.focus();
    if (initial) heading.current?.closest('.chat-log')?.scrollTo(0, 0);
  }, [goal]);
  useEffect(() => {
    try { sessionStorage.setItem(key, JSON.stringify(answers)); } catch { /* Keep in memory. */ }
  }, [answers, key]);
  useEffect(() => {
    if (catalog || !user || !fields.includes('region') || answers.region) return;
    const controller = new AbortController();
    getUserMemory(controller.signal).then(memory => {
      const regions = memory.preferences.preferred_regions;
      if (!memory.enabled || regions?.length !== 1) return;
      setAnswers(old => old.region ? old : { ...old, region: regionAnswer(regions[0]) });
    }).catch(() => {});
    return () => controller.abort();
  }, [goal]);
  function submit(values: Answers) {
    const parts = initial && goal && index !== 4 ? [labels('start')[index]] : [];
    for (const field of fields) {
      const items = values[field] ?? [];
      const value = items[0] === other ? items[1]?.trim() : items[0] === unsure
        ? recommended(field) + (vi ? ' (MAGI chọn)' : ' (MAGI default)') : items.join(' · ').trim();
      if (!value) {
        const missing = document.getElementById('survey-' + field);
        missing?.focus();
        missing?.scrollIntoView({ block: 'center' });
        return;
      }
      parts.push(value);
    }
    if (!initial) {
      try { sessionStorage.removeItem(key); } catch { /* Storage can be disabled. */ }
    }
    send(parts.join(' · '));
  }
  const single = fields.length === 1 && !['idea', 'visitors'].includes(fields[0]);
  const total = start ? 2 : fields.length + 1;
  const progress = start ? 1 : Math.min(total, 2 + fields.filter(field => answers[field]?.length).length);
  return <form className="survey" aria-label={catalog ? vi ? 'Câu trả lời gợi ý' : 'Suggested answers' : undefined} onSubmit={event => { event.preventDefault(); submit(answers); }}
    onKeyDown={event => {
      if (event.target instanceof HTMLInputElement && event.target.type === 'text') return;
      const group = (event.target as HTMLElement).closest('fieldset') ?? event.currentTarget;
      const controls = Array.from(group.querySelectorAll<HTMLElement>('input:not([type=text]), button[data-choice]'));
      const i = controls.indexOf(event.target as HTMLElement);
      if (/^[1-9]$/.test(event.key)) {
        event.preventDefault();
        controls[Number(event.key) - 1]?.click();
      } else if (event.key.startsWith('Arrow') && controls.length) {
        event.preventDefault();
        const forward = ['ArrowRight', 'ArrowDown'].includes(event.key);
        controls[(Math.max(i, forward ? -1 : 0) + (forward ? 1 : -1) + controls.length) % controls.length].focus();
      }
    }}>
    {initial && <div className="survey-progress"><progress value={progress} max={total} />{progress}/{total}</div>}
    {fields.map((field, n) => {
      const multi = field === 'visitors';
      const selected = answers[field] ?? [];
      const choices = field === 'start' ? labels(field) : [...labels(field), other, ...(recommended(field) ? [unsure] : [])];
      const custom = selected[0] === other;
      return <fieldset key={field}>
        <legend><h2 ref={n === 0 ? heading : undefined} tabIndex={-1} id={'survey-' + field} aria-live="polite">{prompt(field)}</h2></legend>
        {multi && <p>{vi ? 'Chọn tất cả mục phù hợp.' : 'Choose all that apply.'}</p>}
        {field !== 'idea' && <div className="survey-options">
          {choices.map((label, i) => {
            if (field === 'start') return <button type="button" key={label} data-choice className="starter-prompt"
              onClick={() => setAnswers({ start: [label] })}><Icon name={icons[i]} size={21} />{label}</button>;
            const checked = selected.includes(label);
            return <label className="starter-prompt" key={label}>
              <input type={multi ? 'checkbox' : 'radio'} name={field} checked={checked} onChange={() => {
                const items = multi && label !== other && label !== unsure && !custom && selected[0] !== unsure
                  ? checked ? selected.filter(item => item !== label) : [...selected, label] : [label];
                const next = { ...answers, [field]: items };
                setAnswers(next);
                if (single && label !== other) submit(next);
              }} />
              <span>{label}</span>
              {label === recommended(field) && <small><strong className="default-badge">{vi ? 'Gợi ý' : 'Suggested'}</strong>
                {!catalog && reasons[field as keyof typeof reasons][vi ? 0 : 1]}</small>}
              {catalog && <small>{question(field)?.options?.[i]?.description}</small>}
            </label>;
          })}
        </div>}
        {(field === 'idea' || custom) && <input type="text" autoFocus={custom} required aria-label={prompt(field)}
          value={selected[custom ? 1 : 0] ?? ''} onChange={event => setAnswers({ ...answers, [field]: custom ? [other, event.target.value] : [event.target.value] })} />}
      </fieldset>;
    })}
    <div className="survey-actions">
      {!start && skip && (initial || !survey?.next) && <button type="button" className="delegate" onClick={() => initial ? setAnswers({}) : skip()}>{vi ? 'Quay lại' : 'Back'}</button>}
      {initial && <button type="button" className="delegate" onClick={skip}>{vi ? 'Bỏ qua, để mình gõ' : "Skip, I'll type"}</button>}
      {(survey?.next || catalog) && <details>
        <summary>{vi ? 'Vì sao?' : 'Why?'}</summary>
        {fields.map(field => <p key={field}>{question(field)?.reason || (field === 'recovery' && survey?.goal !== 'files'
            ? vi ? 'Để xác định nhu cầu sao lưu dữ liệu trên máy chủ.' : 'This identifies your server backup needs.'
            : why[field as keyof typeof why]?.[vi ? 0 : 1] || prompt(field))}</p>)}
      </details>}
      {!start && (!single || answers[fields[0]]) && <button className="button primary">
        {fields.length > 1 ? vi ? 'Gửi câu trả lời' : 'Submit answers' : vi ? 'Tiếp tục' : 'Continue'}</button>}
    </div>
  </form>;
}

export function DesignCard({ card, survey, send, cloud, choose, storageKey }: {
  storageKey: string;
  card: NonNullable<ConversationSnapshot['card']>; survey?: Survey; send: (text: string) => void;
  cloud: boolean; choose: (value: boolean) => void;
}) {
  const { language } = useI18n();
  const vi = language === 'vi';
  const defaults = [...(survey?.defaults ?? []), ...(card.defaults ?? [])];
  const [editing, setEditing] = useState(false);
  if (editing && survey?.fields) return <StartSurvey survey={{ ...survey, missing: survey.fields }} storageKey={storageKey + '.edit.' + card.revision}
    send={send} skip={() => setEditing(false)} />;
  return <section className="design-card" aria-labelledby="design-title">
    <h2 id="design-title">{card.services.join(' + ')} · {card.region.split(' (')[0]}</h2>
    {card.settings.some(item => /Public HTTP|HTTP công khai/.test(item)) && <p>{card.settings[1]}</p>}
    {survey?.access === 'shared' && <p>{card.notice}</p>}
    <div className="survey-actions">
      <div className="design-format">
        <button aria-pressed={!cloud || !card.cloudformation} onClick={() => choose(false)}>Terraform</button>
        <button aria-pressed={cloud && card.cloudformation} disabled={!card.cloudformation} onClick={() => choose(true)}>CloudFormation</button>
      </div>
      {!card.cloudformation && <small>{vi ? 'Mẫu chưa hỗ trợ' : 'Unsupported template'}</small>}
      <button className="button primary" onClick={() => send(vi ? 'Tạo code' : 'Create the code')}>
        <Icon name="code" size={16} />{vi ? 'Tạo code' : 'Create the code'}</button>
    </div>
    <details>
      <summary>{vi ? 'Xem chi tiết' : 'View details'}</summary>
      <p>{card.reason}</p>
      <p>{card.region} · {card.settings.join(' · ')}</p>
      {!!defaults.length && <p>{vi ? 'MAGI chọn' : 'MAGI defaults'} · {defaults.join(' · ')}</p>}
      {survey?.access !== 'shared' && card.notice && <p>{card.notice}</p>}
      <button className="delegate" onClick={() => {
        setEditing(true);
        if (!survey?.fields) document.getElementById('message')?.focus();
      }}>{vi ? 'Sửa' : 'Edit'}</button>
      {editing && <p role="status">{vi ? 'Gõ điều bạn muốn sửa bên dưới.' : 'Type what you’d like to change below.'}</p>}
    </details>
  </section>;
}

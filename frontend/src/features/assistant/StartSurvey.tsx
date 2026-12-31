import { AppQuestions, Grounds } from './AppQuestions';
import { useEffect, useRef, useState } from 'react';
import { Icon } from '../../components/Icon';
import { getUserMemory, type FormAnswer, type ChatMessage, type ConversationSnapshot, type Question, type Survey } from '../../lib/api';
import { useAuth } from '../auth/AuthProvider';
import { useI18n } from '../../lib/i18n';

const questions = {
  idea: ["Ý tưởng của bạn là gì?", "What’s your idea?", [], []],
  start: ["Hoặc chọn cái gần giống nhất", "Or pick the closest match", ["Trang web giới thiệu", "Web hoặc app có chức năng", "Kho lưu file", "Server riêng", "Mình chưa chắc"], ["Information website", "Interactive website or app", "File storage", "My own server", "I’m not sure"]],
  visitors: ["Khách vào trang sẽ làm gì?", "What will visitors do?", ["Xem thông tin", "Để lại lời nhắn", "Đăng ký tài khoản", "Đặt hàng hoặc đặt lịch", "Gửi ảnh hoặc file lên"], ["Read information", "Leave a message", "Create an account", "Place orders or make bookings", "Upload photos or files"]],
  access: ["Ai cần mở các file này?", "Who needs to open these files?", ["Chỉ mình tôi", "Nhóm hoặc đồng nghiệp", "Bất kỳ ai có link"], ["Just me", "My team or colleagues", "Anyone with a link"]],
  recovery: ["Lỡ xoá hoặc ghi đè nhầm, bạn có cần lấy lại file cũ không?", "Do you need to recover deleted or overwritten files?", ["Có, cần lấy lại được", "Không cần"], ["Yes, keep previous versions", "No"]],
  region: ["Người dùng của bạn chủ yếu ở đâu?", "Where are most of your users?", ["Việt Nam, Đông Nam Á", "Nhật Bản", "Châu Âu", "Mỹ"], ["Vietnam or Southeast Asia", "Japan", "Europe", "United States"]],
  reach: ["Ai cần kết nối đến server?", "Who should be able to reach the server?", ["Chỉ nội bộ", "Ai cũng vào được", "Chưa rõ"], ["Internal only", "Anyone", "Not sure"]],
  traffic: ["Lúc đông nhất, khoảng bao nhiêu người dùng cùng lúc?", "How many people will use the server at the same time during peak hours?", ["Vài người", "Vài chục người", "Vài trăm trở lên", "Chưa biết"], ["A few people", "A few dozen", "Hundreds or more", "Not sure yet"]],
} as const;
const helpText: Record<string, string[]> = {
  idea: ["Kể mình nghe trong một câu nhé.", "One sentence is enough."],
  visitors: ["Chọn tất cả ý đúng. Trang chỉ để xem thì đơn giản hơn nhiều, có thêm chức năng thì cần chỗ xử lý và lưu dữ liệu.", "Choose all that apply. Interactive features need processing and storage."],
  access: ["File luôn được khoá với người lạ. Câu này để biết bạn cần cấp quyền cho ai.", "Files stay private. This helps identify who needs permission."],
  recovery: ["Có thể giữ các bản cũ để bạn khôi phục. Đổi lại sẽ tốn thêm dung lượng lưu trữ.", "Keeping previous versions lets you restore them but uses more storage."],
  region: ["AWS có trung tâm dữ liệu ở nhiều nước. Đặt gần người dùng thì mở nhanh hơn.", "AWS has data centers around the world. Nearby locations load faster."],
  traffic: ["Ước tính để chọn cỡ server ban đầu.", "An estimate helps size the server."],
};
const examples: Record<string, string[][]> = {
  start: [["Khách chỉ vào xem. Ví dụ: trang quán cà phê, công ty, hồ sơ cá nhân.", "Khách đăng nhập, đặt hàng, đặt lịch. Ví dụ: shop online, app đặt sân.", "Cất ảnh, tài liệu, bản backup ở một nơi riêng tư trên mạng.", "Một máy tính chạy trên mạng để bạn tự cài phần mềm. Cần biết chút kỹ thuật.", "Viết ý tưởng bằng một câu, sẽ có gợi ý cho bạn."], ["Visitors read about a café or company, or browse a portfolio.", "Customers sign in, order or book a time.", "Keep photos, documents or backups private online.", "Install your own software on a server. Some technical knowledge is required.", "Describe your idea and get a suggested starting point."]],
  visitors: [["Menu, giá, hình ảnh, địa chỉ.", "Tên và số điện thoại để bạn gọi lại.", "Mỗi người có phần riêng của mình.", "Bạn nhận được đơn của khách.", "Ví dụ: ảnh hoá đơn."], ["Menus, prices, photos or directions.", "A name and phone number for a callback.", "A personal area for each visitor.", "Receive customer orders.", "For example, a receipt."]],
  access: [["Ảnh cá nhân.", "Những người bạn cho phép.", "Chưa làm được phần này, file sẽ được giữ riêng tư."], ["Personal photos.", "People you authorize.", "Public links are not available yet. Files stay private."]],
  recovery: [["Hợp với giấy tờ, ảnh gốc, dữ liệu khách hàng.", "Hợp với file tạm hoặc file đã có bản khác."], ["Original photos, documents or customer data.", "Temporary files or copies."]],
  region: [["Đặt ở Singapore.", "Đặt ở Tokyo.", "Đặt ở Frankfurt.", "Đặt ở Bắc Virginia."], ["Singapore.", "Tokyo.", "Frankfurt.", "Northern Virginia."]],
  traffic: [["Dùng thử hoặc nội bộ.", "Ví dụ: một lớp học.", "Một máy nhỏ có thể không đủ, cần thử tải trước.", "Bắt đầu với máy nhỏ."], ["Testing or internal use.", "A small class.", "Test the load first. One small server may not be enough.", "Start small."]],
};
const ids: Record<string, string[]> = {
  start: ['site', 'app', 'files', 'server', 'idea'], visitors: ['read_only', 'contact_form', 'registration', 'orders', 'uploads'],
  access: ['private', 'shared', 'link'], recovery: ['prefer', 'optional'],
  region: ['ap-southeast-1', 'ap-northeast-1', 'eu-central-1', 'us-east-1'],
  reach: ['internal', 'public', 'unknown'],
  traffic: ['t3.micro', 't3.small', 't3.medium', 'unknown'],
};
const openings = [
  ['Ví dụ: mình có tiệm bánh, muốn khách xem menu và đặt bánh sinh nhật', 'I run a bakery and want customers to see the menu and order cakes'],
  ['Mình muốn cất ảnh gia đình ở Mỹ', 'I want private storage for family photos in Japan'],
  ['Lớp học của mình cần trang xem lịch học', 'My class needs a page for lesson times'],
];
/** Wording used by earlier versions, so saved chats still show what was asked. */
const earlier: Record<string, string[]> = {
  start: ['Trang giới thiệu (quán, công ty, cá nhân)', 'App hoặc cửa hàng online', 'Chỗ cất file', 'Máy chủ riêng', 'Máy chủ để tự cài phần mềm', 'Server để tự cài phần mềm', 'Mới có ý tưởng thôi',
    'An information site for a cafe, business or myself', 'An app or online store', 'A place to store files', 'A server for installing my own software', 'Just an idea so far'],
  recovery: ['Không sao, làm lại được', 'Hơi phiền', 'Không được phép mất', 'No problem, I can recreate it', 'A bit inconvenient', 'I can’t lose it'],
};
const asked = (field: string, vi: boolean) => field === 'start' ? vi ? 'Bạn cần gì?' : 'What do you need?'
  : questions[field as keyof typeof questions]?.[vi ? 0 : 1] ?? '';

// Older engine options use a bilingual value as their stable answer ID.
const answerLabels: Record<string, [string, string]> = {
  'Chuẩn bị máy chủ trước / prepare server': ['Chuẩn bị server trước', 'Prepare server first'],
  'Chuẩn bị server trước / prepare server': ['Chuẩn bị server trước', 'Prepare server first'],
  'Chạy public Docker image / container': ['Chạy Docker image công khai', 'Run a public Docker image'],
  'Nhỏ / small (t3.micro)': ['Nhỏ (t3.micro)', 'Small (t3.micro)'],
  'Cân bằng / balanced (t3.small)': ['Cân bằng (t3.small)', 'Balanced (t3.small)'],
  'Lớn hơn / larger (t3.medium)': ['Lớn hơn (t3.medium)', 'Larger (t3.medium)'],
  'Máy cô lập, không inbound, không NAT': ['Máy cô lập, không nhận kết nối, không NAT', 'Isolated server without inbound access or NAT'],
};
const answerLabel = (value: string, vi: boolean) => answerLabels[value]?.[vi ? 0 : 1] ?? value;

/** The questions behind a form reply. Without them a saved chat is a list of answers to nothing. */
export function answeredQuestions(turn: ChatMessage, before: ChatMessage[], vi: boolean) {
  if (turn.role !== 'user') return;
  const rows: { question: string; answer: string }[] = [];
  const add = (question: string, answer: string) => {
    const last = rows[rows.length - 1];
    if (last && question && last.question === question) last.answer += ', ' + answer;
    else rows.push({ question, answer });
  };
  if (turn.answers?.length) {
    for (const row of turn.answers) {
      const options = questions[row.field as keyof typeof questions]?.[vi ? 2 : 3] as readonly string[] | undefined;
      add(row.question || asked(row.field, vi), row.custom || row.ids.map((id, i) =>
        (row.question ? row.labels?.[i] : undefined) ?? options?.[ids[row.field]?.indexOf(id)] ?? row.labels?.[i] ?? id).join(', '));
    }
    return rows;
  }
  const previous = before.at(-1);
  if (previous?.role === 'assistant' && previous.kind === 'question' && answerLabels[turn.text]
      && previous.question.options?.some(option => option.value === turn.text)) {
    return [{ question: '', answer: answerLabel(turn.text, vi) }];
  }
  // Older chats only kept the answer text, and only the opening questions were lost.
  if (before.some(message => message.role === 'assistant')) return;
  for (const part of turn.text.split(' · ')) {
    const answer = part.replace(/ \((MAGI chọn|MAGI default|chọn giúp tôi|default)\)$/, '');
    const field = Object.entries(questions).find(([name, row]) =>
      [...row[2], ...row[3], ...earlier[name] ?? []].some(label => label === answer))?.[0];
    if (!field && !rows.length) return;
    add(field ? asked(field, vi) : '', answer);
  }
  return rows;
}

const icons = ['monitor', 'layers', 'bucket', 'server', 'sparkles'] as const;

type Field = keyof typeof questions | `website_${string}`;
type Answers = Partial<Record<Field, string[]>>;
const paths: Field[][] = [['visitors', 'region'], ['visitors', 'region'], ['access', 'recovery', 'region'],
  ['reach', 'region', 'traffic'], ['idea']];
const regionCodes = ids.region;

export function StartSurvey({ survey, send, skip, initial, catalog, storageKey = 'new' }: {
  catalog?: Question[]; survey?: Survey; send: (text: string, rows?: FormAnswer[]) => void; skip?: () => void; initial?: boolean; storageKey?: string;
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
      if (stored) {
        const saved: Answers = JSON.parse(stored);
        if (saved.start && ['Máy chủ riêng', 'Máy chủ để tự cài phần mềm', 'Server để tự cài phần mềm'].includes(saved.start[0])) {
          saved.start = [questions.start[2][3]];
        }
        return saved;
      }
    } catch { /* Storage can be disabled. */ }
    if (!survey || survey.next) return {};
    const values: Answers = {};
    if (survey.access) values.access = [labels('access')[survey.link ? 2 : survey.access === 'shared' ? 1 : 0]];
    if (survey.recovery) values.recovery = [labels('recovery')[survey.recovery === 'optional' ? 1 : 0]];
    if (survey.region) values.region = regionAnswer(survey.region);
    if (survey.traffic) values.traffic = [labels('traffic')[['t3.micro', 't3.small', 't3.medium', 'unknown'].indexOf(survey.traffic)]];
    return values;
  });
  const [example, setExample] = useState(0);
  useEffect(() => {
    if (!initial) return;
    const timer = window.setInterval(() => setExample(i => (i + 1) % openings.length), 6000);
    return () => clearInterval(timer);
  }, [initial]);
  const goal = answers.start?.[0];
  const index = Math.max(...[questions.start[2], questions.start[3]].map(options =>
    options.findIndex(label => label === goal)));
  const fields = (catalog?.map(item => item.id) ?? survey?.missing?.slice()
    ?? (survey?.next ? [survey.next] : paths[index]?.slice() ?? ['start'])) as Field[];
  const start = fields[0] === 'start';
  const recommended = (field: Field) => catalog ? question(field)?.options?.find(item => item.recommended || item.fallback)?.label
    : labels(field)[0];
  const packed = (field: Field) => survey?.questions?.find(row => row.field === field);
  const prompt = (field: Field) => packed(field)?.prompt ?? (field === 'region' && (index === 2 || survey?.goal === 'files')
    ? (vi ? 'Bạn và mọi người mở file chủ yếu từ đâu?' : 'Where are most people who use the files?') : field === 'visitors' && survey?.noun ? vi ? `Khách của ${survey.noun} sẽ làm gì?` : `What will visitors to your ${survey.noun} do?`
    : question(field)?.prompt ?? questions[field as keyof typeof questions][vi ? 0 : 1]);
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
    if (start || fields[0] === 'idea') {
      if (values.idea?.[0]?.trim()) send(values.idea[0].trim());
      return;
    }
    const rows: FormAnswer[] = [];
    const parts = initial && goal && index !== 4 ? [labels('start')[index]] : [];
    if (parts.length) rows.push({ field: 'start', ids: [ids.start[index]], custom: '', chosen_by_magi: false });
    for (const field of fields) {
      const items = values[field] ?? [];
      const value = items[0] === other ? items[1]?.trim() : items[0] === unsure
        ? recommended(field) + (vi ? ' (chọn giúp tôi)' : ' (default)') : items.join(' · ').trim();
      if (!value) {
        const missing = document.getElementById('survey-' + field);
        missing?.focus();
        missing?.scrollIntoView({ block: 'center' });
        return;
      }
      const chosen = items[0] === unsure;
      const selected = items[0] === other ? [] : chosen ? [recommended(field)!] : items;
      rows.push({ field, ids: selected.map(label => {
        const i = labels(field).indexOf(label);
        return question(field)?.options?.[i]?.value ?? ids[field][i];
      }), custom: items[0] === other ? value : '', chosen_by_magi: chosen });
      parts.push(value);
    }
    if (!initial) {
      try { sessionStorage.removeItem(key); } catch { /* Storage can be disabled. */ }
    }
    send(parts.join(' · '), rows);
  }
  const total = start ? 2 : fields.length + 1;
  const progress = start ? 1 : Math.min(total, 2 + fields.filter(field => answers[field]?.length).length);
  return <form className={start ? "survey" : "survey survey-form"} aria-label={catalog ? vi ? 'Câu trả lời gợi ý' : 'Suggested answers' : undefined} onSubmit={event => { event.preventDefault(); submit(answers); }}
    onKeyDown={event => {
      if (event.target instanceof HTMLInputElement && event.target.type === 'text') return;
      const group = (event.target as HTMLElement).closest('fieldset') ?? event.currentTarget;
      const controls = Array.from(group.querySelectorAll<HTMLElement>('input:is([type=radio],[type=checkbox]), button[data-choice]'));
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
    {start && <>
      <h2>{vi ? 'Bạn muốn làm gì trên AWS?' : 'What do you want to build on AWS?'}</h2>
      <p>{vi ? 'Trả lời vài câu là có sơ đồ, giá tiền và code.' : 'Answer a few questions to get a diagram, a price and code.'}</p>
      <label>
        <input type="text" aria-label={vi ? 'Kể mình nghe bạn định làm gì' : 'Tell me what you plan to do'} placeholder={openings[example][vi ? 0 : 1]} value={answers.idea?.[0] ?? ''}
          onChange={event => setAnswers({ idea: [event.target.value] })} /></label>
      {answers.idea?.[0]?.trim() && <button className="button primary">{vi ? 'Tiếp tục' : 'Continue'}</button>}
    </>}
    {!start && <small>{[goal ?? survey?.noun, ...fields.flatMap(field => answers[field] ?? [])].filter(Boolean).join(' › ')}</small>}
    {fields.map((field, n) => {
      const multi = field === 'visitors';
      const selected = answers[field] ?? [];
      const row = packed(field);
      const ordered = row ? row.ids.map(id => labels(field)[ids[field].indexOf(id)]) : labels(field);
      const choices = field === 'start' || field === 'reach' ? ordered : [...ordered, other, ...(field !== 'traffic' && recommended(field) ? [unsure] : [])];
      const custom = selected[0] === other;
      return <fieldset key={field}>
        <legend><h2 ref={n === 0 ? heading : undefined} tabIndex={-1} id={'survey-' + field} aria-live="polite">{prompt(field)}</h2></legend>
        {field !== 'start' && <p>{field === 'website_delivery' ? vi ? 'Docker image là gói phần mềm đóng sẵn, ví dụ nginx:latest. Nếu chưa có, hãy chọn cài sau.' : 'A Docker image is packaged software, such as nginx:latest. If you don’t have one, install later.'
          : field === 'recovery' && index !== 2 && survey?.goal !== 'files'
          ? vi ? 'Server chưa được tự động backup. Hãy tính trước phần dữ liệu cần giữ.' : 'Servers are not backed up automatically. Plan which data to keep.'
          : helpText[field]?.[vi ? 0 : 1] ?? question(field)?.reason}</p>}
        {field !== 'idea' && <div className="survey-options">
          {choices.map((label, i) => {
            const exampleLine = (i === 0 && row?.example || examples[field]?.[vi ? 0 : 1][labels(field).indexOf(label)]) ?? question(field)?.options?.[i]?.description;
            const quiet = label === other || label === unsure;
            if (field === 'start') return <button type="button" key={label} data-choice aria-label={label} className="starter-prompt"
              onClick={() => i === 1 ? send(label, [{field: 'start', ids: ['app'], custom: '', chosen_by_magi: false}]) : setAnswers({ start: [label] })}><Icon name={icons[i]} size={21} /><span>{label}<small>{exampleLine}</small></span></button>;
            const checked = selected.includes(label);
            return <label className={quiet ? "quiet" : "starter-prompt"} key={label}>
              <input type={multi ? 'checkbox' : 'radio'} name={field} checked={checked} onChange={() => {
                const items = multi && label !== other && label !== unsure && !custom && selected[0] !== unsure
                  ? checked ? selected.filter(item => item !== label) : [...selected, label] : [label];
                setAnswers({ ...answers, [field]: items });
              }} />
              <span><span>{label}</span>
                {question(field)?.options?.[i]?.recommended && <strong className="default-badge">{vi ? 'Gợi ý' : 'Suggested'}</strong>}
                <small>{exampleLine}</small>
              </span>
            </label>;
          })}
        </div>}
        {(field === 'idea' || custom) && <input type="text" autoFocus={custom} placeholder={openings[0][vi ? 0 : 1]} required aria-label={prompt(field)}
          value={selected[custom ? 1 : 0] ?? ''} onChange={event => setAnswers({ ...answers, [field]: custom ? [other, event.target.value] : [event.target.value] })} />}
      </fieldset>;
    })}
    <div className="survey-actions">
      {!start && skip && (initial || !survey?.next) && <button type="button" className="delegate" onClick={() => initial ? setAnswers({}) : skip()}>{vi ? 'Quay lại' : 'Back'}</button>}
      {initial && <button type="button" className="delegate" onClick={skip}>{vi ? 'Bỏ qua, để mình gõ' : "Skip, I'll type"}</button>}
      {!start && <button className="button primary">
        {fields[0] === 'idea' ? vi ? 'Tiếp tục' : 'Continue' : vi ? 'Gửi câu trả lời' : 'Submit answers'}</button>}
    </div>
  </form>;
}

export function DesignCard({ card, survey, send, cloud, choose, storageKey }: {
  storageKey: string;
  card: NonNullable<ConversationSnapshot['card']>; survey?: Survey; send: (text: string, rows?: FormAnswer[]) => void;
  cloud: boolean; choose: (value: boolean) => void;
}) {
  const { language } = useI18n();
  const vi = language === 'vi';
  const defaults = [...(survey?.defaults ?? []), ...(card.defaults ?? [])];
  const [editing, setEditing] = useState(false);
  if (editing && card.editor) return <>
    <AppQuestions fields={card.editor} send={send} storageKey={storageKey + '.edit.' + card.revision} />
    <button className="delegate" onClick={() => setEditing(false)}>{vi ? 'Quay lại' : 'Back'}</button>
  </>;
  if (editing && survey?.fields) return <StartSurvey survey={{ ...survey, missing: survey.fields }} storageKey={storageKey + '.edit.' + card.revision}
    send={send} skip={() => setEditing(false)} />;
  return <section className="design-card" aria-labelledby="design-title">
    <h2 id="design-title">{card.why ? vi ? 'Từ yêu cầu của bạn, mình chọn' : 'From your request, I chose' : `${card.services.join(' + ')} · ${card.region.split(' (')[0]}`}</h2>
    {card.settings.some(item => /Public HTTP|HTTP công khai/.test(item)) && <p>{card.settings[1]}</p>}
    {survey?.defaults?.includes('ap-southeast-1') && <p>{vi ? 'Mình chọn sẵn Singapore.' : 'Singapore was chosen for you.'}</p>}
    {card.why ? <>
      <dl className="evidence">{card.why.map(row => <div key={row.need}>
        <dt>{row.need}{row.source === 'guess' && <small>{vi ? 'Mình đoán' : 'My guess'}</small>}</dt>
        <dd><Icon name="arrow" size={14} />{row.picks.map(pick => <span key={pick}>{pick}</span>)}</dd>
      </div>)}</dl>
      {card.cost && <strong className="design-cost">{card.cost}</strong>}
      {card.alerts?.map(text => <p className="design-alert" key={text}><Icon name="shield" size={14} />{text}</p>)}
    </> : <>{card.notice && <p>{card.notice}</p>}<Grounds rows={card.grounds} /></>}
    {card.editor && <button className="delegate" onClick={() => setEditing(true)}>{vi ? 'Sửa' : 'Edit'}</button>}
    {!card.llmops && !card.why && <p>{vi ? 'Đủ thông tin rồi. Bạn muốn nhận code dạng nào?' : 'All set. Which code format would you like?'}</p>}
    <div className="survey-actions">
      {!card.llmops && <div className="design-format">
        <button aria-pressed={!cloud || !card.cloudformation} onClick={() => choose(false)} aria-label="Terraform">Terraform <strong className="default-badge">{vi ? 'Gợi ý' : 'Suggested'}</strong>
          <small>{vi ? 'Phổ biến, nhiều tài liệu. Chọn cái này nếu bạn chưa biết.' : 'Widely documented. Choose this if unsure.'}</small></button>
        <button aria-pressed={cloud && card.cloudformation} disabled={!card.cloudformation} onClick={() => choose(true)} aria-label="CloudFormation">CloudFormation<small>{vi ? 'Công cụ của riêng AWS.' : 'AWS’s own tool.'}</small></button>
      </div>}
      {card.llmops && <small>{vi ? 'Gói dùng N. Virginia (us-east-1) vì cấu hình model và lịch đã cố định ở vùng này. Chỉ có Terraform. Thiết kế này chưa hỗ trợ CloudFormation.' : 'The package uses N. Virginia (us-east-1) because its model and schedule are configured for that Region. Terraform only. CloudFormation is unavailable for this design.'}</small>}
      {!card.llmops && !card.cloudformation && <small>{vi ? 'Thiết kế này hiện chỉ có bản Terraform.' : 'This design is currently available in Terraform only.'}</small>}
      <button className="button primary" onClick={() => send(vi ? 'Tạo code' : 'Create the code')}>
        <Icon name="code" size={16} />{vi ? 'Tạo code' : 'Create the code'}</button>
    </div>
    <details>
      <summary>{vi ? 'Xem chi tiết' : 'View details'}</summary>

      <p>{card.region} · {card.settings.join(' · ')}</p>
      {card.why && <>{card.notice && <p>{card.notice}</p>}<Grounds rows={card.grounds} /></>}
      {!!defaults.length && <p>{vi ? 'Chọn sẵn' : 'Chosen for you'} · {defaults.map(value => answerLabel(value, vi)).join(' · ')}</p>}
      <button className="delegate" onClick={() => {
        setEditing(true);
        if (!survey?.fields) document.getElementById('message')?.focus();
      }}>{vi ? 'Sửa' : 'Edit'}</button>
      {editing && <p role="status">{vi ? 'Gõ điều bạn muốn sửa bên dưới.' : 'Type what you’d like to change below.'}</p>}
    </details>
  </section>;
}

import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';

const bundle = await build({ entryPoints: [new URL('../src/lib/chat-list.ts', import.meta.url).pathname], bundle: true, write: false, format: 'esm' });
const { chatTitle, groupChats, chatTime } = await import('data:text/javascript;base64,' + Buffer.from(bundle.outputFiles[0].text).toString('base64'));

test('chat names say what the chat is about', () => {
  for (const [prompt, expected] of [
    ['Tạo bucket S3 riêng tư ở Singapore', 'Bucket S3 riêng tư · Singapore'],
    ['Tạo website trên EC2 ở Singapore', 'Website trên EC2 · Singapore'],
    ['Create a website on EC2 in Singapore', 'Website on EC2 · Singapore'],
    ['mình muốn làm web giới thiệu quán cà phê ở Sài Gòn, khách chỉ xem menu', 'Web giới thiệu quán cà phê ở Sài Gòn'],
    ['Tôi cần một website giới thiệu công ty chạy trên máy chủ ở Singapore', 'Website giới thiệu công ty chạy trên máy… · Singapore'],
    ['Kho lưu file · Chỉ mình tôi · Không cần · Nhật Bản', 'Kho lưu file'],
    ['App hoặc cửa hàng online', 'App hoặc cửa hàng online'],
    ['Tạo', 'Tạo'],
  ]) assert.equal(chatTitle({ prompt }), expected);
  assert.equal(chatTitle({ prompt: 'Tạo S3', title: 'Kho ảnh' }), 'Kho ảnh');
});

test('chats are grouped by day', () => {
  const now = new Date(2026, 11, 30, 9, 0);
  const at = (day, hour) => ({ id: `${day}-${hour}`, updated_at: new Date(2026, 11, day, hour).toISOString() });
  const groups = groupChats([{ id: 'new' }, at(30, 1), at(29, 23), at(25, 8), at(2, 8)], now);
  assert.deepEqual(groups.map(group => [group.label, group.runs.map(run => run.id)]), [
    ['Today', ['new', '30-1']], ['Yesterday', ['29-23']], ['Last 7 days', ['25-8']], ['Older', ['2-8']]]);
  assert.equal(chatTime(at(30, 1), 'vi', now), '01:00');
  assert.equal(chatTime(at(2, 8), 'vi', now), '2/12');
  assert.equal(chatTime({ id: 'new' }, 'vi', now), '');
});

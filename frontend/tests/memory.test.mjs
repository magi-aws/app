import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { after, before, test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';
let fixture;
const request = (await readFile(new URL('../../backend/tests/fixtures/multi-region-request.txt', import.meta.url), 'utf8')).trim();
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });

test('Context shows actual intake state and graph steps for an unsupported static page after reload', async () => {
  const page = await fixture.browser.newPage({ viewport: { width: 1440, height: 1000 } });
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox', { name: 'Write a message' }).fill('Create a static website landing page in Singapore with AWS WAF.');
    const sent = page.waitForResponse(response => response.url().endsWith('/api/v1/conversations') && response.request().method() === 'POST');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    const value = await (await sent).json();
    assert.equal(value.run, null);
    assert.equal(value.intake.runtime, 'langgraph');
    assert.equal(value.intake.readiness.status, 'CAPABILITY_GAP');
    await page.reload();
    await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button', { name: 'Conversation context', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Context and memory', exact: true });
    const intake = dialog.getByRole('region', { name: 'Request readiness' });
    await intake.getByText('Design guidance · generator does not support this scope', { exact: true }).waitFor();
    await intake.locator('summary').filter({ hasText: 'Processing steps' }).click();
    assert.deepEqual(await intake.locator('ol li').allTextContents(), ['Understand the message', 'Update sourced requirements',
      'Propose the next action', 'Check handoff conditions', 'Respond in the conversation']);
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    await dialog.getByText('Custom IAM / KMS / WAF / GuardDuty', { exact: true }).waitFor();
  } finally { await page.close(); }
});

test('a full enterprise goal pasted into a pending answer is preserved, kept out of generation and visible after reload', async () => {
  const page=await fixture.browser.newPage({viewport:{width:1440,height:900}});
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox',{name:'Write a message'}).fill('Create a private S3 bucket.');
    await page.getByRole('button',{name:'Send',exact:true}).click();
    const input=page.getByRole('textbox',{name:'Your answer',exact:true});await input.waitFor();
    assert.equal(await input.getAttribute('maxlength'),null);
    await input.fill('a'.repeat(8001));
    assert.equal((await input.inputValue()).length,8001);
    assert.ok(await page.getByRole('button',{name:'Send',exact:true}).isDisabled());
    await input.fill(request);assert.equal(await input.inputValue(),request);
    const sent=page.waitForResponse(response=>response.url().includes('/messages')&&response.request().method()==='POST');
    await page.getByRole('button',{name:'Send',exact:true}).click();
    const value=await(await sent).json();assert.equal(value.brief.objective,request);assert.equal(value.run,null);assert.equal(value.intake.readiness.status,'CAPABILITY_GAP');
    assert.deepEqual(value.brief.regions,['ap-southeast-1','eu-central-1']);
    await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button',{name:'Conversation context',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Context and memory',exact:true});
    assert.match(value.conversation_id, /^[a-f0-9]{32}$/);
    assert.equal(await dialog.locator('.conversation-session code').innerText(),value.conversation_id);
    await page.context().grantPermissions(['clipboard-read','clipboard-write']);
    await dialog.getByRole('button',{name:'Copy session ID',exact:true}).click();
    await dialog.getByText('Session ID copied.',{exact:true}).waitFor();
    assert.equal(await page.evaluate(()=>navigator.clipboard.readText()),value.conversation_id);
    assert.equal(await dialog.locator('.memory-goal').innerText(),request);
    await dialog.getByRole('button',{name:'Saved for you',exact:true}).click();
    await dialog.getByText('Sign in to save preferences across conversations. This conversation is still remembered.').waitFor();
    await page.keyboard.press('Escape');
    await page.reload();await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button',{name:'Conversation context',exact:true}).click();
    await dialog.locator('.memory-goal').waitFor();assert.equal(await dialog.locator('.memory-goal').innerText(),request);
    assert.equal(await dialog.locator('.conversation-session code').innerText(),value.conversation_id);
    await page.setViewportSize({width:320,height:700});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),320);
    const box=await dialog.boundingBox();assert.ok(box.x>=0&&box.x+box.width<=320&&box.height<=700);
  }finally{await page.close();}
});

test('short follow-ups keep the enterprise objective and do not repeatedly restart intake', async () => {
  const page=await fixture.browser.newPage({viewport:{width:390,height:844},colorScheme:'dark'});
  try {
    await page.goto(fixture.baseURL);
    await page.locator('.survey .delegate').click();
    const input=page.getByRole('textbox',{name:'Write a message'});
    for(const text of [request,'customer của chúng tôi','xây dựng thôi','Singapore']) {
      await input.fill(text);
      const response=page.waitForResponse(value=>value.url().includes('/conversations')&&value.request().method()==='POST');
      await page.getByRole('button',{name:'Send',exact:true}).click();
      const state=await(await response).json();assert.equal(state.run,null);assert.equal(state.brief.objective,request);
    }
    await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button',{name:'Conversation context',exact:true}).click();
    await page.getByText('customer của chúng tôi',{exact:true}).last().waitFor();
    assert.equal(await page.locator('.memory-goal').innerText(),request);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollHeight),844);
  }finally{await page.close();}
});

test('account memory is explicitly saved, restored and cleared with SDK session authorization',{timeout:45000},async()=>{
  const page=await fixture.browser.newPage({viewport:{width:390,height:844}});
  const user={id:'11111111-1111-4111-8111-111111111111',email:'memory@example.test',aud:'authenticated',app_metadata:{},user_metadata:{},created_at:'2026-01-01T00:00:00Z'};
  const token=['eyJhbGciOiJIUzI1NiJ9',Buffer.from(JSON.stringify({sub:user.id,role:'authenticated',exp:Math.floor(Date.now()/1000)+3600})).toString('base64url'),'signature'].join('.');
  const session={access_token:token,refresh_token:'memory-refresh',expires_in:3600,token_type:'bearer',user};
  page.setDefaultTimeout(10000);page.setDefaultNavigationTimeout(15000);
  let profile={version:0,enabled:true,preferences:{}};let writes=0;
  try{
    await page.route('**/api/v1/auth/config',route=>route.fulfill({json:{provider:'supabase',url:'https://memory.supabase.test',publishable_key:'sb_publishable_test'}}));
    await page.route('https://memory.supabase.test/**',route=>route.fulfill({headers:{'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'*'},json:route.request().url().includes('/token')?session:user}));
    await page.route('**/api/v1/me/memory**',async route=>{
      assert.equal(route.request().headers().authorization,'Bearer '+token);
      if(route.request().method()==='POST'){
        writes++;const body=route.request().postDataJSON();assert.equal(body.expected_version,profile.version);
        profile=route.request().url().endsWith('/clear')?{version:profile.version+1,enabled:false,preferences:{}}:{version:profile.version+1,enabled:body.enabled,preferences:body.preferences};
      }
      await route.fulfill({json:profile});
    });
    await page.goto(fixture.baseURL);await page.getByLabel('Email',{exact:true}).fill(user.email);await page.getByLabel('Password',{exact:true}).fill('memory-password');
    await page.getByRole('button',{name:'Sign in',exact:true}).click();
    await page.locator('.survey .delegate').click();
    await page.getByRole('textbox',{name:'Write a message'}).waitFor();
    await page.locator('[popovertarget=settings]').click();await page.getByRole('button',{name:'Account',exact:true}).filter({visible:true}).click();await page.getByRole('button',{name:'View and edit',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Context and memory',exact:true});
    await dialog.getByLabel('Project context to remember',{exact:true}).waitFor();assert.equal(writes,0);
    await dialog.getByLabel('Project context to remember',{exact:true}).fill(request);await dialog.getByLabel('Preferred reply language',{exact:true}).selectOption('vi');
    await dialog.getByRole('button',{name:'Save preferences',exact:true}).click();await dialog.getByText('Saved preferences updated.',{exact:true}).waitFor();assert.equal(writes,1);
    await page.keyboard.press('Escape');await page.getByRole('button',{name:'Back to chat'}).click();await page.reload();await page.locator('[popovertarget=settings]').click();
    await page.getByRole('button',{name:'Conversation context',exact:true}).click();
    await dialog.getByRole('button',{name:'Saved for you',exact:true}).click();await dialog.getByLabel('Project context to remember',{exact:true}).waitFor();
    assert.equal(await dialog.getByLabel('Project context to remember',{exact:true}).inputValue(),request);
    await dialog.getByRole('button',{name:'Clear saved memory',exact:true}).click();await dialog.getByText('Saved preferences updated.',{exact:true}).waitFor();
    assert.equal(await dialog.getByLabel('Project context to remember',{exact:true}).inputValue(),'');assert.equal(writes,2);
    assert.equal(await dialog.getByLabel('Use saved preferences',{exact:true}).isChecked(),false);
  }finally{await page.close();}
});

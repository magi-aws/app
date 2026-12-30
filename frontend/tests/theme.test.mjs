import { openSettings } from './support/browser-fixture.mjs';
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startBrowserFixture } from './support/browser-fixture.mjs';
let fixture;
before(async () => { fixture = await startBrowserFixture(); });
after(async () => { await fixture?.close(); });

test('appearance starts light, keeps a choice and can follow the system', async () => {
  const page = await fixture.browser.newPage({ colorScheme: 'dark' });
  try {
    await page.goto(fixture.baseURL);
    const picker = page.getByRole('group', { name: 'Appearance', exact: true });
    await openSettings(page);
    await picker.waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), 'light');
    assert.equal(await picker.locator('[aria-pressed=true]').getAttribute('value'), 'light');
    assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()), '#0866ff');
    await page.evaluate(() => localStorage.setItem('magi.theme', 'system')); // saved by an older version, never chosen
    await page.reload();
    await page.locator('.account-page').waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), 'light');
    await picker.getByRole('button', { name: 'Dark' }).click();
    await page.reload();
    await page.locator('.account-page').waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), 'dark');
    await picker.getByRole('button', { name: 'System theme' }).click();
    await page.reload();
    await page.locator('.account-page').waitFor();
    assert.equal(await picker.locator('[aria-pressed=true]').getAttribute('value'), 'system');
    assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), 'dark');
    await page.emulateMedia({ colorScheme: 'light' });
    await page.waitForFunction(() => document.documentElement.dataset.theme === 'light');
  } finally { await page.close(); }
});

for (const theme of ['light', 'dark']) test(`${theme} theme keeps EN/VI navigation and controls inside narrow and short viewports`, async () => {
  const page = await fixture.browser.newPage({ reducedMotion: 'reduce' });
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  try {
    await page.addInitScript(value=>{if (window !== window.top) return; localStorage.setItem('magi.theme',value);},theme);
    for (const language of ['en','vi']) {
      await page.addInitScript(value=>{if (window !== window.top) return; localStorage.setItem('magi.language',value);},language);
      for (const [width,height] of [[320,700],[390,420],[768,1024],[844,390],[1440,900]]) {
        await page.setViewportSize({width,height});
        for (const hash of ['#/assistant','#/connections','#/metrics']) {
          await page.goto((hash==='#/assistant'?fixture.baseURL:fixture.adminURL)+'/'+hash);
          await page.locator('[data-connection="ready"]').waitFor();
          assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width,`${language} ${width} ${hash}`);
          const controls=await page.locator(':is(.topbar,.admin-topbar) button:visible,:is(.topbar,.admin-topbar) [role=combobox]').evaluateAll(elements=>elements.map(element=>{
            const box=element.getBoundingClientRect();return {left:box.left,right:box.right,top:box.top,bottom:box.bottom};
          }));
          assert.ok(controls.every(box=>box.left>=0 && box.right<=width && box.top>=0 && box.bottom<=height),`${language} ${width} ${hash} toolbar ${JSON.stringify(controls)}`);
        }
      }
    }
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
});

test('MCP Connections reports actual probes and checks AWS account only on explicit request', async () => {
  const page=await fixture.browser.newPage({viewport:{width:390,height:844},colorScheme:'dark'});
  let identityCalls=0;
  try {
    await page.route('**/api/v1/integrations/mcp',route=>route.fulfill({json:{checked_at:new Date().toISOString(),checks:[
      {id:'terraform',configured:true,status:'up',account_verified:false},
      {id:'aws-knowledge',configured:true,status:'down',account_verified:false},
      {id:'aws-api',configured:true,status:'up',account_verified:false}]}}));
    await page.route('**/api/v1/integrations/mcp/aws-identity',route=>{identityCalls++;return route.fulfill({status:503,json:{error:{code:'AWS_IDENTITY_UNVERIFIED'}}});});
    await page.goto(fixture.adminURL+'/#/connections');
    const section=page.getByRole('region',{name:'MCP connections',exact:true});
    await section.getByText('Connection unavailable',{exact:true}).waitFor();
    assert.equal(identityCalls,0);
    await section.getByRole('button',{name:'Verify AWS identity',exact:true}).click();
    await section.getByText('Account could not be verified. Ask your administrator to check AWS credentials.').waitFor();
    assert.equal(identityCalls,1);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390);
    await page.screenshot({path:'/tmp/magi-ui-dark-mobile.png',fullPage:true});
  } finally {await page.close();}
});


test('starter actions provide hover and press feedback while preserving an editable draft', async () => {
  const page=await fixture.browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'});
  try {
    await page.goto(fixture.baseURL);
    await page.getByRole('button', { name: "Skip, I'll type" }).click();
    const starter=page.getByRole('button',{name:'Private S3 storage Configure a private, versioned bucket.'});
    await starter.waitFor();
    assert.equal(await page.locator('body').evaluate(element=>getComputedStyle(element).fontFamily.includes('Inter')),true);
    const background=await starter.evaluate(element=>getComputedStyle(element).backgroundColor);
    await starter.hover();
    assert.notEqual(await starter.evaluate(element=>getComputedStyle(element).backgroundColor),background);
    await page.mouse.down();
    assert.notEqual(await starter.evaluate(element=>getComputedStyle(element).transform),'none');
    await page.mouse.up();
    assert.match(await page.getByRole('textbox',{name:'Write a message'}).inputValue(),/S3/);
    assert.equal(await page.locator('.chat-turn').count(),0);
  } finally {await page.close();}
});

test('overview scrolling stays inside its panel with no empty document area below the app', async () => {
  const page=await fixture.browser.newPage();
  try {
    for (const [width,height] of [[1920,1080],[1440,900],[768,1024],[390,420],[320,700]]) {
      await page.setViewportSize({width,height});
      await page.goto(fixture.adminURL+'/#/overview');
      await page.locator('.system-check').first().waitFor();
      const area=page.locator('.operations-page');
      await area.evaluate(element=>{element.scrollTop=element.scrollHeight;});
      const result=await page.evaluate(()=>({document:document.documentElement.scrollHeight,scrollY,root:document.getElementById('root').getBoundingClientRect().bottom}));
      assert.equal(result.document,height);assert.equal(result.scrollY,0);assert.equal(result.root,height);
      await page.getByText('This overview contains operational metadata. Provider keys and raw conversations are never included.').waitFor();
    }
  }finally{await page.close();}
});

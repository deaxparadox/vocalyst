const { chromium } = require('playwright');

const TOKEN = '***REDACTED-JWT***';
const BASE = 'http://localhost:20198';
const API  = 'http://localhost:8000';

async function shot(page, name) {
  await page.screenshot({ path: `C:/Users/nisha/OneDrive/Desktop/Tellaigent/Afficient-ai/ui_${name}.png`, fullPage: false });
  console.log(`📸 Screenshot: ui_${name}.png`);
}

(async () => {
  const browser = await chromium.launch({ headless: false, slowMo: 400 });
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const page = await ctx.newPage();

  // ── Inject token so the app sees us as logged in ───────────────────────
  await page.goto(BASE);
  await page.evaluate((tok) => {
    localStorage.setItem('access_token', tok);
    localStorage.setItem('token', tok);
    // Try both common key names React apps use
    Object.keys(localStorage).forEach(k => { if (k.toLowerCase().includes('auth') || k.toLowerCase().includes('jwt')) console.log('LS key:', k); });
  }, TOKEN);

  await page.reload();
  await page.waitForTimeout(2000);
  await shot(page, '01_after_token_inject');
  console.log('URL after reload:', page.url());

  // ── Navigate to Settings / Calendar ───────────────────────────────────
  // Try direct nav first
  await page.goto(`${BASE}/settings`);
  await page.waitForTimeout(1500);
  await shot(page, '02_settings_page');
  console.log('Settings URL:', page.url());

  // Click Calendar tab if visible
  const calTab = page.locator('text=/calendar/i').first();
  if (await calTab.isVisible()) {
    await calTab.click();
    await page.waitForTimeout(1000);
    await shot(page, '03_calendar_tab');
  }

  // ── Check calendar status via API ─────────────────────────────────────
  const statusResp = await page.evaluate(async (token) => {
    const r = await fetch('/api/v1/calendar/status', {
      headers: { Authorization: `Bearer ${token}` }
    });
    return { status: r.status, body: await r.json() };
  }, TOKEN);
  console.log('\n📅 Calendar Status API:', JSON.stringify(statusResp, null, 2));

  // ── Check availability via API ────────────────────────────────────────
  const today = new Date();
  today.setDate(today.getDate() + 1);
  const dateStr = today.toISOString().split('T')[0];
  const availResp = await page.evaluate(async ({ token, date }) => {
    const r = await fetch(`/api/v1/calendar/availability?date_iso=${date}&tz=Asia%2FKolkata&count=3`, {
      headers: { Authorization: `Bearer ${token}` }
    });
    return { status: r.status, body: await r.json() };
  }, { token: TOKEN, date: dateStr });
  console.log('\n🕒 Availability for', dateStr, ':', JSON.stringify(availResp, null, 2));

  // ── Trigger a test booking via API ────────────────────────────────────
  console.log('\n📝 Triggering test booking via /api/v1/calendar/book ...');
  const slots = availResp.body?.slots || availResp.body?.free_slots || [];
  const firstSlot = slots[0];
  if (firstSlot) {
    const bookResp = await page.evaluate(async ({ token, slot }) => {
      const r = await fetch('/api/v1/calendar/book', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          slot_start_iso: slot.start,
          duration_minutes: 30,
          title: 'UI Test Booking',
          attendee_email: 'vikas.excel2011@gmail.com',
          attendee_name: 'Vikas Test',
          timezone: 'Asia/Kolkata'
        })
      });
      return { status: r.status, body: await r.json() };
    }, { token: TOKEN, slot: firstSlot });
    console.log('\n✅ Book API response:', JSON.stringify(bookResp, null, 2));
  } else {
    console.log('⚠️  No available slots returned — cannot test booking API');
    console.log('Raw availability body:', JSON.stringify(availResp.body, null, 2));
  }

  // ── Navigate to leads / campaigns to see booking UI ───────────────────
  for (const path of ['/campaigns', '/leads', '/dashboard', '/']) {
    await page.goto(`${BASE}${path}`);
    await page.waitForTimeout(1500);
    const url = page.url();
    if (!url.includes('login') && !url.includes('signin')) {
      console.log(`\n✅ Loaded authenticated page: ${url}`);
      await shot(page, `04_${path.replace('/', '') || 'home'}`);
      break;
    }
  }

  await shot(page, '05_final');
  await browser.close();
  console.log('\nDone. Check ui_*.png screenshots on the Desktop project folder.');
})();

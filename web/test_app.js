const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({ 
    executablePath: '/home/swhite/.cache/ms-playwright/chromium-1223/chrome-linux/chrome',
    headless: true 
  });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  
  const results = [];
  
  // Helper
  async function testPage(name, url, checks) {
    console.log(`\n=== Testing: ${name} ===`);
    try {
      await page.goto(url, { timeout: 10000, waitUntil: 'networkidle' });
      const errors = [];
      for (const [desc, fn] of Object.entries(checks)) {
        try {
          const result = await fn(page);
          if (result === false) {
            errors.push(desc);
            console.log(`  FAIL: ${desc}`);
          } else {
            console.log(`  PASS: ${desc}`);
          }
        } catch (e) {
          errors.push(`${desc} (${e.message})`);
          console.log(`  ERROR: ${desc} - ${e.message}`);
        }
      }
      results.push({ name, passed: Object.keys(checks).length - errors.length, failed: errors.length, errors });
    } catch (e) {
      console.log(`  PAGE LOAD ERROR: ${e.message}`);
      results.push({ name, passed: 0, failed: 1, errors: [e.message] });
    }
  }
  
  // Take screenshot helper
  async function screenshot(name) {
    await page.screenshot({ path: `/tmp/stack-test-${name}.png` });
  }

  // 1. OVERVIEW
  await testPage('Overview', 'http://localhost:8080', {
    'Page loads': async (p) => (await p.title()) === 'Stack',
    'Has nav items': async (p) => (await p.locator('nav button').count()) > 5,
    'Shows running count': async (p) => await p.locator('text=running').first().isVisible(),
    'Has Overview heading': async (p) => await p.locator('text=Overview').first().isVisible(),
  });
  await screenshot('overview');

  // 2. MODEL CATALOG
  await testPage('Model Catalog', 'http://localhost:8080', {
    'Nav to catalog': async (p) => { await p.locator('nav button:has-text("Models")').click(); await p.waitForTimeout(500); return true; },
    'Shows model cards': async (p) => (await p.locator('text=Whisper').count()) > 0,
  });
  await screenshot('catalog');

  // 3. CHAT VIEW
  await testPage('Chat', 'http://localhost:8080', {
    'Nav to chat': async (p) => { await p.locator('nav button:has-text("Chat")').click(); await p.waitForTimeout(500); return true; },
    'Has mode toggle': async (p) => await p.locator('text=Thinking').first().isVisible(),
    'Has Fast mode': async (p) => await p.locator('text=Fast').first().isVisible(),
    'Has textarea': async (p) => (await p.locator('textarea').count()) > 0,
    'Has Send button': async (p) => await p.locator('button:has-text("Send")').first().isVisible(),
    'Has New Chat button': async (p) => await p.locator('button:has-text("New Chat"), button:has-text("New")').first().isVisible().catch(() => false) || (await p.locator('text=New Chat').count()) > 0,
    'Has Save as Template': async (p) => await p.locator('text=Save as Template').first().isVisible(),
  });
  await screenshot('chat');

  // 4. VOICE CHAT
  await testPage('Voice Chat', 'http://localhost:8080', {
    'Nav to voice chat': async (p) => { await p.locator('nav button:has-text("Voice Chat")').click(); await p.waitForTimeout(500); return true; },
    'Shows Voice Chat heading': async (p) => await p.locator('text=Voice Chat').first().isVisible(),
    'Has push-to-talk button': async (p) => (await p.locator('button:has(svg)').count()) > 0,
    'Has status lights': async (p) => await p.locator('text=Whisper').first().isVisible(),
  });
  await screenshot('voicechat');

  // 5. VOICE STUDIO
  await testPage('Voice Studio', 'http://localhost:8080', {
    'Nav to voice': async (p) => { await p.locator('nav button:has-text("Voice")').click(); await p.waitForTimeout(500); return true; },
    'Has Synthesize tab': async (p) => await p.locator('text=Synthesize').first().isVisible(),
    'Has Presets tab': async (p) => await p.locator('text=Presets').first().isVisible(),
    'Has History tab': async (p) => await p.locator('text=History').first().isVisible(),
    'Has Tools tab': async (p) => await p.locator('text=Tools').first().isVisible(),
  });
  await screenshot('voicestudio');

  // 6. MUSIC
  await testPage('Music', 'http://localhost:8080', {
    'Nav to music': async (p) => { await p.locator('nav button:has-text("Music")').click(); await p.waitForTimeout(500); return true; },
    'Music wizard loads': async (p) => (await p.locator('text=Music').count()) > 0,
  });
  await screenshot('music');

  // 7. PLANNER
  await testPage('Resource Planner', 'http://localhost:8080', {
    'Nav to planner': async (p) => { await p.locator('nav button:has-text("Planner")').click(); await p.waitForTimeout(500); return true; },
    'Planner loads': async (p) => (await p.locator('text=Planner, text=Resource').count()) > 0,
  });
  await screenshot('planner');

  // 8. ACTIVITY
  await testPage('Activity', 'http://localhost:8080', {
    'Nav to activity': async (p) => { await p.locator('nav button:has-text("Activity")').click(); await p.waitForTimeout(500); return true; },
    'Activity view loads': async (p) => (await p.locator('text=Activity').count()) > 0,
  });
  await screenshot('activity');

  // 9. TEMPLATES/LIBRARY
  await testPage('Library', 'http://localhost:8080', {
    'Nav to library': async (p) => { await p.locator('nav button:has-text("Library")').click(); await p.waitForTimeout(500); return true; },
    'Library loads': async (p) => (await p.locator('text=Template, text=Library').count()) > 0,
  });
  await screenshot('library');

  // 10. HELP
  await testPage('Help', 'http://localhost:8080', {
    'Nav to help': async (p) => { await p.locator('nav button:has-text("Help")').click(); await p.waitForTimeout(500); return true; },
    'Help loads': async (p) => (await p.locator('text=Help').count()) > 0,
    'Has search input': async (p) => (await p.locator('input[placeholder*="earch"], input[type="text"]').count()) > 0,
  });
  await screenshot('help');

  // 11. SETTINGS
  await testPage('Settings', 'http://localhost:8080', {
    'Nav to settings': async (p) => { await p.locator('nav button:has-text("Settings")').click(); await p.waitForTimeout(500); return true; },
    'Settings loads': async (p) => (await p.locator('text=Settings, text=Config').count()) > 0,
  });
  await screenshot('settings');

  // 12. DARK MODE TOGGLE
  await testPage('Dark Mode', 'http://localhost:8080', {
    'Toggle dark mode': async (p) => { 
      const toggleBtn = p.locator('button:has-text("☾"), button:has-text("☀")').first();
      await toggleBtn.click(); 
      await p.waitForTimeout(300);
      return true;
    },
    'Dark class on html': async (p) => {
      const cls = await p.evaluate(() => document.documentElement.className);
      return cls.includes('dark');
    },
  });
  await screenshot('darkmode');

  // Summary
  console.log('\n========== TEST SUMMARY ==========');
  let totalPassed = 0, totalFailed = 0;
  for (const r of results) {
    const icon = r.failed === 0 ? '✓' : '✗';
    console.log(`  ${icon} ${r.name}: ${r.passed} passed, ${r.failed} failed`);
    if (r.errors.length > 0) {
      for (const e of r.errors) console.log(`      - ${e}`);
    }
    totalPassed += r.passed;
    totalFailed += r.failed;
  }
  console.log(`\n  TOTAL: ${totalPassed} passed, ${totalFailed} failed`);

  await browser.close();
  process.exit(totalFailed > 0 ? 1 : 0);
})();

// Run with Playwright available to Node using node tests/explorer/test_arcade_catalog.cjs
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

const assets = path.resolve(__dirname, '../../gamedb/explorer/assets');
const origin = 'http://catalog.test';
const source = { name: 'Arcade', url: '/archive' };
const summary = {
  makers: { sega: 'Sega', capcom: 'Capcom', pinball: 'Pinball' },
  generations: { '8bit': 'Early & 8-bit', advanced: 'Scaling & late 2D' },
  otherMachines: ['pinball'],
  wordmarks: {
    'sega:advanced': { board: 'superscaler', logos: [], caption: 'Super Scaler' },
    superscaler: { logos: [], caption: 'Super Scaler' }, segasystem32: { logos: ['segasystem32'] },
    cps3: { logos: ['cps3'] }, capcom: { logos: ['capcom'] },
  },
  boards: [
    { id: 'system1', maker: 'sega', generation: '8bit', label: 'System 1 / 2' },
    { id: 'superscaler', maker: 'sega', generation: 'advanced', label: 'Super Scaler' },
    { id: 'segasystem32', maker: 'sega', generation: 'advanced', label: 'System 32' },
    { id: 'cps3', maker: 'capcom', generation: 'advanced', label: 'CPS-3' },
    { id: 'pinball-8bit', maker: 'pinball', generation: '8bit', label: 'Early & 8-bit' },
  ],
};
const games = summary.boards.map(({ id, label }, index) => ({
  key: String(index).repeat(32), board: id, hardware: [label], family: ['flicky', 'aburner2', 'orunners', 'sfiii', 'pin'][index],
  title: ['Flicky', 'After Burner II', 'OutRunners', 'Street Fighter III', 'Pinball'][index],
  aliases: [], genres: [], releases: [], gallery: [],
}));
const editions = ['MAME', 'FBNeo'].map((label, index) => ({
  label, title: 'After Burner II', url: '/software/' + (index + 1) + '-' + String(index).repeat(32),
  fields: { Manufacturer: ['Sega'] },
}));
const art = '/system-icons/arcade-logo-arcade.png';
const releases = [
  { market: 'World', titles: ['After Burner II'], setName: 'aburner2', parent: true,
    sources: [{ url: editions[0].url, label: 'MAME:1', installSignature: '1'.repeat(32) },
      { url: editions[1].url, label: 'FBNeo:1' }] },
  { market: 'Japan', titles: ['After Burner II (Japan)'], setName: 'aburner2j',
    sources: [{ url: editions[0].url, label: 'MAME:1' }] },
];
Object.assign(games[1], {
  setNames: releases.map(r => r.setName), releaseCount: releases.length, aliases: [{ title: 'After Burner 2' }],
  cover: { preview: '/unavailable-art' }, coverAlternative: { preview: art },
});
const gallery = ['flyer', 'snap', 'cabinet', 'marquee', 'panel', 'title'].map(kind =>
  ({ kind, label: kind, url: kind === 'marquee' ? '/unavailable-art' : art }));

async function testArcade() {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => {
      const { origin: host, pathname, searchParams } = new URL(route.request().url());
      if (host !== origin) return route.abort();
      if (pathname === '/api/arcade-retail') {
        const key = searchParams.get('game');
        const payload = key ? { game: { ...games.find(g => g.key === key), releases, editions, gallery } } : { games, summary };
        return route.fulfill({ json: { source, ...payload } });
      }
      if (pathname === '/unavailable-art') return route.fulfill({ status: 404 });
      const file = pathname === '/catalog/arcade' ? 'retail.html' : pathname;
      return route.fulfill({ path: path.join(assets, file) });
    });
    const cards = page.locator('a.snes-game');
    await page.goto(origin + '/catalog/arcade?maker=sega&generation=advanced');
    await cards.first().waitFor();
    assert.equal(await cards.count(), 2);
    assert.equal(await page.locator('#snes-title strong').innerText(), 'Super Scaler');
    await page.selectOption('#snes-hardware', 'segasystem32');
    assert.equal(await page.locator('#snes-title img').getAttribute('src'), '/system-icons/arcade-logo-segasystem32.png');
    assert.match(await cards.innerText(), /OutRunners/);
    // Board links from the original CPU-based grouping still select the right games.
    await page.goto(origin + '/catalog/arcade?maker=sega&generation=16bit&hardware=superscaler');
    assert.match(await cards.innerText(), /After Burner II/);
    assert.equal(await page.inputValue('#arcade-generation'), 'advanced');
    assert.equal(await page.locator('#snes-title strong').innerText(), 'Super Scaler');
    await page.fill('#snes-search', 'After Burner 2');
    await page.waitForURL(url => url.searchParams.get('q') === 'After Burner 2');
    assert.match(await cards.innerText(), /2 sets/);
    await page.fill('#snes-search', 'aburner2j');
    await page.waitForURL(url => url.searchParams.get('q') === 'aburner2j');
    await cards.locator('img[src="' + art + '"]').waitFor();
    const browseUrl = page.url();
    await cards.click();
    await page.locator('#snes-detail').waitFor();
    assert.deepEqual(await page.locator('details a').evaluateAll(as => as.map(a => a.pathname)), editions.map(e => e.url));
    const rows = page.locator('.arcade-releases tbody tr');
    assert.equal(await rows.count(), 2);
    assert.match(await rows.first().innerText(), /aburner2j/);
    assert.match(await rows.first().innerText(), /Clone/);
    assert.equal(await rows.last().locator('a').count(), 2);
    assert.equal(await rows.last().locator('a').first().getAttribute('href'), editions[0].url + '#releases');
    assert.equal(await rows.last().locator('button').count(), 1);
    await page.selectOption('.arcade-releases select', 'World');
    assert.equal(await rows.first().isVisible(), false);
    assert.match(await rows.last().innerText(), /Parent/);
    await page.locator('.snes-art figure[data-kind="panel"]').waitFor();
    assert.equal(await page.locator('.snes-art figure').count(), 4);
    assert.equal(await page.locator('.computer-more-images').innerText(), '+1 image');
    await page.click('#snes-back');
    await cards.waitFor();
    assert.equal(page.url(), browseUrl);
    assert.equal(await page.inputValue('#snes-hardware'), 'superscaler');
    await page.fill('#snes-search', '');
    await page.selectOption('#arcade-maker', 'capcom');
    assert.equal(await page.inputValue('#snes-hardware'), '');
    assert.equal(await page.locator('#snes-title img').getAttribute('src'), '/system-icons/arcade-logo-cps3.png');
    assert.match(await cards.innerText(), /Street Fighter III/);
    await page.selectOption('#arcade-maker', '');
    assert.equal(await cards.count(), 3);
    await page.selectOption('#arcade-generation', '8bit');
    assert.match(await cards.innerText(), /Flicky/);
    await page.selectOption('#arcade-maker', 'pinball');
    assert.match(await cards.innerText(), /Pinball/);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

testArcade().catch(error => { console.error(error); process.exitCode = 1; });

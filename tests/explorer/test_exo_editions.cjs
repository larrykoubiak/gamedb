// Run with Playwright available to Node using node tests/explorer/test_exo_editions.cjs
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

const assets = path.resolve(__dirname, '../../gamedb/explorer/assets');
const origin = 'http://catalog.test';
const work = 'a'.repeat(64);
const source = { name: 'eXo', url: '/software/exo/' + work };
const game = {
  key: work.slice(0, 32), title: 'The Casebook', sourceDetailKey: work,
  aliases: [], genres: [], hardware: ['ScummVM'], collections: ['ScummVM'],
  credits: [], year: '1994', publisher: 'Example', cover: null, gallery: [],
  releases: [], musicFormats: [], multipleSubtunes: false, editionCount: 1,
  editions: [{ title: 'Casebook', label: 'ScummVM', url: source.url, fields: { Runner: ['ScummVM'] } }],
};

async function testEditions() {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname.startsWith('/catalog/')) return route.fulfill({ path: path.join(assets, 'retail.html') });
      if (url.pathname.startsWith('/api/')) {
        const payload = url.searchParams.has('game')
          ? { game, soundtracks: [] }
          : { games: [game], summary: { markets: {}, games: 1, editions: 1, gamesWithArtwork: 0 } };
        return route.fulfill({ json: { source, ...payload } });
      }
      if (/^\/(?:vgm\/)?[\w-]+\.(js|css)$/.test(url.pathname)) {
        return route.fulfill({ path: path.join(assets, url.pathname) });
      }
      return route.fulfill({ status: 204 });
    });
    for (const platform of ['exoscummvm', 'exodos', 'exowin9x', 'ibmpc']) {
      await page.goto(origin + '/catalog/' + platform);
      await page.locator('a.snes-game').first().click({ timeout: 5000 });
      const link = page.getByRole('link', { name: 'Casebook · eXo', exact: true });
      assert.equal(await link.getAttribute('href', { timeout: 5000 }), source.url);
      assert.equal(await link.evaluate(a => a.href), origin + source.url);
      await page.reload();
      await link.waitFor({ timeout: 5000 });
      assert.equal(await page.getByText('Edition details').count(), 1);
      assert.deepEqual(errors, []);
    }
  } finally {
    await browser.close();
  }
}

testEditions().catch(error => { console.error(error); process.exitCode = 1; });

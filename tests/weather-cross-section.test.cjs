const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');

const html = fs.readFileSync('mapa-cr-3d.html', 'utf8');

test('HTML obsahuje stavový prvek a kontejner vertikálního řezu', () => {
  assert.match(html, /id="weatherVortexSectionStatus"/);
  assert.match(html, /id="weatherVortexSectionChart"/);
});

test('vykreslovací funkce řezu je definována a ověřuje dostupné body', () => {
  assert.match(html, /function renderAtmosphericCrossSection\(features\)/);
  assert.match(html, /Čekám na meteorologické body/);
  assert.match(html, /Nedostatek bodů pro západo-východní řez/);
});

test('applyHour vykresluje vertikální řez před analytickými grafy', () => {
  const start = html.indexOf('function applyHour()');
  assert.notEqual(start, -1, 'applyHour musí existovat');
  const end = html.indexOf('\n}', start);
  const body = html.slice(start, end === -1 ? undefined : end);
  const section = body.indexOf('renderAtmosphericCrossSection(features.slice(0,grid.length))');
  const analytics = body.indexOf('renderAnalytics()');
  assert.notEqual(section, -1, 'řez musí být vykreslen');
  assert.notEqual(analytics, -1, 'analytické grafy musí být vykresleny');
  assert.ok(section < analytics, 'řez musí být vykreslen před analytickými grafy');
});

test('chyba řezu je zachycena a zobrazí uživatelské hlášení', () => {
  assert.match(html, /catch\(sectionError\)/);
  assert.match(html, /Chyba vykreslení profilu/);
  assert.match(html, /Vertikální profil se nepodařilo vykreslit/);
});

test('načítání a nedostupnost předpovědi aktualizují stav řezu', () => {
  assert.match(html, /Načítám meteorologická data…/);
  assert.match(html, /Předpověď nedostupná/);
  assert.match(html, /Vertikální profil čeká na obnovení meteorologických dat/);
});

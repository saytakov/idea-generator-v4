// Макет Google Apps Script для проверки gateway/Code.gs (используют gateway_test.js и gateway_server.js).
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const CODE = fs.readFileSync(path.join(__dirname, '..', 'gateway', 'Code.gs'), 'utf8');
const KEY = 'a'.repeat(40);
const KEY2 = 'b'.repeat(40);

function makeSheet(init) {
  const sh = {
    grid: (init || []).map(r => r.slice()),
    maxRows: Math.max(1000, (init || []).length),
    maxCols: Math.max(26, ...(init || []).map(r => r.length)),
    fmt: {},
    frozen: 0,
    copied: 0,
    cleared: 0,
  };
  sh.getLastRow = () => {
    for (let i = sh.grid.length - 1; i >= 0; i--) if (sh.grid[i].some(v => v !== '' && v !== undefined)) return i + 1;
    return 0;
  };
  sh.getMaxRows = () => sh.maxRows;
  sh.getMaxColumns = () => sh.maxCols;
  sh.insertRowsAfter = (after, n) => {
    while (sh.grid.length < after) sh.grid.push([]);
    sh.grid.splice(after, 0, ...Array.from({ length: n }, () => []));
    sh.maxRows += n;
  };
  sh.deleteRows = (from, n) => { sh.grid.splice(from - 1, n); sh.maxRows -= n; };
  sh.insertColumnsAfter = (after, n) => { sh.maxCols += n; };
  sh.setFrozenRows = n => { sh.frozen = n; };
  sh.getRange = (r, c, nr, nc) => ({
    getDisplayValues: () => Array.from({ length: nr }, (_, i) =>
      Array.from({ length: nc }, (_, j) => {
        const v = (sh.grid[r - 1 + i] || [])[c - 1 + j];
        return v === undefined ? '' : String(v);
      })),
    setValues: vals => {
      if (sh.failNext) { sh.failNext = false; throw new Error('сбой записи'); }
      assert.strictEqual(vals.length, nr);
      vals.forEach((row, i) => {
        assert.strictEqual(row.length, nc);
        while (sh.grid.length < r + i) sh.grid.push([]);
        row.forEach((v, j) => {
          const cell = `${r + i},${c + j}`;
          let stored = v;
          // макет: без текстового формата строка «=…» превратилась бы в формулу
          if (typeof v === 'string' && v.startsWith('=') && sh.fmt[cell] !== '@') stored = 'ФОРМУЛА:' + v;
          sh.grid[r - 1 + i][c - 1 + j] = stored;
        });
        for (let k = 0; k < sh.grid[r - 1 + i].length; k++) if (sh.grid[r - 1 + i][k] === undefined) sh.grid[r - 1 + i][k] = '';
      });
    },
    setNumberFormat: f => { for (let i = 0; i < nr; i++) for (let j = 0; j < nc; j++) sh.fmt[`${r + i},${c + j}`] = f; },
    clearFormat: () => { sh.cleared++; },
    copyTo: () => { sh.copied++; },
    setFontWeight: () => {},
  });
  return sh;
}

function header(prefix, n) { return Array.from({ length: n }, (_, i) => prefix + (i + 1)); }
const H = { base: header('Б', 28), old: header('С', 22), drafts: header('Ч', 42), reg: header('Р', 8) };

function make(opts) {
  opts = opts || {};
  const HH = opts.headers || H;
  const books = {
    MAIN: { 'База идей': makeSheet([HH.base, ...(opts.baseRows || [])]), 'Старая база идей': makeSheet([HH.old, ...(opts.oldRows || [])]) },
    DRAFTS: { 'Черновики': makeSheet([HH.drafts, ...(opts.draftRows || [])]), 'Реестр': makeSheet([HH.reg, ...(opts.registryRows || [])]) },
  };
  if (opts.noDrafts) delete books.DRAFTS['Черновики'];
  if (opts.emptyService) { books.DRAFTS['Черновики'] = makeSheet([]); books.DRAFTS['Реестр'] = makeSheet([]); }
  if (opts.partialDrafts) books.DRAFTS['Черновики'] = makeSheet([HH.drafts.slice(0, opts.partialDrafts)]);
  const ids = { 'id-main': books.MAIN, 'id-drafts': books.DRAFTS };
  const props = { KEYS: JSON.stringify({ [KEY]: 'Анна', [KEY2]: 'Борис' }), MAIN_ID: 'id-main', DRAFTS_ID: 'id-drafts' };
  if (opts.registryId) { props.REGISTRY_ID = opts.registryId; ids[opts.registryId] = { 'Реестр': makeSheet([H.reg]) }; books.REG = ids[opts.registryId]; }
  const cache = new Map();
  const state = { lockFails: false, locks: 0 };
  const ctx = {
    PropertiesService: { getScriptProperties: () => ({ getProperty: k => (k in props ? props[k] : null) }) },
    CacheService: { getScriptCache: () => ({ get: k => cache.get(k) || null, put: (k, v) => cache.set(k, v) }) },
    LockService: { getScriptLock: () => ({
      waitLock: () => { if (state.lockFails) throw new Error('timeout'); state.locks++; },
      releaseLock: () => { state.locks--; },
    }) },
    ContentService: { MimeType: { JSON: 'json' }, createTextOutput: s => ({ text: s, setMimeType() { return this; } }) },
    Utilities: { sleep: () => {}, formatDate: () => '11.12.2026 10:00:00' },
    SpreadsheetApp: {
      CopyPasteType: { PASTE_FORMAT: 'f', PASTE_DATA_VALIDATION: 'v', PASTE_CONDITIONAL_FORMATTING: 'c' },
      flush: () => {},
      openById: id => {
        const b = ids[id];
        if (!b) throw new Error('нет доступа');
        return {
          getSheetByName: n => b[n] || null,
          insertSheet: n => { b[n] = makeSheet([]); return b[n]; },
        };
      },
    },
  };
  vm.createContext(ctx);
  vm.runInContext(CODE, ctx);
  const call = body => JSON.parse(ctx.doPost({ postData: { contents: JSON.stringify(body) } }).text);
  return { books, call, state, ctx, props };
}


module.exports = { make, H, header, KEY, KEY2 };

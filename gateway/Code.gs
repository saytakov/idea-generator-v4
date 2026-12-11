/**
 * Шлюз «Автогенератор идей v4» — веб-приложение Google Apps Script.
 *
 * Через него программа tools/tables.py читает основную таблицу и пишет в служебные.
 * Развёртывание и настройка — docs/gateway-setup.md, формат запросов — docs/gateway-api.md.
 *
 * Защита (она здесь, в коде, а главная — в правах аккаунта-робота: в основной таблице у него
 * только «Читатель», так что Google не даст изменить её, даже если в коде ошибка):
 *  1. Каждый запрос несёт личный ключ креатора; ключи лежат в свойствах скрипта (KEYS).
 *  2. Адресов таблиц в запросе нет: они берутся из свойств скрипта (MAIN_ID, DRAFTS_ID, REGISTRY_ID).
 *  3. Читать можно только «Базу идей», «Старую базу идей» и «Реестр»; писать — только в «Черновики»,
 *     «Реестр» и «Журнал» служебных таблиц.
 *  4. Запись идёт под блокировкой; перед записью сверяется шапка; в одном запросе не больше MAX_ROWS строк.
 *  5. Повторный запрос с тем же номером не пишет строки второй раз.
 *  6. Значения пишутся как текст: «=ФОРМУЛА» из чужой веб-страницы не выполнится.
 *  7. Каждая запись попадает в лист «Журнал».
 */

var VERSION = '4.0';
var MAX_ROWS = 50;
var MAX_READ_ROWS = 200;
var MIN_KEY_LENGTH = 24;
var LOCK_WAIT_MS = 30000;
var CACHE_SECONDS = 21600;
var TZ = 'Europe/Moscow';

var SHEET_BASE = 'База идей';
var SHEET_OLD = 'Старая база идей';
var SHEET_DRAFTS = 'Черновики';
var SHEET_REGISTRY = 'Реестр';
var SHEET_JOURNAL = 'Журнал';
var JOURNAL_HEADER = ['Время (МСК)', 'Кто', 'Действие', 'Лист', 'Строк', 'Номер запроса'];

// Сколько столбцов нужно с каждого листа (A…AB, A…V, A…H, A…AP).
var WIDTH = {};
WIDTH[SHEET_BASE] = 28;
WIDTH[SHEET_OLD] = 22;
WIDTH[SHEET_REGISTRY] = 8;
WIDTH[SHEET_DRAFTS] = 42;

var READABLE = [SHEET_BASE, SHEET_OLD, SHEET_REGISTRY];
var HEADER_SHEETS = [SHEET_BASE, SHEET_OLD, SHEET_DRAFTS, SHEET_REGISTRY];
var WRITABLE_HEADERS = [SHEET_DRAFTS, SHEET_REGISTRY];

function GatewayError(code, message) {
  this.code = code;
  this.message = message;
}

// ---------- точки входа ----------

function doPost(e) {
  return respond(handle(e));
}

function doGet(e) {
  return respond({ ok: false, code: 'method', error: 'Шлюз принимает только запросы POST.' });
}

function respond(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function handle(e) {
  try {
    var req = parseRequest(e);
    var who = authorize(req.key);
    switch (req.action) {
      case 'ping': return actionPing(who);
      case 'headers': return actionHeaders();
      case 'read': return actionRead(req);
      case 'write_drafts': return actionWrite(req, who, SHEET_DRAFTS, 'top');
      case 'append_registry': return actionWrite(req, who, SHEET_REGISTRY, 'end');
      case 'write_headers': return actionWriteHeaders(req, who);
      default: throw new GatewayError('bad_request', 'Неизвестное действие: ' + String(req.action).slice(0, 40));
    }
  } catch (err) {
    if (err instanceof GatewayError) return { ok: false, code: err.code, error: err.message };
    return { ok: false, code: 'internal', error: 'Внутренняя ошибка шлюза: ' + (err && err.message ? err.message : err) };
  }
}

// ---------- запрос и ключи ----------

function parseRequest(e) {
  var raw = e && e.postData && e.postData.contents;
  if (!raw) throw new GatewayError('bad_request', 'Пустой запрос.');
  var req;
  try {
    req = JSON.parse(raw);
  } catch (x) {
    throw new GatewayError('bad_request', 'Запрос не разобрался как JSON.');
  }
  if (!req || typeof req !== 'object' || Array.isArray(req)) throw new GatewayError('bad_request', 'Запрос должен быть объектом.');
  return req;
}

function prop(name) {
  return PropertiesService.getScriptProperties().getProperty(name);
}

function authorize(key) {
  var keys;
  try {
    keys = JSON.parse(prop('KEYS') || '{}');
  } catch (x) {
    throw new GatewayError('config', 'В свойствах скрипта KEYS не JSON. Исправьте по docs/gateway-setup.md.');
  }
  var who = (typeof key === 'string' && key.length >= MIN_KEY_LENGTH && Object.prototype.hasOwnProperty.call(keys, key)) ? keys[key] : null;
  if (!who) {
    Utilities.sleep(1000); // чтобы перебор ключей не был быстрым
    throw new GatewayError('auth', 'Ключ не подошёл. Проверьте ключ в config/tables.local.yaml или попросите разработчика выдать новый.');
  }
  return String(who);
}

// ---------- таблицы ----------

function spreadsheetId(sheetName) {
  var id;
  if (sheetName === SHEET_BASE || sheetName === SHEET_OLD) id = prop('MAIN_ID');
  else if (sheetName === SHEET_REGISTRY) id = prop('REGISTRY_ID') || prop('DRAFTS_ID');
  else id = prop('DRAFTS_ID'); // «Черновики» и «Журнал»
  if (!id) throw new GatewayError('config', 'В свойствах скрипта нет адреса таблицы для листа «' + sheetName + '» (MAIN_ID, DRAFTS_ID).');
  var isMain = (sheetName === SHEET_BASE || sheetName === SHEET_OLD);
  if (!isMain && id === prop('MAIN_ID')) {
    throw new GatewayError('config', 'В свойствах скрипта адрес служебной таблицы (DRAFTS_ID или REGISTRY_ID) совпадает с MAIN_ID. Исправьте: основная таблица и служебные — разные.');
  }
  return id;
}

function openSpreadsheet(sheetName) {
  try {
    return SpreadsheetApp.openById(spreadsheetId(sheetName));
  } catch (err) {
    if (err instanceof GatewayError) throw err;
    throw new GatewayError('access', 'Таблица для листа «' + sheetName + '» не открывается: нет доступа у аккаунта-робота или неверный адрес.');
  }
}

function getSheet(sheetName, createIfMissing) {
  var ss = openSpreadsheet(sheetName);
  var sh = ss.getSheetByName(sheetName);
  if (!sh) {
    if (!createIfMissing) throw new GatewayError('no_sheet', 'В таблице нет листа «' + sheetName + '».');
    sh = ss.insertSheet(sheetName);
  }
  return sh;
}

function sheetUrl(id) {
  return 'https://docs.google.com/spreadsheets/d/' + id + '/edit';
}

function now() {
  return Utilities.formatDate(new Date(), TZ, 'dd.MM.yyyy HH:mm:ss');
}

function colIndex(letters) {
  if (typeof letters !== 'string' || !/^[A-Z]{1,2}$/.test(letters)) throw new GatewayError('bad_request', 'Неверная буква столбца: ' + String(letters).slice(0, 10));
  var n = 0;
  for (var i = 0; i < letters.length; i++) n = n * 26 + (letters.charCodeAt(i) - 64);
  return n;
}

function asText(v) {
  if (v === null || v === undefined) return '';
  if (typeof v === 'string') {
    if (v.length > 50000) throw new GatewayError('bad_request', 'Значение длиннее 50 000 знаков: в ячейку Google оно не поместится.');
    return v.replace(/\r\n?/g, '\n'); // Google хранит переводы строк как \n, иначе сверка не совпала бы
  }
  if (typeof v === 'number' || typeof v === 'boolean') return String(v);
  throw new GatewayError('bad_request', 'В строках допустимы только текст, числа и пустые значения.');
}

// ---------- действия ----------

function actionPing(who) {
  var out = { ok: true, user: who, version: VERSION, now_msk: now() };
  if (prop('DRAFTS_ID')) out.drafts_url = sheetUrl(prop('DRAFTS_ID'));
  if (prop('REGISTRY_ID')) out.registry_url = sheetUrl(prop('REGISTRY_ID'));
  return out;
}

function actionHeaders() {
  var result = [];
  HEADER_SHEETS.forEach(function (name) {
    var ss = openSpreadsheet(name);
    var sh = ss.getSheetByName(name);
    if (!sh) {
      result.push({ sheet: name, exists: false, columns: 0, header: [] });
      return;
    }
    var cols = sh.getMaxColumns();
    var n = Math.min(WIDTH[name], cols);
    var header = sh.getRange(1, 1, 1, n).getDisplayValues()[0];
    result.push({ sheet: name, exists: true, columns: cols, header: header });
  });
  return { ok: true, sheets: result };
}

function actionRead(req) {
  var name = req.sheet;
  if (READABLE.indexOf(name) < 0) throw new GatewayError('forbidden', 'Лист «' + String(name).slice(0, 40) + '» читать нельзя.');
  var sh = getSheet(name, false);
  var width = Math.min(WIDTH[name], sh.getMaxColumns());
  var wanted = null;
  if (req.columns !== undefined) {
    if (!Array.isArray(req.columns) || req.columns.length === 0) throw new GatewayError('bad_request', 'columns — непустой список букв.');
    wanted = req.columns.map(colIndex);
    wanted.forEach(function (c) {
      if (c > WIDTH[name]) throw new GatewayError('bad_request', 'Столбец за пределами листа «' + name + '».');
    });
  }
  function pick(rowValues) {
    if (!wanted) return rowValues;
    return wanted.map(function (c) { return c <= rowValues.length ? rowValues[c - 1] : ''; });
  }

  if (req.row_ranges !== undefined) {
    if (!Array.isArray(req.row_ranges) || req.row_ranges.length === 0) throw new GatewayError('bad_request', 'row_ranges — непустой список пар [с, по].');
    var total = 0;
    var rows = [];
    var last = sh.getLastRow();
    req.row_ranges.forEach(function (pair) {
      if (!Array.isArray(pair) || pair.length !== 2) throw new GatewayError('bad_request', 'Диапазон строк — пара [с, по].');
      var a = Number(pair[0]);
      var b = Number(pair[1]);
      if (!(a >= 2 && b >= a && a === Math.floor(a) && b === Math.floor(b))) throw new GatewayError('bad_request', 'Неверный диапазон строк: ' + pair.join('–') + ' (нужно с 2 и по возрастанию).');
      total += b - a + 1;
      if (total > MAX_READ_ROWS) throw new GatewayError('too_many', 'За один запрос можно прочитать не больше ' + MAX_READ_ROWS + ' строк.');
      var upto = Math.min(b, last);
      if (upto >= a) {
        var vals = sh.getRange(a, 1, upto - a + 1, width).getDisplayValues();
        for (var i = 0; i < vals.length; i++) rows.push({ row: a + i, values: pick(vals[i]) });
      }
      for (var r = Math.max(a, last + 1); r <= b; r++) rows.push({ row: r, values: pick(new Array(width).fill('')) });
    });
    rows.sort(function (x, y) { return x.row - y.row; });
    return { ok: true, rows: rows };
  }

  var from = req.from_row === undefined ? 2 : Number(req.from_row);
  if (!(from >= 1) || from !== Math.floor(from)) throw new GatewayError('bad_request', 'from_row — целое число от 1.');
  var lastRow = sh.getLastRow();
  if (lastRow < from) return { ok: true, first_row: from, rows: [] };
  var values = sh.getRange(from, 1, lastRow - from + 1, width).getDisplayValues().map(pick);
  return { ok: true, first_row: from, rows: values };
}

function checkRequestId(req) {
  var id = req.request_id;
  if (typeof id !== 'string' || id.length < 8 || id.length > 64 || !/^[A-Za-z0-9_.:-]+$/.test(id)) {
    throw new GatewayError('bad_request', 'Для записи нужен request_id: 8–64 знака (буквы, цифры, «-», «_», «.», «:»).');
  }
  return id;
}

function checkHeader(sh, name, header) {
  if (!Array.isArray(header) || header.length !== WIDTH[name]) {
    throw new GatewayError('bad_request', 'Для листа «' + name + '» нужна шапка из ' + WIDTH[name] + ' названий.');
  }
  var cols = sh.getMaxColumns();
  var actual = sh.getRange(1, 1, 1, Math.min(header.length, cols)).getDisplayValues()[0];
  for (var i = 0; i < header.length; i++) {
    var got = i < actual.length ? actual[i] : '';
    if (got !== header[i]) {
      throw new GatewayError('header', 'Шапка листа «' + name + '» не совпала в столбце ' + (i + 1) + ': ожидалось «' + header[i] + '», стоит «' + got + '». Ничего не записано; запустите проверку настроек.');
    }
  }
}

function withLock(fn) {
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(LOCK_WAIT_MS);
  } catch (x) {
    throw new GatewayError('busy', 'Таблица занята другой записью. Повторите через минуту.');
  }
  try {
    return fn();
  } finally {
    lock.releaseLock();
  }
}

function actionWrite(req, who, name, mode) {
  var requestId = checkRequestId(req);
  var rows = req.rows;
  if (!Array.isArray(rows) || rows.length === 0) throw new GatewayError('bad_request', 'rows — непустой список строк.');
  if (rows.length > MAX_ROWS) throw new GatewayError('too_many', 'За один запрос можно записать не больше ' + MAX_ROWS + ' строк.');
  var width = WIDTH[name];
  var clean = rows.map(function (row, i) {
    if (!Array.isArray(row) || row.length !== width) {
      throw new GatewayError('bad_request', 'Строка ' + (i + 1) + ': нужно ' + width + ' значений, пришло ' + (Array.isArray(row) ? row.length : 'не список') + '.');
    }
    return row.map(asText);
  });

  return withLock(function () {
    var cache = CacheService.getScriptCache();
    var cacheKey = 'req:' + name + ':' + requestId;
    var seen = cache.get(cacheKey);
    if (seen) {
      var prev = JSON.parse(seen);
      prev.repeat = true;
      return prev;
    }
    var sh = getSheet(name, false);
    checkHeader(sh, name, req.header);

    var n = clean.length;
    var first;
    var inserted = false;
    var range;
    try {
      if (mode === 'top') {
        sh.insertRowsAfter(1, n);
        inserted = true;
        first = 2;
      } else {
        first = sh.getLastRow() + 1;
        var need = first + n - 1 - sh.getMaxRows();
        if (need > 0) sh.insertRowsAfter(sh.getMaxRows(), need);
      }
      range = sh.getRange(first, 1, n, width);
      if (mode === 'top' && sh.getLastRow() > n + 1) {
        // оформление, выпадающие списки и условное форматирование — как у строки, которая была второй
        var model = sh.getRange(n + 2, 1, 1, width);
        model.copyTo(range, SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
        model.copyTo(range, SpreadsheetApp.CopyPasteType.PASTE_DATA_VALIDATION, false);
        model.copyTo(range, SpreadsheetApp.CopyPasteType.PASTE_CONDITIONAL_FORMATTING, false);
      } else {
        range.clearFormat();
      }
      range.setNumberFormat('@'); // всё — текст, формулы не выполняются
      range.setValues(clean);
      SpreadsheetApp.flush();
    } catch (err) {
      if (inserted) {
        try { sh.deleteRows(2, n); } catch (x) { /* пустые строки останутся — их видно */ }
      }
      throw err;
    }

    var result = { ok: true, sheet: name, first_row: first, count: n };
    var back = sh.getRange(first, 1, n, width).getDisplayValues();
    var bad = null;
    for (var i = 0; i < n && !bad; i++) {
      for (var j = 0; j < width; j++) {
        if (back[i][j] !== clean[i][j]) { bad = [i + 1, j + 1]; break; }
      }
    }
    if (bad) {
      // строки уже в таблице: запоминаем запрос, чтобы повтор не вставил их второй раз
      var failed = { ok: false, code: 'verify', error: 'Строки записаны в ' + first + '–' + (first + n - 1) + ' листа «' + name + '», но сверка не совпала (строка ' + bad[0] + ', столбец ' + bad[1] + '). Проверьте лист вручную; повторять запись не нужно.' };
      cache.put(cacheKey, JSON.stringify(failed), CACHE_SECONDS);
      journal(who, 'ОШИБКА СВЕРКИ ' + (mode === 'top' ? 'вставка' : 'дописывание'), name, n, requestId);
      return failed;
    }
    cache.put(cacheKey, JSON.stringify(result), CACHE_SECONDS);
    journal(who, mode === 'top' ? 'вставка под шапку' : 'дописывание в конец', name, n, requestId);
    return result;
  });
}

function actionWriteHeaders(req, who) {
  var name = req.sheet;
  if (WRITABLE_HEADERS.indexOf(name) < 0) throw new GatewayError('forbidden', 'Шапку можно записывать только в «' + SHEET_DRAFTS + '» и «' + SHEET_REGISTRY + '».');
  var header = req.header;
  if (!Array.isArray(header) || header.length !== WIDTH[name]) {
    throw new GatewayError('bad_request', 'Для листа «' + name + '» нужна шапка из ' + WIDTH[name] + ' названий.');
  }
  header = header.map(asText);
  var requestId = checkRequestId(req);

  return withLock(function () {
    var sh = getSheet(name, true);
    var cols = sh.getMaxColumns();
    var actual = sh.getRange(1, 1, 1, Math.min(header.length, cols)).getDisplayValues()[0].slice();
    while (actual.length && actual[actual.length - 1] === '') actual.pop();
    for (var i = 0; i < actual.length; i++) {
      if (actual[i] !== header[i]) {
        throw new GatewayError('header_mismatch', 'Шапка листа «' + name + '» не совпала в столбце ' + (i + 1) + ': ожидалось «' + header[i] + '», стоит «' + actual[i] + '». Ничего не менял.');
      }
    }
    if (actual.length === header.length) return { ok: true, sheet: name, action: 'same', written: [] };
    if (cols < header.length) sh.insertColumnsAfter(cols, header.length - cols);
    var tail = header.slice(actual.length);
    var range = sh.getRange(1, actual.length + 1, 1, tail.length);
    range.setNumberFormat('@');
    range.setValues([tail]);
    if (actual.length === 0) {
      sh.setFrozenRows(1);
      sh.getRange(1, 1, 1, header.length).setFontWeight('bold');
    }
    journal(who, actual.length === 0 ? 'запись шапки' : 'дописывание шапки', name, tail.length, requestId);
    return { ok: true, sheet: name, action: actual.length === 0 ? 'written' : 'extended', from_column: actual.length + 1, written: tail };
  });
}

function journal(who, action, sheetName, count, requestId) {
  try {
    var sh = getSheet(SHEET_JOURNAL, true);
    var width = JOURNAL_HEADER.length;
    if (sh.getLastRow() === 0) {
      sh.getRange(1, 1, 1, width).setValues([JOURNAL_HEADER]);
      sh.setFrozenRows(1);
    }
    var row = sh.getLastRow() + 1;
    if (row > sh.getMaxRows()) sh.insertRowsAfter(sh.getMaxRows(), 1);
    sh.getRange(row, 1, 1, width).setValues([[now(), who, action, sheetName, count, requestId]]);
  } catch (x) {
    // журнал не должен ронять запись
  }
}

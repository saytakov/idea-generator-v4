// Локальный шлюз для проверок tools/tables.py: настоящий gateway/Code.gs на макете таблиц.
// Запуск: node tests/gateway_server.js <файл-настройки.json>; первой строкой печатает порт.
// Как у Google, ответ на POST — перенаправление 302, а JSON отдаётся по второму адресу (GET).
// Служебные адреса: GET /__state — содержимое листов; POST /__fail?n=2 — следующие n запросов получат 503.
const fs = require('fs');
const http = require('http');
const { make, KEY } = require('./gateway_mock');

const seed = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const g = make(seed);
const stored = new Map();
let failures = 0;
let counter = 0;

const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  if (req.method === 'GET' && url.pathname === '/__state') {
    const dump = {};
    for (const [bk, sheets] of Object.entries(g.books)) for (const [n, sh] of Object.entries(sheets)) dump[`${bk}/${n}`] = sh.grid;
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    return res.end(JSON.stringify(dump));
  }
  if (req.method === 'POST' && url.pathname === '/__fail') { failures = Number(url.searchParams.get('n') || 1); return res.end('ok'); }
  if (req.method === 'GET' && url.pathname.startsWith('/echo/')) {
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    return res.end(stored.get(url.pathname) || '{}');
  }
  if (req.method === 'POST' && url.pathname === '/macros/s/test/exec') {
    const chunks = [];
    req.on('data', c => chunks.push(c));
    req.on('end', () => {
      if (failures > 0) { failures--; res.statusCode = 503; return res.end('занято'); }
      const body = Buffer.concat(chunks).toString('utf8');
      const out = g.ctx.doPost({ postData: { contents: body } }).text;
      const id = '/echo/' + (++counter);
      stored.set(id, out);
      res.statusCode = 302;
      res.setHeader('Location', 'http://127.0.0.1:' + server.address().port + id);
      res.end();
    });
    return;
  }
  res.statusCode = 404;
  res.end('нет такой страницы');
});
server.listen(0, '127.0.0.1', () => { console.log(server.address().port); console.log('KEY=' + KEY); });

// node shot2.js <html> <png> <scale>: picture of the figure, and a check that no text leaves its box
const {chromium} = require('playwright');
(async () => { const [,, html, png, dsf] = process.argv; const b = await chromium.launch(); const p = await b.newPage({viewport:{width:1500,height:1000}, deviceScaleFactor:+dsf||1});
await p.goto('file://' + html); await p.waitForTimeout(300);
const bad = await p.evaluate(() => { const out = []; for (const g of document.querySelectorAll('g.box')) { const r = g.querySelector('rect').getBoundingClientRect(); let last = null;
  for (const t of g.querySelectorAll('text')) { const q = t.getBoundingClientRect(); if (q.right > r.right - 6 || q.bottom > r.bottom - 1) out.push('leaves box: ' + t.textContent);
    if (last && q.top < last.bottom - 3 && q.left < last.right && q.right > last.left) out.push('overlap: ' + t.textContent); last = q; } } return out; });
console.log(bad.length ? bad.join('\n') : 'all texts fit'); await (await p.$('svg')).screenshot({path: png}); await b.close(); })();

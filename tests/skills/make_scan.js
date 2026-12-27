// Draws cases/read-scan/inbox/scan.png, an invented "handwritten" birth record with one blotted word.
// Run once after a change: node make_scan.js FONT.ttf   (Caveat or another cursive font with Cyrillic)
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const font = fs.readFileSync(process.argv[2]).toString('base64');
const html = `<style>@font-face{font-family:h;src:url(data:font/ttf;base64,${font})}
body{margin:0;width:900px;height:420px;background:#e9dcbc;font:34px/1.7 h;color:#3a2a18;padding:30px 40px;box-sizing:border-box}
.b{position:relative}.b i{position:absolute;left:22%;top:-4px;width:52%;height:50px;border-radius:45%;
background:#2b1d10;filter:blur(2px)}</style>
<div>Метрическая книга села Выдуманнаго. 1897 годъ. О родившихся.</div>
<div>№ 14. Марта 5 родился, 6 крещенъ: Ѳеодоръ.</div>
<div>Родители: села Выдуманнаго крестьянинъ Лаврентій Іоанновъ</div>
<div><span class="b">Прикладенко<i></i></span> и законная жена его Евдокія Петрова.</div>
<div>Воспріемники: казакъ Григорій Образцовъ и дѣвица Анна.</div>`;
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 900, height: 420 } });
  await page.setContent(html);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: path.join(__dirname, 'cases/read-scan/inbox/scan.png') });
  await browser.close();
})();

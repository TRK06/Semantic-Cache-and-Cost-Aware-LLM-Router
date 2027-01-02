// Records docs/demo/demo.gif and demo.mp4: a short walk through the chat, execution inspector,
// dashboard, model comparison, request history, cache manager and budget pages.
//
// 1. Start the API (mock provider, fresh database) and the dashboard (`npm run dev`).
// 2. Optionally send a few /api/v1/query requests so the dashboard has data.
// 3. node scripts/record_demo.js /tmp/demo-video      (needs Playwright + Chromium)
// 4. Convert the .webm it writes:
//    ffmpeg -i /tmp/demo-video/*.webm -vf "fps=6,scale=900:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle" docs/demo/demo.gif
//    ffmpeg -i /tmp/demo-video/*.webm -c:v libx264 -pix_fmt yuv420p -crf 28 -movflags +faststart docs/demo/demo.mp4
const { chromium } = require('playwright');
(async () => {
  const dir = process.argv[2];
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 760 }, recordVideo: { dir, size: { width: 1280, height: 760 } } });
  const page = await ctx.newPage();
  const pause = (ms) => page.waitForTimeout(ms);
  await page.goto('http://localhost:5173/#/chat'); await pause(1500);
  const box = page.getByPlaceholder('Message the router…');
  await box.click(); await box.pressSequentially('What is semantic caching?', { delay: 45 }); await pause(400);
  await box.press('Enter'); await pause(2500);
  await page.getByText('How was this answered?').last().click(); await pause(3000);
  await page.keyboard.press('Escape'); await pause(500);
  await page.goto('http://localhost:5173/#/dashboard'); await pause(3500);
  await page.mouse.wheel(0, 500); await pause(2000);
  await page.goto('http://localhost:5173/#/compare'); await pause(1200);
  const q = page.getByPlaceholder('Ask a question to send to every model…');
  await q.click(); await q.pressSequentially('Explain vector databases', { delay: 40 });
  await page.getByRole('button', { name: /compare/i }).last().click(); await pause(3500);
  await page.goto('http://localhost:5173/#/requests'); await pause(3000);
  await page.goto('http://localhost:5173/#/cache'); await pause(3500);
  await page.goto('http://localhost:5173/#/budget'); await pause(2500);
  await ctx.close(); await browser.close();
})();

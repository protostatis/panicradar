import test from 'node:test';
import assert from 'node:assert/strict';
import { renderMarkdown } from './blogMarkdown.js';

test('markdown tables render inside a scrollable wrapper without paragraph nesting', () => {
  const html = renderMarkdown('| Asset | Weight |\n|---|---|\n| BTC | 60% |');

  assert.match(
    html,
    /<div class="my-4 overflow-x-auto"><table><thead><tr><th>Asset<\/th><th>Weight<\/th><\/tr><\/thead><tbody>\s*<tr><td>BTC<\/td><td>60%<\/td><\/tr>\s*<\/tbody><\/table><\/div>/,
  );
  assert.doesNotMatch(html, /<p><div class="my-4 overflow-x-auto">/);
});

test('markdown tables accept colon alignment separators', () => {
  const html = renderMarkdown('| Asset | Weight |\n|---|---:|\n| BTC | 60% |');
  assert.match(
    html,
    /<div class="my-4 overflow-x-auto"><table><thead><tr><th>Asset<\/th><th>Weight<\/th><\/tr><\/thead><tbody>\s*<tr><td>BTC<\/td><td>60%<\/td><\/tr>\s*<\/tbody><\/table><\/div>/,
  );
  assert.doesNotMatch(html, /---:/);
});

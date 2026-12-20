// ============================================================================
// SystemVerilogStudio
// Copyright (c) 2026 Simon. All Rights Reserved By Simon.
// Author: Simon
// Version: 0.1.0
// Developed: 2026-12
// Contact: 1470240938@qq.com
// License: Non-commercial use only. Commercial use requires permission.
// Notice: Developed with the assistance of AI. Development is in progress.
// ============================================================================
const fs = require('fs');
const { JSDOM } = require('jsdom');
const html = fs.readFileSync('svstudio/web/index.html', 'utf8');
const dom = new JSDOM(html, { runScripts: 'dangerously', pretendToBeVisual: true, url: 'http://localhost/' });
const { window } = dom;

const METRICS = JSON.parse('{"files":{"a.sv":{"scopes":[{"name":"top","kind":"module","cyclomatic":25,"nloc":100,"nesting":2,"ports":4,"params":1,"severity":"critical","start_line":1,"end_line":50}]}},"summary":{"files":1,"total_nloc":100,"total_cc":25,"scope_count":1,"hotspots":1}}');
const REC = JSON.parse('{"count":1,"recommendations":[{"id":1,"file":"a.sv","line":3,"scope":"top","rule":"R1","severity":"high","title":"split","description":"d","pattern":"Strategy","before":"x","after":"y"}]}');
const TREE = JSON.parse('{"tree":[{"name":"a.sv","path":"a.sv","type":"file"}]}');
const GRAPH = JSON.parse('{"nodes":[{"id":"m:top","label":"top","kind":"module"}],"edges":[]}');

window.monaco = undefined;
window.require = (cfg, cb) => cb && cb();
window.fetch = async (url) => {
  let body = {};
  if (url.includes('/api/metrics')) body = METRICS;
  else if (url.includes('/api/recommend')) body = REC;
  else if (url.includes('/api/tree')) body = TREE;
  else if (url.includes('/api/graph')) body = GRAPH;
  return { ok: true, json: async () => body };
};

const code = fs.readFileSync('svstudio/web/app.js', 'utf8');
const script = window.document.createElement('script');
script.textContent = code + '\n;window.__sv = { openProject, switchView, loadMetrics, loadRecommendations, State };';
window.document.body.appendChild(script);

(async () => {
  const api = window.__sv;
  if (!api) { console.error('SMOKE FAIL: app.js did not expose __sv'); process.exit(1); }
  await api.openProject('D:\\fake');
  await api.loadMetrics();
  await api.loadRecommendations();
  const d = window.document;
  console.log('metrics view rows :', d.querySelectorAll('#metricsListView .row').length);
  console.log('problems rows     :', d.querySelectorAll('#problemsList .row').length);
  console.log('rec view rows     :', d.querySelectorAll('#recommendViewList .row').length);

  // metrics view visible
  await api.switchView('metrics');
  console.log('[metrics] editor hidden? :', d.querySelector('#editorArea').classList.contains('hidden'), '(expect true)');
  console.log('[metrics] view-metrics shown:', !d.querySelector('#view-metrics').classList.contains('hidden'), '(expect true)');

  // recommend view visible, metrics hidden
  await api.switchView('recommend');
  console.log('[recommend] view-recommend shown:', !d.querySelector('#view-recommend').classList.contains('hidden'), '(expect true)');
  console.log('[recommend] view-metrics shown :', !d.querySelector('#view-metrics').classList.contains('hidden'), '(expect false)');

  // explorer -> editor shown again
  await api.switchView('explorer');
  console.log('[explorer] editor shown? :', !d.querySelector('#editorArea').classList.contains('hidden'), '(expect true)');
  console.log('allFiles         :', api.State.allFiles.length);
  console.log('SMOKE OK');
})().catch((e) => { console.error('SMOKE FAIL', e); process.exit(1); });

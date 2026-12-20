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
// Simulate the exact HTML + JS to test menu logic
import { JSDOM } from 'jsdom';

const html = `<!DOCTYPE html>
<html><body>
<nav id="menubar">
  <div class="menu-container" id="menuContainer">
    <button class="menu-btn" data-menu="file">File</button>
    <button class="menu-btn" data-menu="view">View</button>
    <button class="menu-btn" data-menu="edit">Edit</button>
    <button class="menu-btn" data-menu="run">Run</button>
    <button class="menu-btn" data-menu="regress">Regress</button>
    <button class="menu-btn" data-menu="help">Help</button>
  </div>
  <span class="menu-title-right">SystemVerilogStudio v0.1</span>
</nav>
<div id="menuDropdowns" class="menu-dropdowns"></div>
</body></html>`;

const dom = new JSDOM(html, { runScripts: 'outside-only', url: 'http://localhost' });
const win = dom.window;
const doc = win.document;

// Provide the $ and $$ shims
win.$ = (s) => doc.querySelector(s);
win.$$ = (s) => Array.from(doc.querySelectorAll(s));
win.console = console;

// Set up MONUS (simplified)
const MENUS = {
  file: [
    { label: '打开文件', shortcut: 'Ctrl+O', action: 'openFile' },
    { label: '打开文件夹', shortcut: 'Ctrl+K O', action: 'openFolder' },
  ],
  view: [
    { label: '项目文件结构', shortcut: 'Ctrl+Shift+E', action: () => {} },
  ],
};

let _activeMenu = null;

function renderMenuItems(items, parent) {
  items.forEach(item => {
    if (item.sep) {
      const sep = doc.createElement('div'); sep.className = 'menu-separator'; parent.appendChild(sep);
      return;
    }
    const el = doc.createElement('div'); el.className = 'menu-item';
    const label = doc.createElement('span'); label.textContent = item.label; el.appendChild(label);
    if (item.shortcut) {
      const sc = doc.createElement('span'); sc.className = 'shortcut'; sc.textContent = item.shortcut; el.appendChild(sc);
    }
    parent.appendChild(el);
  });
}

function renderMenuBar() {
  const container = win.$('#menuDropdowns');
  if (!container) { console.error('renderMenuBar: #menuDropdowns not found!'); return; }
  container.innerHTML = '';
  const menuKeys = Object.keys(MENUS);
  console.log('renderMenuBar: keys =', menuKeys);
  menuKeys.forEach(key => {
    const items = MENUS[key];
    const div = doc.createElement('div');
    div.className = 'menu-dropdown';
    if (!items || !items.length) { console.warn('renderMenuBar: empty menu', key); return; }
    div.style.display = 'none';
    div.id = 'menu-' + key;
    renderMenuItems(items, div);
    container.appendChild(div);
  });
  const btns = win.$$('#menubar .menu-btn');
  console.log('renderMenuBar: found', btns.length, 'menu buttons');
  btns.forEach(btn => {
    btn.onclick = (e) => { e.stopPropagation(); toggleMenu(btn.dataset.menu); };
  });
  console.log('renderMenuBar: container now has', container.children.length, 'children');
  for (let i = 0; i < container.children.length; i++) {
    const child = container.children[i];
    console.log('  child:', child.id, 'display:', child.style.display);
  }
}

function toggleMenu(name) {
  const dd = win.$('#menu-' + name);
  if (!dd) { console.warn('toggleMenu: #menu-'+name+' not found'); return; }
  dd.style.display = '';
  console.log('toggleMenu: #menu-'+name+' display set to', dd.style.display);
}

function closeAllMenus() {
  win.$$('.menu-dropdown').forEach(d => d.style.display = 'none');
}

// Simulate DOMContentLoaded
renderMenuBar();

// Now test click
console.log('\n=== Simulating File button click ===');
const fileBtn = win.$('[data-menu="file"]');
if (fileBtn) {
  fileBtn.onclick({ stopPropagation: () => {} });
  const dd = win.$('#menu-file');
  console.log('#menu-file display after click:', dd ? dd.style.display : 'NOT FOUND');
  console.log('#menu-file content:', dd ? dd.innerHTML.substring(0, 100) : 'N/A');
} else {
  console.log('File button NOT FOUND');
}
`

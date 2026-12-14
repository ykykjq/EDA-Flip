// render_topology.js — 网表 JSON → 拓扑可视化（网页与 skill 共用同一聚合算法）
// 聚合：把每个网络的 {comp,pad} 列表折叠成“网络 → 元件列表”，按引脚数降序。
// 渲染：简单 HTML/SVG（无需外部 CDN，离线可用）。

'use strict';

/** 聚合网表：netlist.pages[].nets -> [{net, pins, comps:[...], page}]，按 pins 降序。 */
function aggregateNetlist(netlist) {
  const out = [];
  for (const page of netlist.pages || []) {
    for (const [net, items] of Object.entries(page.nets || {})) {
      const comps = [...new Set(items.map(i => i.comp))];
      out.push({ net, pins: items.length, comps, page: page.page });
    }
  }
  out.sort((a, b) => b.pins - a.pins);
  return out;
}

/** 生成拓扑 HTML 字符串。canvas=true 时输出纯 SVG。 */
function renderTopology(netlist, { title } = {}) {
  const agg = aggregateNetlist(netlist);
  const totalComps = netlist.pages.reduce((s, p) => s + (p.components || 0), 0);
  const totalNets = agg.length;
  const rows = agg.map(n => `
    <div class="net">
      <div class="netname">${escapeHtml(n.net || '(unnamed)')}<span>${n.pins} pins</span></div>
      <div class="comps">${n.comps.slice(0, 16).map(escapeHtml).join(' · ')}${n.comps.length > 16 ? ' …' : ''}</div>
    </div>`).join('');

  return `<!DOCTYPE html><html><head><meta charset="utf-8"><title>${escapeHtml(title || netlist.project || 'Topology')}</title>
<style>body{font-family:system-ui;max-width:900px;margin:40px auto;padding:0 20px;color:#1a2233}
h1{font-size:20px} .net{border-left:4px solid #4a7dcc;padding:10px 14px;margin:14px 0;background:#f6f9ff;border-radius:6px}
.netname{font-weight:700;font-size:16px;color:#2c4a7c} .netname span{float:right;font-weight:400;color:#888;font-size:13px}
.comps{margin-top:6px;color:#555;font-size:14px}</style></head>
<body><h1>${escapeHtml(netlist.project || '')} — 网络拓扑</h1>
<p style="color:#888">${netlist.pages.length} 页 · ${totalComps} 元件 · ${totalNets} 网络</p>
${rows}</body></html>`;
}

/** 生成 SVG 网表图（每条网络一条水平泳道，元件为节点）。 */
function renderTopologySVG(netlist) {
  const agg = aggregateNetlist(netlist).slice(0, 30); // 演示上限
  const nodeW = 120, nodeH = 26, padX = 40, gapY = 46;
  const height = agg.length * gapY + 60;
  const width = 1000;
  let svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" font-family="system-ui">`;
  svg += `<text x="20" y="24" font-size="16" font-weight="700">${escapeXml(netlist.project || '')} 网络拓扑（演示取前 ${agg.length} 网络）</text>`;
  agg.forEach((n, i) => {
    const y = 48 + i * gapY;
    svg += `<rect x="10" y="${y}" width="70" height="${nodeH}" rx="6" fill="#e8f0fb" stroke="#4a7dcc"/>`;
    svg += `<text x="45" y="${y + 17}" text-anchor="middle" font-size="11" fill="#2c4a7c">${escapeXml(shorten(n.net, 8))}</text>`;
    // 网络节点连线
    svg += `<line x1="80" y1="${y + 13}" x2="110" y2="${y + 13}" stroke="#4a7dcc" stroke-width="2"/>`;
    svg += `<circle cx="110" cy="${y + 13}" r="4" fill="#4a7dcc"/>`;
    n.comps.slice(0, 8).forEach((c, j) => {
      const cx = 130 + j * 105;
      svg += `<text x="${cx}" y="${y + 17}" font-size="11" fill="#444">${escapeXml(shorten(c, 10))}</text>`;
      svg += `<line x1="114" y1="${y + 13}" x2="${cx - 4}" y2="${y + 13}" stroke="#b9cbe8" stroke-width="1"/>`;
    });
    if (n.comps.length > 8) {
      svg += `<text x="${130 + 8 * 105}" y="${y + 17}" font-size="11" fill="#888">…${n.comps.length - 8}</text>`;
    }
    svg += `<text x="${width - 12}" y="${y + 17}" text-anchor="end" font-size="11" fill="#888">${n.pins} pins</text>`;
  });
  svg += '</svg>';
  return svg;
}

function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, m =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
}
function escapeXml(s) { return escapeHtml(s); }
function shorten(s, n) { s = String(s ?? ''); return s.length > n ? s.slice(0, n) + '…' : s; }

module.exports = { aggregateNetlist, renderTopology, renderTopologySVG };
if (typeof document !== 'undefined') {
  // 浏览器环境：window.renderTopology = ...（同 CommonJS）
  window.renderTopology = { aggregateNetlist, renderTopology, renderTopologySVG };
}

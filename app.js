let chart;
let currentCountry = 'us';

const quadrantColors = {
  recovery: '#42d392',
  overheat: '#ffd166',
  stagflation: '#ff6b6b',
  recession: '#5cc8ff'
};

function fmt(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '--';
  return Number(v).toFixed(2);
}

function trendText(t) {
  if (t === 'up') return '<span class="up">▲ 上行</span>';
  if (t === 'down') return '<span class="down">▼ 下行</span>';
  return '<span class="flat">◆ 走平</span>';
}

function bucketText(b) {
  return b === 'growth' ? '增长' : '通胀';
}

const bgPlugin = {
  id: 'quadrantBackground',
  beforeDraw(chart) {
    const {ctx, chartArea, scales} = chart;
    if (!chartArea) return;
    const {left, right, top, bottom} = chartArea;
    const x0 = scales.x.getPixelForValue(0);
    const y0 = scales.y.getPixelForValue(0);
    ctx.save();
    function rect(x, y, w, h, color, text) {
      ctx.fillStyle = color;
      ctx.fillRect(x, y, w, h);
      ctx.fillStyle = 'rgba(237,245,255,.26)';
      ctx.font = '700 18px system-ui, sans-serif';
      ctx.fillText(text, x + 16, y + 28);
    }
    rect(x0, y0, right - x0, bottom - y0, 'rgba(66,211,146,.10)', '复苏');
    rect(x0, top, right - x0, y0 - top, 'rgba(255,209,102,.10)', '过热');
    rect(left, top, x0 - left, y0 - top, 'rgba(255,107,107,.10)', '滞胀');
    rect(left, y0, x0 - left, bottom - y0, 'rgba(92,200,255,.10)', '衰退');
    ctx.strokeStyle = 'rgba(237,245,255,.30)';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x0, top); ctx.lineTo(x0, bottom); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(left, y0); ctx.lineTo(right, y0); ctx.stroke();
    ctx.restore();
  }
};

try { Chart.register(bgPlugin); } catch(e) {}

function renderChart(data) {
  const point = {x: data.growthScore, y: data.inflationScore};
  const color = quadrantColors[data.quadrant.key] || '#5cc8ff';
  const ctx = document.getElementById('clockChart');
  if (chart) chart.destroy();
  chart = new Chart(ctx, {
    type: 'scatter',
    data: {
      datasets: [{
        label: data.countryName,
        data: [point],
        pointRadius: 12,
        pointHoverRadius: 15,
        pointBackgroundColor: color,
        pointBorderColor: '#fff',
        pointBorderWidth: 2
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { min: -2, max: 2, grid: { color: 'rgba(255,255,255,.08)' }, ticks: { color: '#9fb0c8' }, title: { display: true, text: '增长动能', color: '#9fb0c8' } },
        y: { min: -2, max: 2, grid: { color: 'rgba(255,255,255,.08)' }, ticks: { color: '#9fb0c8' }, title: { display: true, text: '通胀动能', color: '#9fb0c8' } }
      },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: () => `${data.countryName}：${data.quadrant.name}（增长 ${fmt(data.growthScore)}，通胀 ${fmt(data.inflationScore)}）` } }
      }
    }
  });
}

function render(data) {
  document.getElementById('countryName').textContent = data.countryName;
  document.getElementById('quadrant').textContent = data.quadrant.name;
  document.getElementById('growthScore').textContent = fmt(data.growthScore);
  document.getElementById('inflationScore').textContent = fmt(data.inflationScore);
  document.getElementById('confidence').textContent = data.confidence;
  document.getElementById('updatedAt').textContent = data.updatedAt;
  document.getElementById('modelText').textContent = data.model || '';

  document.getElementById('assets').innerHTML = (data.assets || []).map(a => `
    <div class="asset">
      <div class="name">${a.asset}</div>
      <div class="stance">${a.stance}</div>
      <div class="reason">${a.reason}</div>
    </div>`).join('');

  document.getElementById('indicatorRows').innerHTML = (data.indicators || []).map(i => `
    <tr>
      <td>${i.name}</td>
      <td><span class="badge">${bucketText(i.bucket)}</span></td>
      <td>${fmt(i.latest)} ${i.unit || ''}</td>
      <td>${fmt(i.previous)} ${i.unit || ''}</td>
      <td>${trendText(i.trend)}</td>
      <td>${fmt(i.contribution)}</td>
      <td>${i.date}</td>
    </tr>`).join('') || '<tr><td colspan="7" class="muted">暂无可用指标</td></tr>';

  const errors = data.errors || [];
  const errorsWrap = document.getElementById('errorsWrap');
  errorsWrap.hidden = errors.length === 0;
  document.getElementById('errors').textContent = JSON.stringify(errors, null, 2);
  renderChart(data);
}

async function load(country) {
  currentCountry = country;
  document.querySelectorAll('.switcher button').forEach(btn => btn.classList.toggle('active', btn.dataset.country === country));
  const res = await fetch(`data/${country}.json`);
  if (!res.ok) throw new Error(`load failed: ${res.status}`);
  render(await res.json());
}

document.querySelectorAll('.switcher button').forEach(btn => btn.addEventListener('click', () => load(btn.dataset.country)));
load(currentCountry).catch(err => {
  document.body.insertAdjacentHTML('afterbegin', `<div style="padding:12px;background:#5d1720;color:white">加载失败：${err.message}</div>`);
});

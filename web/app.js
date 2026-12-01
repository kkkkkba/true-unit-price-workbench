'use strict';
let data = { as_of: '', options: [] }, calculation = null;
const $ = id => document.getElementById(id);
const message = (text, error = false) => { $('message').textContent = text; $('message').classList.toggle('error', error); };
function element(tag, text, className) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (className) e.className = className; return e; }
function field(label, value, onChange, options) {
  const wrap = element('label', label), input = document.createElement(options ? 'select' : 'input');
  if (options) options.forEach(([v, t]) => { const o = element('option', t); o.value = v; input.append(o); });
  input.value = value ?? ''; input.addEventListener('change', () => { onChange(input.value); invalidate(); }); wrap.append(input); return wrap;
}
function invalidate() { calculation = null; $('report').disabled = true; $('stamp').textContent = '输入已更新，请计算'; }
function renderCoupons(container, item) {
  container.replaceChildren();
  item.coupons.forEach((coupon, index) => {
    const box = element('div', undefined, 'coupon'), grid = element('div', undefined, 'coupon-grid');
    const add = (label, key, options) => grid.append(field(label, coupon[key], v => coupon[key] = v, options));
    add('券名称', 'name'); add('券类型', 'kind', [['cash', '满减券'], ['rate', '折扣券']]);
    add('满减门槛', 'min_spend'); add(coupon.kind === 'rate' ? '支付比例（九折填 0.9）' : '减免金额', coupon.kind === 'rate' ? 'pay_rate' : 'amount');
    if (coupon.kind === 'rate') grid.append(field('最高减免（可空）', coupon.max_discount, v => { if (v.trim()) coupon.max_discount = v; else delete coupon.max_discount; }));
    grid.append(field('起始日期（可空）', coupon.start, v => { if (v.trim()) coupon.start = v; else delete coupon.start; }));
    grid.append(field('截止日期（可空，全天有效）', coupon.end, v => { if (v.trim()) coupon.end = v; else delete coupon.end; }));
    grid.append(field('精确截止（含时区，可空）', coupon.expires_at, v => { if (v.trim()) coupon.expires_at = v; else delete coupon.expires_at; }));
    const actions = element('div', undefined, 'coupon-actions'), checkLabel = element('label', '满足适用资格 ', 'check'), check = document.createElement('input');
    check.type = 'checkbox'; check.checked = coupon.eligible === true;
    check.addEventListener('change', () => { coupon.eligible = check.checked; invalidate(); }); checkLabel.prepend(check);
    const remove = element('button', '删除此券', 'quiet'); remove.type = 'button'; remove.onclick = () => { item.coupons.splice(index, 1); render(); invalidate(); };
    actions.append(checkLabel, remove); box.append(grid, actions); container.append(box);
    grid.querySelectorAll('select')[0].addEventListener('change', () => { if (coupon.kind === 'rate' && !coupon.pay_rate) coupon.pay_rate = '0.9'; if (coupon.kind === 'cash' && !coupon.amount) coupon.amount = '0'; render(); });
  });
}
function render() {
  $('asof').value = data.as_of; $('options').replaceChildren();
  $('meta').textContent = `${data.options.length} 个独立购买选项 · 金额按分舍入 · 合成示例可编辑`;
  data.options.forEach((item, index) => {
    const card = $('option-template').content.firstElementChild.cloneNode(true);
    card.querySelector('.option-number').textContent = String(index + 1).padStart(2, '0');
    card.querySelectorAll('[data-key]').forEach(input => { const key = input.dataset.key; input.value = item[key]; input.addEventListener('change', () => { item[key] = key === 'packs' ? Number(input.value) : input.value; invalidate(); }); });
    card.querySelector('.remove').onclick = () => { data.options.splice(index, 1); render(); invalidate(); };
    card.querySelector('summary').textContent = `优惠券 ${item.coupons.length} 张 · 可编辑有效期和适用资格`;
    renderCoupons(card.querySelector('.coupon-fields'), item);
    card.querySelector('.add-coupon').onclick = () => { item.coupons.push({name: '新优惠券', kind: 'cash', min_spend: '0', amount: '0', eligible: true}); render(); invalidate(); const details = $('options').children[index].querySelector('details'); details.open = true; };
    $('options').append(card);
  });
}
async function calculate() {
  $('calculate').disabled = true; message('正在本机核对规格和券规则…');
  try {
    const response = await fetch('/api/compare', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)}), result = await response.json();
    if (!response.ok) throw new Error(result.error || '计算失败，请检查输入');
    calculation = result; $('recommendations').replaceChildren(); $('rows').replaceChildren();
    result.groups.forEach(group => {
      const section = element('section', undefined, 'recommendation');
      section.append(element('p', group.group, 'group'), element('span', '最低单价', 'best-label'));
      const price = element('div', group.unit_price, 'best-price'); price.append(element('small', ` 元 / ${group.label}`));
      section.append(price, element('p', group.unit_best, 'best-name'));
      const total = element('div', '最低总支出  ', 'low-total'); total.append(element('b', `${group.total_price} 元`), document.createTextNode(` · ${group.total_best}`)); section.append(total); $('recommendations').append(section);
    });
    result.rows.forEach(row => {
      const section = element('section', undefined, 'result-row'), title = element('h3', row.name); title.append(element('span', `${row.total} 元`));
      section.append(title, element('p', `${row.subtotal} − ${row.direct} − ${row.discount} + ${row.shipping} = ${row.total}`, 'equation'), element('p', `${row.coupon} · ${row.quantity} 标准含量 · ${row.unit_price} 元/${row.label}`, 'row-meta'));
      if (row.notes.length) { const notes = element('ul', undefined, 'notes'); row.notes.forEach(note => notes.append(element('li', note))); section.append(notes); }
      $('rows').append(section);
    });
    $('stamp').textContent = `已核对 ${result.rows.length} 个选项`; $('report').disabled = false; message('计算完成。可逐项复算，也可导出报告。');
  } catch (error) { invalidate(); $('recommendations').replaceChildren(); $('rows').replaceChildren(); message(error.message, true); }
  finally { $('calculate').disabled = false; }
}
function download(name, content, type) { const url = URL.createObjectURL(new Blob([content], {type})), a = document.createElement('a'); a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
async function loadSample() { try { const r = await fetch('/api/sample'); if (!r.ok) throw new Error('示例读取失败'); data = await r.json(); render(); await calculate(); } catch(e) { message(e.message, true); } }
$('asof').addEventListener('change', () => { data.as_of = $('asof').value; invalidate(); });
$('calculate').onclick = calculate; $('sample').onclick = loadSample;
$('add').onclick = () => { if (data.options.length >= 200) return message('最多比较 200 个选项', true); data.options.push({name: `商品 ${data.options.length + 1}`, comparison_group: '同类商品', amount: '100', unit: 'g', packs: 1, price: '0', direct_discount: '0', shipping: '0', coupons: []}); render(); invalidate(); };
$('export').onclick = () => download('price-input.json', JSON.stringify(data, null, 2), 'application/json');
$('report').onclick = () => { if (calculation) download('price-report.md', calculation.markdown, 'text/markdown;charset=utf-8'); };
$('import').addEventListener('change', async event => { try { const file = event.target.files[0]; if (!file) return; if (file.size > 1024 * 1024) throw new Error('文件请控制在 1MB 以内'); const value = JSON.parse((await file.text()).replace(/^\uFEFF/, '')); if (!value || !Array.isArray(value.options) || !value.options.length || value.options.length > 200 || value.options.some(x => !x || !Array.isArray(x.coupons) || x.coupons.some(c => !c || typeof c !== 'object'))) throw new Error('需要含 1–200 个选项的 JSON，每个选项须有 coupons 列表'); data = value; render(); await calculate(); } catch(error) { message('导入失败：' + error.message, true); } finally { event.target.value = ''; } });
loadSample();

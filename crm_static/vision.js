/* Illustrative planning only: this module never reads or writes CRM data. */
(function () {
  'use strict';

  const defaults = Object.freeze({clients: 1500, fee: 3000, margin: 25, multiple: 8, newClients: 300, churn: 2, cac: 1500});
  const constants = Object.freeze({targetValue: 100000000, answerRate: .5, bookingRate: .05, showRate: .75, closeRate: .3, workDays: 22, dialsPerCallerDay: 300, heldCallsPerCloserDay: 5, grossMargin: .6});
  const bounds = Object.freeze({clients: [0, 1000000], fee: [0, 1000000], margin: [0, 100], multiple: [0, 100], newClients: [0, 1000000], churn: [0, 100], cac: [0, 1000000000]});
  const fields = Object.freeze({clients: 'vision-clients', fee: 'vision-fee', margin: 'vision-margin', multiple: 'vision-multiple', newClients: 'vision-new', churn: 'vision-churn', cac: 'vision-cac'});
  const milestones = [1, 3, 6, 9, 12];
  const bindings = new WeakMap();

  function number(value, fallback, minimum, maximum) {
    const parsed = value === '' || value === null || value === undefined ? NaN : Number(value);
    return Math.min(maximum, Math.max(minimum, Number.isFinite(parsed) ? parsed : fallback));
  }

  function monthsTo(target, grossAdds, churnRate) {
    if (grossAdds <= 0) return null;
    if (grossAdds >= target) return 1;
    if (!churnRate) return Math.ceil(target / grossAdds);
    const ceiling = grossAdds / churnRate;
    if (ceiling <= target) return null;
    return Math.max(1, Math.ceil(Math.log1p(-target / ceiling) / Math.log1p(-churnRate) - 1e-10));
  }

  function compute(input) {
    const source = input && typeof input === 'object' ? input : {};
    const values = {};
    for (const key of Object.keys(defaults)) {
      const supplied = key === 'newClients' && source[key] === undefined ? source.new : source[key];
      values[key] = number(supplied, defaults[key], bounds[key][0], bounds[key][1]);
    }
    const churnRate = values.churn / 100;
    const mrr = values.clients * values.fee;
    const annual = mrr * 12;
    const ebitda = annual * values.margin / 100;
    const value = ebitda * values.multiple;
    const perClientValue = values.fee * 12 * values.margin / 100 * values.multiple;
    const held = values.newClients / constants.closeRate;
    const booked = held / constants.showRate;
    const answered = booked / constants.bookingRate;
    const dials = answered / constants.answerRate;
    const grossProfit = values.fee * constants.grossMargin;
    const churned = values.clients * churnRate;
    const acquisitionSpend = values.newClients * values.cac;
    const overheadBudget = mrr * constants.grossMargin - acquisitionSpend - ebitda / 12;
    const months = [];
    let active = 0;
    for (let month = 1; month <= 12; month++) {
      active = active * (1 - churnRate) + values.newClients;
      months.push({month, clients: active, mrr: active * values.fee, annual: active * values.fee * 12});
    }
    return {
      input: values, mrr, annual, ebitda, value,
      targetClients: perClientValue > 0 ? Math.ceil(constants.targetValue / perClientValue) : null,
      dials, answered, booked, held,
      callers: Math.ceil(dials / (constants.workDays * constants.dialsPerCallerDay)),
      closers: Math.ceil(held / (constants.workDays * constants.heldCallsPerCloserDay)),
      newClients: values.newClients,
      acquisitionSpend, overheadBudget,
      budgetNote: overheadBudget >= 0
        ? 'Available for all other monthly operating overhead at these assumptions.'
        : 'Acquisition spending alone leaves insufficient gross profit for the selected EBITDA margin, even before other overhead.',
      churned, netAdds: values.newClients - churned,
      grossProfit, payback: grossProfit > 0 ? values.cac / grossProfit : null,
      retention: Math.pow(1 - churnRate, 12),
      months, monthsTo1000: monthsTo(1000, values.newClients, churnRate),
      monthsTo1500: monthsTo(1500, values.newClients, churnRate)
    };
  }

  const whole = new Intl.NumberFormat('en-US', {maximumFractionDigits: 0});
  const decimal = new Intl.NumberFormat('en-US', {maximumFractionDigits: 1});
  const compact = new Intl.NumberFormat('en-US', {notation: 'compact', maximumFractionDigits: 1});
  const money = value => 'US$' + (Math.abs(value) >= 1000000 ? compact : whole).format(value);
  const moneyKeys = new Set(['mrr', 'annual', 'ebitda', 'value', 'acquisitionSpend', 'grossProfit']);
  const volumeKeys = new Set(['dials', 'answered', 'booked', 'held', 'newClients', 'callers', 'closers', 'targetClients']);

  function display(key, value) {
    if (typeof value === 'string') return value;
    if (value === null || !Number.isFinite(value)) return 'Not reached';
    if (key === 'overheadBudget') return 'US$' + whole.format(value);
    if (moneyKeys.has(key)) return money(value);
    if (key === 'retention') return (value * 100).toFixed(1) + '%';
    if (key === 'payback') return value.toFixed(2) + ' months';
    if (key === 'monthsTo1000' || key === 'monthsTo1500') return whole.format(value) + (value === 1 ? ' month' : ' months');
    if (volumeKeys.has(key)) return whole.format(Math.ceil(value));
    return decimal.format(value);
  }

  function svgNode(document, tag, attrs, text) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function drawChart(svg, result) {
    if (!svg) return;
    const document = svg.ownerDocument;
    const measured = svg.getBoundingClientRect ? svg.getBoundingClientRect().width : 0;
    const width = Math.max(280, measured || 700), height = 300;
    const left = width < 440 ? 46 : 58, right = 20, top = 44, bottom = 50;
    const plotWidth = width - left - right, plotHeight = height - top - bottom;
    const highest = Math.max(10, ...result.months.map(point => point.clients));
    const unit = Math.pow(10, Math.floor(Math.log10(highest)));
    const ceiling = [1, 2, 5, 10].find(step => step * unit >= highest) * unit;
    const x = month => left + (month - 1) / 11 * plotWidth;
    const y = clients => top + (1 - clients / ceiling) * plotHeight;
    const children = [
      svgNode(document, 'title', {id: 'vision-chart-title'}, 'Illustrative active clients over twelve months'),
      svgNode(document, 'desc', {id: 'vision-chart-description'}, `Starts at zero clients. Adds ${whole.format(result.newClients)} gross clients every month with ${result.input.churn}% monthly churn. Month twelve has ${whole.format(result.months[11].clients)} active clients. Exact milestone values are provided in the accompanying table.`)
    ];
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-labelledby', 'vision-chart-title vision-chart-description');
    for (let step = 0; step <= 4; step++) {
      const value = ceiling * step / 4, py = y(value);
      children.push(svgNode(document, 'line', {x1: left, x2: width - right, y1: py, y2: py, class: 'vision-chart-grid'}));
      children.push(svgNode(document, 'text', {x: left - 9, y: py + 4, 'text-anchor': 'end', class: 'vision-chart-tick'}, compact.format(value)));
    }
    const line = result.months.map((point, index) => `${index ? 'L' : 'M'}${x(point.month)},${y(point.clients)}`).join(' ');
    children.push(svgNode(document, 'path', {d: line + ` L${x(12)},${y(0)} L${x(1)},${y(0)} Z`, class: 'vision-chart-area'}));
    children.push(svgNode(document, 'path', {d: line, class: 'vision-chart-line'}));
    for (const month of milestones) {
      const point = result.months[month - 1], px = x(month), py = y(point.clients);
      children.push(svgNode(document, 'circle', {cx: px, cy: py, r: 4, class: 'vision-chart-point'}));
      children.push(svgNode(document, 'text', {x: px, y: py - 11, 'text-anchor': month === 1 ? 'start' : month === 12 ? 'end' : 'middle', class: 'vision-chart-value'}, compact.format(point.clients)));
      children.push(svgNode(document, 'text', {x: px, y: height - bottom + 23, 'text-anchor': 'middle', class: 'vision-chart-tick'}, String(month)));
    }
    children.push(svgNode(document, 'text', {x: left, y: 15, class: 'vision-chart-axis'}, 'Active clients'));
    children.push(svgNode(document, 'text', {x: left + plotWidth / 2, y: height - 5, 'text-anchor': 'middle', class: 'vision-chart-axis'}, 'Month'));
    svg.replaceChildren(...children);
  }

  function drawTable(table, result) {
    if (!table) return;
    const document = table.ownerDocument;
    const rows = milestones.map(month => {
      const point = result.months[month - 1], row = document.createElement('tr');
      const label = document.createElement('th');
      label.scope = 'row'; label.textContent = 'Month ' + month; row.append(label);
      for (const value of [whole.format(point.clients), money(point.annual)]) {
        const cell = document.createElement('td'); cell.textContent = value; row.append(cell);
      }
      return row;
    });
    table.replaceChildren(...rows);
  }

  function bind(document) {
    const page = document && document.querySelector('#vision-page');
    if (!page) return null;
    if (bindings.has(page)) return bindings.get(page);
    const controls = {};
    for (const [key, id] of Object.entries(fields)) {
      const input = page.querySelector('#' + id);
      if (input) {
        controls[key] = input;
        if (input.value === '' && !input.hasAttribute('value')) input.value = String(defaults[key]);
      }
    }
    const chart = page.querySelector('#vision-growth-chart');
    const table = page.querySelector('#vision-growth-table');
    let current;
    function update() {
      const values = {};
      for (const [key, input] of Object.entries(controls)) {
        const value = input.value === '' ? NaN : Number(input.value);
        if (!Number.isFinite(value)) continue;
        const min = input.min === '' ? -Infinity : Number(input.min);
        const max = input.max === '' ? Infinity : Number(input.max);
        values[key] = Math.min(Number.isFinite(max) ? max : Infinity, Math.max(Number.isFinite(min) ? min : -Infinity, value));
      }
      current = compute(values);
      for (const output of page.querySelectorAll('[data-vision-output]')) {
        const key = output.getAttribute('data-vision-output');
        if (typeof current[key] === 'string') output.textContent = current[key];
        else if (Object.prototype.hasOwnProperty.call(current, key) && typeof current[key] !== 'object') output.textContent = display(key, current[key]);
        else if (current[key] === null) output.textContent = 'Not reached';
      }
      drawChart(chart, current); drawTable(table, current);
      return current;
    }
    for (const input of Object.values(controls)) input.addEventListener('input', update);
    const view = document.defaultView;
    const observer = chart && view && view.ResizeObserver ? new view.ResizeObserver(() => {if (current) drawChart(chart, current);}) : null;
    if (observer) observer.observe(chart);
    const binding = {update, destroy() {
      for (const input of Object.values(controls)) input.removeEventListener('input', update);
      if (observer) observer.disconnect();
      bindings.delete(page);
    }};
    bindings.set(page, binding); update();
    return binding;
  }

  const api = Object.freeze({compute, bind, defaults, constants});
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') {
    window.BMTVision = api;
    const ready = () => bind(window.document);
    if (window.document.readyState === 'loading') window.document.addEventListener('DOMContentLoaded', ready, {once: true});
    else ready();
  }
})();

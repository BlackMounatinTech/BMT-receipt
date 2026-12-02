/* Illustrative planning only: this module never reads or writes CRM data. */
(function () {
  'use strict';

  const plan = typeof module === 'object' && module.exports ? require('./roadmap-plan.json') : JSON.parse(document.getElementById('vision-roadmap-data').textContent);
  const plan2027 = plan.months.filter(row => row.month_start.startsWith('2027-'));
  const defaults = Object.freeze({clients: 1000, fee: 3000, margin: 30, multiple: 10, month: 1, newClients: plan2027[0].gross_new_clients, churn: 2, cac: null});
  // bookingRate is the share of total dials booked, not the share of answers.
  const constants = Object.freeze({targetValue: 108000000, answerRate: .5, bookingRate: .05, showRate: .75, closeRate: .3, workDays: 22, dialsPerCallerDay: 200, utilization: .85, heldCallsPerCloserDay: 5, grossMargin: .6});
  const rampGross = Object.freeze(plan2027.map(row => row.gross_new_clients));
  const rampLabels = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const bounds = Object.freeze({clients: [0, 1000000], fee: [0, 1000000], margin: [0, 100], multiple: [0, 100], month: [1, 12], newClients: [0, 1000000], churn: [0, 100], cac: [0, 1000000000]});
  const fields = Object.freeze({clients: 'vision-clients', fee: 'vision-fee', margin: 'vision-margin', multiple: 'vision-multiple', month: 'vision-month', newClients: 'vision-new', churn: 'vision-churn', cac: 'vision-cac'});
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

  function normalize(input) {
    const source = input && typeof input === 'object' ? input : {};
    const values = {};
    const month = Math.round(number(source.month, defaults.month, 1, 12));
    for (const key of Object.keys(defaults)) {
      const supplied = key === 'newClients' && source[key] === undefined ? source.new : source[key];
      if (key === 'cac') {
        const absent = supplied === null || supplied === undefined || (typeof supplied === 'string' && supplied.trim() === '');
        values[key] = absent || !Number.isFinite(Number(supplied)) ? null : number(supplied, 0, bounds[key][0], bounds[key][1]);
      } else values[key] = key === 'month' ? month : number(supplied, key === 'newClients' ? rampGross[month - 1] : defaults[key], bounds[key][0], bounds[key][1]);
    }
    return values;
  }

  function ramp2027(input) {
    const values = normalize(input);
    const months = [];
    let active = plan.months[0].ending_clients, approxAnnualFeeRevenue = 0;
    for (let index = 0; index < rampGross.length; index++) {
      active = active * (1 - values.churn / 100) + rampGross[index];
      const mrr = active * values.fee;
      approxAnnualFeeRevenue += mrr;
      months.push({month: index + 1, year: 2027, label: rampLabels[index] + ' 2027', grossNew: rampGross[index], workDays: plan2027[index].workdays, clients: active, mrr, annual: mrr * 12});
    }
    const ending = months[months.length - 1];
    return {months, endingClients: ending.clients, endingMrr: ending.mrr, endingAnnual: ending.annual,
      endingEbitda: ending.annual * values.margin / 100, approxAnnualFeeRevenue,
      annualFeeRevenueBasis: 'Proxy: sum of month-end active clients × monthly fee; not actual earned annual revenue.'};
  }

  function compute(input) {
    const values = normalize(input);
    const churnRate = values.churn / 100;
    const mrr = values.clients * values.fee;
    const annual = mrr * 12;
    const ebitda = annual * values.margin / 100;
    const value = ebitda * values.multiple;
    const perClientValue = values.fee * 12 * values.margin / 100 * values.multiple;
    const ramp = ramp2027(values);
    const selected = ramp.months[values.month - 1];
    const openingClients = values.month === 1 ? plan.months[0].ending_clients : ramp.months[values.month - 2].clients;
    const selectedClients = openingClients * (1 - churnRate) + values.newClients;
    const selectedMrr = selectedClients * values.fee;
    const held = Math.ceil(values.newClients / constants.closeRate);
    const booked = Math.ceil(held / constants.showRate);
    const dials = Math.ceil(booked / constants.bookingRate);
    const answered = dials * constants.answerRate;
    const grossProfit = values.fee * constants.grossMargin;
    const churned = openingClients * churnRate;
    const acquisitionSpend = values.cac === null ? null : values.newClients * values.cac;
    const overheadBudget = acquisitionSpend === null ? null : selectedMrr * constants.grossMargin - acquisitionSpend - selectedMrr * values.margin / 100;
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
      callers: Math.ceil(dials / (selected.workDays * constants.dialsPerCallerDay * constants.utilization)),
      closers: Math.ceil(held / (selected.workDays * constants.heldCallsPerCloserDay * constants.utilization)),
      newClients: values.newClients,
      selectedMonth: selected.label,
      acquisitionContext: (values.newClients === selected.grossNew ? selected.label : 'Custom goal for ' + selected.label),
      openingClients, selectedClients, selectedMrr,
      acquisitionLow: values.newClients * 1000, acquisitionHigh: values.newClients * 1500,
      launchesPerDay: values.newClients / selected.workDays,
      onboardingHours: values.newClients * 6,
      onboardingFte: Math.ceil(values.newClients * 6 / (selected.workDays * 6 * constants.utilization) * 4) / 4,
      acquisitionSpend, overheadBudget,
      budgetNote: values.cac === null
        ? 'Enter a CAC scenario to compare acquisition spending with the selected margin.'
        : overheadBudget >= 0
        ? 'Available for all other monthly operating overhead at these assumptions.'
        : 'Acquisition spending alone leaves insufficient gross profit for the selected EBITDA margin, even before other overhead.',
      churned, netAdds: values.newClients - churned,
      grossProfit, payback: values.cac !== null && grossProfit > 0 ? values.cac / grossProfit : null,
      retention: Math.pow(1 - churnRate, 12),
      months, monthsTo1000: monthsTo(1000, values.newClients, churnRate),
      monthsTo1500: monthsTo(1500, values.newClients, churnRate),
      rampMonths: ramp.months, rampClients: ramp.endingClients, rampMrr: ramp.endingMrr,
      rampAnnual: ramp.endingAnnual, rampEbitda: ramp.endingEbitda,
      rampApproxAnnualFeeRevenue: ramp.approxAnnualFeeRevenue,
      rampAnnualFeeRevenueBasis: ramp.annualFeeRevenueBasis
    };
  }

  const whole = new Intl.NumberFormat('en-US', {maximumFractionDigits: 0});
  const decimal = new Intl.NumberFormat('en-US', {maximumFractionDigits: 1});
  const compact = new Intl.NumberFormat('en-US', {notation: 'compact', maximumFractionDigits: 1});
  const money = value => 'US$' + (Math.abs(value) >= 1000000 ? compact : whole).format(value);
  const moneyKeys = new Set(['mrr', 'annual', 'ebitda', 'value', 'acquisitionSpend', 'grossProfit', 'rampMrr', 'rampAnnual', 'rampEbitda', 'selectedMrr', 'acquisitionLow', 'acquisitionHigh']);
  const optionalCostKeys = new Set(['acquisitionSpend', 'payback', 'overheadBudget']);
  const volumeKeys = new Set(['dials', 'answered', 'booked', 'held', 'newClients', 'callers', 'closers', 'targetClients']);

  function display(key, value) {
    if (typeof value === 'string') return value;
    if (value === null || !Number.isFinite(value)) return optionalCostKeys.has(key) ? 'Not set' : 'Not reached';
    if (key === 'overheadBudget') return 'US$' + whole.format(value);
    if (moneyKeys.has(key)) return money(value);
    if (key === 'rampClients') return whole.format(value);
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
    const width = Math.max(220, measured || 700), height = width < 440 ? 260 : 300;
    const left = width < 440 ? 46 : 58, right = 20, top = 44, bottom = 50;
    const plotWidth = width - left - right, plotHeight = height - top - bottom;
    const points = result.rampMonths;
    const highest = Math.max(10, ...points.map(point => point.clients));
    const unit = Math.pow(10, Math.floor(Math.log10(highest)));
    const ceiling = [1, 2, 5, 10].find(step => step * unit >= highest) * unit;
    const x = month => left + (month - 1) / 11 * plotWidth;
    const y = clients => top + (1 - clients / ceiling) * plotHeight;
    const children = [
      svgNode(document, 'title', {id: 'vision-chart-title'}, 'The accelerated January to December 2027 client roadmap'),
      svgNode(document, 'desc', {id: 'vision-chart-description'}, `January targets at least 25 active clients. The accelerated plan reaches about 1,000 by October and maintains that base through December. At ${result.input.churn}% monthly churn, December ends with ${whole.format(points[11].clients)} expected active clients. This is an illustrative ramp, not recorded results. Monthly figures appear in the accompanying table.`)
    ];
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-labelledby', 'vision-chart-title vision-chart-description');
    for (let step = 0; step <= 4; step++) {
      const value = ceiling * step / 4, py = y(value);
      children.push(svgNode(document, 'line', {x1: left, x2: width - right, y1: py, y2: py, class: 'vision-chart-grid'}));
      children.push(svgNode(document, 'text', {x: left - 9, y: py + 4, 'text-anchor': 'end', class: 'vision-chart-tick'}, compact.format(value)));
    }
    const line = points.map((point, index) => `${index ? 'L' : 'M'}${x(point.month)},${y(point.clients)}`).join(' ');
    children.push(svgNode(document, 'path', {d: line + ` L${x(12)},${y(0)} L${x(1)},${y(0)} Z`, class: 'vision-chart-area'}));
    children.push(svgNode(document, 'path', {d: line, class: 'vision-chart-line'}));
    for (const month of milestones) {
      const point = points[month - 1], px = x(month), py = y(point.clients);
      children.push(svgNode(document, 'circle', {cx: px, cy: py, r: 4, class: 'vision-chart-point'}));
      children.push(svgNode(document, 'text', {x: px, y: py - 11, 'text-anchor': month === 1 ? 'start' : month === 12 ? 'end' : 'middle', class: 'vision-chart-value'}, compact.format(point.clients)));
      children.push(svgNode(document, 'text', {x: px, y: height - bottom + 23, 'text-anchor': month === 1 ? 'start' : month === 12 ? 'end' : 'middle', class: 'vision-chart-tick'}, rampLabels[month - 1]));
    }
    children.push(svgNode(document, 'text', {x: left, y: 15, class: 'vision-chart-axis'}, 'Active clients'));
    children.push(svgNode(document, 'text', {x: left + plotWidth / 2, y: height - 5, 'text-anchor': 'middle', class: 'vision-chart-axis'}, '2027'));
    svg.replaceChildren(...children);
  }

  function drawTable(table, result) {
    if (!table) return;
    const document = table.ownerDocument;
    const rows = milestones.map(month => {
      const point = result.rampMonths[month - 1], row = document.createElement('tr');
      const label = document.createElement('th');
      label.scope = 'row'; label.textContent = point.label; row.append(label);
      for (const value of [whole.format(point.clients), money(point.annual)]) {
        const cell = document.createElement('td'); cell.textContent = value; row.append(cell);
      }
      return row;
    });
    table.replaceChildren(...rows);
  }

  function drawRampTable(table, result) {
    if (!table) return;
    const document = table.ownerDocument;
    const rows = result.rampMonths.map(point => {
      const row = document.createElement('tr'), label = document.createElement('th');
      label.scope = 'row'; label.textContent = point.label; row.append(label);
      for (const value of [whole.format(point.grossNew), whole.format(point.clients), money(point.mrr)]) {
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
        if (key !== 'cac' && input.value === '' && !input.hasAttribute('value')) input.value = String(defaults[key]);
      }
    }
    const chart = page.querySelector('#vision-growth-chart');
    const table = page.querySelector('#vision-growth-table');
    const rampTable = page.querySelector('#vision-ramp-table');
    let current;
    function update() {
      const values = {};
      for (const [key, input] of Object.entries(controls)) {
        const value = input.value.trim() === '' ? NaN : Number(input.value);
        if (!Number.isFinite(value)) continue;
        const min = input.min === '' ? -Infinity : Number(input.min);
        const max = input.max === '' ? Infinity : Number(input.max);
        values[key] = Math.min(Number.isFinite(max) ? max : Infinity, Math.max(Number.isFinite(min) ? min : -Infinity, value));
      }
      current = compute(values);
      for (const output of page.querySelectorAll('[data-vision-output]')) {
        const key = output.getAttribute('data-vision-output');
        if (Object.prototype.hasOwnProperty.call(current, key) && (current[key] === null || typeof current[key] !== 'object')) output.textContent = display(key, current[key]);
      }
      drawChart(chart, current); drawTable(table, current); drawRampTable(rampTable, current);
      return current;
    }
    function handleMonth() {
      const month = Math.round(number(controls.month.value, 1, 1, 12));
      if (controls.newClients) controls.newClients.value = String(rampGross[month - 1]);
      update();
    }
    for (const [key, input] of Object.entries(controls)) input.addEventListener(key === 'month' ? 'change' : 'input', key === 'month' ? handleMonth : update);
    const view = document.defaultView;
    const observer = chart && view && view.ResizeObserver ? new view.ResizeObserver(() => {if (current) drawChart(chart, current);}) : null;
    if (observer) observer.observe(chart);
    const binding = {update, destroy() {
      for (const [key, input] of Object.entries(controls)) input.removeEventListener(key === 'month' ? 'change' : 'input', key === 'month' ? handleMonth : update);
      if (observer) observer.disconnect();
      bindings.delete(page);
    }};
    bindings.set(page, binding); update();
    return binding;
  }

  const api = Object.freeze({compute, ramp2027, bind, defaults, constants});
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') {
    window.BMTVision = api;
    const ready = () => bind(window.document);
    if (window.document.readyState === 'loading') window.document.addEventListener('DOMContentLoaded', ready, {once: true});
    else ready();
  }
})();

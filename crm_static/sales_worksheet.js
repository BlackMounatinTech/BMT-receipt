/* Operator-only controls for the CRM sales worksheet. Nothing here writes to the CRM. */
(() => {
  'use strict';
  const page = document.getElementById('sales-call-page');
  if (!page) return;
  const byId = id => document.getElementById(id);
  const extras = [...page.querySelectorAll('[data-sales-extra]')];
  const fields = Object.fromEntries(extras.map(field => [field.dataset.salesExtra, field]));
  const defaults = {job_count:'2', renewal_budget:'900'};
  const jump = byId('sales-section-jump');
  jump.onchange = () => byId(jump.value).scrollIntoView({block:'start'});
  byId('sales-script-size').onchange = e => page.style.setProperty('--sales-reading-size', e.target.value + 'px');
  byId('sales-extra-toggle').onclick = e => {
    const on = page.classList.toggle('sales-show-extra');
    e.currentTarget.textContent = on ? 'Hide extra notes' : 'Show extra notes';
    e.currentTarget.setAttribute('aria-pressed', String(on));
  };
  byId('sales-review-job-values').onclick = () => {
    jump.value = 'sales-discovery';
    const target = byId('sales-answer-project_value') || byId('sales-discovery');
    target.scrollIntoView({block:'center'});
    target.focus();
  };
  const objections = [...page.querySelectorAll('.sales-objection')];
  const toggle = byId('sales-answers-toggle');
  function syncObjections() {
    const visible = objections.filter(item => !item.hidden);
    toggle.disabled = !visible.length;
    toggle.textContent = visible.length && visible.every(item => item.open) ? 'Hide all answers' : 'Show all answers';
    byId('sales-no-objections').hidden = Boolean(visible.length);
  }
  objections.forEach(item => item.addEventListener('toggle', syncObjections));
  toggle.onclick = () => {
    const visible = objections.filter(item => !item.hidden);
    const open = !visible.every(item => item.open);
    visible.forEach(item => {item.open = open;});
    syncObjections();
  };
  byId('sales-objection-search').oninput = e => {
    const term = e.target.value.trim().toLowerCase();
    objections.forEach(item => {
      item.hidden = !item.textContent.toLowerCase().includes(term);
      if (term && !item.hidden) item.open = true;
    });
    syncObjections();
  };
  let start = null, elapsed = 0, interval = null;
  const timerButton = byId('sales-clock-toggle');
  function paintClock() {
    const seconds = Math.floor((elapsed + (start === null ? 0 : performance.now()-start)) / 1000);
    byId('sales-clock').textContent = String(Math.floor(seconds/60)).padStart(2,'0') + ':' + String(seconds%60).padStart(2,'0');
  }
  function resetClock() {
    clearInterval(interval); start = null; elapsed = 0; paintClock();
    byId('sales-clock-reset').hidden = true; timerButton.textContent = 'Start timer';
  }
  timerButton.onclick = () => {
    if (start === null) {
      start = performance.now(); interval = setInterval(paintClock, 200); timerButton.textContent = 'Pause timer';
      byId('sales-clock-reset').hidden = false;
    } else {
      elapsed += performance.now()-start; start = null; clearInterval(interval); timerButton.textContent = 'Resume timer';
    }
    paintClock();
  };
  byId('sales-clock-reset').onclick = resetClock;

  let autoRange = null;
  function fillRange(text) {
    const low = fields.job_low, high = fields.job_high;
    if ((low.value || high.value) && (!autoRange || low.value !== autoRange[0] || high.value !== autoRange[1])) return;
    const parsed = window.BMTCampaign.parseJobValue(text);
    autoRange = parsed.low === null ? null : [String(parsed.low), String(parsed.high)];
    [low.value, high.value] = autoRange || ['', ''];
  }
  function apply(answers = {}, selected = false) {
    extras.forEach(field => {
      const key = field.dataset.salesExtra;
      field.value = answers[key] ?? defaults[key] ?? '';
      field.disabled = !selected;
    });
    autoRange = null;
    if (selected && answers.project_value) {
      const known = window.BMTCampaign.parseJobValue(answers.project_value);
      if (known.low !== null && fields.job_low.value===String(known.low) && fields.job_high.value===String(known.high)) {
        autoRange = [fields.job_low.value,fields.job_high.value];
      } else fillRange(answers.project_value);
    }
  }
  const read = () => Object.fromEntries(extras.map(field => [field.dataset.salesExtra, field.value.trim()]));
  function scenarioError() {
    if (Object.values(fields).some(field => field.type === 'number' && !field.validity.valid))
      return 'Check the job values and scenario assumptions in Discovery.';
    if (!fields.job_count.value || !fields.renewal_budget.value)
      return 'Enter an illustrative win count and later Meta budget in Scenario assumptions.';
    const low = fields.job_low.value, high = fields.job_high.value;
    if (Boolean(low) !== Boolean(high) || (low && +low > +high))
      return 'Enter both ends of the job range, with the higher amount second, or leave both blank.';
    if (fields.job_contribution.value && (!high || +fields.job_contribution.value > +high))
      return 'Check the contribution against the job value or leave it blank.';
    return '';
  }
  window.BMTSalesWorksheet = {
    apply, read, fillRange, scenarioError, resetClock,
    onChange:listen => extras.forEach(field => {field.oninput = listen;})
  };
})();

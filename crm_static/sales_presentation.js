(() => {
  'use strict';

  const element = id => document.getElementById(id);
  const leadId = document.body.dataset.leadId;
  const dialog = element('photo-viewer');
  for (const link of document.querySelectorAll('.creative a, .pair a')) {
    link.addEventListener('click', event => {
      if (!dialog.showModal || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const fullPhoto = element('full-photo');
      fullPhoto.alt = link.querySelector('img').alt;
      fullPhoto.src = link.href;
      element('photo-caption').textContent = fullPhoto.alt;
      dialog.showModal();
    });
  }
  element('close-photo').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  });
  const fullScreen = element('present-toggle');
  fullScreen.hidden = !document.documentElement.requestFullscreen;
  fullScreen.addEventListener('click', async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      fullScreen.textContent = 'Full screen unavailable';
    }
  });
  document.addEventListener('fullscreenchange', () => {
    fullScreen.textContent = document.fullscreenElement ? 'Exit full screen' : 'Full screen';
  });

  const image = element('project-photo');
  const placeholder = element('missing-photo');
  const showPlaceholder = () => { image.hidden = true; placeholder.hidden = false; };
  image.addEventListener('load', () => { image.hidden = false; placeholder.hidden = true; });
  image.addEventListener('error', showPlaceholder);
  if (image.hasAttribute('src') && image.complete && !image.naturalWidth) showPlaceholder();
  let photoTicket = 0;
  async function refreshPhoto() {
    if (!/^\d+$/.test(leadId)) return;
    const ticket = ++photoTicket;
    const ownPhoto = new RegExp('^/api/leads/' + leadId + '/presentation-photos/[a-f0-9]{32}$');
    try {
      const response = await fetch('/api/leads/' + leadId + '/presentation-data', {cache:'no-store'});
      if (!response.ok) return;
      const data = await response.json();
      if (ticket !== photoTicket || !Array.isArray(data.photos)) return;
      const photo = data.photos.find(p => p.creative_ready === true && ownPhoto.test(p.url));
      if (photo) {
        image.alt = photo.caption || 'Project photo';
        if (image.getAttribute('src') !== photo.url) image.src = photo.url;
      } else {
        image.removeAttribute('src');
        image.alt = '';
        showPlaceholder();
      }
    } catch { /* Continue showing the selected photo from this same CRM file. */ }
  }

  const dollars = new Intl.NumberFormat('en-US', {style:'currency',currency:'USD',minimumFractionDigits:0,maximumFractionDigits:2});
  const factors = new Intl.NumberFormat('en-US', {maximumFractionDigits:1});
  const formatMoney = value => dollars.format(value);
  const times = value => value > 0 && value < 0.1 ? '<0.1×' : factors.format(value) + '×';
  const range = (low, high, format) => low === high ? format(low) : format(low) + '–' + format(high);
  const optionalNumber = value => {
    if (typeof value !== 'number' && (typeof value !== 'string' || !value.trim())) return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  };
  let example;
  function showNumbers() {
    const valid = example.low > 0 && example.high >= example.low && example.high <= 10000000;
    element('numbers-blank').hidden = valid;
    element('numbers-detail').hidden = !valid;
    if (!valid) return;
    const wins = Number(element('wins').value);
    const low = wins * example.low, high = wins * example.high;
    const laterCost = 3000 + example.budget;
    element('job-range').textContent = range(example.low, example.high, formatMoney);
    element('gross-range').textContent = range(low, high, formatMoney);
    element('launch-ad').textContent = range(low / 1500, high / 1500, times);
    element('launch-all').textContent = range(low / 4500, high / 4500, times);
    element('later-ad-budget').textContent = formatMoney(example.budget);
    element('later-cost').textContent = formatMoney(laterCost);
    element('later-ad').textContent = range(low / example.budget, high / example.budget, times);
    element('later-all').textContent = range(low / laterCost, high / laterCost, times);
    const note = element('contribution');
    note.hidden = example.contribution === null || example.contribution < 0 || example.contribution > example.high;
    if (!note.hidden) {
      const remaining = wins * example.contribution - 4500;
      const effect = remaining < 0 ? 'falls short of the first period’s marketing cost by ' + formatMoney(-remaining)
        : 'leaves ' + formatMoney(remaining) + ' after the first period’s marketing cost';
      note.textContent = 'At ' + formatMoney(example.contribution) + ' contribution per job after direct project costs, this example '
        + effect + ', before fixed overhead and taxes.';
    }
  }
  element('wins').addEventListener('change', showNumbers);

  const initial = JSON.parse(element('campaign-context').textContent);
  if (String(initial.leadId ?? '') !== leadId) return;
  const initialCompany = element('advertiser').textContent.trim();
  element('initials').textContent = initialCompany.split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase();
  function render(context) {
    const plan = window.BMTCampaign.prepare(context);
    const service = plan.service === 'Your next project' ? '' : plan.service;
    const area = plan.area && plan.area.toLowerCase() !== 'your service area' ? plan.area : '';
    const focus = service ? service + (area ? ' in ' + area : '') + '. ' : (area ? 'Serving ' + area + '. ' : '');
    element('ad-copy').textContent = focus + 'Tell us about your project and request a quote.';
    const explicit = [context.low, context.high].some(value => value != null && String(value).trim());
    const budget = optionalNumber(context.adSpend), count = optionalNumber(context.count);
    example = {
      low: explicit ? optionalNumber(context.low) : plan.jobLow,
      high: explicit ? optionalNumber(context.high) : plan.jobHigh,
      budget: budget >= 900 && budget <= 1500 ? budget : 900,
      contribution: optionalNumber(context.contribution)
    };
    element('wins').value = String(Number.isInteger(count) && count >= 0 && count <= 6 ? count : 2);
    showNumbers();
  }

  // An open worksheet is authoritative, even when it starts with blank answers.
  const fresh = {...initial, low:'', high:'', job_value:'', count:'', contribution:'', adSpend:''};
  render(window.opener ? fresh : initial);
  window.addEventListener('message', event => {
    const data = event.data;
    if (!window.opener || event.origin !== location.origin || event.source !== window.opener
        || data?.type !== 'bmt-presentation-context' || String(data.leadId) !== leadId) return;
    const context = {...fresh};
    for (const key of ['trade','service','area','job_value']) {
      if (typeof data[key] === 'string') context[key] = data[key].slice(0, 500);
    }
    for (const key of ['low','high','count','contribution','adSpend']) {
      if (typeof data[key] === 'number' || typeof data[key] === 'string') context[key] = data[key];
    }
    render(context);
    refreshPhoto();
  });
  if (window.opener) window.opener.postMessage({type:'bmt-presentation-ready'}, location.origin);
})();

(() => {
  const nav = $('#email-view-nav');
  const scraped = $('#email-scraped');
  const filters = $('#email-batch-filter');
  const imports = $('#email-import-form');
  const message = $('#email-batch-message');
  const rows = $('#email-batch-rows');
  const dates = $('#email-saved-dates');
  const route = '/api/email-outreach/scraped-leads';
  const openedByLink = new URLSearchParams(location.search).get('email_view') === 'research';
  const format = new Intl.DateTimeFormat(undefined, {dateStyle:'medium', timeStyle:'short', timeZone:'Etc/GMT+7'});
  let owner = false, view = openedByLink ? 'research' : 'overview', page = 1, requestId = 0;
  let displayed = '', nextBatch = '', searchTimer, importing = false, openMatch = false;
  const stamp = value => value ? format.format(new Date(value)) + ' Vancouver' : '—';

  function source(label, url) {
    if (!url) return null;
    let parsed;
    try { parsed = new URL(url); } catch { return null; }
    if (!['https:', 'http:'].includes(parsed.protocol)) return null;
    const link = el('a', 'text-button', label);
    link.href = parsed.href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }

  function detailsFor(row) {
    const content = el('div', 'email-research-detail');
    const contact = el('p', 'email-meta', [row.email, row.phone].filter(Boolean).join(' · '));
    const action = el('div', 'email-actions');
    for (const [label, url] of [['Website', row.website], ['Service source', row.evidence_url],
      ['Published email', row.email_source_url], ['Published phone', row.phone_source_url], ['Facebook', row.facebook_url], ['Instagram', row.instagram_url], ['Inquiry page', row.inquiry_url], ['Service area source', row.location_source_url], ['Ad source', row.ad_evidence_url], ['Discovery source', row.discovery_source_url]]) {
      const link = source(label, url);
      if (link) action.append(link);
    }
    content.append(contact, action);
    if (row.discovery_credit) content.append(el('p', 'email-meta', row.discovery_credit));
    if (row.email_verification) content.append(el('p', 'email-meta', row.email_verification));
    if (row.ad_observation && row.ad_evidence_url) content.append(el('h3', '', 'Observed advertisement'), el('p', '', row.ad_observation));
    if (row.evidence_excerpt) content.append(el('h3', '', 'What we found'), el('p', '', row.evidence_excerpt));
    content.append(el('h3', '', 'Ad idea'), el('p', '', row.outreach_angle));
    if (row.photo_url && row.photo_source_url) {
      const figure = el('figure', '');
      const img = el('img', '');
      img.loading = 'lazy';
      img.referrerPolicy = 'no-referrer';
      img.alt = row.photo_caption || 'Project photo from ' + row.company_name;
      const caption = el('figcaption', 'email-meta');
      const origin = source('Photo source', row.photo_source_url);
      if (origin) caption.append(origin);
      if (row.photo_width && row.photo_height) caption.append(' · ' + row.photo_width + ' × ' + row.photo_height + ' px');
      if (row.photo_observation) caption.append(' · ' + row.photo_observation);
      if (row.photo_review) caption.append(' · ' + row.photo_review);
      img.addEventListener('error', () => { img.hidden = true; caption.prepend('Photo preview unavailable. '); }, {once:true});
      img.src = row.thumbnail_url || row.photo_url;
      figure.append(img, caption);
      content.append(figure);
    }
    if (row.hold_reason) content.append(el('p', 'email-meta', row.hold_reason));
    content.append(el('p', 'email-meta', 'Prepared ' + stamp(row.imported_at) + ' · Planned ' + row.planned_date +
      (row.first_sent_at ? ' · First email sent ' + stamp(row.first_sent_at) : ' · No confirmed first send')));
    const preview = el('button', '', 'Preview email');
    preview.type = 'button';
    const copy = el('div', 'email-original');
    preview.onclick = async () => {
      preview.disabled = true;
      try {
        const result = await api(route + '/' + row.id + '/preview');
        copy.replaceChildren();
        if (result.available) {
          copy.append(el('strong', '', result.subject), el('p','email-body', result.body));
          const followups = (result.steps || []).slice(1);
          if (followups.length) {
            const steps = el('details', '');
            steps.append(el('summary', '', 'Follow-up drafts (' + followups.length + ')'));
            for (const step of followups) steps.append(el('h3', '', 'Follow-up ' + step.step), el('p', 'email-body', step.body));
            copy.append(steps);
          }
        } else copy.append(el('p','email-meta', result.reason));
        preview.hidden = true;
      } catch (error) { copy.textContent = error.message; }
      finally { preview.disabled = false; }
    };
    content.append(preview, copy);
    return content;
  }

  function showRow(row) {
    const item = el('details', 'email-batch-record');
    const summary = el('summary', '');
    const name = el('span', 'email-batch-name');
    name.append(el('strong', '', row.company_name),
      el('small', 'email-meta', [row.city + ', ' + row.state, row.service].filter(Boolean).join(' · ')));
    const badge = el('span', 'email-batch-status', row.status);
    if (['Suppressed','On hold','Skipped'].includes(row.status)) badge.dataset.tone = 'hold';
    summary.append(name, badge);
    item.append(summary);
    item.ontoggle = () => {
      if (item.open && item.children.length === 1) item.append(detailsFor(row));
    };
    return item;
  }

  function render(data) {
    nextBatch = data.next_batch_date;
    filters.elements.day.value = data.date;
    if (!imports.elements.planned_date.value) imports.elements.planned_date.value = nextBatch;
    page = data.page;
    $('#email-batch-count').textContent = data.mode === 'sent' ? 'Provider-confirmed first emails by send date.' :
      'Nightly research grouped by its planned send date.';
    const opts = data.dates.map(day => {
      const opt = el('option', '', day.day + ' (' + day.leads + ')');
      opt.value = day.day;
      return opt;
    });
    const placeholder = el('option', '', 'Choose a saved date');
    placeholder.value = '';
    dates.replaceChildren(placeholder, ...opts);
    dates.value = data.dates.some(day => day.day === data.date) ? data.date : '';
    $('#email-saved-dates-label').hidden = data.dates.length <= 1;
    const toggle = $('#email-nightly-toggle');
    toggle.hidden = false;
    toggle.dataset.paused = String(Boolean(data.worker_paused));
    toggle.textContent = data.worker_paused ? 'Resume nightly research' : 'Pause nightly research';
    const state = $('#email-worker-state');
    state.hidden = !data.worker && !data.worker_paused;
    const currentState = data.worker_paused ? 'paused' : data.worker?.state;
    state.textContent = data.worker ? ('Nightly research · ' + currentState + ' · ' + data.worker.inspected +
      ' websites checked · Updated ' + stamp(data.worker.updated_at) + '. ' + data.worker.note) :
      (data.worker_paused ? 'Nightly research is paused.' : '');
    message.textContent = data.total ? data.total + (data.total === 1 ? ' company' : ' companies') + ' · ' + data.date : '';
    const key = JSON.stringify([data.date, data.mode, data.page, data.rows, filters.elements.search.value]);
    if (key !== displayed) {
      rows.replaceChildren(...(data.rows.length ? data.rows.map(showRow) : [el('p', 'email-empty',
        filters.elements.search.value.trim() ? 'No matching companies for this date.' :
          (data.mode === 'sent' ? 'No confirmed first emails for this date.' : 'No researched leads for this date.'))]));
      displayed = key;
    }
    if (openMatch && data.rows.length === 1) {
      const item = rows.firstElementChild;
      item.open = true;
      item.querySelector('summary').focus();
    }
    openMatch = false;
    $('#email-batch-pages').hidden = data.pages <= 1;
    $('#email-batch-prev').disabled = page <= 1;
    $('#email-batch-next').disabled = page >= data.pages;
    $('#email-batch-position').textContent = 'Page ' + page + ' of ' + data.pages;
  }

  async function load(resetDate = false) {
    if (!owner || view !== 'research' || location.hash !== '#email-outreach') return;
    const ticket = ++requestId;
    const query = new URLSearchParams({mode:filters.elements.mode.value, page:String(page)});
    const day = filters.elements.day.value;
    if (day && !resetDate) query.set('date', day);
    if (filters.elements.search.value.trim()) query.set('q', filters.elements.search.value.trim());
    scraped.setAttribute('aria-busy', 'true');
    try {
      const data = await api(route + '?' + query);
      if (ticket === requestId) render(data);
    } catch (error) {
      if (ticket !== requestId) return;
      rows.replaceChildren();
      displayed = '';
      $('#email-batch-pages').hidden = true;
      message.textContent = error.message;
    } finally {
      if (ticket === requestId) scraped.removeAttribute('aria-busy');
    }
  }

  function changeView(next) {
    view = next;
    const research = owner && view === 'research';
    $('#email-overview').hidden = research;
    scraped.hidden = !research;
    $('#email-show-scraped').setAttribute('aria-pressed', String(research));
    $('#email-show-overview').setAttribute('aria-pressed', String(!research));
    if (research) load();
    else { ++requestId; scraped.removeAttribute('aria-busy'); }
  }

  document.addEventListener('crm-email-operator', event => {
    const next = event.detail === true;
    const changed = next !== owner;
    owner = next;
    nav.hidden = !owner;
    if (changed || !owner) changeView(view);
    else if (owner && view === 'research') load();
    if (!owner) {
      ++requestId;
      rows.replaceChildren();
      dates.replaceChildren();
      imports.reset();
      message.textContent = '';
      displayed = '';
    }
  });
  document.addEventListener('crm-email-show-research', event => {
    if (!owner) return;
    page = 1;
    openMatch = true;
    filters.elements.mode.value = 'planned';
    filters.elements.day.value = event.detail.date;
    filters.elements.search.value = event.detail.email;
    changeView('research');
  });
  $('#email-show-overview').onclick = () => changeView('overview');
  $('#email-show-scraped').onclick = () => changeView('research');
  filters.onsubmit = event => { event.preventDefault(); page = 1; load(); };
  filters.elements.mode.onchange = () => { page = 1; load(true); };
  filters.elements.day.onchange = () => { page = 1; load(); };
  dates.onchange = () => { if (dates.value) { filters.elements.day.value = dates.value; page = 1; load(); } };
  filters.elements.search.oninput = () => {
    ++requestId;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { page = 1; load(); }, 180);
  };
  $('#email-batch-prev').onclick = () => { if (page > 1) { page--; load(); } };
  $('#email-batch-next').onclick = () => { page++; load(); };
  $('#email-nightly-toggle').onclick = async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api('/api/email-outreach/research-worker', {method:'POST',
        body:JSON.stringify({action:'pause', paused:button.dataset.paused !== 'true'})});
      await load();
    } catch (error) { message.textContent = error.message; }
    finally { button.disabled = false; }
  };
  $('#email-toggle-import').onclick = () => {
    imports.hidden = !imports.hidden;
    $('#email-toggle-import').setAttribute('aria-expanded', String(!imports.hidden));
    if (!imports.hidden) imports.elements.planned_date.focus();
  };
  imports.onsubmit = async event => {
    event.preventDefault();
    if (importing || !owner) return;
    const file = imports.elements.file.files[0];
    const planned = imports.elements.planned_date.value;
    importing = true;
    imports.querySelector('button').disabled = true;
    const status = $('#email-operation-status');
    status.hidden = false;
    status.textContent = 'Reading the research file…';
    try {
      if (!file || !/\.(csv|json)$/i.test(file.name)) throw Error('Choose a CSV or JSON research file.');
      if (file.size > 4500000) throw Error('Choose a file under 4.5 MB.');
      const raw = (await file.text()).replace(/^\uFEFF/, '');
      let payload;
      if (/\.csv$/i.test(file.name)) payload = {csv:raw};
      else {
        const value = JSON.parse(raw);
        payload = {rows: Array.isArray(value) ? value : value.rows};
      }
      const data = await api(route, {method:'POST', body:JSON.stringify({...payload, planned_date:planned})});
      filters.elements.mode.value = 'planned';
      filters.elements.day.value = data.planned_date;
      filters.elements.search.value = '';
      page = 1;
      status.textContent = data.imported + ' added · ' + data.duplicates + ' already saved · ' + data.identity_holds + ' held for identity review.';
      imports.elements.file.value = '';
      imports.hidden = true;
      $('#email-toggle-import').setAttribute('aria-expanded', 'false');
      await load();
    } catch (error) { status.textContent = error instanceof SyntaxError ? 'The file contains invalid JSON.' : error.message; }
    finally { importing = false; imports.querySelector('button').disabled = false; }
  };
})();

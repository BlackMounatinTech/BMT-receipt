(() => {
  const page = $('#email-outreach-page');
  const form = $('#email-plan-form');
  const status = $('#email-operation-status');
  const error = $('#email-outreach-error');
  const refresh = $('#email-outreach-refresh');
  const dateTime = new Intl.DateTimeFormat(undefined, {dateStyle: 'medium', timeStyle: 'short', timeZone: 'Etc/GMT+7'});
  const states = {
    not_connected: 'Not connected', awaiting_sync: 'Waiting for first sync',
    connected: 'Connected', sync_error: 'Sync needs attention',
  };
  const rendered = new Map();
  let revision = 0, pending = false, dirty = false;
  function stamp(value) {
    if (!value) return '';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? '' : dateTime.format(date) + ' Vancouver';
  }
  function notice(node, message) {
    node.textContent = message;
    node.hidden = !message;
  }
  function renderList(id, rows, empty, makeRow) {
    const key = JSON.stringify(rows);
    if (rendered.get(id) === key) return;
    rendered.set(id, key);
    $(id).replaceChildren(...(rows.length ? rows.map(makeRow) : [el('p', 'email-empty', empty)]));
  }
  function showReply(row, warm) {
    const box = el('article', 'email-record');
    box.append(el('h3', '', row.company || row.email),
      el('p', 'email-meta', [row.email, stamp(row.received_at), row.status === 'later' ? 'Contact later' : ''].filter(Boolean).join(' · ')),
      el('p', 'email-body', row.reply_text || 'Reply body unavailable.'));
    if (row.original_subject || row.original_body) {
      const original = el('details', 'email-original');
      original.append(el('summary', '', 'Email they replied to'));
      if (row.original_subject) original.append(el('strong', '', row.original_subject));
      if (row.original_body) original.append(el('p', 'email-body', row.original_body));
      box.append(original);
    }
    const actions = el('div', 'email-actions');
    if (row.phone) {
      const phone = el('a', '', row.phone);
      phone.href = 'tel:' + String(row.phone).replace(/[^0-9+*#,;]/g, '');
      actions.append(phone);
    }
    if (row.research_id && row.research_date) {
      const research = el('button', '', 'View research');
      research.type = 'button';
      research.onclick = () => document.dispatchEvent(new CustomEvent('crm-email-show-research',
        {detail:{date:row.research_date, email:row.email}}));
      actions.append(research);
    }
    if (row.lead_id && row.profile_visible !== false) {
      const profile = el('button', '', 'Open lead');
      profile.type = 'button';
      profile.onclick = async () => {
        try {
          const available = (await api('/api/leads')).leads;
          const match = available.find(lead => String(lead.id) === String(row.lead_id));
          if (!match) throw new Error('This CRM lead is no longer available.');
          await openLead(match);
        } catch (e) { notice(error, e.message); }
      };
      actions.append(profile);
    }
    const options = warm
      ? [['handled', 'Mark callback handled']]
      : [['interested', 'Interested'], ['later', 'Contact later'], ['declined', 'Declined'], ['handled', 'Mark handled']];
    for (const [outcome, label] of options) {
      if (row.status === outcome) continue;
      const button = el('button', '', label);
      button.type = 'button';
      button.onclick = () => change('/review/' + encodeURIComponent(row.id), {outcome}, 'Reply updated.');
      actions.append(button);
    }
    box.append(actions);
    return box;
  }
  function showDraft(row) {
    const details = el('details', 'email-record');
    details.append(el('summary', '', [row.company || row.email, row.subject].filter(Boolean).join(' · ')),
      el('p', 'email-meta', row.email), el('p', 'email-body', row.body));
    if (row.source_url) {
      try {
        const source = new URL(row.source_url);
        if (['https:', 'http:'].includes(source.protocol)) {
          const link = el('a', 'text-button', row.evidence_kind || 'View research source');
          link.href = source.href;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          details.append(link);
        }
      } catch {}
    }
    (row.followups || []).forEach((body, index) => {
      details.append(el('h3', '', 'Follow-up ' + (index + 1)), el('p', 'email-body', body));
    });
    return details;
  }
  function render(data) {
    const operator = data.operator === true;
    document.dispatchEvent(new CustomEvent('crm-email-operator', {detail: operator}));
    const provider = data.provider || 'Instantly';
    $('#email-provider-status').textContent = provider + ' · ' + (states[data.connection_status] || 'Status unavailable');
    $('#email-sync-at').textContent = data.last_sync_at ? 'Last sync ' + stamp(data.last_sync_at) : '';
    $('#email-sync-note').textContent = data.sync_note || '';
    const mailboxInfo = [];
    if (data.mailbox_count != null) mailboxInfo.push(data.mailbox_count + ' mailboxes');
    if (data.active_mailboxes != null) mailboxInfo.push(data.active_mailboxes + ' active');
    if (data.warming_mailboxes != null) mailboxInfo.push(data.warming_mailboxes + ' warming');
    if (data.provider_daily_limit != null) mailboxInfo.push('Provider daily limit ' + data.provider_daily_limit);
    if (data.unknown_sent > 0) mailboxInfo.push(data.unknown_sent + ' additional sends with an unknown sequence step');
    notice($('#email-provider-limits'), mailboxInfo.join(' · '));
    for (const [id, value] of Object.entries({
      '#email-limit': data.daily_limit, '#email-new-sent': data.new_sent,
      '#email-followups-sent': data.followups_sent, '#email-followups-due': data.followups_due,
      '#email-available-new': data.available_new
    })) $(id).textContent = value == null ? '—' : value.toLocaleString();
    $('#email-owner-message').hidden = operator;
    $('#email-planning').hidden = !operator;
    const boxes = operator ? data.mailboxes || [] : [];
    $('#email-mailboxes').hidden = boxes.length === 0;
    renderList('#email-mailbox-list', boxes, 'No sender mailboxes available.', mailbox => {
      const record = el('div', 'email-record');
      const info = [];
      if (mailbox.daily_limit != null) info.push('Daily limit ' + mailbox.daily_limit);
      if (mailbox.warmup_score != null) info.push('Warm-up score ' + mailbox.warmup_score);
      record.append(el('strong', '', mailbox.email), el('span', 'email-meta', info.join(' · ')));
      return record;
    });
    page.querySelectorAll('.email-private').forEach(section => { section.hidden = !operator; });
    if (!operator) {
      notice($('#email-dispatch'), '');
      for (const id of ['#email-drafts', '#email-warm-replies', '#email-review-replies']) {
        $(id).replaceChildren(); rendered.delete(id);
      }
      return;
    }
    if (!dirty) {
      form.elements.daily_limit.value = data.daily_limit ?? '';
      form.elements.followup_count.value = data.followup_count ?? '';
    }
    const dispatch = data.dispatch || {};
    let dispatchText = dispatch.enabled ? 'Automatic enrollment enabled.' : 'Automatic enrollment is off.';
    if (data.batch_time) dispatchText += ' Planned batch time ' + data.batch_time + ' Vancouver.';
    if (dispatch.note) dispatchText += ' ' + dispatch.note;
    notice($('#email-dispatch'), dispatchText);
    const cadence = data.cadence_days || [];
    $('#email-cadence').textContent = cadence.length ? 'Wait ' + cadence.join(', then ') + ' days between successive emails.' : '';
    const drafts = data.drafts || [];
    $('#email-drafts-export').hidden = drafts.length === 0;
    notice($('#email-staging-note'), data.staging_note || '');
    $('#email-stage-drafts').hidden = !data.staging_enabled || !drafts.some(draft => !draft.staged);
    renderList('#email-drafts', drafts, 'No prepared drafts yet.', showDraft);
    renderList('#email-warm-replies', data.warm_replies || [], 'No callbacks waiting.', row => showReply(row, true));
    renderList('#email-review-replies', data.review_replies || [], 'No replies to review.', row => showReply(row, false));
  }
  async function load() {
    const ticket = ++revision;
    refresh.disabled = true;
    try {
      const data = await api('/api/email-outreach');
      if (ticket !== revision) return false;
      render(data);
      notice(error, '');
      return true;
    } catch (e) {
      if (ticket === revision) notice(error, e.message);
      return false;
    } finally {
      if (ticket === revision) refresh.disabled = false;
    }
  }
  async function change(path, body, savedText) {
    if (pending) return;
    pending = true;
    ++revision;
    page.setAttribute('aria-busy', 'true');
    for (const target of page.querySelectorAll('.email-private, #email-planning')) target.inert = true;
    notice(status, '');
    try {
      const result = await api('/api/email-outreach' + path, {method: 'POST', body: JSON.stringify(body)});
      if (path === '/settings') dirty = false;
      if (path === '/stage') {
        const counts = ['accepted', 'skipped', 'pending'].map(key => result[key] + ' ' + key);
        notice(status, result.message || counts.join(', ') + '.');
      } else {
        notice(status, result.message || savedText);
      }
      await load();
    } catch (e) {
      notice(error, e.message);
    } finally {
      pending = false;
      page.removeAttribute('aria-busy');
      refresh.disabled = false;
      for (const target of page.querySelectorAll('.email-private, #email-planning')) target.inert = false;
    }
  }
  form.oninput = () => { dirty = true; };
  form.onsubmit = event => {
    event.preventDefault();
    change('/settings', {daily_limit: Number(form.elements.daily_limit.value), followup_count: Number(form.elements.followup_count.value)}, 'Sending plan saved.');
  };
  $('#email-prepare-drafts').onclick = () => change('/drafts', {}, 'Draft preparation finished.');
  $('#email-stage-drafts').onclick = () => {
    if (confirm('Verify these addresses and add them to the Instantly lead list? Verification can use Instantly credits.')) {
      change('/stage', {confirm: true}, '');
    }
  };
  function refreshVisible() {
    if (!pending && !document.hidden && location.hash === '#email-outreach') load();
  }
  refresh.onclick = refreshVisible;
  document.addEventListener('crm-email-outreach-open', refreshVisible);
  document.addEventListener('visibilitychange', refreshVisible);
  setInterval(refreshVisible, 60000);
  refreshVisible();
})();

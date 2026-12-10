(function (root, factory) {
 'use strict';
 const api = factory(root);
 if (typeof module === 'object' && module.exports) module.exports = api;
 else {
  root.BMTPriorities = api;
  const ready = () => api.bind(root.document);
  if (root.document?.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', ready, {once:true});
  else ready();
 }
})(typeof window !== 'undefined' ? window : globalThis, function (root) {
 'use strict';
 const PERIODS = Object.freeze({today:'Today', tomorrow:'Tomorrow', week:'This Week', month:'This Month'});
 const NOTES = 'https://bmdw-estimator.onrender.com/notes/';
 const bindings = new WeakMap();
 const number = value => typeof value === 'number' && Number.isFinite(value) && value >= 0 ? new Intl.NumberFormat('en-US', {maximumFractionDigits:0}).format(value) : '—';
 const expectedNumber = value => typeof value === 'number' && Number.isFinite(value) && value >= 0 ? new Intl.NumberFormat('en-US', {maximumFractionDigits:1}).format(value) : '—';
 const date = value => {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return 'date not set';
  const parsed = new Date(value + 'T12:00:00Z');
  return Number.isFinite(parsed.getTime()) ? new Intl.DateTimeFormat('en-US', {timeZone:'UTC', month:'short', day:'numeric', year:'numeric'}).format(parsed) : 'date not set';
 };
 const stamp = value => {
  const parsed = value ? new Date(value) : null;
  return parsed && Number.isFinite(parsed.getTime()) ? new Intl.DateTimeFormat('en-US', {timeZone:'America/Vancouver', month:'short', day:'numeric', hour:'numeric', minute:'2-digit'}).format(parsed) + ' Vancouver' : '';
 };
 const clock = value => {
  if (typeof value !== 'string' || !/^([01]\d|2[0-3]):[0-5]\d$/.test(value)) return 'time not set';
  const [hours, minutes] = value.split(':').map(Number);
  return (hours % 12 || 12) + ':' + String(minutes).padStart(2,'0') + (hours < 12 ? ' a.m.' : ' p.m.');
 };

 async function requestJSON(path, options = {}, {fetch:fetcher = root.fetch?.bind(root), document:doc = root.document} = {}) {
  const writing = !['GET','HEAD'].includes((options.method || 'GET').toUpperCase());
  function unavailable(status, unreadable = false) {
   const detail = status >= 400 ? 'CRM is temporarily unavailable (HTTP ' + status + '). It may be restarting.' : unreadable ? 'CRM returned an unreadable response.' : 'Could not reach the CRM.';
   const error = Error(detail + (writing ? ' Your request may already have completed. Refresh to check before trying again.' : ' Refresh to try again.'));
   error.status = status; error.uncertain = writing; return error;
  }
  let response;
  try {
   response = await fetcher(path, {...options, headers:{'Content-Type':'application/json', 'X-CSRF-Token':doc?.querySelector('meta[name=csrf]')?.content || '', ...options.headers}});
  } catch (_) { throw unavailable(null); }
  let data;
  try { data = JSON.parse(await response.text()); } catch (_) { throw unavailable(response.status, true); }
  if (!response.ok) {
   if (response.status >= 500) throw unavailable(response.status);
   const error = Error(data?.error || 'Could not complete the request.'); error.status = response.status; error.uncertain = false; throw error;
  }
  return data;
 }

 function create({document:doc = root.document, host = doc?.querySelector('#vision-priorities'), request} = {}) {
  if (!doc || !host) return null;
  request = request || ((path, options) => requestJSON(path, options, {document:doc}));
  let data = null, revision = null, dirty = false, stale = false, busy = false, loading = false, loadTicket = 0, edits = 0, period = 'today', destroyed = false;
  const fields = {}, tabs = {}, cards = {};
  function el(tag, text, cls) { const node = doc.createElement(tag); if (text !== undefined) node.textContent = text; if (cls) node.className = cls; return node; }
  function button(text, action, cls) { const node = el('button', text, cls); node.type = 'button'; node.onclick = action; return node; }
  const header = el('div', undefined, 'priorities-heading'), heading = el('div'), title = el('h2', 'Call targets'); title.id = 'priorities-title';
  const goal = el('p', 'Loading your goal…', 'priorities-goal'); goal.id = 'priorities-goal'; heading.append(title);
  const actions = el('div', undefined, 'priorities-actions');
  const refreshButton = button('Refresh', () => load()), syncButton = button('Sync now', () => sync(), 'primary');
  refreshButton.id = 'priorities-refresh'; syncButton.id = 'priorities-sync'; actions.append(refreshButton, syncButton); header.append(heading, actions);
  const intro = el('p', 'Choose one calling level for the day.', 'priorities-hint'); intro.id = 'priorities-instruction';
  const cadence = el('p', 'Today/Tomorrow update daily; week goals weekly; month goals monthly.', 'priorities-hint');
  const assumptions = el('p', 'Call targets meet the roadmap requirement and your saved daily floors. Expected bookings use the planning rates: 5% book, 75% show, 30% close.', 'priorities-hint');
  const metrics = el('div', undefined, 'priorities-metrics');
  for (const key of ['today','tomorrow','week','month']) {
   const card = el('div', undefined, 'priorities-metric'), label = el('h3', PERIODS[key]), calls = el('strong', '—'), bookings = el('span', '—'), clients = el('span', '—');
   card.dataset.priorityMetric = key; card.append(label, calls, bookings, clients); cards[key] = {label, calls, bookings, clients}; metrics.append(card);
  }
  const navigation = el('div', undefined, 'priorities-tabs'); navigation.setAttribute('role','tablist'); navigation.setAttribute('aria-label','Priority period');
  const tasksPanel = el('div', undefined, 'priorities-panel'); tasksPanel.id = 'priorities-tasks'; tasksPanel.setAttribute('role','tabpanel');
  const tasksHeading = el('h3');
  const scopeHint = el('p', 'Shared team target: these call totals are for the team, not one person.', 'priorities-scope'); scopeHint.id = 'priorities-scope'; scopeHint.hidden = true;
  const planState = el('p','','priorities-plan-state'); planState.id = 'priorities-plan-state'; planState.hidden = true;
  const taskList = el('div',undefined,'priorities-options'), workload = el('p', '', 'priorities-hint'); taskList.id = 'priorities-goals'; taskList.setAttribute('role','list'); workload.id = 'priorities-workload';
  const nextPriority = el('section',undefined,'priorities-next-priority'), nextPriorityText = el('p'); nextPriority.id = 'priorities-next-priority'; nextPriority.hidden = true; nextPriorityText.id = 'priorities-next-priority-text'; nextPriority.append(el('h4','Next priority'),nextPriorityText);
  const meetings = el('p','','priorities-meetings'); meetings.id = 'priorities-meetings'; meetings.hidden = true; tasksPanel.append(tasksHeading,taskList,nextPriority,meetings);
  for (const [key, label] of Object.entries(PERIODS)) {
   const tab = button(label, () => selectPeriod(key)); tab.id = 'priorities-tab-' + key; tab.dataset.priorityPeriod = key;
   tab.setAttribute('role','tab'); tab.setAttribute('aria-controls', tasksPanel.id);
   tab.onkeydown = event => {
    const keys = Object.keys(PERIODS), current = keys.indexOf(period); let next;
    if (event.key === 'ArrowRight') next = keys[(current + 1) % keys.length];
    else if (event.key === 'ArrowLeft') next = keys[(current + keys.length - 1) % keys.length];
    else if (event.key === 'Home') next = keys[0]; else if (event.key === 'End') next = keys[keys.length - 1];
    if (next) { event.preventDefault(); selectPeriod(next); tabs[next].focus(); }
   };
   tabs[key] = tab; navigation.append(tab);
  }
  const notesLink = el('a', 'Choose one in Mickey’s Notes'); notesLink.className = 'priorities-notes-link'; notesLink.href = NOTES; notesLink.target = '_blank'; notesLink.rel = 'noopener noreferrer';
  const schedule = el('p', 'Loading automatic sync status…', 'priorities-schedule'); schedule.id = 'priorities-schedule'; schedule.setAttribute('role','status');
  const syncState = el('p', '', 'priorities-hint'); syncState.id = 'priorities-notes-state';
  const error = el('p', '', 'priorities-error'); error.id = 'priorities-error'; error.hidden = true; error.setAttribute('role','alert');
  const status = el('p', '', 'priorities-status'); status.id = 'priorities-state'; status.setAttribute('role','status');
  const annual = el('section', undefined, 'priorities-annual'); annual.id = 'priorities-annual';
  const annualTitle = el('h2', 'The whole route to the close'), annualIntro = el('p', '25 active clients by January 31. Build toward 1,000 by October, then demonstrate retention and management independence through December. January 2028 is the target close. Intermediate targets are an accelerated planning scenario, gated by cash and delivery capacity.', 'priorities-hint');
  const fundingNote = el('p', '', 'priorities-hint'); fundingNote.id='priorities-funding';
  const annualCards = el('div', undefined, 'priorities-months');
  annualIntro.textContent += ' Monthly funnel figures belong to each paid-client cohort. The weekly workbook schedules upstream calling one week earlier and shows extra founder prospecting separately; extra calls do not create automatic sales.';
  const download = el('a', 'Download the weekly roadmap and cash model'); download.href='/crm-assets/downloads/BMT-Exit-Roadmap.xlsx'; download.className='priorities-notes-link';
  annual.append(annualTitle, annualIntro, fundingNote, annualCards, download);
  const planning = el('details',undefined,'priorities-planning'); planning.id = 'priorities-planning'; planning.open = false;
  planning.append(el('summary','Planning details'),goal,el('p','Client count uses confirmed first payments recorded in the CRM.','priorities-hint'),metrics,assumptions,planState,scopeHint,workload,annual);
  const details = el('details', undefined, 'priorities-settings'); details.append(el('summary','Goal, availability and sync settings'));
  const form = el('form'); form.id = 'priorities-settings-form';
  const enabledLabel = el('label', undefined, 'priorities-enabled'), enabled = el('input'); enabled.type = 'checkbox'; enabled.id = 'priorities-enabled'; enabled.name = 'enabled'; fields.enabled = enabled;
  enabledLabel.append(enabled, el('span','Automatically sync daily priorities to Mickey’s Notes')); form.append(enabledLabel);
  const visionLabel = el('label', undefined, 'priorities-enabled'), followVision = el('input'); followVision.type = 'checkbox'; followVision.id = 'priorities-follow-vision'; followVision.name = 'follow_vision'; fields.follow_vision = followVision;
  visionLabel.append(followVision, el('span','Follow Vision milestones')); form.append(visionLabel);
  const grid = el('div', undefined, 'priorities-fields');
  function field(name, title, type, attrs = {}) {
   const label = el('label', title), input = el('input'); input.name = name; input.id = 'priorities-' + name.replaceAll('_','-'); input.type = type;
   Object.assign(input, attrs); fields[name] = input; label.htmlFor = input.id; label.append(input); grid.append(label); return input;
  }
  field('target_clients','Manual paying-client goal','number',{min:'1',max:'100000',step:'1',required:true});
  field('day_hours','Usual available hours / weekday','number',{min:'6',max:'16',step:'.25',required:true});
  field('availability_date','Day with different availability','date',{required:true});
  field('availability_hours','Available hours on that date','number',{min:'6',max:'16',step:'.25',required:true});
  field('target_date','Manual target date','date',{required:true}); field('push_time','Daily sync · Vancouver time','time',{required:true});
  field('daily_min_calls','Daily calling Min','number',{min:'1',max:'100000',step:'1',required:true});
  field('daily_max_calls','Daily calling Max','number',{min:'1',max:'100000',step:'1',required:true});
  form.append(grid, el('p','Daily Min and Max set the calling floors. The roadmap can raise all three options when more calls are needed. Availability shows the founder’s capacity and any extra team coverage required. Choose one option in Mickey’s Notes.', 'priorities-hint'));
  const formActions = el('div', undefined, 'priorities-actions'), saveButton = el('button','Save settings','primary'); saveButton.type = 'submit'; saveButton.id = 'priorities-save';
  const reloadButton = button('Discard draft & load saved settings', () => load({replaceSettings:true})); reloadButton.id = 'priorities-reload'; formActions.append(saveButton,reloadButton); form.append(formActions); details.append(form);
  host.replaceChildren(header,intro,navigation,tasksPanel,notesLink,cadence,schedule,syncState,error,status,details,planning);

  function setError(message) { error.textContent = message || ''; error.hidden = !message; }
  function buttons() {
   refreshButton.disabled = busy || loading; syncButton.disabled = busy || loading || !data || dirty || stale;
   saveButton.disabled = busy || loading || !data || !dirty || stale; reloadButton.disabled = busy || loading;
   for (const [key,input] of Object.entries(fields)) input.disabled = !data || (fields.follow_vision.checked && ['target_clients','target_date'].includes(key));
   reloadButton.hidden = !dirty && !stale;
  }
  function fill(settings) {
   fields.enabled.checked = settings.enabled === true;
   fields.follow_vision.checked = settings.follow_vision !== false;
   for (const key of Object.keys(fields).filter(key => !['enabled','follow_vision'].includes(key))) fields[key].value = settings[key] === null || settings[key] === undefined ? ({day_hours:10,availability_date:'2026-12-03',availability_hours:14,daily_min_calls:150,daily_max_calls:300}[key] ?? '') : String(settings[key]);
  }
  function currentSettings() {
   return {enabled:fields.enabled.checked, follow_vision:fields.follow_vision.checked, target_clients:Number(fields.target_clients.value), target_date:fields.target_date.value,
    daily_min_calls:Number(fields.daily_min_calls.value), daily_max_calls:Number(fields.daily_max_calls.value), day_hours:Number(fields.day_hours.value), availability_date:fields.availability_date.value, availability_hours:Number(fields.availability_hours.value), push_time:fields.push_time.value,
    daily_focus:data.settings.daily_focus ?? '', weekly_focus:data.settings.weekly_focus ?? '', monthly_focus:data.settings.monthly_focus ?? ''};
  }
  function markDirty(key) { if (['target_clients','target_date'].includes(key)) fields.follow_vision.checked = false; dirty = true; edits++; status.textContent = stale ? 'Your settings draft is kept. Load saved settings before saving again.' : 'Unsaved settings. Save before syncing.'; buttons(); }
  for (const [key,input] of Object.entries(fields)) { if (['enabled','follow_vision'].includes(key)) input.onchange = () => markDirty(key); else input.oninput = () => markDirty(key); }
  form.onsubmit = event => { event.preventDefault(); return save(); };
  function selectPeriod(key) {
   period = key;
   for (const [name,tab] of Object.entries(tabs)) { tab.setAttribute('aria-selected',String(name === key)); tab.tabIndex = name === key ? 0 : -1; }
   tasksPanel.setAttribute('aria-labelledby',tabs[key].id);
   tasksHeading.textContent = PERIODS[key] + ' · calling goal'; taskList.replaceChildren(); workload.textContent = '';
   const values = data?.periods?.[key] || {}, budget = values.workload;
   const planTimes = [];
   if (stamp(values.generated_at)) planTimes.push('Plan generated: ' + stamp(values.generated_at));
   if (stamp(values.next_refresh_at)) planTimes.push('Next refresh: ' + stamp(values.next_refresh_at));
   planState.textContent = planTimes.join(' · '); planState.hidden = !planTimes.length;
   scopeHint.hidden = (values.operating_scope || data?.operating_scope || data?.metrics?.operating_scope) !== 'team';
   if (budget) {
    const parts = [['calling_hours','calling'],['meetings_hours','scheduled meetings'],['follow_up_hours','follow-up'],['onboarding_hours','delivery'],['prep_hours','preparation'],['review_hours','review / hiring'],['break_hours','breaks']].filter(([field]) => typeof budget[field] === 'number' && (field !== 'meetings_hours' || values.upcoming_sales_calls > 0)).map(([field,label]) => budget[field] + 'h ' + label);
    workload.textContent = budget.available_hours + ' hours available: ' + parts.join(' · ') + '. ';
   }
   if (typeof values.expected_bookings === 'number') {
    const outcomes = [values.expected_bookings.toFixed(1) + ' bookings'];
    if (typeof values.expected_held === 'number') outcomes.push(values.expected_held.toFixed(1) + ' eventual held meetings');
    if (typeof values.expected_wins === 'number') outcomes.push(values.expected_wins.toFixed(1) + ' eventual paid deals');
    workload.textContent += 'At the assumed rates, ' + number(values.target_calls) + ' dials create about ' + outcomes.join(', ') + '. Meetings and wins occur later; these are pipeline expectations.';
   }
   if (typeof values.required_calls === 'number') workload.textContent += ' Roadmap and goal pace require at least ' + number(values.required_calls) + ' calls this period; the minimum option includes that requirement.';
   if (values.capacity_shortfall_calls > 0) workload.textContent += ' Team capacity needed beyond the founder: ' + number(values.capacity_shortfall_calls) + ' dials this period.';
   const tasks = Array.isArray(values.tasks) ? values.tasks : [], callGoal = tasks.find(task => task?.key === 'call_goal');
   const action = tasks.find(task => task?.key === 'priority_action' && typeof task.text === 'string' && task.text.trim());
   nextPriority.hidden = !action; nextPriorityText.textContent = action ? action.text : '';
   intro.textContent = 'Choose one calling level for ' + (['today','tomorrow'].includes(key) ? 'the day' : 'this period') + '. ' + (action ? 'Then complete the next priority below.' : 'You only need to complete one calling option.');
   if (callGoal) taskList.dataset.priorityGoal = 'call_goal'; else delete taskList.dataset.priorityGoal;
   const options = Array.isArray(callGoal?.options) ? callGoal.options : [];
   for (const key of ['minimum','standard','maximum']) {
    const option = options.find(item => item?.key === key && typeof item.text === 'string' && item.text.trim());
    if (!option) continue;
    const row = el('div',option.text,'priorities-option'); row.dataset.priorityOption = key; row.setAttribute('role','listitem'); taskList.append(row);
   }
   if (!taskList.children.length) taskList.append(el('p',data ? 'No call options available yet. Refresh to load the saved goal.' : 'Call options will appear after loading.','priorities-empty'));
   meetings.hidden = !(typeof values.upcoming_sales_calls === 'number' && values.upcoming_sales_calls > 0);
   meetings.textContent = meetings.hidden ? '' : number(values.upcoming_sales_calls) + ' upcoming sales meeting' + (values.upcoming_sales_calls === 1 ? '' : 's') + ' in this period.';
   notesLink.href = NOTES + ({today:'',tomorrow:'tomorrow',week:'lists/week',month:'lists/month'}[key]);
   notesLink.textContent = 'Choose one in Mickey’s Notes'; notesLink.setAttribute('aria-label','Choose one ' + PERIODS[key] + ' calling option in Mickey’s Notes');
  }
  function render() {
   if (!data) return;
   const settings = data.settings || {}, progress = data.metrics || {}, notes = data.notes_sync || {}, effective = data.effective_goal || settings;
   goal.textContent = number(progress.paying_clients) + ' of ' + number(effective.target_clients) + ' paying clients · by ' + date(effective.target_date) + (effective.label ? ' · ' + effective.label : '');
   for (const [key,card] of Object.entries(cards)) {
    const values = data.periods?.[key] || {};
    const scope = values.operating_scope || data.operating_scope || progress.operating_scope;
    card.label.textContent = PERIODS[key] + (scope === 'team' ? ' · shared team target' : '');
    card.calls.textContent = 'Calls: ' + number(values.actual_calls) + ' · Min ' + number(values.min_calls ?? values.target_calls) + ' · Max ' + number(values.max_calls);
    card.bookings.textContent = 'Bookings: ' + number(values.actual_bookings) + ' recorded · Min ' + expectedNumber(values.min_bookings ?? values.target_bookings) + ' · Max ' + expectedNumber(values.max_bookings) + ' expected';
    card.clients.hidden = typeof values.target_clients !== 'number' || typeof values.actual_clients !== 'number';
    card.clients.textContent = number(values.actual_clients) + ' / ' + number(values.target_clients) + ' new paying clients';
   }
   schedule.textContent = settings.enabled === true ? 'Automatic daily sync: ' + clock(settings.push_time) + ' Vancouver.' : 'Automatic daily sync is paused.';
   const parts = [];
   if (notes.state) parts.push('Status: ' + notes.state + '.');
   if (settings.enabled === true && stamp(notes.next_run_at)) parts.push('Next run: ' + stamp(notes.next_run_at) + '.');
   if (stamp(notes.last_success_at)) parts.push('Last successful sync: ' + stamp(notes.last_success_at) + '.');
   if (notes.error) parts.push('Sync error: ' + notes.error);
   if (notes.result && typeof notes.result === 'object') {
    const counts = [['added','Added'],['updated','Updated'],['skipped','Skipped']].filter(([key]) => typeof notes.result[key] === 'number').map(([key,label]) => label + ': ' + number(notes.result[key]));
    if (counts.length) parts.push(counts.join(' · ') + '.');
   }
   syncState.textContent = parts.join(' ') || 'No successful sync has been recorded yet.';
   syncState.className = notes.error ? 'priorities-error' : 'priorities-hint';
   annualCards.replaceChildren();
   const cashPlan=data.roadmap?.financial_metadata;
   fundingNote.textContent=cashPlan ? 'This cash scenario requires ' + new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(cashPlan.minimum_opening_cash) + ' opening working capital. Opening cash is an editable zero placeholder. The US$125,000 owner withdrawal is conditional on collections and reserves; the current model places it on ' + date(cashPlan.owner_lump_date) + '.' : '';
   for (const row of data.roadmap?.months || []) {
    const card = el('article', undefined, 'priorities-month'), title = el('h3', row.label), stats = el('dl', undefined, 'priorities-month-stats');
    for (const [label,value] of [['Active-client floor',row.target_clients],['New paid deals',row.gross_new_clients],['Execution dials',row.financial?.execution_dials ?? row.dials],['Meetings booked · cohort',row.bookings],['Meetings held · cohort',row.held]]) { const item=el('div'); item.append(el('dt',label),el('dd',number(value)));stats.append(item); }
    if (row.financial) {
     const cash = value => new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(value);
     for (const [label,value] of [['Payroll',row.financial.payroll],['Cash collected',row.financial.cash_collected],['Operating cash out',row.financial.operating_cash_out],['Net after owner draws',row.financial.net_after_owner]]) { const item=el('div'); item.append(el('dt',label+' · USD'),el('dd',cash(value)));stats.append(item); }
    }
    card.append(title, stats, el('p', row.milestone || '', 'priorities-hint'));
    if (row.financial?.new_paid_hires) card.append(el('p','Paid starts this month: '+row.financial.new_paid_hires+'.','priorities-hint'));
    const hiring = el('details'); hiring.append(el('summary','People and capacity'));
    const hires = Array.isArray(row.hires) ? row.hires.join(' ') : row.hires || ''; hiring.append(el('p',hires,'priorities-hint'));
    if (row.staffing) { const list=el('ul'); for (const [role,count] of Object.entries(row.staffing)) list.append(el('li', role.replaceAll('_',' ') + ': ' + new Intl.NumberFormat('en-US',{maximumFractionDigits:2}).format(count) + ' FTE'));hiring.append(list); }
    card.append(hiring);annualCards.append(card);
   }
   selectPeriod(period);
  }
  function validRecord(value) { return value && Number.isInteger(value.revision) && value.settings && typeof value.settings === 'object'; }
  async function load({replaceSettings = false} = {}) {
   if (busy || destroyed) return false;
   const ticket = ++loadTicket; loading = true; buttons(); setError(''); status.textContent = 'Loading goal tracker…';
   try {
    const result = await request('/api/priorities');
    if (destroyed || ticket !== loadTicket) return false;
    if (!validRecord(result)) throw Error('The goal tracker returned an incomplete response. Your draft is kept.');
    const preserve = dirty && !replaceSettings;
    if (preserve && result.revision !== revision) stale = true;
    data = result;
    if (!preserve) { revision = result.revision; dirty = false; stale = false; fill(result.settings); }
    render(); status.textContent = stale ? 'Settings changed elsewhere. Your draft is kept; load saved settings to review before saving.' : preserve ? 'Results refreshed. Your unsaved settings are kept.' : 'Saved goal and priorities loaded.';
    return true;
   } catch (failure) { if (!destroyed && ticket === loadTicket) { setError(failure.message); status.textContent = 'Could not refresh. Your current settings are kept.'; } return false; }
   finally { if (!destroyed && ticket === loadTicket) { loading = false; buttons(); } }
  }
  async function save() {
   if (busy || loading || destroyed || !data || !dirty || stale) return false;
   if (typeof form.reportValidity === 'function' && !form.reportValidity()) return false;
   const settings = currentSettings();
   if (!Number.isInteger(settings.target_clients) || settings.target_clients < 1 || settings.target_clients > 100000 || !/^\d{4}-\d{2}-\d{2}$/.test(settings.target_date) || !/^([01]\d|2[0-3]):[0-5]\d$/.test(settings.push_time) || ['daily_focus','weekly_focus','monthly_focus'].some(key => settings[key].length > 160)) { setError('Check the goal, date, daily sync time and focus lengths.'); return false; }
   if (![settings.daily_min_calls,settings.daily_max_calls].every(value => Number.isInteger(value) && value >= 1 && value <= 100000) || settings.daily_max_calls < settings.daily_min_calls) { setError('Choose whole daily call levels from 1 to 100,000. Max must include at least the Min.'); return false; }
   busy = true; ++loadTicket; const savedEdits = edits; buttons(); setError(''); status.textContent = 'Saving settings…';
   try {
    const result = await request('/api/priorities/settings',{method:'POST',body:JSON.stringify({revision,settings})});
    if (destroyed) return false;
    if (!validRecord(result)) { const failure = Error('Could not confirm the saved settings. Refresh to check before trying again.'); failure.uncertain = true; throw failure; }
    data = result; revision = result.revision; dirty = edits !== savedEdits; stale = false;
    if (!dirty) fill(result.settings); render(); status.textContent = dirty ? 'Settings saved. New edits are still unsaved.' : 'Settings saved. Automatic sync uses this schedule; Sync now applies the priorities immediately.'; return true;
   } catch (failure) {
    if (!destroyed) { if (failure.status === 409 || failure.uncertain) stale = true; setError(failure.message); status.textContent = stale ? 'Your draft is kept. Load saved settings to review before saving again.' : 'Settings were not saved. Your draft is kept.'; } return false;
   } finally { if (!destroyed) { busy = false; buttons(); } }
  }
  async function sync() {
   if (busy || loading || destroyed || !data) return false;
   if (dirty || stale) { status.textContent = 'Save or reload your settings before syncing.'; return false; }
   const previousSuccess = data.notes_sync?.last_success_at;
   busy = true; ++loadTicket; buttons(); setError(''); status.textContent = 'Syncing saved priorities to Mickey’s Notes…';
   try {
    const result = await request('/api/priorities/sync',{method:'POST',body:'{}'});
    if (destroyed) return false;
    if (!validRecord(result)) throw Error('Could not confirm the sync result. Refresh to check before trying again.');
    const preserve = dirty;
    data = result;
    if (preserve && result.revision !== revision) stale = true;
    if (!preserve) { revision = result.revision; fill(result.settings); }
    render();
    const notes = result.notes_sync || {}, failed = Boolean(notes.error) || notes.state === 'error';
    status.textContent = failed ? 'Sync needs attention. Saved CRM settings are unchanged.' : notes.state === 'syncing' ? 'Sync in progress.' : notes.state === 'synced' && stamp(notes.last_success_at) && notes.last_success_at !== previousSuccess ? 'Synced to Mickey’s Notes. Complete and move tasks there.' : 'Notes sync request finished. Review the saved status above.';
    if (dirty) status.textContent += ' New settings edits are still unsaved.';
    return !failed;
   } catch (failure) { if (!destroyed) { setError(failure.message); status.textContent = 'Could not confirm the Notes sync. Refresh to check its status before trying again.'; } return false; }
   finally { if (!destroyed) { busy = false; buttons(); } }
  }
  selectPeriod(period); buttons();
  return {load,save,sync,destroy() { destroyed = true; ++loadTicket; }};
 }
 function bind(document = root.document) {
  const host = document?.querySelector('#vision-priorities'); if (!host) return null;
  if (bindings.has(host)) return bindings.get(host);
  const ui = create({document,host}); bindings.set(host,ui); if(root.location?.hash==='#vision')ui.load();
  root.addEventListener?.('hashchange', () => { if (root.location?.hash === '#vision') ui.load(); });
  return ui;
 }
 return Object.freeze({create,bind,requestJSON,PERIODS});
});

(() => {
  const worksheet = document.getElementById('sales-saved-meetings');
  let selected = '';
  let labels;
  function questionLabels() {
    if (!labels) labels = api('/api/sales-call/questions').catch(error => {
      labels = null;
      throw error;
    });
    return labels;
  }

  function showAnswers(host, saved, definition) {
    const prompts = saved.question_prompts || definition.common.map(([key, text]) => [key, text.split('\n')[0]]);
    const names = {...Object.fromEntries(definition.follow_up), ...definition.extra_labels, trade:'Contractor type'};
    const list = document.createElement('dl');
    const add = (question, value) => {
      const term = document.createElement('dt');
      term.textContent = question;
      const answer = document.createElement('dd');
      answer.textContent = value || 'Not recorded';
      list.append(term, answer);
    };
    const handled = new Set();
    for (const [key, question] of prompts) {
      add(question, saved.answers[key]);
      handled.add(key);
    }
    for (const [key, value] of Object.entries(saved.answers)) {
      if (value && !handled.has(key)) add(names[key] || key.replaceAll('_', ' '), value);
    }
    for (const [stage, item] of Object.entries(saved.coaching || {})) {
      if (item.notes) add(stage.charAt(0).toUpperCase() + stage.slice(1) + ' notes', item.notes);
      for (const response of Object.values(item.responses || {})) {
        if (response.answer) add(response.prompt, response.answer);
      }
    }
    host.replaceChildren(list);
  }

  function show(root, leadId) {
    root.replaceChildren();
    if (!leadId) return;
    const base = '/api/leads/' + encodeURIComponent(leadId) + '/sales-call/meetings';
    const panel = document.createElement('details');
    const title = document.createElement('summary');
    title.textContent = 'Saved meeting history';
    const rows = document.createElement('div');
    panel.append(title, rows);
    root.append(panel);
    let loaded = false;
    panel.ontoggle = async () => {
      if (!panel.open || loaded) return;
      loaded = true;
      rows.textContent = 'Loading saved meetings…';
      try {
        const {meetings} = await api(base);
        rows.replaceChildren();
        if (!meetings.length) rows.textContent = 'No saved meetings yet.';
        for (const meeting of meetings) {
          const entry = document.createElement('details');
          const heading = document.createElement('summary');
          heading.textContent = 'Meeting ' + meeting.number + ' · ' + new Date(meeting.saved_at).toLocaleString();
          const answers = document.createElement('div');
          entry.append(heading, answers);
          rows.append(entry);
          let opened = false;
          entry.ontoggle = async () => {
            if (!entry.open || opened) return;
            opened = true;
            answers.textContent = 'Loading answers…';
            try {
              const [snapshot, definition] = await Promise.all([api(base + '/' + encodeURIComponent(meeting.id)), questionLabels()]);
              showAnswers(answers, snapshot, definition);
            } catch (error) {
              opened = false;
              answers.textContent = error.message;
            }
          };
        }
      } catch (error) {
        loaded = false;
        rows.textContent = error.message;
      }
    };
  }
  window.BMTSalesMeetingHistory = {show};
  document.addEventListener('crm-sales-prospect-selected', event => {
    selected = String(event.detail.id || '');
    if (worksheet) show(worksheet, selected);
  });
  document.addEventListener('crm-sales-meeting-saved', event => {
    if (worksheet && selected === String(event.detail.id)) show(worksheet, selected);
  });
})();

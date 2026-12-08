// One research session per open booking form. Only Gather Information starts a job.
function bookingResearch(form, updateSendButton, updateZone) {
  const controls = $('#booking-research-controls');
  const gather = $('#gather-booking-information');
  const status = $('#booking-research-status');
  const material = $('#booking-ad-material');
  const figure = $('#booking-ad-photo');
  const imageBox = $('#booking-photo-image');
  const ready = $('#booking-photo-ready');
  const photoStatus = $('#booking-photo-status');
  const skip = $('#skip-booking-photo');
  let current = null;
  let timer;

  function query() {
    return new URLSearchParams({
      project: form.elements.namedItem('booking_project').value.trim(),
      area: form.elements.namedItem('booking_area').value.trim()
    }).toString();
  }
  function blocked() {
    return !!current && !current.skipped && !current.readyId && !current.error &&
      !!(current.starting || current.checking || current.loadingPhoto || current.running);
  }
  function draw() {
    const s = current;
    if (!s) return;
    gather.disabled = s.starting || s.running || form.inert;
    gather.textContent = s.starting || s.running ? 'Gathering information…' : 'Gather Information';
    status.textContent = s.error || s.phase || '';
    const service = s.material?.service, area = s.material?.area;
    material.hidden = !(s.started || service || area || s.photo);
    $('#booking-ad-details').textContent = [service, area].filter(Boolean).join(' · ');
    figure.hidden = !s.photo || !!s.photoError || s.skipped;
    ready.hidden = !s.readyId;
    let message = '';
    if (s.skipped) message = 'Your confirmation will go out without a project photo.';
    else if (s.photoError) message = 'The photo could not load. Gather information again to retry, or send without a project photo.';
    else if (!s.readyId && blocked()) message = 'Looking for a matching project photo…';
    else if (s.started && !s.readyId) message = 'No matching project photo is ready. You can send the ad example with text only.';
    photoStatus.textContent = message;
    skip.hidden = !blocked() || !s.started;
    updateSendButton();
  }
  function showPhoto(s, photo) {
    if (s.photo && photo?.id === s.photo.id) return;
    s.photo = photo;
    s.readyId = '';
    s.loadingPhoto = !!photo;
    s.photoError = false;
    imageBox.replaceChildren();
    if (!photo) return;
    const img = document.createElement('img');
    img.alt = photo.caption || 'Company project photo';
    function loaded(ok) {
      if (s !== current || s.photo !== photo || s.skipped) return;
      s.loadingPhoto = false;
      s.photoError = !ok;
      s.readyId = ok ? photo.id : '';
      draw();
    }
    img.onload = () => loaded(true);
    img.onerror = () => loaded(false);
    imageBox.append(img);
    img.src = photo.url;
  }
  function poll(s) {
    timer = setTimeout(() => {
      if (s !== current) return;
      if (document.hidden || $('#booking-page').hidden) poll(s);
      else refresh(s);
    }, 3000);
  }
  async function refresh(s, start = false) {
    if (s !== current) return;
    clearTimeout(timer);
    const ticket = ++s.ticket;
    const fields = query();
    if (start) {
      s.started = s.starting = true;
      s.skipped = false;
      s.error = '';
      s.phase = 'Research requested.';
      if (s.photoError) showPhoto(s, null);
      draw();
    }
    try {
      const data = await api('/api/leads/' + s.id + '/booking-research?' + fields,
        start ? {method:'POST', body:'{}'} : {});
      if (s !== current || ticket !== s.ticket) return;
      s.starting = s.checking = false;
      if (fields !== query()) return refresh(s);
      if (Object.hasOwn(data, 'company_timezone')) updateZone(data);
      const job = data.job;
      s.running = !!job && ['queued','running'].includes(job.state);
      s.started = s.started || !!job || !!data.report;
      s.error = job?.error || '';
      s.phase = s.running
        ? (data.worker_online === false ? 'Research queued. The Mac worker is offline.' : job.phase || 'Checking the company’s information.')
        : data.report ? 'Company research saved.' : '';
      s.material = data.material;
      showPhoto(s, s.skipped ? null : data.material?.photo || null);
      if (s.running) poll(s);
    } catch (error) {
      if (s !== current || ticket !== s.ticket) return;
      s.starting = s.checking = s.running = false;
      s.error = error.message;
    }
    draw();
  }
  function close() {
    clearTimeout(timer);
    current = null;
    controls.hidden = true;
  }
  function open(id) {
    close();
    controls.hidden = false;
    current = {id, ticket:0, readyId:'', phase:'', started:false};
    imageBox.replaceChildren();
    draw();
    refresh(current);
  }
  function fieldsChanged() {
    const s = current;
    if (!s || s.skipped) return;
    clearTimeout(timer);
    showPhoto(s, null);
    s.material = null;
    s.checking = true;
    draw();
    // The outstanding POST will fetch the new values once the job has been queued.
    if (s.starting) return;
    ++s.ticket;
    timer = setTimeout(() => refresh(s), 350);
  }
  gather.onclick = () => { if (current && !gather.disabled) return refresh(current, true); };
  skip.onclick = () => {
    if (!current) return;
    current.skipped = true;
    showPhoto(current, null);
    draw();
  };
  return {open, close, fieldsChanged, blocked, photoId:() => current?.readyId || '',
    sendWithoutPhoto:() => !!current?.started && !current.readyId && !blocked()};
}

/* Local controls for The Story's recorded narration. No CRM data access. */
(function () {
  'use strict';
  const page = document.querySelector('#vision-page');
  if (!page) return;
  const audio = page.querySelector('#story-audio');
  const play = page.querySelector('#story-audio-play');
  const label = page.querySelector('#story-audio-play-label');
  const restart = page.querySelector('#story-audio-restart');
  const speed = page.querySelector('#story-audio-speed');
  const status = page.querySelector('#story-audio-status');
  const story = page.querySelector('#vision-story');
  if (!audio || !play || !label || !restart || !speed || !status) return;
  let started = false;
  let loading = false;

  function durationText(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return '';
    const rounded = Math.round(seconds);
    const minutes = Math.floor(rounded / 60);
    const remainder = rounded % 60;
    return minutes + ':' + String(remainder).padStart(2, '0');
  }

  function updateButton() {
    play.setAttribute('aria-pressed', String(!audio.paused && !audio.ended));
    label.textContent = loading ? 'Loading audio…' : audio.ended ? 'Listen again' : !audio.paused ? 'Pause narration' : started ? 'Resume The Story' : 'Listen to The Story';
  }

  function fail() {
    loading = false;
    audio.pause();
    updateButton();
    status.textContent = 'The audio could not load. Press Listen to try again, or use Download audio.';
  }

  async function begin() {
    if (story) story.open = true;
    if (audio.error) audio.load();
    if (audio.ended) audio.currentTime = 0;
    loading = true;
    updateButton();
    status.textContent = 'Loading the narration…';
    try {
      await audio.play();
    } catch (error) {
      loading = false;
      updateButton();
      if (error && error.name === 'AbortError') return;
      status.textContent = 'Playback could not start. Press Listen to try again, or use the audio controls or Download audio.';
    }
  }

  play.addEventListener('click', function () {
    if (!audio.paused || loading) {
      audio.pause();
      loading = false;
      updateButton();
      status.textContent = 'Paused. Resume whenever you are ready.';
    } else begin();
  });
  restart.addEventListener('click', function () {
    audio.currentTime = 0;
    begin();
  });
  speed.addEventListener('change', function () {
    audio.playbackRate = Number(speed.value);
  });
  audio.addEventListener('loadedmetadata', function () {
    if (!started && !loading) status.textContent = 'Complete story · ' + durationText(audio.duration) + ' at normal speed.';
  });
  audio.addEventListener('playing', function () {
    started = true;
    loading = false;
    updateButton();
    status.textContent = 'Playing The Story' + (Number.isFinite(audio.duration) ? ' · ' + durationText(audio.duration) + ' at normal speed.' : '.');
  });
  audio.addEventListener('pause', function () {
    loading = false;
    updateButton();
    if (!audio.ended && started) status.textContent = 'Paused. Resume whenever you are ready.';
  });
  audio.addEventListener('ended', function () {
    loading = false;
    updateButton();
    status.textContent = 'The Story is finished. Listen again or restart from the beginning.';
  });
  audio.addEventListener('waiting', function () {
    if (!audio.paused) status.textContent = 'Buffering the narration…';
  });
  audio.addEventListener('error', fail);
  audio.addEventListener('ratechange', function () {
    const matching = Array.from(speed.options).some(option => Number(option.value) === audio.playbackRate);
    if (matching) speed.value = String(audio.playbackRate);
  });
  updateButton();
})();

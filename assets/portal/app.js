(() => {
  'use strict';

  const kiwixBase = `${window.location.protocol}//${window.location.hostname}:8080/`;

  document.querySelectorAll('[data-kiwix]').forEach((link) => {
    link.href = kiwixBase;
  });

  document.querySelectorAll('[data-kiwix-query]').forEach((link) => {
    const query = link.dataset.kiwixQuery || '';
    const url = new URL('search', kiwixBase);
    url.searchParams.set('pattern', query);
    link.href = url.toString();
  });

  const powerPanel = document.getElementById('power-panel');
  if (powerPanel) {
    const openButton = document.getElementById('power-open');
    const message = document.getElementById('power-message');
    const pinRow = document.getElementById('power-pin-row');
    const pinInput = document.getElementById('power-pin');
    const confirmButton = document.getElementById('power-confirm');
    const closeButton = document.getElementById('power-close');
    const choices = powerPanel.querySelectorAll('[data-power-action]');
    const wording = {
      poweroff: {
        ask: 'Shut down this server? Everyone connected will lose the library. Downloads resume the next time it starts.',
        button: 'Yes, shut down now',
        done: 'Shutting down. Wait about 30 seconds, until the green light stops flashing, before removing power.',
      },
      reboot: {
        ask: 'Restart this server? Everyone connected will be disconnected for a minute or two.',
        button: 'Yes, restart now',
        done: 'Restarting. Reconnect to the Wi-Fi in a minute or two.',
      },
    };
    const idle = 'Choose what to do with this server.';
    let chosen = null;
    let pinRequired = false;

    const reset = () => {
      chosen = null;
      message.textContent = idle;
      confirmButton.hidden = true;
      pinRow.hidden = true;
      pinInput.value = '';
      choices.forEach((button) => { button.hidden = false; });
    };

    openButton.addEventListener('click', async () => {
      powerPanel.hidden = false;
      reset();
      powerPanel.scrollIntoView({ behavior: 'smooth', block: 'center' });
      try {
        const response = await fetch('/api/power', { cache: 'no-store' });
        if (!response.ok) throw new Error('unavailable');
        pinRequired = Boolean((await response.json()).pin_required);
      } catch (error) {
        message.textContent = 'Power control is not available on this server.';
        choices.forEach((button) => { button.hidden = true; });
      }
    });

    choices.forEach((button) => {
      button.addEventListener('click', () => {
        chosen = button.dataset.powerAction;
        message.textContent = wording[chosen].ask;
        confirmButton.textContent = wording[chosen].button;
        confirmButton.hidden = false;
        pinRow.hidden = !pinRequired;
        choices.forEach((other) => { other.hidden = true; });
      });
    });

    confirmButton.addEventListener('click', async () => {
      if (!chosen) return;
      confirmButton.disabled = true;
      try {
        const response = await fetch('/api/power', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: chosen, pin: pinInput.value }),
        });
        const result = await response.json().catch(() => ({}));
        if (response.ok) {
          message.textContent = wording[chosen].done;
          confirmButton.hidden = true;
          pinRow.hidden = true;
        } else {
          message.textContent = result.error || 'The server refused the request.';
        }
      } catch (error) {
        message.textContent = 'Could not reach the server. It may already be shutting down.';
      } finally {
        confirmButton.disabled = false;
      }
    });

    closeButton.addEventListener('click', () => {
      powerPanel.hidden = true;
      reset();
    });
  }

  const maintPanel = document.getElementById('maint-panel');
  if (maintPanel) {
    const openButton = document.getElementById('maint-open');
    const message = document.getElementById('maint-message');
    const pinRow = document.getElementById('maint-pin-row');
    const pinInput = document.getElementById('maint-pin');
    const confirmButton = document.getElementById('maint-confirm');
    const closeButton = document.getElementById('maint-close');
    const logBox = document.getElementById('maint-log');
    const choices = maintPanel.querySelectorAll('[data-maint-action]');
    const wording = {
      'retry-downloads': {
        ask: 'Retry the downloads now? Finished files are kept and only missing or failed items are fetched again. Needs an internet connection.',
        button: 'Yes, retry now',
        done: 'Retry started. It runs in the background. Reload this page in a minute and check the status box and the download report.',
      },
      'restart-kiwix': {
        ask: 'Restart the search server? Searches and archive pages stop for a few seconds.',
        button: 'Yes, restart',
        done: 'Search server restarting. Reload the page in a few seconds.',
      },
      'show-log': {
        ask: 'Show the last lines of the download log?',
        button: 'Show log',
        done: 'Latest download log (newest at the bottom):',
      },
    };
    const idle = 'Choose a maintenance task.';
    let chosen = null;
    let pinRequired = false;

    const reset = () => {
      chosen = null;
      message.textContent = idle;
      confirmButton.hidden = true;
      pinRow.hidden = true;
      pinInput.value = '';
      logBox.hidden = true;
      logBox.textContent = '';
      choices.forEach((button) => { button.hidden = false; });
    };

    openButton.addEventListener('click', async () => {
      maintPanel.hidden = false;
      reset();
      maintPanel.scrollIntoView({ behavior: 'smooth', block: 'center' });
      try {
        const response = await fetch('/api/maint', { cache: 'no-store' });
        if (!response.ok) throw new Error('unavailable');
        pinRequired = Boolean((await response.json()).pin_required);
      } catch (error) {
        message.textContent = 'Maintenance is not available on this server.';
        choices.forEach((button) => { button.hidden = true; });
      }
    });

    choices.forEach((button) => {
      button.addEventListener('click', () => {
        chosen = button.dataset.maintAction;
        message.textContent = wording[chosen].ask;
        confirmButton.textContent = wording[chosen].button;
        confirmButton.hidden = false;
        pinRow.hidden = !pinRequired;
        logBox.hidden = true;
        choices.forEach((other) => { other.hidden = true; });
      });
    });

    confirmButton.addEventListener('click', async () => {
      if (!chosen) return;
      confirmButton.disabled = true;
      try {
        const response = await fetch('/api/maint', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: chosen, pin: pinInput.value }),
        });
        const result = await response.json().catch(() => ({}));
        if (response.ok) {
          message.textContent = wording[chosen].done;
          if (chosen === 'show-log') {
            logBox.textContent = String(result.text || '');
            logBox.hidden = false;
            logBox.scrollTop = logBox.scrollHeight;
          }
          confirmButton.hidden = true;
          pinRow.hidden = true;
          choices.forEach((other) => { other.hidden = false; });
          chosen = null;
        } else {
          message.textContent = result.error || 'The server refused the request.';
        }
      } catch (error) {
        message.textContent = 'Could not reach the server.';
      } finally {
        confirmButton.disabled = false;
      }
    });

    closeButton.addEventListener('click', () => {
      maintPanel.hidden = true;
      reset();
    });
  }

  const myFilesCard = document.getElementById('my-files-card');
  if (myFilesCard) {
    // /my-files-status answers 204 when the My files page is switched on and 404 when it
    // is off. Never probe /my-files/ itself: with a password it answers 401, and the
    // browser would pop up a login box on every page load.
    fetch('/my-files-status', { method: 'HEAD', cache: 'no-store' })
      .then((response) => { if (response.status === 204) myFilesCard.hidden = false; })
      .catch(() => {});
  }

  const statusGrid = document.getElementById('status-grid');
  if (!statusGrid) return;

  const formatBytes = (bytes) => {
    if (!Number.isFinite(bytes)) return 'Unknown';
    const gib = bytes / (1024 ** 3);
    return `${gib.toFixed(gib >= 100 ? 0 : 1)} GiB`;
  };

  const metric = (value, label, wide = false) => {
    const item = document.createElement('div');
    item.className = `metric${wide ? ' wide' : ''}`;
    const strong = document.createElement('strong');
    const caption = document.createElement('span');
    strong.textContent = value;
    caption.textContent = label;
    item.append(strong, caption);
    return item;
  };

  const countText = (available, expected, legacy) => {
    if (Number.isFinite(available) && Number.isFinite(expected) && expected > 0) {
      return `${available} of ${expected}`;
    }
    return String(Number.isFinite(legacy) ? legacy : 0);
  };

  fetch('/status.json', { cache: 'no-store' })
    .then((response) => {
      if (!response.ok) throw new Error('No status file');
      return response.json();
    })
    .then((status) => {
      const items = [
        metric(status.kiwix === 'ok' ? 'Online' : 'Check', 'Search server'),
        metric(countText(status.zimCount, status.expectedZimCount, status.zimCount), 'Knowledge archives'),
        metric(countText(status.documentCount, status.expectedDocumentCount, status.documentCount), 'Local documents'),
        metric(status.mapState === 'ready' ? 'Ready' : (status.mapState === 'downloading' ? 'Downloading' : 'Not ready'), 'Offline map'),
        metric(formatBytes(status.freeBytes), 'Storage free'),
        metric(status.hotspot === 'ok' ? 'Online' : 'Check', 'Axiom Wi-Fi'),
      ];

      if (status.downloadState && !['complete', 'ready', 'idle'].includes(status.downloadState)) {
        const position = Number(status.currentIndex) > 0 && Number(status.currentTotal) > 0
          ? ` · item ${status.currentIndex} of ${status.currentTotal}`
          : '';
        const bytes = Number(status.currentBytes) > 0 && Number(status.currentTotalBytes) > 0
          ? ` · ${formatBytes(status.currentBytes)} of ${formatBytes(status.currentTotalBytes)}`
          : '';
        const detail = status.currentItem
          ? `${status.downloadState}: ${status.currentItem}${position}${bytes}`
          : status.downloadState;
        items.push(metric(detail, 'Library installation in progress', true));
      }

      const issuesPanel = document.getElementById('issues-panel');
      const issuesList = document.getElementById('issues-list');
      if (issuesPanel && issuesList) {
        const issues = Array.isArray(status.issues) ? status.issues : [];
        const sourceLabels = { kiwix: 'Archive', documents: 'Manual', toolbox: 'Toolbox' };
        issuesList.replaceChildren(...issues.map((issue) => {
          const row = document.createElement('li');
          const tag = document.createElement('span');
          tag.className = `issue-tag${issue.required ? ' required' : ''}`;
          tag.textContent = issue.required ? 'Required' : 'Optional';
          const text = document.createElement('span');
          text.textContent = `${sourceLabels[issue.source] || 'Item'}: ${issue.name} \u2014 ${issue.message}`;
          row.append(tag, text);
          return row;
        }));
        issuesPanel.hidden = issues.length === 0;
      }

      statusGrid.replaceChildren(...items);
      statusGrid.setAttribute('aria-busy', 'false');

      const hostLabel = document.getElementById('host-label');
      if (hostLabel) {
        const generated = status.generated ? ` · Updated ${status.generated}` : '';
        hostLabel.textContent = `${status.hostname || 'box'}${generated}`;
      }
    })
    .catch(() => {
      statusGrid.replaceChildren(metric('Starting', 'Status will update shortly', true));
      statusGrid.setAttribute('aria-busy', 'false');
    });
})();

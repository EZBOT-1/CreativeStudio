(() => {
  const node = (tag, text, className) => {
    const value = document.createElement(tag);
    if (text != null) value.textContent = text;
    if (className) value.className = className;
    return value;
  };
  const disclosure = (label, content, key = label) => {
    const details = node('details');
    details.dataset.designKey = key;
    details.append(node('summary', label), content);
    return details;
  };
  const code = text => node('pre', text, 'chat-code design-code');
  const image = (src, alt) => {
    const element = node('img');
    element.src = src;
    element.alt = alt;
    element.loading = 'lazy';
    return element;
  };
  const startable = new Set(['Passed', 'Failed', 'Blocked', 'Canceled', 'Restored']);

  window.mountDesignLoop = ({ kind, card, menu, input, modal, chooseProject, model, project, attachments, effort, onState }) => {
    if (typeof pywebview.api.design_loop_status !== 'function') return;
    const open = node('button', 'Design loop', 'chat-menu-row');
    menu.append(open);
    const panel = node('section', null, 'design-loop');
    panel.hidden = true;
    panel.setAttribute('aria-label', 'Design loop activity');
    const heading = node('h3', 'Design loop');
    const status = node('p', '', 'design-state');
    const details = node('div', null, 'design-evidence');
    const bar = node('div', null, 'actions');
    const meter = node('progress');
    meter.max = 8;
    meter.setAttribute('aria-label', 'Stages reviewed in this iteration');
    const notice = node('p', '', 'note');
    notice.setAttribute('role', 'status');
    panel.append(heading, status, studioProgressTrack(meter, 4), bar, notice, details);
    card.insertBefore(panel, card.querySelector('.chat-composer'));

    function configure() {
      const dialog = modal('Start a design loop');
      dialog.classList.add('design-config');
      const form = node('form');
      const field = (label, value, { placeholder = '', type = 'text', multiline = false } = {}) => {
        const wrap = node('label', label);
        const element = node(multiline ? 'textarea' : 'input');
        if (!multiline) element.type = type;
        element.value = value;
        element.placeholder = placeholder;
        wrap.append(element);
        form.append(wrap);
        return element;
      };
      const folder = node('p', project() || 'Choose the folder you want the agent to work on.', 'note');
      const pick = node('button', 'Choose project folder');
      pick.type = 'button';
      pick.onclick = async () => {
        await chooseProject.onclick();
        folder.textContent = project() || 'Choose the folder you want the agent to work on.';
      };
      form.append(folder, pick);
      const task = field('Task', input.value, { multiline: true });
      task.required = true;
      const selected = model();
      const coding = field('Installed Ollama model', selected?.startsWith('ollama:') ? selected.slice(7) : 'auto');
      const preview = field('Static HTML preview', '', { placeholder: 'index.html' });
      const server = field('Or start a local web preview (JSON)', '', { placeholder: '{"argv":["python","app.py"],"port":8765}' });
      const desktop = field('Or launch a Windows app (JSON)', '', { placeholder: '{"argv":["python","app.py"]}' });
      const commands = field('Approved commands (JSON)', '', { multiline: true, placeholder: '[["python","-m","unittest"]]' });
      const steps = field('Interaction and assertions (JSON)', '', { multiline: true, placeholder: '[{"action":"text","selector":"#result","value":"Ready"}]' });
      const rounds = field('Maximum iterations', '3', { type: 'number' });
      rounds.min = 1; rounds.max = 6; rounds.required = true;
      const review = field('Require a vision model review', '', { type: 'checkbox' }); review.setAttribute('role','switch');
      const approval = field('Approve edits in this folder and the exact commands above. Commands run with your Windows account permissions.', '', { type: 'checkbox' });
      approval.required = true;
      const error = node('p', '', 'note');
      error.setAttribute('role', 'alert');
      const controls = node('div', null, 'actions');
      const launch = node('button', 'Start design loop', 'primary');
      const close = node('button', 'Cancel');
      close.type = 'button';
      close.onclick = () => dialog.close();
      controls.append(launch, close);
      form.append(error, controls);
      dialog.append(form);
      form.onsubmit = async event => {
        event.preventDefault();
        launch.disabled = true;
        try {
          await pywebview.api.design_loop_start(task.value, { model: coding.value.trim(), preview: preview.value.trim(),
            commands: JSON.parse(commands.value || '[]'), steps: JSON.parse(steps.value || '[]'),
            server: server.value ? JSON.parse(server.value) : null, desktop: desktop.value ? JSON.parse(desktop.value) : null,
            iterations: Number(rounds.value), require_vision: review.checked, attachments: attachments(),
            effort: effort() }, approval.checked, kind);
          dialog.close();
          void poll();
        } catch (failure) {
          error.textContent = failure.message || String(failure);
          launch.disabled = false;
        }
      };
      dialog.showModal();
    }
    open.onclick = () => {
      menu.closest('details').open = false;
      configure();
    };

    function compare(pair) {
      const group = node('div', null, 'design-comparison');
      const pairGrid = node('div', null, 'design-image-grid');
      pairGrid.append(image(pair.before, 'Before'), image(pair.after, 'After'));
      const overlay = node('div', null, 'design-overlay');
      const after = image(pair.after, 'After');
      overlay.append(image(pair.before, 'Before'), after);
      const slider = node('input');
      slider.type = 'range'; slider.value = 50;
      slider.setAttribute('aria-label', 'Reveal before and after');
      slider.oninput = () => { after.style.clipPath = 'inset(0 ' + (100 - Number(slider.value)) + '% 0 0)'; };
      slider.oninput();
      group.append(pairGrid, overlay, slider, disclosure('Highlight changed pixels', image(pair.diff, 'Changed pixels highlighted')));
      return group;
    }

    function render(state) {
      panel.hidden = !state;
      if (!state) return;
      heading.textContent = state.prompt;
      const last = state.iterations.at(-1);
      const completed = last?.stages.filter(stage => !['Pending','Running'].includes(stage.status)).length || 0;
      const waiting = ['Queued','Running'].includes(state.status) && !completed;
      studioSetProgress(meter, waiting ? null : completed, !['Queued','Running'].includes(state.status));
      status.textContent = [state.status, state.stage, state.iteration ? 'Iteration ' + state.iteration + ' of ' + state.config.iterations : '',
        completed ? Math.round(completed / meter.max * 100) + '% of stages reviewed' : '', state.message].filter(Boolean).join(' · ');
      studioLoadingText(status,waiting);
      const button = (label, action) => {
        const control = node('button', label);
        control.onclick = async () => {
          if (action === 'rollback' && !window.confirm('Restore the original versions of the files changed by this task?')) return;
          control.disabled = true;
          try { await pywebview.api.design_loop_control(action, kind); notice.textContent = ''; }
          catch (failure) { notice.textContent = failure.message || String(failure); }
          finally { control.disabled = false; void poll(); }
        };
        bar.append(control);
      };
      bar.replaceChildren();
      if (state.status === 'Running') button('Pause', 'pause');
      if (['Paused','Pausing'].includes(state.status)) button('Resume', 'resume');
      if (!startable.has(state.status) && state.status !== 'Stopping') button('Stop', 'stop');
      if (['Failed','Blocked','Canceled'].includes(state.status)) button('Retry', 'retry');
      if (startable.has(state.status) && state.status !== 'Restored' && state.changes.length) button('Restore checkpoint', 'rollback');

      const expanded = new Set([...details.querySelectorAll('details[open]')].map(row => row.dataset.designKey));
      details.replaceChildren();
      const activity = node('ol', null, 'design-events');
      for (const event of state.events.slice(-50)) {
        const row = node('li', event.message);
        if (event.command) row.append(code(JSON.stringify(event.command)));
        if (event.observed || event.output) row.append(code(event.observed || event.output));
        activity.append(row);
      }
      const latest = state.events.at(-1);
      if (latest?.tool) details.append(node('p', latest.tool + (latest.command ? ' · ' + JSON.stringify(latest.command) : ''), 'note'));
      if (state.events.length) details.append(disclosure('Activity', activity));
      for (const iteration of [...state.iterations].reverse()) {
        const stepsList = node('div', null, 'design-stages');
        const key = 'attempt-' + (iteration.attempt || 1) + '-iteration-' + iteration.number;
        for (const stage of iteration.stages) {
          const evidence = node('div');
          if (stage.message) evidence.append(node('p', stage.message));
          for (const [name, value] of Object.entries(stage)) {
            if (['name','status','message'].includes(name)) continue;
            evidence.append(disclosure(name, code(JSON.stringify(value, null, 2)), key + stage.name + name));
          }
          stepsList.append(disclosure(stage.name + ' · ' + stage.status, evidence, key + stage.name));
        }
        details.append(disclosure('Attempt ' + (iteration.attempt || 1) + ' · Iteration ' + iteration.number, stepsList, key));
      }
      if (state.changes.length) {
        const files = node('div');
        for (const file of state.changes) files.append(disclosure(file.path, code(file.diff), 'file-' + file.path));
        details.append(disclosure(state.changes.length + ' files changed', files, 'changes'));
      }
      if (state.screenshots.length) {
        const captures = node('div', null, 'design-image-grid');
        for (const shot of state.screenshots) {
          const figure = node('figure');
          figure.append(image(shot.url, shot.label), node('figcaption', shot.label + ' · ' + shot.width + ' px'));
          captures.append(figure);
        }
        details.append(disclosure('Screenshots (' + state.screenshots.length + ')', captures, 'shots'));
      }
      for (const pair of state.comparisons.slice(-6)) {
        details.append(disclosure(pair.width + ' px · ' + pair.changed_pixels_percent + '% of pixels changed', compare(pair), pair.diff));
      }
      for (const row of details.querySelectorAll('details')) row.open = expanded.has(row.dataset.designKey);
    }

    let lastUpdate = '', polling = false;
    async function poll() {
      if (!card.isConnected || polling) return;
      polling = true;
      try {
        const state = await pywebview.api.design_loop_status(kind);
        const update = JSON.stringify(state);
        if (update !== lastUpdate) { lastUpdate = update; render(state); onState(state); }
      } catch (failure) {
        if (!panel.hidden) notice.textContent = failure.message || String(failure);
      } finally { polling = false; }
    }
    const timer = setInterval(() => card.isConnected ? void poll() : clearInterval(timer), 850);
    void poll();
  };
})();

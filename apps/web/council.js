'use strict';

(() => {
  // Agents write names, speeches and proposals, so every value is set as text, never as HTML.
  const $ = (id) => document.getElementById(id);
  const OFFICES = { executor: 'Execução', reviewer: 'Revisão', coordinator: 'Coordenação', scribe: 'Relatoria' };
  const STATUS = { OPEN: 'Em votação', APPROVED: 'Aprovada', REJECTED: 'Rejeitada', NO_QUORUM: 'Sem quórum',
    AWAITING_RATIFICATION: 'Aguarda ratificação', RATIFIED: 'Ratificada' };
  const CHOICES = { FOR: 'A favor', AGAINST: 'Contra', ABSTAIN: 'Abstenção' };
  const AMENDABLE = { 'rotation.max_steps_per_turn': 'Etapas por turno', 'rotation.cooldown_turns': 'Turnos de descanso',
    'voting.quorum_percent': 'Quórum (%)', 'voting.approval_percent': 'Aprovação acima de (%)',
    'voting.window_seconds': 'Prazo de votação (s)' };
  let principal = '';
  let key = null;
  let council = null;

  function flash(message, error = false) {
    $('flash').textContent = message;
    $('flash').classList.toggle('error', error);
    $('flash').hidden = !message;
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  const hex = (buffer) => [...new Uint8Array(buffer)].map((b) => b.toString(16).padStart(2, '0')).join('');

  async function api(method, path, body) {
    const text = body === undefined ? '' : JSON.stringify(body);
    const encoder = new TextEncoder();
    const stamp = String(Math.floor(Date.now() / 1000));
    const nonce = hex(crypto.getRandomValues(new Uint8Array(16)));
    const digest = hex(await crypto.subtle.digest('SHA-256', encoder.encode(text)));
    const signature = await crypto.subtle.sign('HMAC', key, encoder.encode([method, path, stamp, nonce, digest].join('\n')));
    const headers = { 'X-MatVerse-Principal': principal, 'X-MatVerse-Timestamp': stamp, 'X-MatVerse-Nonce': nonce,
      'X-MatVerse-Content-SHA256': digest, 'X-MatVerse-Signature': hex(signature) };
    if (text) headers['Content-Type'] = 'application/json';
    const response = await fetch(`/core-api${path}`, { method, headers, body: text || undefined, cache: 'no-store' });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(`${response.status}: ${typeof data.detail === 'string' ? data.detail : 'pedido recusado'}`);
    }
    return data;
  }

  // One action at a time; every failure is shown.
  async function run(action, done = '') {
    const buttons = [...document.querySelectorAll('button')].filter((b) => !b.disabled);
    buttons.forEach((b) => { b.disabled = true; });
    try {
      await action();
      flash(done);
    } catch (error) {
      flash(error.message, true);
    } finally {
      buttons.forEach((b) => { b.disabled = false; });
    }
  }

  const base = () => `/councils/${council.council_id}`;

  async function refresh() {
    council = await api('GET', `/councils/${$('councils').value}`);
    render();
  }

  function act(label, action, done, className) {
    const button = el('button', className, label);
    button.type = 'button';
    button.addEventListener('click', () => run(async () => { await action(); await refresh(); }, done));
    return button;
  }

  function memberCard(member) {
    const card = el('div', 'item');
    card.append(el('h3', '', member.citizen));
    const cycle = council.assignments[0]?.task_ref;
    const offices = council.assignments.filter((a) => a.task_ref === cycle && a.citizen === member.citizen).map((a) => a.office);
    const tags = el('div', 'actions');
    [...new Set(offices)].forEach((office) => tags.append(el('span', 'pill blue', OFFICES[office] || office)));
    if (!offices.length) tags.append(el('span', 'pill', 'Descanso'));
    card.append(tags, el('p', 'muted', `${member.provider} · ${member.assignments} turno(s) no total`));
    return card;
  }

  function proposalCard(proposal) {
    const card = el('div', 'item');
    const route = `${base()}/proposals/${proposal.proposal_id}`;
    const waiting = ['OPEN', 'AWAITING_RATIFICATION'].includes(proposal.status);
    card.append(el('span', `pill ${waiting ? 'amber' : proposal.status === 'REJECTED' || proposal.status === 'NO_QUORUM' ? '' : 'green'}`,
      STATUS[proposal.status] || proposal.status), el('p', 'text', proposal.text));
    Object.entries(proposal.amendment || {}).forEach(([path, value]) => {
      card.append(el('p', 'muted', `Emenda: ${AMENDABLE[path] || path} → ${value}`));
    });
    const votes = Object.entries(proposal.votes).map(([citizen, choice]) => `${citizen}: ${CHOICES[choice]}`);
    card.append(el('p', 'muted', `${votes.length} de ${council.citizens.length} votos${votes.length ? ` · ${votes.join(' · ')}` : ''}`));
    const actions = el('div', 'actions');
    if (proposal.status === 'OPEN') {
      if (council.citizens.includes(principal) && !proposal.votes[principal]) {
        Object.entries(CHOICES).forEach(([choice, label]) => actions.append(
          act(label, () => api('POST', `${route}/votes`, { citizen: principal, choice }), 'Voto registrado.', 'plain')));
      }
      if (votes.length === council.citizens.length || Date.now() / 1000 > proposal.closes_at) {
        actions.append(act('Apurar', () => api('POST', `${route}/close`, {}), 'Votação apurada.'));
      }
    }
    if (proposal.status === 'AWAITING_RATIFICATION' && !council.citizens.includes(principal)) {
      actions.append(act('Ratificar', () => api('POST', `${route}/ratify`, {}), 'Emenda em vigor.'));
    }
    if (actions.childElementCount) card.append(actions);
    return card;
  }

  function render() {
    const { principles, rotation, voting } = council.constitution;
    $('version').textContent = `Versão ${council.version}`;
    $('principles').replaceChildren(...principles.map((text) => el('li', '', text)));
    $('rules').textContent = `Até ${rotation.max_steps_per_turn} etapa(s) por turno · descanso de ${rotation.cooldown_turns} turno(s) · `
      + `quórum de ${voting.quorum_percent}% · aprovação acima de ${voting.approval_percent}%`;
    $('members').replaceChildren(...council.members.map(memberCard));
    $('proposals').replaceChildren(...[...council.proposals].reverse().map(proposalCard));
    if (!council.proposals.length) $('proposals').append(el('p', 'muted', 'Nenhuma proposta ainda.'));
    $('messages').replaceChildren(...council.messages.map((message) => {
      const item = el('div', 'item');
      const time = new Date(message.created_at).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
      item.append(el('h3', '', message.citizen), el('p', 'text', message.text), el('p', 'muted', time));
      return item;
    }));
    if (!council.messages.length) $('messages').append(el('p', 'muted', 'Nenhuma fala registrada.'));
    $('messages').scrollTop = $('messages').scrollHeight;
    const citizen = council.citizens.includes(principal);
    $('speak-label').textContent = citizen ? `Falar como ${principal}` : 'Só os agentes falam aqui. Você pode propor e ratificar.';
    $('speak').querySelectorAll('input,button').forEach((node) => { node.hidden = !citizen; });
    $('rotate').hidden = citizen;
  }

  $('login').addEventListener('submit', (event) => {
    event.preventDefault();
    run(async () => {
      if (!['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) {
        throw new Error('Esta tela assina com a sua chave e só funciona em localhost.');
      }
      principal = $('principal').value.trim();
      key = await crypto.subtle.importKey('raw', new TextEncoder().encode($('secret').value),
        { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
      const { councils } = await api('GET', '/councils');
      if (!councils.length) throw new Error('Nenhum conselho para este principal. Crie um com scripts/agent_council.py.');
      $('councils').replaceChildren(...councils.map((c) => {
        const option = el('option', '', `${new Date(c.created_at).toLocaleString('pt-BR')} — ${c.citizens.join(', ')}`);
        option.value = c.council_id;
        return option;
      }));
      await refresh();
      $('secret').value = '';
      $('login').hidden = true;
      $('app').hidden = false;
    });
  });

  $('rotate').addEventListener('click', () => run(async () => {
    const task_ref = `ciclo-${Date.now()}`;
    const vacant = [];
    for (const office of Object.keys(OFFICES)) {
      try {
        await api('POST', `${base()}/assignments`, { office, task_ref });
      } catch (error) {
        if (!error.message.startsWith('409')) throw error;
        vacant.push(OFFICES[office]);
      }
    }
    await refresh();
    if (vacant.length) throw new Error(`Rodízio feito, mas sem agente elegível para: ${vacant.join(', ')}.`);
  }, 'Rodízio feito.'));

  $('councils').addEventListener('change', () => run(refresh));
  $('refresh').addEventListener('click', () => run(refresh));

  Object.entries(AMENDABLE).forEach(([path, label]) => {
    const option = el('option', '', `Emenda: ${label}`);
    option.value = path;
    $('kind').append(option);
  });
  $('kind').addEventListener('change', () => {
    $('value-field').hidden = !$('kind').value;
    $('value').required = Boolean($('kind').value);
  });

  $('propose').addEventListener('submit', (event) => {
    event.preventDefault();
    run(async () => {
      const body = { text: $('proposal-text').value };
      if ($('kind').value) body.amendment = { [$('kind').value]: Number($('value').value) };
      await api('POST', `${base()}/proposals`, body);
      event.target.reset();
      $('value-field').hidden = true;
      $('value').required = false;
      await refresh();
    }, 'Proposta aberta para votação.');
  });

  $('speak').addEventListener('submit', (event) => {
    event.preventDefault();
    run(async () => {
      await api('POST', `${base()}/messages`, { citizen: principal, text: $('speech').value });
      event.target.reset();
      await refresh();
    });
  });
})();

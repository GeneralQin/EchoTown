(() => {
  const $ = id => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const host = (params.get('host_run') || '').trim();
  const session = params.get('session');
  const role = ['resident', 'teacher'].includes(params.get('role')) ? params.get('role') : 'resident';
  const FAILED = '暂时无法读取本局结果，请稍后刷新页面重试。';
  const SOURCE = {rules: '规则决定', live: '模型决定', fallback: '模型失败，改由规则执行'};
  const ACT_TITLES = {review: '档案公告', seal: '九点前封存', family: '家属求助'};

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text) element.textContent = text;
    return element;
  }

  function setActions(items) {
    const nav = $('actions');
    nav.replaceChildren(...items.map(([label, href, quiet]) => {
      const link = node('a', quiet ? 'quiet' : '', label);
      link.href = href;
      return link;
    }));
    nav.hidden = false;
  }

  function fail(message) {
    $('title').textContent = '结局读取失败';
    $('status').hidden = true;
    $('error').textContent = message;
    $('error').hidden = false;
    setActions([['返回主线', '/', false]]);
  }

  function branchLink(view) {
    const query = new URLSearchParams({session: view.id, role});
    if (host) query.set('host_run', host);
    return `./?${query}`;
  }

  function messageOf(data) {
    const detail = data && data.detail;
    if (typeof detail === 'string') return detail;
    return detail && typeof detail.message === 'string' ? detail.message : null;
  }

  function buildActs(view) {
    const decisions = view.decisions || [];
    const order = [];
    for (const id of [...(view.lines || []), ...decisions].map(item => item.stage_id)) {
      if (id && !order.includes(id)) order.push(id);
    }
    return order.map(id => {
      const mine = decisions.filter(decision => decision.stage_id === id);
      const title = mine[0]?.stage || ACT_TITLES[id] || id;
      return {title, mine};
    });
  }

  function renderActs(view) {
    const acts = $('acts');
    const name = view.lens?.name || '本角色';
    acts.replaceChildren(...buildActs(view).map(act => {
      const block = node('div', 'act');
      block.append(node('h3', 'act-title', act.title));
      if (!act.mine.length) {
        block.append(node('p', 'none', `本幕没有${name}的行动记录。`));
        return block;
      }
      const list = node('ul', 'act-list');
      for (const decision of act.mine) {
        const item = node('li', 'act-item');
        item.append(node('p', 'act-choice', decision.choice));
        if (decision.response) item.append(node('p', 'act-response', decision.response));
        item.append(node('p', 'act-meta', SOURCE[decision.source] || decision.source || '来源未知'));
        list.append(item);
      }
      block.append(list);
      return block;
    }));
  }

  function renderChoices(view) {
    const choices = view.own_choices || [];
    const list = $('choice-list');
    list.replaceChildren(...choices.map(choice => node('li', '', choice.label)));
    list.hidden = !choices.length;
    $('choice-empty').hidden = choices.length > 0;
  }

  function renderStats(view) {
    const decisions = view.decisions || [];
    const count = source => decisions.filter(decision => decision.source === source).length;
    const rules = count('rules');
    const live = count('live');
    const fallback = count('fallback');
    const other = decisions.length - rules - live - fallback;
    const items = [['行动次数', decisions.length], ['规则决定', rules], ['模型决定', live], ['模型失败后改由规则', fallback]];
    if (other > 0) items.push(['其他来源', other]);
    $('stat-grid').replaceChildren(...items.map(([label, value]) => {
      const group = node('div');
      group.append(node('dt', '', label), node('dd', '', String(value)));
      return group;
    }));

    const notes = [];
    if (view.lens?.name) notes.push(`统计的是${view.lens.name}角色的行动。`);
    if (view.mode_notice) notes.push(view.mode_notice);
    if (!decisions.length) notes.push('本局没有记录到该角色的行动。');
    if (live) notes.push(`模型决定的行动共 ${live} 次，均通过校验后执行。`);
    if (fallback) notes.push(`模型调用失败后改由规则执行的行动共 ${fallback} 次。`);
    if (decisions.length && !live && !fallback) notes.push('该角色的行动全部由规则决定。');
    $('stat-notes').replaceChildren(...notes.map(text => node('p', '', text)));
  }

  function renderFinished(view) {
    $('title').textContent = '支线结束';
    $('status').textContent = '以下是本局的结局、三幕小结与行动来源。';
    $('outcome-text').textContent = view.outcome || '接口没有返回结局文本。';
    $('outcome').hidden = false;
    renderActs(view);
    $('summary').hidden = false;
    renderChoices(view);
    $('choices').hidden = false;
    renderStats(view);
    $('stats').hidden = false;
    setActions([['回看支线', branchLink(view), true], ['返回主线', '/', false]]);
  }

  function renderUnfinished(view) {
    const stage = view.stage || {};
    $('title').textContent = '支线尚未结束';
    $('status').textContent = stage.title
      ? `当前进行到「${stage.title}」，结束后可回来查看结局。`
      : '结束后可回来查看结局。';
    if (stage.notice) {
      $('stage-notice').textContent = stage.notice;
      $('stage-notice').hidden = false;
    }
    setActions([['回到观看', branchLink(view), false], ['返回主线', '/', true]]);
  }

  function render(view) {
    if (view.finished) renderFinished(view);
    else renderUnfinished(view);
  }

  async function load() {
    if (!session && !host) {
      fail('缺少支线会话编号。请从支线放映结束后的入口进入本页。');
      return;
    }
    let response;
    let data;
    try {
      const path = '/api/branch/sessions';
      response = session
        ? await fetch(`${path}/${encodeURIComponent(session)}?role=${role}`, {cache: 'no-store'})
        : await fetch(path, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({host_run: host, role}),
          cache: 'no-store',
        });
      data = await response.json();
    } catch {
      fail(FAILED);
      return;
    }
    if (!response.ok) {
      fail(messageOf(data) || FAILED);
      return;
    }
    if (typeof data?.finished !== 'boolean' || (data.host_run || '') !== host || data.role !== role) {
      fail(FAILED);
      return;
    }
    render(data);
  }

  load();
})();

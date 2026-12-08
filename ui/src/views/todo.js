import { icon } from '../icons.js';
import { esc, formatRemindLabel, getDueDisplay, getTodoTasks, getUrlDomain, state } from '../state.js';

export const TYPE_META = {
  todo: { label: '待办', ico: 'checkSm', cls: 'type-todo' },
  idea: { label: '想法', ico: 'lightbulb', cls: 'type-idea' },
  note: { label: '记事', ico: 'stickyNote', cls: 'type-note' },
  link: { label: '链接', ico: 'link', cls: 'type-link' },
};

export function getItemType(t) {
  const it = String(t?.item_type || '').toLowerCase();
  if (TYPE_META[it]) return it;
  return Array.isArray(t?.links) && t.links.length > 0 ? 'link' : 'todo';
}

export function renderCardExpanded(t) {
  const draft = state.todoEditDraft && state.todoEditDraft.id === t.id
    ? state.todoEditDraft
    : {
        id: t.id,
        title: t.title || '',
        body: t.body || '',
        item_type: getItemType(t),
        remind_at: t.remind_at || '',
        pinned: Boolean(t.pinned),
      };
  const links = Array.isArray(t.links) ? t.links : [];
  const sessions = Array.isArray(t.chat_sessions) ? t.chat_sessions : [];

  return `
    <div class="sb-card sb-card-editing ${t.pinned ? 'is-pinned' : ''}" data-suibi-id="${esc(t.id)}" data-action="suibi-collapse-check">
      <div class="sb-edit-top">
        <div class="sb-type-pills">
          ${Object.entries(TYPE_META).map(([k, meta]) => `
            <button
              type="button"
              class="sb-type-pill ${meta.cls} ${draft.item_type === k ? 'active' : ''}"
              data-action="suibi-edit-type"
              data-id="${esc(t.id)}"
              data-type="${esc(k)}"
            >
              ${icon(meta.ico)} <span>${esc(meta.label)}</span>
            </button>
          `).join('')}
        </div>
        <div class="sb-edit-top-right">
          <button
            type="button"
            class="btn-ghost-xs ${draft.pinned ? 'is-active' : ''}"
            data-action="suibi-edit-pin"
            data-id="${esc(t.id)}"
            data-tip="${draft.pinned ? '取消置顶' : '置顶到最上方'}"
          >
            ${icon('pin')} <span>置顶</span>
          </button>
          <button
            type="button"
            class="icon-btn-sm"
            data-action="suibi-collapse"
            data-id="${esc(t.id)}"
            data-tip="收起卡片（内容已实时保存）"
          >
            ${icon('chevronUp')}
          </button>
        </div>
      </div>

      <input
        type="text"
        class="prop-title-input"
        style="font-size:14.5px;"
        data-field="suibi-edit-title"
        data-id="${esc(t.id)}"
        value="${esc(draft.title)}"
        placeholder="输入随笔标题…"
      />

      <textarea
        class="form-textarea sb-edit-body"
        style="background:var(--bg-input);"
        data-field="suibi-edit-body"
        data-id="${esc(t.id)}"
        data-resize-key="suibi_edit"
        ${state.textareaHeights?.suibi_edit ? `style="height:${state.textareaHeights.suibi_edit}px"` : ''}
        rows="4"
        placeholder="补充详细记录、想法要点、会议摘要或直接粘贴网址（支持 #标签）…"
      >${esc(draft.body)}</textarea>

      ${links.length > 0 ? `
        <div class="sb-link-row">
          ${links.map((u) => `
            <button type="button" class="sb-link-chip" data-action="open-external-url" data-url="${esc(u)}" data-tip="${esc(u)}">
              ${icon('external')} <span>${esc(getUrlDomain(u))}</span>
            </button>
          `).join('')}
        </div>
      ` : ''}

      <div class="sb-edit-remind-row">
        <span class="sb-edit-remind-lbl">${icon('bell')} 定时提醒</span>
        <input
          type="datetime-local"
          class="form-input sb-remind-dt"
          data-field="suibi-edit-remind"
          data-id="${esc(t.id)}"
          value="${esc(draft.remind_at)}"
        />
        ${draft.remind_at ? `
          <button type="button" class="btn-ghost-xs" data-action="suibi-edit-clear-remind" data-id="${esc(t.id)}">
            ${icon('close')} <span>清除</span>
          </button>
        ` : ''}
      </div>

      ${sessions.length > 0 ? `
        <div class="sb-chat-hist">
          <span>已关联 ${sessions.length} 次 AI 对话 · 最近：${esc(sessions[sessions.length - 1].title || '新对话')}</span>
        </div>
      ` : ''}

      <div class="sb-edit-foot">
        <button type="button" class="btn-secondary btn-sm" data-action="open-handoff" data-id="${esc(t.id)}">
          ${icon('messageCircle')} <span>转 AI</span>
        </button>
        <div class="sb-edit-foot-right">
          <span class="sb-autosave-status" id="suibiAutoSaveStatus">已自动保存</span>
          <button type="button" class="btn-secondary btn-sm" data-action="suibi-collapse" data-id="${esc(t.id)}">
            ${icon('chevronUp')} <span>收起</span>
          </button>
        </div>
      </div>
    </div>
  `;
}

export function renderCardCollapsed(t) {
  const isDone = t.status === 'done';
  const itype = getItemType(t);
  const meta = TYPE_META[itype];
  const dueInfo = getDueDisplay(t.due_at, isDone);
  const remInfo = formatRemindLabel(t.remind_at);
  const editingDue = state.todoDueEditingId === t.id;
  const links = Array.isArray(t.links) ? t.links : [];
  const tags = Array.isArray(t.tags) ? t.tags : [];
  const chatCount = Array.isArray(t.chat_sessions) ? t.chat_sessions.length : 0;

  return `
    <div class="sb-flat-row ${isDone ? 'is-done' : ''} ${meta.cls}" data-suibi-id="${esc(t.id)}">
      <div class="sb-card-main">
        <div class="sb-card-lead">
          ${itype === 'todo' ? `
            <button
              type="button"
              class="todo-check ${isDone ? 'checked' : ''}"
              data-action="toggle-todo-done"
              data-id="${esc(t.id)}"
              data-tip="${isDone ? '恢复为待办' : '标记完成'}"
            >
              ${isDone ? icon('checkSm') : ''}
            </button>
          ` : `
            <button
              type="button"
              class="sb-kind-badge ${meta.cls}"
              data-action="toggle-todo-done"
              data-id="${esc(t.id)}"
              data-tip="${isDone ? '恢复记录' : `${meta.label} · 点击可归档`}"
            >
              ${isDone ? icon('checkSm') : icon(meta.ico)}
            </button>
          `}
        </div>

        <div class="sb-card-content" data-action="suibi-expand" data-id="${esc(t.id)}">
          <div class="sb-card-title-row">
            ${t.pinned && !isDone ? `<span class="sb-pin-dot" data-tip="已置顶">${icon('pin')}</span>` : ''}
            <span class="sb-card-title">${esc(t.title)}</span>
            ${itype !== 'todo' ? `<span class="meta-caption">${esc(meta.label)}</span>` : ''}
            ${chatCount > 0 ? `<span class="meta-caption" data-tip="已开过 ${chatCount} 次 AI 讨论">${icon('messageCircle')} ${chatCount}</span>` : ''}
          </div>

          ${t.body ? `<div class="sb-card-body-preview">${esc(t.body)}</div>` : ''}

          ${(links.length > 0 || tags.length > 0 || remInfo || dueInfo) ? `
            <div class="sb-card-meta">
              ${links.map((u) => `
                <button type="button" class="sb-link-chip" data-action="open-external-url" data-url="${esc(u)}" data-tip="打开：${esc(u)}">
                  ${icon('external')} <span>${esc(getUrlDomain(u))}</span>
                </button>
              `).join('')}
              ${tags.map((tg) => `<span class="meta-caption">#${esc(tg)}</span>`).join('')}
              ${remInfo && !isDone ? `
                <span class="sb-remind-pill ${remInfo.isDue ? 'is-due' : ''} tabular" data-tip="定时弹窗提醒">
                  ${icon('bell')} ${esc(remInfo.label)}
                </span>
              ` : ''}
              ${editingDue ? `
                <input type="date" class="todo-date-inline" data-field="todo-inline-due" data-id="${esc(t.id)}" value="${esc((t.due_at || '').slice(0, 10))}" />
              ` : (dueInfo ? `
                <button type="button" class="due-pill ${dueInfo.cls} tabular" data-action="edit-todo-due" data-id="${esc(t.id)}" data-tip="修改截止日期">
                  ${esc(dueInfo.label)}
                </button>
              ` : '')}
            </div>
          ` : ''}
        </div>

        <div class="sb-card-actions">
          ${!isDone ? `
            <button type="button" class="todo-hover-btn ${t.pinned ? 'is-active' : ''}" data-action="suibi-toggle-pin" data-id="${esc(t.id)}" data-tip="${t.pinned ? '取消置顶' : '置顶'}">${icon('pin')}</button>
          ` : ''}
          <button type="button" class="todo-hover-btn" data-action="suibi-copy" data-id="${esc(t.id)}" data-tip="复制全文与链接">${icon('copy')}</button>
          ${!isDone ? `
            <button type="button" class="todo-handoff-btn" data-action="open-handoff" data-id="${esc(t.id)}" data-tip="新开 AI 对话或转交执行">
              ${icon('messageCircle')} <span>转 AI</span>
            </button>
          ` : ''}
          <button type="button" class="todo-hover-btn danger" data-action="delete-task" data-id="${esc(t.id)}" data-tip="删除此条">${icon('trash')}</button>
        </div>
      </div>
    </div>
  `;
}
export function renderTodoListHtml() {
  const showDone = state.todoTab === 'done';
  const rawList = getTodoTasks(showDone);
  const kw = (state.todoSearch || '').trim().toLowerCase();
  const filter = state.todoFilter || 'all';

  let list = rawList;
  if (!showDone && filter !== 'all') {
    if (filter === 'remind') list = list.filter((t) => Boolean(t.remind_at));
    else list = list.filter((t) => getItemType(t) === filter);
  }
  if (kw) {
    list = list.filter((t) => {
      const hay = `${t.title || ''}\n${t.body || ''}\n${(t.tags || []).join(' ')}\n${(t.links || []).join(' ')}`.toLowerCase();
      return hay.includes(kw);
    });
  }

  if (list.length === 0) {
    return `
      <div class="empty-state">
        <div class="empty-ico">${icon('feather')}</div>
        <div class="empty-title">${kw ? '没有匹配的随笔记录' : (showDone ? '暂无已归档记录' : '这里还是空的')}</div>
        <div class="empty-desc">在上方单行快记条输入待办、想法或粘贴链接；点右侧「转 AI」可直接发起讨论或执行。</div>
      </div>
    `;
  }

  return list
    .map((t) => (state.todoExpandedId === t.id && !showDone ? renderCardExpanded(t) : renderCardCollapsed(t)))
    .join('');
}
export function renderTodoView() {
  const showDone = state.todoTab === 'done';
  const activeAll = getTodoTasks(false);
  const activeCount = activeAll.length;
  const doneCount = getTodoTasks(true).length;
  const dueAlerts = showDone ? [] : (state.dueReminders || []);
  const isComposerExpanded = Boolean(state.todoNewText.trim()) || Boolean(state.todoNewRemindAt) || Boolean(state.todoRemindPopoverOpen);

  const filterCounts = {
    all: activeAll.length,
    todo: activeAll.filter((t) => getItemType(t) === 'todo').length,
    idea: activeAll.filter((t) => getItemType(t) === 'idea').length,
    note: activeAll.filter((t) => getItemType(t) === 'note').length,
    link: activeAll.filter((t) => getItemType(t) === 'link').length,
    remind: activeAll.filter((t) => Boolean(t.remind_at)).length,
  };

  const remLabel = state.todoNewRemindAt ? formatRemindLabel(state.todoNewRemindAt)?.label || state.todoNewRemindAt : '';

  return `
    <div class="view-page todo-page">
      <header class="view-header">
        <div class="view-title-group">
          <h1 class="view-title">载物随笔</h1>
        </div>
        <div class="todo-controls">
          <div class="seg-switch ${showDone ? 'is-right' : ''}">
            <span class="seg-thumb"></span>
            <button type="button" class="seg-btn ${!showDone ? 'active' : ''}" data-action="set-todo-tab" data-tab="active">
              记录 <span class="tabular">${activeCount}</span>
            </button>
            <button type="button" class="seg-btn ${showDone ? 'active' : ''}" data-action="set-todo-tab" data-tab="done">
              归档 <span class="tabular">${doneCount}</span>
            </button>
          </div>
        </div>
      </header>

      ${dueAlerts.length > 0 ? `
        <div class="sb-due-banners">
          ${dueAlerts.map((r) => `
            <div class="sb-due-banner">
              <div class="sb-due-left">
                <span class="sb-due-ico">${icon('bell')}</span>
                <div class="sb-due-text">
                  <strong>${esc(r.title)}</strong>
                  <span class="tabular">定于 ${esc(String(r.remind_at || '').replace('T', ' '))} 提醒</span>
                </div>
              </div>
              <div class="sb-due-actions">
                <button type="button" class="btn-ghost-xs" data-action="snooze-reminder" data-id="${esc(r.id)}" data-mins="15">+15分</button>
                <button type="button" class="btn-ghost-xs" data-action="snooze-reminder" data-id="${esc(r.id)}" data-mins="60">+1时</button>
                <button type="button" class="btn-ghost-xs" data-action="dismiss-reminder" data-id="${esc(r.id)}">忽略</button>
                <button type="button" class="btn-secondary btn-xs" data-action="toggle-todo-done" data-id="${esc(r.id)}">${icon('checkSm')} <span>完成</span></button>
              </div>
            </div>
          `).join('')}
        </div>
      ` : ''}

      <section class="unified-composer ${Boolean(state.composerExpanded?.suibi) || isComposerExpanded ? 'is-expanded' : ''}" data-composer-key="suibi">
        <div class="uc-main-row">
          <span class="icon-btn uc-inline-attach" style="pointer-events:none;color:var(--text-3);">${icon('feather')}</span>
          <textarea
            class="uc-textarea"
            rows="1"
            data-field="todo-new-text"
            data-resize-key="suibi"
            placeholder="闪记一条待办、灵感或粘贴链接…"
          >${esc(state.todoNewText)}</textarea>
          <button type="button" class="btn-primary uc-inline-send" data-action="create-todo">
            ${icon('plus')} <span>记下</span>
          </button>
        </div>

        <div class="uc-bottom-bar"><div class="uc-bottom-inner" style="flex-wrap:wrap;">
          <div class="uc-bottom-left">
            <div class="sb-type-pills">
              ${Object.entries(TYPE_META).map(([k, meta]) => `
                <button type="button" class="sb-type-pill ${meta.cls} ${state.todoNewType === k ? 'active' : ''}" data-action="set-suibi-new-type" data-type="${esc(k)}">
                  ${icon(meta.ico)} <span>${esc(meta.label)}</span>
                </button>
              `).join('')}
            </div>
            <button type="button" class="btn-secondary btn-xs ${remLabel ? 'has-remind' : ''}" data-action="toggle-suibi-remind-pop" data-tip="设置定时弹窗提醒">
              ${icon('clock')} <span>${remLabel || '提醒'}</span>
            </button>
          </div>
          <div class="uc-bottom-right">
            <button type="button" class="btn-primary" data-action="create-todo">
              ${icon('plus')} <span>记下</span>
            </button>
          </div>
          ${state.todoRemindPopoverOpen ? `
            <div class="suibi-remind-pop" style="width:100%;margin-top:6px;">
              <div class="suibi-remind-presets">
                <button type="button" class="btn-ghost-xs" data-action="pick-remind-preset" data-preset="30m">30分后</button>
                <button type="button" class="btn-ghost-xs" data-action="pick-remind-preset" data-preset="1h">1时后</button>
                <button type="button" class="btn-ghost-xs" data-action="pick-remind-preset" data-preset="today1730">今天 17:30</button>
                <button type="button" class="btn-ghost-xs" data-action="pick-remind-preset" data-preset="tomorrow0900">明天 09:00</button>
              </div>
              <div class="suibi-remind-custom">
                <input type="datetime-local" class="form-input sb-remind-dt" data-field="todo-new-remind" value="${esc(state.todoNewRemindAt)}" />
                ${state.todoNewRemindAt ? `<button type="button" class="btn-ghost-xs" data-action="clear-suibi-new-remind">${icon('close')}</button>` : ''}
              </div>
            </div>
          ` : ''}
        </div></div>
      </section>

      <div class="suibi-filter-row">
        ${!showDone ? `
          <div class="suibi-filters">
            ${[
              { id: 'all', label: '全部', cnt: filterCounts.all, cls: 'type-all' },
              { id: 'todo', label: '待办', cnt: filterCounts.todo, cls: 'type-todo' },
              { id: 'idea', label: '想法', cnt: filterCounts.idea, cls: 'type-idea' },
              { id: 'note', label: '记事', cnt: filterCounts.note, cls: 'type-note' },
              { id: 'link', label: '链接', cnt: filterCounts.link, cls: 'type-link' },
              { id: 'remind', label: '提醒', cnt: filterCounts.remind, cls: 'type-remind' },
            ].map((f) => `
              <button type="button" class="suibi-filter-chip ${f.cls} ${state.todoFilter === f.id ? 'active' : ''}" data-action="set-suibi-filter" data-filter="${f.id}">
                ${esc(f.label)}${f.cnt > 0 ? ` <span class="tabular">${f.cnt}</span>` : ''}
              </button>
            `).join('')}
          </div>
        ` : '<div class="suibi-filters-placeholder">已归档记录（点击左侧图标可随时恢复）</div>'}

        <div class="todo-search-wrap">
          <span class="search-ico">${icon('search')}</span>
          <input type="text" class="todo-search-input" data-field="todo-search" placeholder="搜标题、正文或 #标签…" value="${esc(state.todoSearch)}" />
        </div>
      </div>

      <div class="flat-stream-list" id="todoListRoot">
        ${renderTodoListHtml()}
      </div>
    </div>
  `;
}

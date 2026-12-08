import { icon } from '../icons.js';
import { baseName, esc, formatElapsed, getDueDisplay, getQuickTasks, getTaskSummaryPreview, state } from '../state.js';

export function renderReviewHeroCard(t) {
  const latestVersion = Array.isArray(t.versions) && t.versions.length > 0
    ? t.versions[t.versions.length - 1]
    : null;
  const verNum = latestVersion?.version || (t.artifacts?.length ? 1 : 0);
  const firstArt = (t.artifacts || [])[0] || null;
  const summaryPreview = getTaskSummaryPreview(t.ai_summary);
  const tweakDraft = state.drafts.tweakDrafts[t.id] || '';
  const dueInfo = getDueDisplay(t.due_at, false);
  const menuOpen = state.quickMenuTaskId === t.id;
  const isDrawerActive = state.drawerOpen && state.drawerTaskId === t.id;

  return `
    <article class="hero-review-card ${isDrawerActive ? 'is-selected' : ''}" data-quick-card="${esc(t.id)}">
      <div class="hero-card-top" data-action="open-drawer" data-id="${esc(t.id)}" style="cursor:pointer;">
        <div class="hero-title-group">
          <span class="hero-title-rail"></span>
          <span class="q-status-tag review">待验收</span>
          ${verNum > 0 ? `<span class="hero-ver-badge">v${verNum}</span>` : ''}
          <h3 class="hero-headline" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(t.title)}</h3>
          ${t.stats_delta ? `<span class="hero-delta-badge">${esc(t.stats_delta)}</span>` : ''}
        </div>
        <div class="q-card-head-right" data-stop-card-click="1">
          ${dueInfo ? `<span class="due-pill ${dueInfo.cls} tabular">${esc(dueInfo.label)}</span>` : ''}
          <button type="button" class="icon-btn-sm" data-action="open-drawer" data-id="${esc(t.id)}" data-tip="审计抽屉">
            ${icon('history')}
          </button>
          <div class="menu-anchor">
            <button type="button" class="icon-btn-sm" data-action="toggle-quick-menu" data-id="${esc(t.id)}" data-tip="更多操作">
              ${icon('more')}
            </button>
            ${menuOpen ? `
              <div class="pop-menu">
                <button type="button" class="pop-menu-item" data-action="promote-to-project" data-id="${esc(t.id)}">${icon('briefcase')} 转为长期项目</button>
                <button type="button" class="pop-menu-item" data-action="copy-dispatch-prompt" data-id="${esc(t.id)}">${icon('copy')} 复制派发指令</button>
                <button type="button" class="pop-menu-item danger" data-action="delete-task" data-id="${esc(t.id)}">${icon('trash')} 删除任务</button>
              </div>
            ` : ''}
          </div>
        </div>
      </div>

      ${summaryPreview ? `
        <div class="hero-summary" data-action="open-drawer" data-id="${esc(t.id)}">${esc(summaryPreview)}</div>
      ` : ''}

      <div class="hero-cta-row">
        <div class="q-outputs-left">
          ${firstArt ? `
            <button type="button" class="hero-output-chip" data-action="open-local-path" data-path="${esc(firstArt.path)}" data-tip="直接用本机软件打开">
              <span class="chip-ico">${icon('fileText')}</span>
              <span class="chip-name">${esc(firstArt.name || baseName(firstArt.path))}</span>
              <span class="chip-ext">${icon('external')}</span>
            </button>
            ${(t.artifacts || []).length > 1 ? `<button type="button" class="more-arts-btn tabular" data-action="open-drawer" data-id="${esc(t.id)}">+${t.artifacts.length - 1}</button>` : ''}
          ` : ''}
        </div>
        <div class="hero-actions-right">
          <button type="button" class="btn-primary" data-action="accept-quick-task" data-id="${esc(t.id)}">
            ${icon('check')} <span>验收</span>
          </button>
        </div>
      </div>

      <div class="hero-tweak-row">
        <input
          type="text"
          class="tweak-input"
          data-field="quick-tweak"
          data-id="${esc(t.id)}"
          placeholder="需要微调？输入修改要求按 Enter 发起二次重跑…"
          value="${esc(tweakDraft)}"
        />
        <button
          type="button"
          class="tweak-send-btn ${tweakDraft.trim() ? 'active' : ''}"
          data-tweak-btn="${esc(t.id)}"
          data-action="send-quick-tweak"
          data-id="${esc(t.id)}"
          data-tip="发送微调要求"
        >
          ${icon('cornerDownLeft')}
        </button>
      </div>
    </article>
  `;
}

export function renderCommandBar() {
  const d = state.drafts;
  const hasStaged = d.quickStagedFiles.length > 0;
  const hasText = Boolean(d.quickText.trim());
  const isExpanded = Boolean(state.composerExpanded?.quick) || hasStaged || hasText || Boolean(d.quickLinkedTodoId) || Boolean(d.quickOriginalPrompt);
  const canSend = hasStaged || hasText;
  const hasOptimized = Boolean(d.quickOriginalPrompt);

  const stagedChips = [
    ...d.quickStagedFiles.map((sf, idx) => {
      const route = sf.file_route || 'copy';
      const isInplace = route === 'inplace';
      const routeTip = isInplace
        ? `${sf.route_reason || '原地处理'} · 点击切换为副本隔离`
        : `${sf.route_reason || '副本隔离'} · 点击切换为原地处理`;
      return `
        <span class="file-chip">
          <span class="file-chip-ico">${icon('sheet')}</span>
          <span class="file-chip-name">${esc(sf.orig_name || sf.preview_name)}</span>
          ${sf.row_count > 0 ? `<span class="chip-meta tabular">${sf.row_count}行</span>` : ''}
          <span class="chip-route-sep">|</span>
          <button type="button" class="chip-route-btn ${isInplace ? 'is-inplace' : 'is-copy'}" data-action="toggle-file-route" data-idx="${idx}" data-tip="${esc(routeTip)}">${isInplace ? '原地' : '副本'}</button>
          <button type="button" class="chip-x" data-action="quick-unstage" data-idx="${idx}" data-tip="移除">${icon('close')}</button>
        </span>
      `;
    }),
    ...d.quickOptimisticFiles.map((opt) => `
      <span class="file-chip uploading">
        <span class="file-chip-ico">${icon('loader')}</span>
        <span class="file-chip-name">${esc(opt.name)}</span>
      </span>
    `),
  ].join('');

  const tplPills = (state.templates || [])
    .slice(0, 6)
    .map((tpl) => `
      <button type="button" class="tpl-pill" data-action="apply-quick-template" data-id="${esc(tpl.id)}" data-tip="${esc(tpl.content)}">
        ${esc(tpl.name)}
      </button>
    `)
    .join('');

  return `
    <section class="unified-composer ${isExpanded ? 'is-expanded' : ''}" id="quickComposer" data-drop-zone="quick" data-composer-key="quick">
        <button
          type="button"
          class="icon-btn-sm uc-opt-btn ${d.isOptimizing ? 'loading' : ''} ${hasOptimized ? 'is-restore' : ''}"
          data-action="${hasOptimized ? 'restore-orig-prompt' : 'optimize-quick-prompt'}"
          ${d.isOptimizing ? 'disabled' : ''}
          data-tip="${hasOptimized ? '还原为优化前原话' : '润色指令'}"
        >
          ${d.isOptimizing ? icon('loader') : (hasOptimized ? icon('rotateCcw') : icon('sparkles'))}
        </button>
      ${d.quickLinkedTodoId ? `
        <div class="composer-linked-bar">
          <span>关联随笔：<strong>${esc(d.quickLinkedTodoTitle)}</strong></span>
          <button type="button" class="chip-x" data-action="clear-quick-todo-link">${icon('close')}</button>
        </div>
      ` : ''}

      ${stagedChips ? `<div class="uc-files-row">${stagedChips}</div>` : ''}

      <div class="uc-main-row">
        <button type="button" class="icon-btn uc-inline-attach" data-action="pick-files" data-target="" data-tip="添加表格或文档">
          ${icon('paperclip')}
        </button>
        <textarea
          class="uc-textarea"
          rows="1"
          data-field="quick-composer-text"
          data-focus-key="quick-composer"
          data-resize-key="quick"
          ${state.textareaHeights?.quick ? `style="height:${state.textareaHeights.quick}px"` : ''}
          placeholder="拖入文件或输入指令发起下一步…"
        >${esc(d.quickText)}</textarea>

        <button
          type="button"
          class="btn-primary uc-inline-send ${canSend ? '' : 'is-dim'}"
          data-action="submit-quick-task"
        >
          ${icon('send')} <span>发送</span>
        </button>
      </div>

      <div class="uc-bottom-bar"><div class="uc-bottom-inner">
        <div class="uc-bottom-left">
          <button type="button" class="icon-btn-sm" data-action="pick-files" data-target="" data-tip="添加表格或文档">
            ${icon('paperclip')}
          </button>
          <div class="tpl-pills-row">
            ${tplPills}
            <button type="button" class="icon-btn-sm" data-action="open-modal" data-modal="templates" data-tip="管理短词模板">
              ${icon('edit')}
            </button>
          </div>
        </div>
        <div class="uc-bottom-right">
          <button
            type="button"
            id="quickSubmitBtn"
            class="btn-primary ${canSend ? '' : 'is-dim'}"
            data-action="submit-quick-task"
          >
            ${icon('send')} <span>发送</span>
          </button>
        </div>
      </div></div>
    </section>
  `;
}

export function renderFlatQuickRow(t) {
  const isRunning = t.status === 'running';
  const lastLog = Array.isArray(t.run_logs) && t.run_logs.length > 0 ? t.run_logs[t.run_logs.length - 1] : null;
  const hasErrorLog = lastLog && lastLog.level === 'error';
  const dueInfo = getDueDisplay(t.due_at, false);
  const fileNodes = (t.timeline || []).filter((n) => n.kind === 'file');
  const noteNodes = (t.timeline || []).filter((n) => n.kind === 'note');
  const menuOpen = state.quickMenuTaskId === t.id;
  const isDrawerActive = state.drawerOpen && state.drawerTaskId === t.id;

  return `
    <article class="flat-row-item ${isDrawerActive ? 'is-selected' : ''}" data-quick-card="${esc(t.id)}">
      ${isRunning ? '<div class="run-progress-bar"></div>' : ''}
      <div class="q-card-head" data-action="open-drawer" data-id="${esc(t.id)}">
        <div class="q-card-title-wrap">
          <span class="q-status-tag ${t.status}">${isRunning ? '处理中' : '待派发'}</span>
          <h3 class="q-card-title">${esc(t.title)}</h3>
          ${fileNodes.length > 0 ? `<span class="meta-caption">${fileNodes.length} 个文件</span>` : ''}
        </div>
        <div class="q-card-head-right" data-stop-card-click="1">
          ${isRunning ? `
            <span class="run-clock tabular" data-run-timer="${esc(t.running_started_at || t.updated_at)}">${formatElapsed(t.running_started_at || t.updated_at)}</span>
            <button type="button" class="btn-ghost-danger btn-xs" data-action="cancel-running" data-id="${esc(t.id)}">${icon('stop')} <span>中止</span></button>
          ` : `
            ${dueInfo ? `<span class="due-pill ${dueInfo.cls} tabular">${esc(dueInfo.label)}</span>` : ''}
            <button type="button" class="btn-secondary btn-xs" data-action="dispatch-quick-task" data-id="${esc(t.id)}">${icon('send')} <span>发送</span></button>
            <div class="menu-anchor">
              <button type="button" class="icon-btn-sm" data-action="toggle-quick-menu" data-id="${esc(t.id)}">${icon('more')}</button>
              ${menuOpen ? `
                <div class="pop-menu">
                  <button type="button" class="pop-menu-item" data-action="promote-to-project" data-id="${esc(t.id)}">${icon('briefcase')} 转为长期项目</button>
                  <button type="button" class="pop-menu-item" data-action="copy-dispatch-prompt" data-id="${esc(t.id)}">${icon('copy')} 复制派发指令</button>
                  <button type="button" class="pop-menu-item danger" data-action="delete-task" data-id="${esc(t.id)}">${icon('trash')} 删除任务</button>
                </div>
              ` : ''}
            </div>
          `}
        </div>
      </div>
      ${hasErrorLog ? `<div class="q-error-strip">${icon('alert')} <span>${esc(lastLog.message)}</span></div>` : ''}
      ${noteNodes.length > 0 ? `<div class="body-text" style="padding-left:2px;">${esc(noteNodes[noteNodes.length - 1].text)}</div>` : ''}
    </article>
  `;
}
export function renderQuickView() {
  const tasks = getQuickTasks();
  const reviewList = tasks.filter((t) => t.status === 'review');
  const runningList = tasks.filter((t) => t.status === 'running');
  const todoList = tasks.filter((t) => t.status === 'todo');

  return `
    <div class="view-page quick-page">
      <header class="view-header">
        <div class="view-title-group">
          <h1 class="view-title">快捷处理</h1>
          ${state.quickRunnerOnline
            ? `<span class="status-beacon online" data-tip="快办会话在线待命中（本班 ${state.quickRunnerBatch.count}/${state.quickRunnerBatch.max}）">${icon('radio')}</span>`
            : `<button type="button" class="status-beacon offline" data-action="copy-connect-quick" data-tip="快办会话离线 · 点击复制接入指令">${icon('radio')}</button>`}
        </div>
        <span class="meta-caption">${reviewList.length} 待验收 · ${runningList.length} 处理中 · ${todoList.length} 待派发</span>
      </header>

      ${reviewList.length > 0 ? `
        <section class="hero-showcase">
          <div class="hero-section-label">
            <span><span class="q-dot emerald" style="display:inline-block;margin-right:6px;"></span>待验收交付</span>
            <span class="meta-caption">${reviewList.length} 项就绪</span>
          </div>
          ${reviewList.map(renderReviewHeroCard).join('')}
        </section>
      ` : ''}

      ${renderCommandBar()}

      ${runningList.length > 0 ? `
        <section class="flat-stream-group">
          <div class="hero-section-label">
            <span><span class="q-dot running" style="display:inline-block;margin-right:6px;"></span>AI 处理中</span>
            <span class="meta-caption">${runningList.length}</span>
          </div>
          <div class="flat-stream-list">${runningList.map(renderFlatQuickRow).join('')}</div>
        </section>
      ` : ''}

      ${todoList.length > 0 ? `
        <section class="flat-stream-group">
          <div class="hero-section-label">
            <span>待派发队列</span>
            <span class="meta-caption">${todoList.length}</span>
          </div>
          <div class="flat-stream-list">${todoList.map(renderFlatQuickRow).join('')}</div>
        </section>
      ` : ''}

      ${tasks.length === 0 ? `
        <div class="empty-state">
          <div class="empty-ico">${icon('zap')}</div>
          <div class="empty-title">暂无进行中的一次性任务</div>
          <div class="empty-desc">在上方输入区拖入文件或输入需求即可派发。</div>
        </div>
      ` : ''}
    </div>
  `;
}

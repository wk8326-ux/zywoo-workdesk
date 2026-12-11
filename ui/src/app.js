import { App, applyHostStyleVariables } from '@modelcontextprotocol/ext-apps';
import { icon } from './icons.js';
import { applyDocumentTheme, applySnapshot, buildDiscussionPreview, copyText, formatElapsed, getProjects, getQuickTasks, getSnapshotSig, getSubTabPerm, getTask, getTaskMode, imeGuard, isLanGuest, renderRenamePreviewLocal, resetProjectTransientViewState, saveRoomPoolWidth, saveSidebarWidth, saveTextareaHeight, showToast, state, todayIso, toggleProjSummaryDefaultExpanded, toggleSidebarCollapsed } from './state.js';
import { ensureProjectConfigDraft, renderDrawer, renderGlobalDropOverlay, renderLanLoginScreen, renderModal } from './views/overlays.js';
import { renderProjectView } from './views/project.js';
import { renderQuickView } from './views/quick.js';
import { getEffectiveHotels } from './views/logistics.js';
import { buildDispatchWechatText, buildTransferModel, getBlockDraft } from './views/transfers.js';
import { renderSidebar } from './views/sidebar.js';
import { renderTodoListHtml, renderTodoView } from './views/todo.js';

const app = new App(
  { name: 'zywoo-node', version: '1.0.0' },
  {},
  { autoResize: false },
);

async function callAppTool(name, args = {}) {
  let res;
  if (state.isStandaloneWeb) {
    const resp = await fetch('/api/tool', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, arguments: args || {} }),
    });
    if (!resp.ok) {
      throw new Error(`本地服务响应异常（HTTP ${resp.status}）`);
    }
    res = await resp.json();
  } else {
    res = await app.callServerTool({ name, arguments: args });
  }
  if (res?.isError) {
    const msg = res?.content?.[0]?.text || `操作失败：${name}`;
    throw new Error(msg);
  }
  if (res?.structuredContent) {
    applySnapshot(res.structuredContent);
  }
  return res;
}

/* Global Singleton Viewport-Clamped Tooltip */
let currentTipTarget = null;

function hideTip() {
  currentTipTarget = null;
  const tip = document.getElementById('zywooTip');
  if (tip) tip.classList.remove('show');
}

function positionTip(target) {
  const tip = document.getElementById('zywooTip');
  if (!tip) return;
  const text = target?.getAttribute?.('data-tip');
  if (!text) {
    hideTip();
    return;
  }
  currentTipTarget = target;
  tip.textContent = text;
  tip.style.visibility = 'hidden';
  tip.style.left = '0px';
  tip.style.top = '0px';
  tip.classList.add('show');

  const rect = target.getBoundingClientRect();
  const tipRect = tip.getBoundingClientRect();
  const margin = 8;

  let left = rect.left + rect.width / 2 - tipRect.width / 2;
  left = Math.max(margin, Math.min(left, window.innerWidth - tipRect.width - margin));

  let top = rect.top - tipRect.height - 6;
  if (top < margin) {
    top = Math.min(rect.bottom + 6, window.innerHeight - tipRect.height - margin);
  }

  tip.style.left = `${Math.round(left)}px`;
  tip.style.top = `${Math.round(top)}px`;
  tip.style.visibility = '';
}

document.addEventListener('mouseover', (ev) => {
  const target = ev.target?.closest?.('[data-tip]');
  if (!target) {
    if (currentTipTarget) hideTip();
    return;
  }
  if (target !== currentTipTarget) positionTip(target);
});

document.addEventListener('mouseout', (ev) => {
  if (!currentTipTarget) return;
  const next = ev.relatedTarget?.closest?.('[data-tip]');
  if (!next) hideTip();
});

document.addEventListener('mousedown', hideTip, true);
window.addEventListener('scroll', hideTip, true);

/* Core Render */
function render() {
  hideTip();
  const root = document.getElementById('appRoot');
  if (!root) return;
  if (state.isStandaloneWeb && state.auth?.loaded && !state.auth.authenticated) {
    root.innerHTML = renderLanLoginScreen();
    return;
  }

  const scrollSelectors = ['.rm2-canvas', '.rm2-pool-list', '.lg-table-scroll', '.main-canvas'];
  const savedScrolls = scrollSelectors.map((sel) => {
    const el = root.querySelector(sel);
    return el ? [sel, el.scrollTop, el.scrollLeft] : null;
  }).filter(Boolean);

  let mainHtml = '';
  if (state.activeView === 'todo') {
    mainHtml = renderTodoView();
  } else if (state.activeView === 'project') {
    mainHtml = renderProjectView();
  } else {
    mainHtml = renderQuickView();
  }

  root.innerHTML = `
    <div class="workbench-shell ${state.drawerOpen && state.drawerPinned ? 'has-pinned-drawer' : ''}">
      ${renderSidebar()}
      <main class="main-canvas">
        ${mainHtml}
      </main>
      ${renderDrawer()}
      ${renderModal()}
      ${renderGlobalDropOverlay()}
    </div>
  `;

  for (const [sel, top, left] of savedScrolls) {
    const el = root.querySelector(sel);
    if (el) {
      el.scrollTop = top;
      el.scrollLeft = left;
    }
  }
}

/* Refresh State with IME Protection */
async function refreshState(silent = true) {
  if (state.isSyncing) return;
  state.isSyncing = true;
  try {
    const prevSig = getSnapshotSig();
    const activeTid = state.activeView === 'project' ? state.activeProjectId : '';
    const prevProj = activeTid ? getTask(activeTid) : null;
    const prevStatus = prevProj?.status || '';
    const prevSummary = String(prevProj?.ai_summary || '');

    await callAppTool('app_get_state', {});
    const newSig = getSnapshotSig();

    let boardReloaded = false;
    if (activeTid) {
      const activeSub = state.projectSubTab?.[activeTid] || 'overview';
      const curProj = getTask(activeTid);
      const finishedRun = prevStatus === 'running' && curProj?.status !== 'running';
      const summaryChanged = Boolean(curProj?.ai_summary) && String(curProj.ai_summary) !== prevSummary;
      if (activeSub !== 'overview' && (finishedRun || summaryChanged || (state.isStandaloneWeb && newSig !== prevSig))) {
        try {
          const bRes = await callAppTool('app_get_logistics_board', { task_id: activeTid });
          if (bRes?.structuredContent?.logistics_board) {
            state.logisticsBoards[activeTid] = bRes.structuredContent.logistics_board;
            boardReloaded = true;
          }
        } catch {
          // ignore transient board reload errors
        }
      }
    }

    if (!silent || newSig !== prevSig || boardReloaded) {
      const editingPersonal = Boolean(document.activeElement?.closest?.('.sb-card-editing, .suibi-composer, .cf-note-input, .lg-search-input, .lg-composer-input, .drw-body input, .drw-body textarea, .drw-body select'));
      if (silent && (imeGuard.composing || editingPersonal)) {
        imeGuard.pendingRender = true;
      } else {
        imeGuard.pendingRender = false;
        render();
      }
    }
    if (!silent) showToast('已同步', 'refresh');
  } catch (err) {
    if (!silent) showToast(err?.message || '同步失败', 'alert');
  } finally {
    state.isSyncing = false;
  }
}

/* Real-time Auto-Save & Collapse Helpers for 载物随笔 */
let suibiSaveTimer = null;
let suibiDirty = false;

function setAutoSaveStatusText(text, stateCls = '') {
  const el = document.getElementById('suibiAutoSaveStatus');
  if (!el) return;
  el.textContent = text;
  el.className = `sb-autosave-status${stateCls ? ` ${stateCls}` : ''}`;
}

async function flushSuibiAutoSave({ rerender = false } = {}) {
  clearTimeout(suibiSaveTimer);
  suibiSaveTimer = null;
  const draft = state.todoEditDraft;
  if (!suibiDirty || !draft || !draft.id) return;
  const cleanTitle = (draft.title || '').trim();
  if (!cleanTitle) {
    setAutoSaveStatusText('标题不能为空', 'error');
    return;
  }
  suibiDirty = false;
  setAutoSaveStatusText('保存中…', 'saving');
  try {
    await callAppTool('app_update_task_meta', {
      task_id: draft.id,
      title: cleanTitle,
      body: draft.body || '',
      item_type: draft.item_type || 'todo',
      remind_at: draft.remind_at || '',
      pinned: Boolean(draft.pinned),
    });
    setAutoSaveStatusText('已自动保存', 'saved');
    if (rerender) render();
  } catch (err) {
    suibiDirty = true;
    setAutoSaveStatusText('保存失败', 'error');
    showToast(err?.message || '自动保存失败', 'alert');
  }
}

function scheduleSuibiAutoSave() {
  suibiDirty = true;
  setAutoSaveStatusText('编辑中…', 'saving');
  clearTimeout(suibiSaveTimer);
  suibiSaveTimer = setTimeout(() => {
    if (!imeGuard.composing) {
      void flushSuibiAutoSave({ rerender: false });
    }
  }, 600);
}

async function collapseSuibiEditor({ rerender = true } = {}) {
  await flushSuibiAutoSave({ rerender: false });
  state.todoExpandedId = '';
  state.todoEditDraft = null;
  suibiDirty = false;
  if (rerender) render();
}

/* Localized Todo List Refresh (Never disrupts search input IME) */
function updateTodoListDom() {
  const listRoot = document.getElementById('todoListRoot');
  if (!listRoot) return;
  listRoot.innerHTML = renderTodoListHtml();
}

function computeRemindPresetIso(preset) {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  const fmt = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  if (preset === '30m') {
    return fmt(new Date(now.getTime() + 30 * 60 * 1000));
  }
  if (preset === '1h') {
    return fmt(new Date(now.getTime() + 60 * 60 * 1000));
  }
  if (preset === 'today1730') {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 17, 30, 0);
    if (d.getTime() <= now.getTime()) d.setDate(d.getDate() + 1);
    return fmt(d);
  }
  if (preset === 'tomorrow0900') {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 9, 0, 0);
    return fmt(d);
  }
  return '';
}

async function handleCreateSuibi() {
  const raw = state.todoNewText.trim();
  if (!raw) return;
  const lines = raw.split(/\r?\n/);
  const title = lines[0].trim();
  const body = lines.slice(1).join('\n').trim();
  if (!title) return;
  try {
    await callAppTool('app_create_task', {
      title,
      body,
      item_type: state.todoNewType || 'todo',
      due_at: state.todoNewDue || '',
      remind_at: state.todoNewRemindAt || '',
    });
    state.todoNewText = '';
    state.todoNewDue = '';
    state.todoNewRemindAt = '';
    state.todoRemindPopoverOpen = false;
    render();
    document.querySelector('[data-field="todo-new-text"]')?.focus();
  } catch (err) {
    showToast(err?.message || '记下失败', 'alert');
  }
}

/* File Staging Helpers */
function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const raw = String(reader.result || '');
      const idx = raw.indexOf(',');
      resolve(idx >= 0 ? raw.slice(idx + 1) : raw);
    };
    reader.onerror = () => reject(new Error(`读取失败：${file.name}`));
    reader.readAsDataURL(file);
  });
}

async function stageFilesToQuick(fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  const optItems = files.map((f, i) => ({ id: `opt_q_${Date.now()}_${i}`, name: f.name }));
  state.drafts.quickOptimisticFiles.push(...optItems);
  render();

  const optIds = new Set(optItems.map((x) => x.id));
  try {
    const results = await Promise.all(
      files.map(async (f) => {
        const b64 = await readFileAsBase64(f);
        const res = await callAppTool('app_stage_file', { filename: f.name, content_base64: b64 });
        return res?.structuredContent?.staged_file || null;
      }),
    );
    const valid = results.filter(Boolean);
    state.drafts.quickStagedFiles.push(...valid);
    if (valid.length > 0) showToast(`已载入 ${valid.length} 个文件`, 'paperclip');
  } catch (err) {
    showToast(err?.message || '文件读取失败', 'alert');
  } finally {
    state.drafts.quickOptimisticFiles = state.drafts.quickOptimisticFiles.filter((x) => !optIds.has(x.id));
    render();
    document.querySelector('[data-focus-key="quick-composer"]')?.focus();
  }
}

async function stageFilesToProject(taskId, fileList) {
  const files = Array.from(fileList || []);
  if (!files.length || !taskId) return;
  if (!state.drafts.projectOptimisticFiles[taskId]) state.drafts.projectOptimisticFiles[taskId] = [];
  if (!state.drafts.projectStagedFiles[taskId]) state.drafts.projectStagedFiles[taskId] = [];

  const optItems = files.map((f, i) => ({ id: `opt_p_${Date.now()}_${i}`, name: f.name }));
  state.drafts.projectOptimisticFiles[taskId].push(...optItems);
  render();

  const optIds = new Set(optItems.map((x) => x.id));
  try {
    const results = await Promise.all(
      files.map(async (f) => {
        const b64 = await readFileAsBase64(f);
        const res = await callAppTool('app_stage_file', {
          filename: f.name,
          content_base64: b64,
          task_id: taskId,
        });
        return res?.structuredContent?.staged_file || null;
      }),
    );
    const valid = results.filter(Boolean);
    state.drafts.projectStagedFiles[taskId].push(...valid);
    if (valid.length > 0) showToast(`已载入 ${valid.length} 份分表`, 'paperclip');
  } catch (err) {
    showToast(err?.message || '分表读取失败', 'alert');
  } finally {
    state.drafts.projectOptimisticFiles[taskId] = (state.drafts.projectOptimisticFiles[taskId] || []).filter(
      (x) => !optIds.has(x.id),
    );
    render();
  }
}

/* Dispatch & Business Actions */
async function dispatchToQuickOrCopy(taskId) {
  if (state.quickRunnerOnline) {
    await callAppTool('app_ring_quick_runner', { task_id: taskId });
    showToast('已发给日常快办通用会话执行', 'send');
    render();
    return;
  }
  const prep = await callAppTool('app_prepare_dispatch', { task_id: taskId, attach_doorbell_loop: true });
  const promptText = prep?.structuredContent?.dispatch_prompt || '';
  if (state.canMessage && promptText) {
    try {
      await app.sendMessage({ role: 'user', content: [{ type: 'text', text: promptText }] });
      await callAppTool('app_mark_running', { task_id: taskId });
      showToast('已发送给当前会话', 'send');
      render();
      return;
    } catch {
      // Fallback to clipboard
    }
  }
  if (promptText) {
    await copyText(promptText, '快办会话当前离线，已复制任务指令（粘贴即可运行并挂起守护）');
  }
}

async function handleSubmitQuickComposer() {
  const d = state.drafts;
  const txt = d.quickText.trim();
  const staged = d.quickStagedFiles;
  if (!txt && staged.length === 0) {
    showToast('请先拖入文件或输入处理需求', 'alert');
    return;
  }

  let title = '';
  if (staged.length === 0) {
    title = txt
      ? txt.split('\n')[0].replace(/^(?:目标|任务)[:：]\s*/, '').trim().slice(0, 48)
      : '快捷处理任务';
  }

  try {
    const res = await callAppTool('app_create_task', {
      title: title,
      note: txt,
      staged_files: staged,
      linked_todo_id: d.quickLinkedTodoId || '',
      original_prompt: d.quickOriginalPrompt || '',
      file_route: d.quickRoute,
      force_quick: true,
    });
    const newId = res?.structuredContent?.created_task_id || '';
    d.quickText = '';
    d.quickOriginalPrompt = '';
    d.quickStagedFiles = [];
    d.quickLinkedTodoId = '';
    d.quickLinkedTodoTitle = '';
    render();

    if (newId) {
      await dispatchToQuickOrCopy(newId);
    }
  } catch (err) {
    showToast(err?.message || '提交失败', 'alert');
  }
}

async function handleQuickTweak(taskId) {
  const txt = (state.drafts.tweakDrafts[taskId] || '').trim();
  if (!txt) return;
  try {
    await callAppTool('app_add_note', { task_id: taskId, text: `微调要求：${txt}` });
    state.drafts.tweakDrafts[taskId] = '';
    await dispatchToQuickOrCopy(taskId);
  } catch (err) {
    showToast(err?.message || '发送微调失败', 'alert');
  }
}

async function handleSaveProjectAppend(taskId) {
  const txt = (state.drafts.projectNoteDrafts[taskId] || '').trim();
  const staged = state.drafts.projectStagedFiles[taskId] || [];
  if (!txt && staged.length === 0) return false;
  try {
    await callAppTool('app_add_note', { task_id: taskId, text: txt, staged_files: staged });
    state.drafts.projectNoteDrafts[taskId] = '';
    state.drafts.projectStagedFiles[taskId] = [];
    showToast('已加入项目时间轴', 'check');
    render();
    return true;
  } catch (err) {
    showToast(err?.message || '存入失败', 'alert');
    return false;
  }
}

async function handleDispatchProject(taskId) {
  const proj = getTask(taskId);
  if (!proj) return;
  const hasPendingDraft = Boolean((state.drafts.projectNoteDrafts[taskId] || '').trim())
    || (state.drafts.projectStagedFiles[taskId] || []).length > 0;
  if (hasPendingDraft) {
    const saved = await handleSaveProjectAppend(taskId);
    if (!saved) return;
  }

  try {
    if (getTask(taskId)?.doorbell_online) {
      await callAppTool('app_ring_doorbell', { task_id: taskId });
      showToast('已静默唤醒专属会话处理', 'bell');
      render();
      return;
    }
    const prep = await callAppTool('app_prepare_dispatch', { task_id: taskId, attach_doorbell_loop: true });
    const promptText = prep?.structuredContent?.dispatch_prompt || '';
    if (promptText) {
      await copyText(promptText, '专属会话门铃离线，已复制汇总指令（粘贴到专属会话运行即可）');
    }
  } catch (err) {
    showToast(err?.message || '派发失败', 'alert');
  }
}

async function handleSaveProjectConfig(taskId) {
  const cfg = state.configDrafts[taskId];
  if (!cfg) return;
  if (!cfg.title.trim()) {
    showToast('项目名称不能为空', 'alert');
    return;
  }
  try {
    await callAppTool('app_update_task_meta', {
      task_id: taskId,
      title: cfg.title.trim(),
      start_at: cfg.start_at,
      due_at: cfg.due_at,
      workspace_dir: cfg.workspace_dir.trim(),
      linked_tables: cfg.linked_tables,
      playbook_id: cfg.playbook_id,
      auto_rename_enabled: Boolean(cfg.auto_rename_enabled),
      rename_template: cfg.rename_template.trim() || '{部门}{时间}',
      rename_field_regex: cfg.rename_field_regex.trim(),
      session_label: cfg.session_label.trim(),
      stage_columns: cfg.stage_columns,
    });
    delete state.configDrafts[taskId];
    showToast('项目配置已保存', 'check');
    render();
  } catch (err) {
    showToast(err?.message || '保存配置失败', 'alert');
  }
}

async function handleLoadSnapshots(taskId) {
  state.loadingSnapshotsTaskId = taskId;
  render();
  try {
    const res = await callAppTool('app_list_snapshots', { task_id: taskId });
    state.snapshotsByTask[taskId] = res?.structuredContent?.snapshots || [];
  } catch (err) {
    showToast(err?.message || '读取快照失败', 'alert');
  } finally {
    state.loadingSnapshotsTaskId = '';
    render();
  }
}

/* Click Action Dispatcher */
document.addEventListener('click', async (ev) => {
  const target = ev.target?.closest?.('[data-action]');
  if (
    state.todoExpandedId
    && !ev.target?.closest?.('.sb-card-editing')
    && !ev.target?.closest?.('.modal-card, .modal-backdrop, .drawer-panel')
    && (!target || !['suibi-expand'].includes(target.getAttribute('data-action') || ''))
  ) {
    await collapseSuibiEditor({ rerender: !target });
  }
  if (!target) {
    if (state.quickMenuTaskId && !ev.target?.closest?.('.menu-anchor')) {
      state.quickMenuTaskId = '';
      render();
    }
    if (state.themeMenuOpen && !ev.target?.closest?.('.theme-menu-anchor')) {
      state.themeMenuOpen = false;
      render();
    }
    return;
  }
  const action = target.getAttribute('data-action');
  if (action !== 'open-drawer' && ev.target?.closest?.('[data-stop-card-click]')) {
    // Allow button inside card head right without double-opening drawer
  }

  switch (action) {
    case 'toggle-mobile-nav':
      state.mobileNavOpen = !state.mobileNavOpen;
      render();
      break;

    case 'close-mobile-nav':
      state.mobileNavOpen = false;
      render();
      break;

    case 'toggle-sidebar': {
      if (window.innerWidth < 640) {
        state.mobileNavOpen = !state.mobileNavOpen;
        render();
        break;
      }
      toggleSidebarCollapsed();
      hideTip();
      render();
      break;
    }

    case 'jump-suibi-item': {
      const jid = target.getAttribute('data-id') || '';
      resetProjectTransientViewState();
      state.activeView = 'todo';
      state.todoTab = 'active';
      state.todoFilter = 'all';
      state.mobileNavOpen = false;
      const jt = getTask(jid);
      if (jt) {
        state.todoExpandedId = jt.id;
        state.todoEditDraft = {
          id: jt.id,
          title: jt.title || '',
          body: jt.body || '',
          item_type: jt.item_type || 'todo',
          remind_at: jt.remind_at || '',
          pinned: Boolean(jt.pinned),
        };
      }
      render();
      break;
    }

    case 'switch-view': {
      resetProjectTransientViewState();
      state.activeView = target.getAttribute('data-view') || 'quick';
      state.mobileNavOpen = false;
      state.quickMenuTaskId = '';
      render();
      break;
    }

    case 'select-project': {
      const pid = target.getAttribute('data-id') || '';
      if (pid) {
        if (state.activeView === 'project' && state.activeProjectId === pid) {
          state.sidebarProjectExpanded[pid] = state.sidebarProjectExpanded[pid] === false;
          render();
          break;
        }
        resetProjectTransientViewState();
        state.activeView = 'project';
        state.activeProjectId = pid;
        state.sidebarProjectExpanded[pid] = true;
        state.mobileNavOpen = false;
        if (state.drawerOpen && state.drawerTaskId !== pid) {
          state.drawerTaskId = pid;
          state.drawerTab = 'report';
        }
        render();
      }
      break;
    }

    case 'toggle-theme-menu':
      state.themeMenuOpen = !state.themeMenuOpen;
      render();
      break;

    case 'select-theme': {
      const nextTheme = target.getAttribute('data-theme-id') || 'obsidian';
      state.manualTheme = true;
      state.themeMenuOpen = false;
      const docEl = document.documentElement;
      docEl.classList.add('theme-animating');
      clearTimeout(window.__zywooThemeAnimTimer);
      window.__zywooThemeAnimTimer = setTimeout(() => {
        docEl.classList.remove('theme-animating');
      }, 320);
      state.theme = nextTheme;
      try { localStorage.setItem('zywoo_theme_preset_v1', nextTheme); } catch {}
      applyDocumentTheme(nextTheme);
      render();
      break;
    }

    case 'toggle-theme': {
      state.manualTheme = true;
      const docEl = document.documentElement;
      docEl.classList.add('theme-animating');
      clearTimeout(window.__zywooThemeAnimTimer);
      window.__zywooThemeAnimTimer = setTimeout(() => {
        docEl.classList.remove('theme-animating');
      }, 320);

      state.theme = state.theme === 'dark' ? 'light' : 'dark';
      applyDocumentTheme(state.theme);
      const isLightNow = state.theme === 'light';
      const tBtn = document.getElementById('themeToggleBtn');
      if (tBtn) {
        tBtn.classList.toggle('is-light', isLightNow);
        tBtn.classList.toggle('is-dark', !isLightNow);
        tBtn.setAttribute(
          'data-tip',
          isLightNow ? '当前纸墨浅色 · 点击切换深色' : '当前哑光深色 · 点击切换浅色',
        );
        const icoWrap = tBtn.querySelector('.theme-ico-wrap');
        if (icoWrap) {
          icoWrap.innerHTML = isLightNow ? icon('sun') : icon('moon');
          icoWrap.classList.remove('is-spinning');
          void icoWrap.offsetWidth;
          icoWrap.classList.add('is-spinning');
        }
      } else {
        render();
      }
      break;
    }

    case 'download-master-table': {
      const tid = target.getAttribute('data-id') || '';
      const idx = target.getAttribute('data-idx') || '0';
      if (!tid) return;
      const a = document.createElement('a');
      a.href = `/api/download/master?task_id=${encodeURIComponent(tid)}&index=${encodeURIComponent(idx)}`;
      a.download = '';
      document.body.appendChild(a);
      a.click();
      a.remove();
      showToast('正在下载最新总表…', 'ok');
      break;
    }

    case 'lan-login-submit': {
      const lf = state.lanLoginForm || { username: '', password: '', error: '', submitting: false };
      if (!lf.username.trim() || !lf.password) {
        state.lanLoginForm = { ...lf, error: '请输入账号和口令' };
        render();
        return;
      }
      state.lanLoginForm = { ...lf, submitting: true, error: '' };
      render();
      try {
        const resp = await fetch('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username: lf.username.trim(), password: lf.password }),
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          state.lanLoginForm = { ...lf, submitting: false, error: data.error || '登录失败' };
          render();
          return;
        }
        state.lanLoginForm = { username: '', password: '', error: '', submitting: false };
        window.location.reload();
      } catch (err) {
        state.lanLoginForm = { ...lf, submitting: false, error: err?.message || '网络连接失败' };
        render();
      }
      break;
    }

    case 'lan-logout': {
      try {
        await fetch('/api/auth/logout', { method: 'POST' });
      } catch {
        // ignore
      }
      window.location.href = '/';
      break;
    }

    case 'lan-preview-account': {
      const aid = target.getAttribute('data-aid') || '';
      if (!aid) return;
      try {
        const resp = await fetch('/api/auth/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ account_id: aid }),
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          showToast(data.error || '切换预览失败', 'alert');
          return;
        }
        window.location.href = '/';
      } catch (err) {
        showToast(err?.message || '切换预览失败', 'alert');
      }
      break;
    }

    case 'settings-tab': {
      state.settingsModalTab = target.getAttribute('data-tab') || 'general';
      if (state.settingsModalTab === 'lan') {
        callAppTool('app_get_lan_runtime', {}).then(() => render()).catch(() => {});
      }
      render();
      break;
    }

    case 'lan-toggle-enabled': {
      const next = !(state.lanAccess && state.lanAccess.enabled);
      try {
        await callAppTool('app_save_lan_access', { enabled: next });
        render();
        showToast(next ? '已开启局域网共享（监听 0.0.0.0）' : '已关闭局域网共享（仅限本机）', 'ok');
      } catch (err) {
        showToast(err?.message || '切换局域网共享失败', 'alert');
      }
      break;
    }

    case 'lan-copy-url': {
      const u = target.getAttribute('data-url') || '';
      if (u) {
        await copyText(u);
        showToast(`已复制局域网地址：${u}`, 'ok');
      }
      break;
    }

    case 'lan-copy-fw': {
      const cmd = target.getAttribute('data-cmd') || '';
      if (cmd) {
        await copyText(cmd);
        showToast('已复制防火墙放行命令', 'ok');
      }
      break;
    }

    case 'lan-new-account': {
      const projs = getProjects();
      state.lanAccountDraft = {
        id: '',
        username: '',
        display_name: '',
        password: '',
        enabled: true,
        allowed_projects: projs.length === 1 ? [projs[0].id] : [],
        permissions: { overview: 'read', trips: 'read', rooms: 'read', transfers: 'edit', meals: 'none' },
        allowed_hotels: [],
      };
      render();
      break;
    }

    case 'lan-edit-account': {
      const aid = target.getAttribute('data-aid') || '';
      const acc = (state.lanAccess?.accounts || []).find((a) => a.id === aid);
      if (!acc) return;
      state.lanAccountDraft = {
        id: acc.id,
        username: acc.username || '',
        display_name: acc.display_name || '',
        password: '',
        enabled: acc.enabled !== false,
        allowed_projects: [...(acc.allowed_projects || [])],
        permissions: { overview: 'read', trips: 'read', rooms: 'read', transfers: 'edit', meals: 'none', ...(acc.permissions || {}) },
        allowed_hotels: [...(acc.allowed_hotels || [])],
      };
      render();
      break;
    }

    case 'lan-cancel-account': {
      state.lanAccountDraft = null;
      render();
      break;
    }

    case 'lan-toggle-draft-enabled': {
      if (!state.lanAccountDraft) return;
      state.lanAccountDraft.enabled = !(state.lanAccountDraft.enabled !== false);
      render();
      break;
    }

    case 'lan-toggle-draft-project': {
      if (!state.lanAccountDraft) return;
      const pid = target.getAttribute('data-pid') || '';
      const arr = new Set(state.lanAccountDraft.allowed_projects || []);
      if (arr.has(pid)) arr.delete(pid);
      else arr.add(pid);
      state.lanAccountDraft.allowed_projects = Array.from(arr);
      render();
      break;
    }

    case 'lan-toggle-draft-hotel': {
      if (!state.lanAccountDraft) return;
      const hid = target.getAttribute('data-hid') || '';
      const arr = new Set(state.lanAccountDraft.allowed_hotels || []);
      if (arr.has(hid)) arr.delete(hid);
      else arr.add(hid);
      state.lanAccountDraft.allowed_hotels = Array.from(arr);
      render();
      break;
    }

    case 'lan-set-draft-perm': {
      if (!state.lanAccountDraft) return;
      const k = target.getAttribute('data-key') || '';
      const v = target.getAttribute('data-val') || 'none';
      state.lanAccountDraft.permissions = { ...(state.lanAccountDraft.permissions || {}), [k]: v };
      render();
      break;
    }

    case 'lan-save-account': {
      const d = state.lanAccountDraft;
      if (!d) return;
      const uname = String(d.username || '').trim();
      if (!uname) {
        showToast('用户名不能为空', 'alert');
        return;
      }
      if (!d.id && !String(d.password || '')) {
        showToast('新建账号必须设置登录口令', 'alert');
        return;
      }
      const list = (state.lanAccess?.accounts || []).map((a) => ({ ...a }));
      const idx = d.id ? list.findIndex((a) => a.id === d.id) : -1;
      const nextItem = {
        id: d.id || '',
        username: uname,
        display_name: String(d.display_name || uname).trim(),
        password: String(d.password || ''),
        enabled: d.enabled !== false,
        allowed_projects: d.allowed_projects || [],
        permissions: d.permissions || {},
        allowed_hotels: d.allowed_hotels || [],
      };
      if (idx >= 0) list[idx] = nextItem;
      else list.push(nextItem);
      try {
        await callAppTool('app_save_lan_access', { accounts_json: JSON.stringify(list) });
        state.lanAccountDraft = null;
        render();
        showToast(`协作者「${nextItem.display_name}」已保存`, 'ok');
      } catch (err) {
        showToast(err?.message || '保存协作者失败', 'alert');
      }
      break;
    }

    case 'lan-delete-account': {
      const aid = target.getAttribute('data-aid') || '';
      if (!aid) return;
      const list = (state.lanAccess?.accounts || []).filter((a) => a.id !== aid);
      try {
        await callAppTool('app_save_lan_access', { accounts_json: JSON.stringify(list) });
        if (state.lanAccountDraft?.id === aid) state.lanAccountDraft = null;
        render();
        showToast('已删除该协作者账号', 'ok');
      } catch (err) {
        showToast(err?.message || '删除协作者失败', 'alert');
      }
      break;
    }

    case 'open-local-web': {
      try {
        const pid = state.activeView === 'project' ? String(state.activeProjectId || '') : '';
        const sub = pid ? String(state.projectSubTab?.[pid] || '') : '';
        const res = await callAppTool('app_open_local_web', { project_id: pid, subtab: sub });
        const url = res?.structuredContent?.url || '';
        showToast(url ? `已在浏览器打开：${url}` : '已在本地浏览器打开', 'ok');
      } catch (err) {
        showToast(err?.message || '打开本地浏览器工作台失败', 'alert');
      }
      break;
    }

    case 'open-modal': {
      const m = target.getAttribute('data-modal');
      state.modal = m;
      if (m === 'settings') {
        state.lanAccountDraft = null;
        callAppTool('app_get_lan_runtime', {}).then(() => render()).catch(() => {});
        state.settingsForm = {
          base_url: state.promptOptimizer.base_url || '',
          api_key: '',
          model: state.promptOptimizer.model || 'gpt-4o-mini',
          clear_api_key: false,
          system_prompt: state.promptOptimizer.system_prompt || state.promptOptimizer.default_system_prompt || '',
          show_sys_prompt: false,
          testing: false,
          testResult: null,
        };
      }
      render();
      break;
    }

    case 'close-modal':
      state.modal = null;
      render();
      break;

    case 'open-new-project': {
      state.newProjectForm = {
        title: '',
        start_at: todayIso(),
        due_at: '',
        workspace_dir: '',
        playbook_id: '',
        auto_rename_enabled: false,
        rename_template: '{部门}{时间}',
        rename_field_regex: '',
        session_label: '',
      };
      state.modal = 'new-project';
      render();
      break;
    }

    case 'create-new-project': {
      const f = state.newProjectForm;
      if (!f.title.trim()) {
        showToast('请填写项目名称', 'alert');
        return;
      }
      try {
        await callAppTool('app_create_task', {
          title: f.title.trim(),
          start_at: f.start_at,
          due_at: f.due_at,
          workspace_dir: f.workspace_dir.trim(),
          playbook_id: f.playbook_id,
          auto_rename_enabled: Boolean(f.auto_rename_enabled),
          rename_template: f.rename_template.trim() || '{部门}{时间}',
          rename_field_regex: f.rename_field_regex.trim(),
          session_label: f.session_label.trim(),
          force_dedicated: true,
        });
        state.modal = null;
        showToast('长期项目已创建', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '创建失败', 'alert');
      }
      break;
    }

    /* Quick Processing Actions */
    case 'pick-files': {
      const targetTaskId = target.getAttribute('data-target') || null;
      if (!targetTaskId) {
        state.filePickerTargetTaskId = null;
        state.filePickerActive = true; document.getElementById('hiddenFilePicker')?.click();
        break;
      }
      if (state.pickingNativeFiles) break;
      state.pickingNativeFiles = true;
      try {
        const res = await callAppTool('app_pick_project_files', { task_id: targetTaskId });
        const sc = res?.structuredContent || {};
        if (sc.fallback_browser) {
          state.filePickerTargetTaskId = targetTaskId;
          state.filePickerActive = true; document.getElementById('hiddenFilePicker')?.click();
        } else {
          const added = Array.isArray(sc.staged_files) ? sc.staged_files : [];
          if (added.length > 0) {
            if (!state.drafts.projectStagedFiles[targetTaskId]) {
              state.drafts.projectStagedFiles[targetTaskId] = [];
            }
            state.drafts.projectStagedFiles[targetTaskId].push(...added);
            render();
          }
          if (Array.isArray(sc.errors) && sc.errors.length > 0) {
            showToast(sc.errors.join('；'), 'alert');
          }
        }
      } catch {
        state.filePickerTargetTaskId = targetTaskId;
        state.filePickerActive = true; document.getElementById('hiddenFilePicker')?.click();
      } finally {
        state.pickingNativeFiles = false;
      }
      break;
    }

    case 'quick-unstage': {
      const idx = Number(target.getAttribute('data-idx'));
      const removed = state.drafts.quickStagedFiles.splice(idx, 1)[0];
      if (removed?.stage_path) {
        callAppTool('app_unstage_file', { stage_path: removed.stage_path }).catch(() => {});
      }
      render();
      break;
    }

    case 'toggle-file-route': {
      const idx = Number(target.getAttribute('data-idx'));
      const sf = state.drafts.quickStagedFiles[idx];
      if (sf) {
        sf.file_route = sf.file_route === 'inplace' ? 'copy' : 'inplace';
        sf.route_reason = sf.file_route === 'inplace' ? '已手动切换为原地处理' : '已手动切换为副本隔离';
        render();
      }
      break;
    }

    case 'optimize-project-prompt': {
      const pid = target.getAttribute('data-id') || '';
      const raw = (state.drafts.projectNoteDrafts[pid] || '').trim();
      if (!raw) {
        showToast('请先输入一段说明再润色', 'alert');
        break;
      }
      state.drafts.optimizingProjectId = pid;
      render();
      try {
        const res = await callAppTool('app_optimize_prompt', { text: raw, context_hint: getTask(pid)?.title || '' });
        const sc = res?.structuredContent;
        if (sc?.optimized) {
          state.drafts.projectOriginalPrompts[pid] = sc.original || raw;
          state.drafts.projectNoteDrafts[pid] = sc.optimized;
          showToast(`指令已润色（${sc.latency_ms} ms）`, 'sparkles');
        }
      } catch (err) {
        showToast(err?.message || '提示词优化失败', 'alert');
      } finally {
        state.drafts.optimizingProjectId = '';
        render();
      }
      break;
    }

    case 'restore-project-prompt': {
      const pid = target.getAttribute('data-id') || '';
      if (state.drafts.projectOriginalPrompts?.[pid]) {
        state.drafts.projectNoteDrafts[pid] = state.drafts.projectOriginalPrompts[pid];
        delete state.drafts.projectOriginalPrompts[pid];
        render();
      }
      break;
    }

    case 'toggle-quick-route':
      state.drafts.quickRoute = state.drafts.quickRoute === 'copy' ? 'inplace' : 'copy';
      render();
      break;

    case 'apply-quick-template': {
      const tid = target.getAttribute('data-id');
      const tpl = (state.templates || []).find((x) => x.id === tid);
      if (tpl) {
        const cur = state.drafts.quickText.trim();
        state.drafts.quickText = cur ? `${tpl.content}\n${cur}` : tpl.content;
        render();
        document.querySelector('[data-focus-key="quick-composer"]')?.focus();
      }
      break;
    }

    case 'optimize-quick-prompt': {
      const raw = state.drafts.quickText.trim();
      if (!raw) {
        showToast('请先输入一段口语需求再优化', 'alert');
        return;
      }
      state.drafts.isOptimizing = true;
      render();
      try {
        const fileHints = state.drafts.quickStagedFiles
          .map((sf) => `${sf.orig_name}${sf.headers?.length ? `(列:${sf.headers.join(',')})` : ''}`)
          .join('; ');
        const res = await callAppTool('app_optimize_prompt', { text: raw, context_hint: fileHints });
        const sc = res?.structuredContent;
        if (sc?.optimized) {
          if (!state.drafts.quickOriginalPrompt) {
            state.drafts.quickOriginalPrompt = sc.original || raw;
          }
          state.drafts.quickText = sc.optimized;
          state.drafts.quickOriginalCollapsed = true;
          showToast(`指令已润色（${sc.latency_ms} ms）`, 'sparkles');
        }
      } catch (err) {
        const msg = err?.message || '';
        if (msg.includes('UNCONFIGURED_OPTIMIZER')) {
          showToast('尚未配置优化接口，请先到左下角「设置」填写 API URL 与密钥', 'alert');
          state.modal = 'settings';
          state.settingsForm = {
            base_url: state.promptOptimizer.base_url || '',
            api_key: '',
            model: state.promptOptimizer.model || 'gpt-4o-mini',
            clear_api_key: false,
            system_prompt: state.promptOptimizer.system_prompt || state.promptOptimizer.default_system_prompt || '',
            show_sys_prompt: false,
            testing: false,
            testResult: null,
          };
        } else {
          showToast(msg || '提示词优化失败', 'alert');
        }
      } finally {
        state.drafts.isOptimizing = false;
        render();
      }
      break;
    }

    case 'toggle-orig-prompt':
      state.drafts.quickOriginalCollapsed = !state.drafts.quickOriginalCollapsed;
      render();
      break;

    case 'restore-orig-prompt':
      if (state.drafts.quickOriginalPrompt) {
        state.drafts.quickText = state.drafts.quickOriginalPrompt;
        state.drafts.quickOriginalPrompt = '';
        render();
      }
      break;

    case 'clear-quick-todo-link':
      state.drafts.quickLinkedTodoId = '';
      state.drafts.quickLinkedTodoTitle = '';
      render();
      break;

    case 'copy-connect-quick': {
      try {
        const res = await callAppTool('app_prepare_connect_quick_runner', {});
        const txt = res?.structuredContent?.connect_prompt || '';
        if (txt) await copyText(txt, '已复制接入指令，粘贴到日常快办通用会话运行即可');
      } catch (err) {
        showToast(err?.message || '生成接入指令失败', 'alert');
      }
      break;
    }

    case 'submit-quick-task':
      await handleSubmitQuickComposer();
      break;

    case 'dispatch-quick-task': {
      const id = target.getAttribute('data-id');
      if (id) await dispatchToQuickOrCopy(id);
      break;
    }

    case 'send-quick-tweak': {
      const id = target.getAttribute('data-id');
      if (id) await handleQuickTweak(id);
      break;
    }

    case 'accept-quick-task': {
      const id = target.getAttribute('data-id');
      if (!id) return;
      try {
        await callAppTool('app_set_task_status', { task_id: id, status: 'done' });
        if (state.drawerOpen && state.drawerTaskId === id) {
          state.drawerOpen = false;
          state.drawerTaskId = '';
        }
        render();
        showToast('已验收并移入归档库', 'check', {
          undoLabel: '撤销',
          onUndo: async () => {
            await callAppTool('app_set_task_status', { task_id: id, status: 'review' });
            render();
          },
        });
      } catch (err) {
        showToast(err?.message || '验收失败', 'alert');
      }
      break;
    }

    case 'toggle-quick-menu': {
      const id = target.getAttribute('data-id');
      state.quickMenuTaskId = state.quickMenuTaskId === id ? '' : id;
      render();
      break;
    }

    case 'promote-to-project': {
      const id = target.getAttribute('data-id');
      state.quickMenuTaskId = '';
      try {
        await callAppTool('app_update_task_meta', { task_id: id, force_dedicated: true });
        state.activeView = 'project';
        state.activeProjectId = id;
        showToast('已转为长期项目', 'briefcase');
        render();
      } catch (err) {
        showToast(err?.message || '转换失败', 'alert');
      }
      break;
    }

    case 'copy-dispatch-prompt': {
      const id = target.getAttribute('data-id');
      state.quickMenuTaskId = '';
      try {
        const res = await callAppTool('app_prepare_dispatch', { task_id: id, attach_doorbell_loop: true });
        await copyText(res?.structuredContent?.dispatch_prompt || '', '已复制派发指令');
      } catch (err) {
        showToast(err?.message || '复制失败', 'alert');
      }
      render();
      break;
    }

    /* Project View Actions */
    case 'proj-unstage': {
      const pid = target.getAttribute('data-id');
      const idx = Number(target.getAttribute('data-idx'));
      const list = state.drafts.projectStagedFiles[pid] || [];
      const removed = list.splice(idx, 1)[0];
      if (removed?.stage_path) {
        callAppTool('app_unstage_file', { stage_path: removed.stage_path }).catch(() => {});
      }
      render();
      break;
    }

    case 'save-project-append': {
      const pid = target.getAttribute('data-id');
      if (pid) await handleSaveProjectAppend(pid);
      break;
    }

    case 'dispatch-project': {
      const pid = target.getAttribute('data-id');
      if (pid) await handleDispatchProject(pid);
      break;
    }

    case 'copy-connect-doorbell': {
      const pid = target.getAttribute('data-id');
      try {
        const res = await callAppTool('app_prepare_connect', { task_id: pid, also_run: false });
        await copyText(res?.structuredContent?.connect_prompt || '', '已复制静默守护接入指令，粘贴到专属会话运行即可');
      } catch (err) {
        showToast(err?.message || '生成指令失败', 'alert');
      }
      break;
    }

    case 'remove-node': {
      const tid = target.getAttribute('data-task-id');
      const nid = target.getAttribute('data-node-id');
      try {
        await callAppTool('app_remove_node', { task_id: tid, node_id: nid });
        showToast('已撤回记录', 'trash');
        render();
      } catch (err) {
        showToast(err?.message || '撤回失败', 'alert');
      }
      break;
    }

    case 'start-edit-dept':
      state.editingDeptNodeId = target.getAttribute('data-node-id') || '';
      render();
      break;

    case 'save-node-dept': {
      const tid = target.getAttribute('data-task-id');
      const nid = target.getAttribute('data-node-id');
      const dept = (state.deptDrafts[nid] || '').trim();
      if (!dept) {
        showToast('请先输入部门名称', 'alert');
        return;
      }
      try {
        await callAppTool('app_rename_node_dept', { task_id: tid, node_id: nid, dept });
        state.editingDeptNodeId = '';
        delete state.deptDrafts[nid];
        showToast('已按规则重命名分表', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '改名失败', 'alert');
      }
      break;
    }

    case 'pick-conflict': {
      const cfId = target.getAttribute('data-cf-id');
      const choice = target.getAttribute('data-choice');
      if (cfId && choice) {
        state.conflictChoices[cfId] = choice;
        render();
      }
      break;
    }

    case 'toggle-stage-menu': {
      const tid = target.getAttribute('data-id') || '';
      state.stageMenuOpenId = state.stageMenuOpenId === tid ? '' : tid;
      render();
      break;
    }

    case 'switch-project-stage': {
      const tid = target.getAttribute('data-id');
      const stage = target.getAttribute('data-stage') || 'L1';
      const spawnNew = target.getAttribute('data-spawn') === '1';
      state.stageMenuOpenId = '';
      if (!tid) return;
      try {
        const res = await callAppTool('app_switch_project_stage', {
          task_id: tid,
          stage,
          spawn_new_session: spawnNew,
        });
        const sw = res?.structuredContent?.stage_switch;
        if (spawnNew) {
          if (sw?.spawned) {
            showToast(`已切至 ${sw.stage_label || stage} 并自动拉起全新专属会话`, 'check');
          } else if (sw?.fallback_prompt) {
            await copyText(sw.fallback_prompt, `已切至 ${sw.stage_label || stage}，交接指令已复制`);
          } else {
            showToast(sw?.error || `已切至 ${stage}`, 'alert');
          }
        } else {
          showToast(`项目已切换至 ${sw?.stage_label || stage}`, 'check');
        }
        render();
      } catch (err) {
        showToast(err?.message || '切换阶段失败', 'alert');
      }
      break;
    }

    case 'toggle-passive-gaps': {
      const tid = target.getAttribute('data-id');
      if (tid) {
        state.passiveGapsExpanded = state.passiveGapsExpanded || {};
        state.passiveGapsExpanded[tid] = !state.passiveGapsExpanded[tid];
        render();
      }
      break;
    }

    case 'submit-conflicts': {
      const tid = target.getAttribute('data-id');
      const t = getTask(tid);
      if (!t) return;
      const resolutions = (t.conflicts || []).map((c) => {
        const chosen = state.conflictChoices[c.id] || c.option_a || '保留手改';
        const note = (state.conflictNotes?.[c.id] || '').trim();
        let action = 'accept';
        if (chosen.startsWith('忽略')) action = 'ignore';
        else if (note) action = 'respond';
        return { id: c.id, choice: chosen, action, note };
      });
      try {
        const res = await callAppTool('app_resolve_conflicts', {
          task_id: tid,
          resolutions,
          ring_if_online: true,
        });
        const sc = res?.structuredContent;
        for (const c of (t.conflicts || [])) {
          delete state.conflictChoices[c.id];
          if (state.conflictNotes) delete state.conflictNotes[c.id];
        }
        if (sc?.rung_online) {
          showToast('已确认决议并唤醒专属会话处理', 'bell');
        } else if (sc?.dispatch_prompt) {
          await copyText(sc.dispatch_prompt, '已复制决议指令，请发给专属会话落地');
        }
        render();
      } catch (err) {
        showToast(err?.message || '提交冲突决议失败', 'alert');
      }
      break;
    }

    /* Drawer Actions */
    case 'open-drawer': {
      if (target.classList.contains('q-card-head') && ev.target?.closest?.('[data-stop-card-click]')) return;
      const id = target.getAttribute('data-id');
      if (!id) return;
      state.drawerOpen = true;
      state.drawerTaskId = id;
      render();
      break;
    }

    case 'open-project-drawer': {
      const id = target.getAttribute('data-id');
      const tab = target.getAttribute('data-tab') || 'report';
      if (!id) return;
      state.drawerOpen = true;
      state.drawerTaskId = id;
      state.drawerTab = tab;
      if (tab === 'config') ensureProjectConfigDraft(getTask(id));
      render();
      if (tab === 'history') handleLoadSnapshots(id);
      break;
    }

    case 'set-drawer-tab': {
      const tab = target.getAttribute('data-tab') || 'report';
      state.drawerTab = tab;
      if (tab === 'config') ensureProjectConfigDraft(getTask(state.drawerTaskId));
      render();
      if (tab === 'history') handleLoadSnapshots(state.drawerTaskId);
      break;
    }

    case 'drawer-step': {
      const dir = Number(target.getAttribute('data-dir') || 0);
      const qList = getQuickTasks();
      const curIdx = qList.findIndex((t) => t.id === state.drawerTaskId);
      const nextIdx = curIdx + dir;
      if (nextIdx >= 0 && nextIdx < qList.length) {
        state.drawerTaskId = qList[nextIdx].id;
        render();
      }
      break;
    }

    case 'close-drawer':
      state.drawerOpen = false;
      render();
      break;

    case 'toggle-drawer-pin':
      state.drawerPinned = !state.drawerPinned;
      render();
      break;

    case 'toggle-log-accordion':
      state.logAccordionOpen = !state.logAccordionOpen;
      render();
      break;

    case 'toggle-proj-tl-expand': {
      const pid = target.getAttribute('data-id') || '';
      if (pid) {
        state.projTimelineExpanded[pid] = !state.projTimelineExpanded[pid];
        render();
      }
      break;
    }

    case 'toggle-audit-row': {
      const tid = target.getAttribute('data-task-id') || '';
      const rKey = target.getAttribute('data-row-key') || '';
      const defRaw = target.getAttribute('data-default-keys') || '';
      if (!tid || !rKey) break;
      if (!Array.isArray(state.auditExpandedByTask[tid])) {
        state.auditExpandedByTask[tid] = defRaw ? defRaw.split(',').filter(Boolean) : [];
      }
      const list = state.auditExpandedByTask[tid];
      const idx = list.indexOf(rKey);
      if (idx >= 0) {
        list.splice(idx, 1);
      } else {
        list.push(rKey);
      }
      render();
      break;
    }

    case 'toggle-audit-all': {
      const tid = target.getAttribute('data-task-id') || '';
      const mode = target.getAttribute('data-mode') || 'collapse';
      const allRaw = target.getAttribute('data-all-keys') || '';
      if (!tid) break;
      state.auditExpandedByTask[tid] = mode === 'expand'
        ? allRaw.split(',').filter(Boolean)
        : [];
      render();
      break;
    }

    case 'toggle-audit-raw': {
      const rawKey = target.getAttribute('data-raw-key') || '';
      if (!rawKey) break;
      state.auditRawExpanded[rawKey] = !state.auditRawExpanded[rawKey];
      render();
      break;
    }

    case 'toggle-proj-summary': {
      const pid = target.getAttribute('data-id') || '';
      if (!pid) break;
      const sel = window.getSelection?.()?.toString().trim();
      if (sel) break;
      const hasOverride = Object.prototype.hasOwnProperty.call(
        state.projSummaryExpandedOverride || {},
        pid,
      );
      const curExpanded = hasOverride
        ? Boolean(state.projSummaryExpandedOverride[pid])
        : Boolean(state.projSummaryDefaultExpanded);
      const nextExpanded = !curExpanded;
      state.projSummaryExpandedOverride[pid] = nextExpanded;
      const card = target.classList?.contains('proj-summary-card')
        ? target
        : target.closest('.proj-summary-card');
      if (card) {
        card.classList.toggle('is-expanded', nextExpanded);
        card.classList.toggle('is-collapsed', !nextExpanded);
      } else {
        render();
      }
      break;
    }

    case 'toggle-proj-summary-default': {
      const pid = target.getAttribute('data-id') || '';
      const nextDefault = toggleProjSummaryDefaultExpanded();
      if (pid && state.projSummaryExpandedOverride) {
        delete state.projSummaryExpandedOverride[pid];
      }
      const card = target.closest('.proj-summary-card');
      if (card) {
        card.classList.toggle('is-expanded', nextDefault);
        card.classList.toggle('is-collapsed', !nextDefault);
        target.classList.toggle('is-active', nextDefault);
        target.setAttribute(
          'data-tip',
          nextDefault ? '当前常驻展开 · 点击切回默认折叠' : '当前默认折叠 · 点击切换为常驻展开',
        );
        if (currentTipTarget === target) {
          positionTip(target);
        }
      } else {
        render();
      }
      break;
    }

    case 'select-timeline-node': {
      const pid = target.getAttribute('data-id') || '';
      const nodeId = target.getAttribute('data-node-id') || '';
      if (!pid || !nodeId) break;
      state.projSelectedNodeByTask[pid] = nodeId;
      render();
      break;
    }

    case 'reset-proj-summary-latest': {
      const pid = target.getAttribute('data-id') || '';
      if (!pid) break;
      delete state.projSelectedNodeByTask[pid];
      render();
      break;
    }

    case 'refresh-snapshots': {
      const id = target.getAttribute('data-id');
      if (id) await handleLoadSnapshots(id);
      break;
    }

    case 'ask-rollback-snapshot':
      state.confirmRollbackKey = target.getAttribute('data-key') || '';
      render();
      break;

    case 'cancel-rollback-snapshot':
      state.confirmRollbackKey = '';
      render();
      break;

    case 'confirm-rollback-snapshot': {
      const tid = target.getAttribute('data-task-id');
      const snapPath = target.getAttribute('data-snap');
      const targetPath = target.getAttribute('data-target');
      try {
        const res = await callAppTool('app_rollback_snapshot', {
          task_id: tid,
          snapshot_path: snapPath,
          target_path: targetPath,
        });
        state.confirmRollbackKey = '';
        if (state.projSelectedBatchKey) delete state.projSelectedBatchKey[tid];
        const rbRes = res?.structuredContent?.rollback_result || {};
        const rv = rbRes.restored_version;
        let msg = rbRes.safety_backup ? '已回滚并自动备份当前版本' : '已回滚主表';
        if (typeof rv === 'number') {
          msg = rv > 0
            ? `已时光回滚至 v${rv}（相关输入已恢复待汇总）`
            : '已回滚至初始状态（相关输入已恢复待汇总）';
        }
        showToast(msg, 'rotateCcw');
        render();
      } catch (err) {
        showToast(err?.message || '回滚失败', 'alert');
      }
      break;
    }

    /* Project Config Draft Actions */
    case 'scan-cfg-tables': {
      const id = target.getAttribute('data-id');
      const cfg = state.configDrafts[id];
      if (!cfg?.workspace_dir?.trim()) {
        showToast('请先填写项目文件夹路径', 'alert');
        return;
      }
      try {
        const res = await callAppTool('app_scan_workspace_tables', { workspace_dir: cfg.workspace_dir.trim() });
        cfg.scanned_tables = res?.structuredContent?.tables || [];
        if (cfg.scanned_tables.length === 0) showToast('目录顶层未发现 Excel 表格', 'alert');
        render();
      } catch (err) {
        showToast(err?.message || '扫描失败', 'alert');
      }
      break;
    }

    case 'add-scanned-table':
    case 'add-scanned-ref': {
      const id = target.getAttribute('data-id');
      const idx = Number(target.getAttribute('data-idx'));
      const role = action === 'add-scanned-ref' ? 'reference' : 'master';
      const cfg = state.configDrafts[id];
      const item = cfg?.scanned_tables?.[idx];
      if (item && !cfg.linked_tables.some((t) => t.path.toLowerCase() === item.path.toLowerCase())) {
        cfg.linked_tables.push({
          id: `tbl_${Date.now()}_${idx}`,
          path: item.path,
          name: item.name,
          role,
          usage: '',
          stats_delta: '',
        });
        const newIdx = cfg.linked_tables.length - 1;
        render();
        if (role === 'reference') {
          requestAnimationFrame(() => {
            const el = document.querySelector(`[data-cfg-task="${id}"][data-cfg-table-idx="${newIdx}"]`);
            if (el) el.focus();
          });
        }
      }
      break;
    }

    case 'add-cfg-table': {
      const id = target.getAttribute('data-id');
      const cfg = state.configDrafts[id];
      const raw = (cfg?.new_table_path || '').trim().replace(/^["']|["']$/g, '');
      if (!raw) return;
      const role = cfg.new_table_role || 'master';
      if (!cfg.linked_tables.some((t) => t.path.toLowerCase() === raw.toLowerCase())) {
        const parts = raw.replace(/\\/g, '/').split('/');
        cfg.linked_tables.push({
          id: `tbl_${Date.now()}`,
          path: raw,
          name: parts[parts.length - 1] || raw,
          role,
          usage: role === 'reference' ? (cfg.new_table_usage || '').trim() : '',
          stats_delta: '',
        });
      }
      cfg.new_table_path = '';
      cfg.new_table_usage = '';
      render();
      break;
    }

    case 'toggle-table-role': {
      const id = target.getAttribute('data-id');
      const idx = Number(target.getAttribute('data-idx'));
      const tbl = state.configDrafts[id]?.linked_tables?.[idx];
      if (tbl) {
        tbl.role = tbl.role === 'master' ? 'reference' : 'master';
        render();
      }
      break;
    }

    case 'remove-cfg-table': {
      const id = target.getAttribute('data-id');
      const idx = Number(target.getAttribute('data-idx'));
      state.configDrafts[id]?.linked_tables?.splice(idx, 1);
      render();
      break;
    }

    case 'insert-rename-token': {
      const id = target.getAttribute('data-id');
      const tok = target.getAttribute('data-token') || '';
      const cfg = state.configDrafts[id];
      if (cfg && tok) {
        cfg.rename_template = `${cfg.rename_template || ''}${tok}`;
        render();
      }
      break;
    }

    case 'set-project-subtab': {
      const tid = target.getAttribute('data-id');
      const subtab = target.getAttribute('data-subtab') || 'overview';
      if (!tid) return;
      state.projectSubTab = state.projectSubTab || {};
      state.projectSubTab[tid] = subtab;
      state.logisticsColorOpen = false;
      render();
      if (subtab !== 'overview') {
        try {
          const res = await callAppTool('app_get_logistics_board', { task_id: tid, view: subtab });
          if (res?.structuredContent?.logistics_board) {
            state.logisticsBoards[tid] = res.structuredContent.logistics_board;
            render();
          }
        } catch (err) {
          showToast(err?.message || '读取保障台账失败', 'alert');
        }
      }
      break;
    }

    case 'reload-logistics-board': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      try {
        const res = await callAppTool('app_get_logistics_board', { task_id: tid });
        if (res?.structuredContent?.logistics_board) {
          state.logisticsBoards[tid] = res.structuredContent.logistics_board;
          render();
        }
      } catch (err) {
        showToast(err?.message || '刷新保障台账失败', 'alert');
      }
      break;
    }

    case 'sync-logistics-guests': {
      state.logisticsDataMenuOpen = false;
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      try {
        const res = await callAppTool('app_sync_logistics_guests', { task_id: tid });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const sr = sc?.sync_result || {};
        showToast(`已同步名单（新增 ${sr.added || 0}、更新 ${sr.updated || 0}、共 ${sr.total_guests || 0} 人）`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '同步名单失败', 'alert');
      }
      break;
    }

    case 'approve-logistics-blue': {
      const tid = target.getAttribute('data-id');
      const kindsAttr = target.getAttribute('data-kinds') || '';
      const kinds = kindsAttr ? kindsAttr.split(',').map((x) => x.trim()).filter(Boolean) : undefined;
      if (!tid) return;
      try {
        const res = await callAppTool('app_approve_logistics_blue', { task_id: tid, ...(kinds ? { kinds } : {}) });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        showToast(`已确认 ${sc?.approve_result?.approved || 0} 项更新`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '确认更新失败', 'alert');
      }
      break;
    }

    case 'toggle-logistics-export-menu': {
      state.logisticsExportMenuOpen = !state.logisticsExportMenuOpen;
      render();
      break;
    }

    case 'reset-trips-filters': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      state.logisticsDeptFilter[tid] = '';
      state.logisticsDateFilter[tid] = '';
      state.logisticsAttFilter[tid] = '';
      state.logisticsFlightFilter[tid] = '';
      state.logisticsTransferFilter[tid] = '';
      state.logisticsPage[tid] = 1;
      render();
      break;
    }

    case 'toggle-colmap-popover': {
      state.logisticsDataMenuOpen = false;
      state.logisticsColMapOpen = !state.logisticsColMapOpen;
      render();
      break;
    }

    case 'toggle-lg-session-expand': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      state.lgSessionExpandedByTask[tid] = !state.lgSessionExpandedByTask[tid];
      render();
      break;
    }

    case 'sync-trips-from-master': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      const draftMap = state.logisticsColMapDraft?.[tid] || state.logisticsBoards?.[tid]?.trip_column_map || {};
      try {
        const res = await callAppTool('app_sync_trips_from_master', { task_id: tid, column_map: draftMap });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const r = sc?.sync_trips_result || {};
        state.logisticsColMapOpen = false;
        const parts = [
          `规则识别 ${r.cleaned || 0}`,
          r.pending_ticket ? `待出票 ${r.pending_ticket}` : '',
          `待 AGY ${r.dirty || 0}`,
          r.unchanged ? `无变化跳过 ${r.unchanged}` : '',
        ].filter(Boolean);
        showToast(`原表预清洗完成：${parts.join(' · ')}`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '读取原表行程失败', 'alert');
      }
      break;
    }

    case 'toggle-logistics-data-menu': {
      state.logisticsColMapOpen = false;
      state.logisticsWorkerConfigOpen = false;
      state.logisticsDataMenuOpen = !state.logisticsDataMenuOpen;
      render();
      break;
    }

    case 'set-worker-popover-tab': {
      state.logisticsWorkerTab = target.getAttribute('data-tab') || 'review';
      render();
      break;
    }

    case 'toggle-worker-config': {
      state.logisticsColMapOpen = false;
      state.logisticsDataMenuOpen = false;
      state.logisticsSettingsOpen = false;
      state.logisticsWorkerConfigOpen = !state.logisticsWorkerConfigOpen;
      render();
      break;
    }

    case 'toggle-logistics-settings': {
      const tid = target.getAttribute('data-id');
      state.logisticsWorkerConfigOpen = false;
      state.logisticsDataMenuOpen = false;
      state.logisticsColMapOpen = false;
      state.logisticsSettingsOpen = !state.logisticsSettingsOpen;
      if (state.logisticsSettingsOpen) {
        const cfg = state.logisticsBoards?.[tid]?.worker_config || {};
        state.logisticsWorkerDraft = {
          worker_url: cfg.worker_url || '',
          worker_token: '',
          train_worker_url: cfg.train_worker_url || '',
          train_worker_token: '',
          proxy_url: cfg.proxy_url ?? 'http://127.0.0.1:10808',
          enable_12306: cfg.enable_12306 !== false,
          insecure_ssl: cfg.insecure_ssl !== false,
        };
      }
      render();
      break;
    }

    case 'set-logistics-settings-tab': {
      state.logisticsSettingsTab = target.getAttribute('data-tab') || 'colmap';
      render();
      break;
    }

    case 'sync-trips-all': {
      const tid = target.getAttribute('data-id');
      if (!tid || state.logisticsSyncingAll) return;
      state.logisticsSettingsOpen = false;
      state.logisticsWorkerConfigOpen = false;
      state.logisticsDataMenuOpen = false;
      state.logisticsColMapOpen = false;
      state.logisticsSyncingAll = true;
      render();
      showToast('正在同步主表名单、预清洗行程并补齐航班时刻…', 'bell');
      try {
        // Step 1: Sync guests from master
        const resG = await callAppTool('app_sync_logistics_guests', { task_id: tid });
        const scG = resG?.structuredContent;
        if (scG?.logistics_board) state.logisticsBoards[tid] = scG.logistics_board;
        const sr = scG?.sync_result || {};

        // Step 2: Read master with saved column map & pre-clean
        const draftMap = state.logisticsColMapDraft?.[tid] || state.logisticsBoards?.[tid]?.trip_column_map || {};
        const resT = await callAppTool('app_sync_trips_from_master', { task_id: tid, column_map: draftMap });
        const scT = resT?.structuredContent;
        if (scT?.logistics_board) state.logisticsBoards[tid] = scT.logistics_board;
        const tr = scT?.sync_trips_result || {};

        // Step 3: Fill missing flight/train times (table -> cache -> Worker -> 12306)
        const resF = await callAppTool('app_apply_flight_templates', { task_id: tid, fetch_remote: true });
        const scF = resF?.structuredContent;
        if (scF?.logistics_board) state.logisticsBoards[tid] = scF.logistics_board;
        const fr = scF?.template_result || {};

        const effGuestCnt = sr.confirmed_guests ?? sr.master_count ?? sr.total_guests ?? 0;
        const summaryParts = [
          `有效名单 ${effGuestCnt} 人${sr.added ? `(+${sr.added})` : ''}`,
          `识别 ${tr.cleaned || 0} 条`,
          fr.updated_count ? `补齐时刻 ${fr.updated_count} 条` : '',
          tr.dirty ? `待清洗 ${tr.dirty}` : '',
        ].filter(Boolean);
        if (fr.worker_error) {
          showToast(`同步完成（${summaryParts.join(' · ')}），Worker 异常：${fr.worker_error}`, 'alert');
        } else {
          showToast(`同步完成：${summaryParts.join(' · ')}`, 'check');
        }
      } catch (err) {
        showToast(err?.message || '一键同步失败', 'alert');
      } finally {
        state.logisticsSyncingAll = false;
        render();
      }
      break;
    }

    case 'save-worker-config': {
      const tid = target.getAttribute('data-id') || '';
      const d = state.logisticsWorkerDraft || {};
      const tokArg = String(d.worker_token || '').trim() ? String(d.worker_token).trim() : '__KEEP__';
      const trainTokArg = String(d.train_worker_token || '').trim() ? String(d.train_worker_token).trim() : '__KEEP__';
      try {
        const res = await callAppTool('app_save_flight_worker_config', {
          task_id: tid,
          worker_url: String(d.worker_url || '').trim(),
          worker_token: tokArg,
          train_worker_url: String(d.train_worker_url || '').trim(),
          train_worker_token: trainTokArg,
          proxy_url: String(d.proxy_url || '').trim(),
          enable_12306: false,
          insecure_ssl: d.insecure_ssl !== false,
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board && tid) state.logisticsBoards[tid] = sc.logistics_board;
        state.logisticsSettingsOpen = false;
        state.logisticsWorkerDraft = null;
        showToast('航班 / 12306 接口配置已保存到本机', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '保存接口配置失败', 'alert');
      }
      break;
    }

    case 'test-worker-config': {
      const kind = target.getAttribute('data-kind') || 'flight';
      const d = state.logisticsWorkerDraft || {};
      const isTrain = kind === 'train';
      const urlVal = String(isTrain ? (d.train_worker_url || '') : (d.worker_url || '')).trim();
      const rawTok = String(isTrain ? (d.train_worker_token || '') : (d.worker_token || '')).trim();
      const tokArg = rawTok ? rawTok : '__KEEP__';
      showToast(isTrain ? '正在测试 12306 Worker 连通性…' : '正在测试航班 Worker 连通性与密钥…', 'bell');
      try {
        const res = await callAppTool('app_test_flight_worker', {
          worker_url: urlVal,
          worker_token: tokArg,
          proxy_url: String(d.proxy_url || '').trim(),
          insecure_ssl: d.insecure_ssl !== false,
          kind,
        });
        const h = res?.structuredContent?.health || {};
        const tags = isTrain
          ? [
              h.vps_ok === false ? 'VPS 不可达' : 'VPS 正常',
              h.auth_enabled ? (h.auth_verified ? '密钥校验通过' : '密钥未验') : '无密钥模式',
            ]
          : [
              h.kv_bound ? 'KV 已绑定' : '未绑 KV',
              h.auth_enabled ? (h.auth_verified ? '密钥校验通过' : '密钥未验') : '无密钥模式',
            ];
        showToast(`${isTrain ? '12306 Worker' : '航班 Worker'} 连接正常（${tags.join(' · ')}）`, 'check');
      } catch (err) {
        showToast(err?.message || `${isTrain ? '12306 Worker' : '航班 Worker'} 测试失败`, 'alert');
      }
      break;
    }

    case 'select-flight-segment': {
      const tid = target.getAttribute('data-id') || '';
      const code = target.getAttribute('data-code') || '';
      if (!code) break;
      try {
        const res = await callAppTool('app_select_flight_segment', {
          task_id: tid,
          transport_no: code,
          dep_station: target.getAttribute('data-dep-st') || '',
          arr_station: target.getAttribute('data-arr-st') || '',
          dep_time: target.getAttribute('data-dep-tm') || '',
          arr_time: target.getAttribute('data-arr-tm') || '',
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board && tid) state.logisticsBoards[tid] = sc.logistics_board;
        const sr = sc?.segment_result || {};
        const cnt = Number(sr.updated_trips || 0);
        showToast(`${code} 已统一为 ${sr.route || ''}（${sr.trip_time || ''}）${cnt > 0 ? `，同步更新 ${cnt} 条行程` : ''}`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '设置航班默认航段失败', 'alert');
      }
      break;
    }

    case 'refresh-cached-flight': {
      const tid = target.getAttribute('data-id') || '';
      const code = target.getAttribute('data-code') || '';
      const dt = target.getAttribute('data-date') || '';
      if (!code || state.logisticsRefreshingFlight) break;
      state.logisticsRefreshingFlight = code;
      render();
      try {
        const res = await callAppTool('app_refresh_cached_flight', {
          task_id: tid,
          transport_no: code,
          trip_date: dt,
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board && tid) state.logisticsBoards[tid] = sc.logistics_board;
        const rr = sc?.refresh_result || {};
        const cands = Number(rr.candidates_count || 0);
        const cnt = Number(rr.updated_trips || 0);
        showToast(`${code} 已重抓：识别到 ${cands} 个航段${cnt > 0 ? `，同步更新 ${cnt} 条行程` : ''}`, 'check');
      } catch (err) {
        showToast(err?.message || `重抓 ${code} 失败`, 'alert');
      } finally {
        state.logisticsRefreshingFlight = '';
        render();
      }
      break;
    }

    case 'apply-flight-templates': {
      const tid = target.getAttribute('data-id');
      if (!tid || state.logisticsApplyingTemplates) return;
      state.logisticsApplyingTemplates = true;
      render();
      showToast('正在补齐航班与车次时刻（本地库 + Worker + 12306）…', 'bell');
      try {
        const res = await callAppTool('app_apply_flight_templates', { task_id: tid, fetch_remote: true });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const r = sc?.template_result || {};
        const detail = [
          r.table_updated ? `表内 ${r.table_updated}` : '',
          r.cache_hits ? `本地库 ${r.cache_hits}` : '',
          r.worker_fetched ? `Worker ${r.worker_fetched}` : '',
          r.train_fetched ? `12306 ${r.train_fetched}` : '',
        ].filter(Boolean).join(' · ');
        const missCnt = Array.isArray(r.unmatched_codes) ? r.unmatched_codes.length : 0;
        if (r.worker_error) {
          showToast(`已补齐 ${r.updated_count || 0} 条，但 Worker 请求异常：${r.worker_error}`, 'alert');
        } else if (r.updated_count > 0) {
          showToast(`已自动补齐 ${r.updated_count} 条行程${detail ? `（${detail}）` : ''}${missCnt > 0 ? ` · 未命中 ${missCnt} 个` : ''}`, 'check');
        } else if (!r.worker_configured && missCnt > 0) {
          showToast(`还有 ${missCnt} 个航班缺时刻，点旁边云朵图标配置你的 Worker 即可自动拉齐`, 'bell');
        } else if (missCnt > 0) {
          showToast(`未命中 ${missCnt} 个班次：${r.unmatched_codes.slice(0, 3).join('、')}`, 'bell');
        } else {
          showToast('当前所有已识别班次均已齐全，无需补齐', 'check');
        }
      } catch (err) {
        showToast(err?.message || '自动补齐失败', 'alert');
      } finally {
        state.logisticsApplyingTemplates = false;
        render();
      }
      break;
    }

    case 'clean-dirty-trips-agy': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      try {
        const res = await callAppTool('app_clean_dirty_trips_with_agy', { task_id: tid });
        const sc = res?.structuredContent;
        if (sc?.dirty_count === 0) {
          showToast('当前没有需要 AGY 清洗的未识别项', 'check');
          return;
        }
        if (sc?.rung_online) {
          showToast(`已将 ${sc.dirty_count} 条未识别行程发给 AGY 清洗入库`, 'bell');
        } else if (sc?.dispatch_prompt) {
          await copyText(sc.dispatch_prompt, `专属会话离线，已复制 ${sc.dirty_count} 条清洗指令`);
        }
        render();
      } catch (err) {
        showToast(err?.message || '派发 AGY 清洗失败', 'alert');
      }
      break;
    }

    case 'release-cancelled-guest': {
      const tid = target.getAttribute('data-id');
      const gid = target.getAttribute('data-gid');
      if (!tid || !gid) return;
      try {
        const res = await callAppTool('app_update_guest_attendance', {
          task_id: tid,
          guest_id: gid,
          attendance_status: 'cancelled',
          release_assignments: true,
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const ar = sc?.attendance_result || {};
        showToast(`已释放接机 ${ar.released_transfers || 0} 处、床位 ${ar.released_rooms || 0} 处（原行程已留痕）`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '释放失败', 'alert');
      }
      break;
    }

    case 'rm2-select-hotel': {
      const tid = target.getAttribute('data-id');
      const hid = target.getAttribute('data-hid');
      if (!tid || !hid || state.roomActiveHotelByTask[tid] === hid) return;
      state.roomActiveHotelByTask[tid] = hid;
      state.roomSelectedByTask[tid] = '';
      state.roomSelectedIdsByTask[tid] = [];
      const board = state.logisticsBoards?.[tid];
      if (board) {
        const h = getEffectiveHotels(board).find((x) => x.id === hid);
        const tlDays = Array.isArray(board.timeline_days) ? board.timeline_days : [];
        const closedSet = new Set(Array.isArray(board.closed_days) ? board.closed_days : []);
        const curDay = state.roomSelectedDayByTask?.[tid] || '';
        const af = String(h?.active_from || '').trim();
        const at = String(h?.active_to || '').trim();
        const isActiveDay = (d) => (!af || d >= af) && (!at || d <= at);
        if (h && (af || at) && curDay && !isActiveDay(curDay)) {
          const hRids = new Set((board.rooms || []).filter((r) => (r.hotel_id ? r.hotel_id === hid : (r.hotel_name || '主酒店') === h.name)).map((r) => r.room_id));
          const hasStay = (board.room_stays || []).some((st) => hRids.has(st.room_id) && st.check_in <= curDay && curDay < st.check_out);
          if (!hasStay) {
            const actDays = tlDays.filter(isActiveDay);
            const nextDay = actDays.find((d) => !closedSet.has(d)) || actDays[0];
            if (nextDay) state.roomSelectedDayByTask[tid] = nextDay;
          }
        }
      }
      state.roomHotelSwitching = true;
      render();
      clearTimeout(state._hotelSwitchTimer);
      state._hotelSwitchTimer = setTimeout(() => {
        state.roomHotelSwitching = false;
        const el = document.querySelector('[data-rm2-canvas]');
        if (el) el.classList.remove('is-hotel-switching');
      }, 220);
      break;
    }

    case 'rm2-toggle-pool': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      state.roomPoolCollapsedByTask[tid] = !state.roomPoolCollapsedByTask[tid];
      render();
      break;
    }

    case 'rm2-filter-reset': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      state.roomSexFilterByTask[tid] = '';
      state.roomRoleFilterByTask[tid] = '';
      state.roomDeptFilterByTask[tid] = [];
      render();
      break;
    }

    case 'rm2-toggle-pool-filter': {
      state.roomPoolFilterOpen = !state.roomPoolFilterOpen;
      if (state.roomPoolFilterOpen) {
        state.roomMoreMenuOpen = false;
        state.roomClearMenuOpen = false;
      }
      render();
      break;
    }

    case 'rm2-clear-dept-filter': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      const prevEl = document.querySelector('.rm2-dept-checklist');
      const prevTop = prevEl ? prevEl.scrollTop : 0;
      state.roomDeptFilterByTask[tid] = [];
      render();
      const nextEl = document.querySelector('.rm2-dept-checklist');
      if (nextEl) nextEl.scrollTop = prevTop;
      break;
    }

    case 'rm2-toggle-dept-filter': {
      const tid = target.getAttribute('data-id');
      const dept = target.getAttribute('data-dept') || '';
      if (!tid || !dept) return;
      const prevEl = document.querySelector('.rm2-dept-checklist');
      const prevTop = prevEl ? prevEl.scrollTop : 0;
      const prevRaw = state.roomDeptFilterByTask[tid];
      const prev = Array.isArray(prevRaw) ? prevRaw.slice() : (prevRaw ? [prevRaw] : []);
      const idx = prev.indexOf(dept);
      if (idx >= 0) prev.splice(idx, 1);
      else prev.push(dept);
      state.roomDeptFilterByTask[tid] = prev;
      render();
      const nextEl = document.querySelector('.rm2-dept-checklist');
      if (nextEl) nextEl.scrollTop = prevTop;
      break;
    }

    case 'tf-set-view': {
      const tid = target.getAttribute('data-id');
      const view = target.getAttribute('data-view') || 'overview';
      if (!tid) return;
      state.transferViewModeByTask[tid] = view;
      render();
      break;
    }

    case 'tf-zoom': {
      const delta = Number(target.getAttribute('data-delta') || 0);
      if (!delta) return;
      const cur = Number(state.transferChartZoom || 1);
      state.transferChartZoom = Math.round(Math.max(0.6, Math.min(2.2, cur + delta)) * 100) / 100;
      render();
      break;
    }

    case 'tf-zoom-reset': {
      state.transferChartZoom = 1;
      render();
      break;
    }

    case 'tf-select-day': {
      const tid = target.getAttribute('data-id');
      const day = target.getAttribute('data-day') || '';
      if (!tid || !day) return;
      state.transferSelectedDayByTask[tid] = day;
      state.transferViewModeByTask[tid] = 'day';
      render();
      break;
    }

    case 'tf-drill-block': {
      const tid = target.getAttribute('data-id');
      const day = target.getAttribute('data-day') || '';
      const bid = target.getAttribute('data-block') || '';
      if (!tid || !day) return;
      state.transferSelectedDayByTask[tid] = day;
      if (bid) state.transferSelectedBlockByTask[tid] = bid;
      state.transferViewModeByTask[tid] = 'day';
      render();
      break;
    }

    case 'tf-select-block': {
      const tid = target.getAttribute('data-id');
      const bid = target.getAttribute('data-block') || '';
      if (!tid || !bid) return;
      state.transferSelectedBlockByTask[tid] = bid;
      render();
      break;
    }

    case 'tf-toggle-palette-menu': {
      state.transferPaletteMenuOpen = !state.transferPaletteMenuOpen;
      render();
      break;
    }

    case 'tf-set-palette': {
      const pal = target.getAttribute('data-palette') || 'violet';
      state.transferPalette = pal;
      state.transferPaletteMenuOpen = false;
      try { localStorage.setItem('zywoo_transfer_palette_v1', pal); } catch {}
      render();
      break;
    }

    case 'tf-step-day': {
      const tid = target.getAttribute('data-id');
      const dir = Number(target.getAttribute('data-dir') || 0);
      if (!tid || !dir) return;
      const board = state.logisticsBoards?.[tid];
      if (!board) return;
      const model = buildTransferModel(board);
      if (!model.days.length) return;
      const curDay = state.transferSelectedDayByTask?.[tid] || model.days[0].day;
      const curIdx = Math.max(0, model.days.findIndex((d) => d.day === curDay));
      const nextIdx = Math.max(0, Math.min(model.days.length - 1, curIdx + dir));
      state.transferSelectedDayByTask[tid] = model.days[nextIdx].day;
      state.transferSelectedBlockByTask[tid] = '';
      state.transferViewModeByTask[tid] = 'day';
      render();
      break;
    }

    case 'tf-toggle-fleet-modal': {
      state.transferFleetModalOpen = !state.transferFleetModalOpen;
      if (!state.transferFleetModalOpen) {
        state.transferFleetEditId = null;
        state.transferFleetDeleteConfirmId = null;
      }
      render();
      break;
    }

    case 'tf-toggle-missing-modal': {
      state.transferMissingModalOpen = !state.transferMissingModalOpen;
      render();
      break;
    }

    case 'tf-goto-trips': {
      const tid = target.getAttribute('data-id');
      state.transferMissingModalOpen = false;
      if (tid) state.projectSubTabByTask[tid] = 'trips';
      render();
      break;
    }

    case 'tf-copy-dispatch': {
      const tid = target.getAttribute('data-id');
      const bid = target.getAttribute('data-block');
      if (!tid || !bid) return;
      const board = state.logisticsBoards?.[tid];
      if (!board) return;
      const model = buildTransferModel(board);
      const blk = model.blockById[bid];
      if (!blk) return;
      const text = buildDispatchWechatText(blk, getBlockDraft(blk), model);
      let copied = false;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
          copied = true;
        }
      } catch {}
      if (!copied) {
        try {
          const ta = document.createElement('textarea');
          ta.value = text;
          ta.setAttribute('readonly', '');
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          ta.style.left = '-9999px';
          document.body.appendChild(ta);
          ta.select();
          ta.setSelectionRange(0, text.length);
          copied = document.execCommand('copy');
          document.body.removeChild(ta);
        } catch {}
      }
      showToast(copied ? '已复制派车通知，可直接粘贴到微信群' : '复制受限，请检查浏览器剪贴板权限');
      break;
    }

    case 'tf-reset-draft': {
      const bid = target.getAttribute('data-block');
      if (!bid) return;
      delete state.transferDraftByBlock[bid];
      render();
      break;
    }

    case 'tf-toggle-scatter': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      state.transferScatterOpenByTask[tid] = !state.transferScatterOpenByTask[tid];
      render();
      break;
    }

    case 'tf-set-mode': {
      const tid = target.getAttribute('data-id');
      const bid = target.getAttribute('data-block');
      const mode = target.getAttribute('data-mode') || 'bus';
      if (!tid || !bid) return;
      const board = state.logisticsBoards?.[tid];
      const existing = state.transferDraftByBlock[bid] || board?.transfer_plans?.[bid] || {};
      state.transferDraftByBlock[bid] = {
        mode,
        bus_ids: Array.isArray(existing.bus_ids) ? existing.bus_ids.slice() : [],
        custom_vehicle: existing.custom_vehicle || '',
        depart_time: existing.depart_time || '',
        leader: existing.leader || '',
        note: existing.note || '',
      };
      render();
      break;
    }

    case 'tf-toggle-bus': {
      const tid = target.getAttribute('data-id');
      const bid = target.getAttribute('data-block');
      const busId = target.getAttribute('data-bus');
      if (!tid || !bid || !busId) return;
      const board = state.logisticsBoards?.[tid];
      const existing = state.transferDraftByBlock[bid] || board?.transfer_plans?.[bid] || {};
      const nextIds = Array.isArray(existing.bus_ids) ? existing.bus_ids.slice() : [];
      const idx = nextIds.indexOf(busId);
      if (idx >= 0) nextIds.splice(idx, 1);
      else nextIds.push(busId);
      state.transferDraftByBlock[bid] = {
        mode: existing.mode || 'bus',
        bus_ids: nextIds,
        custom_vehicle: existing.custom_vehicle || '',
        depart_time: existing.depart_time || '',
        leader: existing.leader || '',
        note: existing.note || '',
      };
      render();
      break;
    }

    case 'tf-save-plan': {
      const tid = target.getAttribute('data-id');
      const bid = target.getAttribute('data-block');
      if (!tid || !bid) return;
      const board = state.logisticsBoards?.[tid];
      const draft = state.transferDraftByBlock[bid] || board?.transfer_plans?.[bid] || { mode: 'bus', bus_ids: [] };
      try {
        const res = await callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'save_block_plan',
          payload: {
            block_id: bid,
            mode: draft.mode || 'bus',
            bus_ids: draft.bus_ids || [],
            custom_vehicle: draft.custom_vehicle || '',
            depart_time: draft.depart_time || '',
            leader: draft.leader || '',
            note: draft.note || '',
          },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        delete state.transferDraftByBlock[bid];
        showToast('批次接送安排已保存');
        render();
      } catch (err) {
        showToast(`保存失败：${err.message || err}`);
      }
      break;
    }

    case 'tf-clear-plan': {
      const tid = target.getAttribute('data-id');
      const bid = target.getAttribute('data-block');
      if (!tid || !bid) return;
      try {
        const res = await callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'save_block_plan',
          payload: { block_id: bid, clear: true },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        delete state.transferDraftByBlock[bid];
        showToast('已清除该批次安排');
        render();
      } catch (err) {
        showToast(`清除失败：${err.message || err}`);
      }
      break;
    }

    case 'tf-add-vehicle': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      const fd = state.transferFleetDraft || {};
      const name = String(fd.name || '').trim();
      if (!name) {
        showToast('请先输入车号名称（如 1号大巴）');
        return;
      }
      try {
        const res = await callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'add_vehicle',
          payload: {
            name,
            seats: Number(fd.seats || 45),
            plate: String(fd.plate || '').trim(),
            driver: String(fd.driver || '').trim(),
            phone: String(fd.phone || '').trim(),
          },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        state.transferFleetDraft = { name: '', seats: '45', plate: '', driver: '', phone: '' };
        showToast(`已添加车辆：${name}`);
        render();
      } catch (err) {
        showToast(`添加失败：${err.message || err}`);
      }
      break;
    }

    case 'tf-edit-vehicle': {
      const tid = target.getAttribute('data-id');
      const busId = target.getAttribute('data-bus');
      if (!tid || !busId) return;
      const fleet = state.logisticsBoards?.[tid]?.transfer_fleet || [];
      const v = fleet.find((x) => x.id === busId);
      if (!v) return;
      state.transferFleetEditId = busId;
      state.transferFleetDeleteConfirmId = null;
      state.transferFleetDraft = {
        name: v.name || '',
        seats: String(v.seats || 45),
        plate: v.plate || '',
        driver: v.driver || '',
        phone: v.phone || '',
      };
      render();
      break;
    }

    case 'tf-cancel-edit-vehicle': {
      state.transferFleetEditId = null;
      state.transferFleetDraft = { name: '', seats: '45', plate: '', driver: '', phone: '' };
      render();
      break;
    }

    case 'tf-save-edit-vehicle': {
      const tid = target.getAttribute('data-id');
      const editId = state.transferFleetEditId;
      if (!tid || !editId) return;
      const fd = state.transferFleetDraft || {};
      const name = String(fd.name || '').trim();
      if (!name) {
        showToast('请先输入车号名称（如 1号大巴）');
        return;
      }
      try {
        const res = await callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'update_vehicle',
          payload: {
            id: editId,
            name,
            seats: Number(fd.seats || 45),
            plate: String(fd.plate || '').trim(),
            driver: String(fd.driver || '').trim(),
            phone: String(fd.phone || '').trim(),
          },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        state.transferFleetEditId = null;
        state.transferFleetDraft = { name: '', seats: '45', plate: '', driver: '', phone: '' };
        showToast(`已更新车辆：${name}`);
        render();
      } catch (err) {
        showToast(`更新失败：${err.message || err}`);
      }
      break;
    }

    case 'tf-delete-vehicle': {
      const busId = target.getAttribute('data-bus');
      if (!busId) return;
      state.transferFleetDeleteConfirmId = busId;
      state.transferFleetEditId = null;
      render();
      break;
    }

    case 'tf-cancel-delete-vehicle': {
      state.transferFleetDeleteConfirmId = null;
      render();
      break;
    }

    case 'tf-confirm-delete-vehicle': {
      const tid = target.getAttribute('data-id');
      const busId = target.getAttribute('data-bus');
      if (!tid || !busId) return;
      try {
        const res = await callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'delete_vehicle',
          payload: { id: busId },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        const aff = res?.structuredContent?.result?.affected_blocks || [];
        state.transferFleetDeleteConfirmId = null;
        showToast(aff.length > 0 ? `已删除车辆（已从 ${aff.length} 个批次中移除）` : '已删除车辆');
        render();
      } catch (err) {
        showToast(`删除失败：${err.message || err}`);
      }
      break;
    }

    case 'tf-staff-self-block': {
      const tid = target.getAttribute('data-id');
      const bid = target.getAttribute('data-block');
      if (!tid || !bid) return;
      const board = state.logisticsBoards?.[tid];
      if (!board) return;
      const model = buildTransferModel(board);
      const blk = model.blockById[bid];
      if (!blk) return;
      const items = blk.guests
        .filter((g) => Number(g.is_staff || 0) === 1 && model.overrides[`${bid}::${g.guest_id}`]?.mode !== 'self')
        .map((g) => ({ block_id: bid, guest_id: g.guest_id, mode: 'self', note: '员工自行安排' }));
      if (!items.length) return;
      try {
        const res = await callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'batch_guest_override',
          payload: { items },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        showToast(`已将 ${items.length} 位员工设为自行安排`);
        render();
      } catch (err) {
        showToast(`批量设置失败：${err.message || err}`);
      }
      break;
    }

    case 'tf-staff-self-scatter': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      const board = state.logisticsBoards?.[tid];
      if (!board) return;
      const model = buildTransferModel(board);
      const items = model.scatterItems
        .filter((it) => Number(it.guest.is_staff || 0) === 1 && it.mode !== 'self')
        .map((it) => ({ block_id: it.blockId, guest_id: it.guestId, mode: 'self', note: '员工自行安排' }));
      if (!items.length) return;
      try {
        const res = await callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'batch_guest_override',
          payload: { items },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        showToast(`已将 ${items.length} 位零散员工设为自行安排`);
        render();
      } catch (err) {
        showToast(`批量设置失败：${err.message || err}`);
      }
      break;
    }

    case 'rm2-sex-filter': {
      const tid = target.getAttribute('data-id');
      const sex = target.getAttribute('data-sex') || '';
      if (!tid) return;
      state.roomSexFilterByTask[tid] = !sex ? '' : (state.roomSexFilterByTask[tid] === sex ? '' : sex);
      render();
      break;
    }

    case 'rm2-role-filter': {
      const tid = target.getAttribute('data-id');
      const role = target.getAttribute('data-role') || '';
      if (!tid) return;
      state.roomRoleFilterByTask[tid] = !role ? '' : (state.roomRoleFilterByTask[tid] === role ? '' : role);
      render();
      break;
    }

    case 'rm2-locate-guest': {
      const tid = target.getAttribute('data-id');
      const hid = target.getAttribute('data-hid');
      const rid = target.getAttribute('data-rid');
      const day = target.getAttribute('data-day');
      if (!tid || !rid) return;
      if (hid && state.roomActiveHotelByTask[tid] !== hid) {
        state.roomActiveHotelByTask[tid] = hid;
      }
      if (day) state.roomSelectedDayByTask[tid] = day;
      state.roomSelectedByTask[tid] = rid;
      state.roomSelectedIdsByTask[tid] = [rid];
      render();
      requestAnimationFrame(() => {
        const cardEl = document.querySelector(`[data-rm2-room-card="${rid}"]`);
        if (cardEl) cardEl.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
      });
      break;
    }

    case 'rm2-select-day': {
      const tid = target.getAttribute('data-id');
      const day = target.getAttribute('data-day');
      if (!tid || !day) return;
      state.roomSelectedDayByTask[tid] = day;
      state.roomSelectedByTask[tid] = '';
      state.roomSelectedIdsByTask[tid] = [];
      render();
      break;
    }

    case 'rm2-set-view': {
      const tid = target.getAttribute('data-id');
      const mode = target.getAttribute('data-mode') || 'cards';
      if (!tid) return;
      state.roomViewModeByTask[tid] = mode;
      if (mode !== 'gantt') state.roomGanttFullscreen = false;
      render();
      break;
    }

    case 'rm2-toggle-gantt-fs': {
      state.roomGanttFullscreen = !state.roomGanttFullscreen;
      render();
      break;
    }

    case 'rm2-toggle-tl-group': {
      const gKey = target.getAttribute('data-gkey');
      if (!gKey) return;
      state.roomExpandedTimelineGroups ||= {};
      state.roomExpandedTimelineGroups[gKey] = !state.roomExpandedTimelineGroups[gKey];
      render();
      break;
    }

    case 'rm2-repack-type': {
      const tid = target.getAttribute('data-id');
      const hid = target.getAttribute('data-hid') || '';
      const rtid = target.getAttribute('data-rtid') || '';
      const rtname = target.getAttribute('data-rtname') || '';
      if (!tid) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'repack_room_type',
          payload: { hotel_id: hid, room_type_id: rtid, room_type: rtname },
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const ar = sc?.action_result || {};
        const moved = Number(ar.repacked_stays || 0);
        const freed = Number(ar.freed_rooms || 0);
        if (moved > 0) {
          showToast(
            freed > 0
              ? `「${rtname}」重排拼房完成：调整 ${moved} 段入住，腾出 ${freed} 间整房`
              : `「${rtname}」重排拼房完成：已优化 ${moved} 段入住搭配`,
            'check',
          );
        } else {
          showToast(`「${rtname}」当前排房已足够紧凑（或受性别/锁定房限制），无需重排`, 'check');
        }
        render();
      } catch (err) {
        showToast(err?.message || '房型内重排失败', 'alert');
      }
      break;
    }

    case 'rm2-pool-scope': {
      const tid = target.getAttribute('data-id');
      const scope = target.getAttribute('data-scope') || 'day';
      if (!tid) return;
      state.roomPoolScopeByTask[tid] = scope;
      render();
      break;
    }

    case 'rm2-focus-filter': {
      const tid = target.getAttribute('data-id');
      const focus = target.getAttribute('data-focus') || '';
      if (!tid) return;
      state.roomFocusFilterByTask[tid] = state.roomFocusFilterByTask[tid] === focus ? '' : focus;
      render();
      break;
    }

    case 'rm2-toggle-type-fold': {
      const tid = target.getAttribute('data-id');
      const rtkey = target.getAttribute('data-rtkey');
      if (!tid || !rtkey) return;
      state.roomCollapsedTypesByTask[tid] ||= {};
      state.roomCollapsedTypesByTask[tid][rtkey] = !state.roomCollapsedTypesByTask[tid][rtkey];
      render();
      break;
    }

    case 'rm2-gantt-zoom': {
      const tid = target.getAttribute('data-id');
      const zoom = target.getAttribute('data-zoom') || 'all';
      if (!tid) return;
      state.roomGanttZoomByTask[tid] = zoom;
      render();
      break;
    }

    case 'rm2-toggle-stay-ci': {
      const tid = target.getAttribute('data-id');
      const sid = target.getAttribute('data-sid');
      const day = target.getAttribute('data-day');
      if (!tid || !sid || !day) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'toggle_stay_day_checkin',
          payload: { stay_id: sid, day },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        const checked = res?.structuredContent?.action_result?.checked_in;
        showToast(checked ? '已确认当日实际入住' : '已取消当日入住确认', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '操作失败', 'alert');
      }
      break;
    }

    case 'rm2-open-stay-modal': {
      const tid = target.getAttribute('data-id');
      const sid = target.getAttribute('data-sid');
      if (!tid || !sid) return;
      state.roomStayModal = { taskId: tid, stayId: sid };
      render();
      break;
    }

    case 'rm2-close-stay-modal': {
      state.roomStayModal = null;
      render();
      break;
    }

    case 'rm2-save-stay-dates': {
      const tid = target.getAttribute('data-id');
      const sid = target.getAttribute('data-sid');
      const ci = document.getElementById('rm2StayEditIn')?.value;
      const co = document.getElementById('rm2StayEditOut')?.value;
      if (!tid || !sid || !ci || !co) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'update_stay_dates',
          payload: { stay_id: sid, check_in: ci, check_out: co },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.roomStayModal = null;
        showToast('已更新入住起止日期', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '更新日期失败', 'alert');
      }
      break;
    }

    case 'rm2-exec-split-stay': {
      const tid = target.getAttribute('data-id');
      const sid = target.getAttribute('data-sid');
      const splitDate = document.getElementById('rm2StaySplitDay')?.value;
      const targetRid = document.getElementById('rm2StaySplitRoom')?.value;
      if (!tid || !sid || !splitDate || !targetRid) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'split_stay',
          payload: { stay_id: sid, split_date: splitDate, target_room_id: targetRid },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.roomStayModal = null;
        showToast('已完成拆段换房/换酒店', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '拆段失败', 'alert');
      }
      break;
    }

    case 'rm2-remove-stay': {
      const tid = target.getAttribute('data-id');
      const sid = target.getAttribute('data-sid');
      if (!tid || !sid) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'remove_stay',
          payload: { stay_id: sid },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.roomStayModal = null;
        const kept = Number(res?.structuredContent?.action_result?.preserved_closed_nights || 0);
        showToast(kept > 0 ? `已释放未封账日期（保留 ${kept} 晚已封账历史）` : '已移出当前房间', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '移出失败', 'alert');
      }
      break;
    }

    case 'rm2-align-stay-trip': {
      const tid = target.getAttribute('data-id');
      const sid = target.getAttribute('data-sid');
      const ci = target.getAttribute('data-ci') || '';
      const co = target.getAttribute('data-co') || '';
      if (!tid || !sid || !ci || !co) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'align_stay_to_trip',
          payload: { stay_id: sid, check_in: ci, check_out: co },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.roomConflictModal = null;
        showToast('已按行程窗口对齐入住日期', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '对齐失败', 'alert');
      }
      break;
    }

    case 'rm2-open-conflict': {
      const tid = target.getAttribute('data-id');
      const cid = target.getAttribute('data-cid');
      if (!tid || !cid) return;
      const board = state.logisticsBoards?.[tid];
      const cf = (board?.stay_conflicts || []).find((c) => c.conflict_id === cid);
      if (cf) {
        if (cf.hotel_id) state.roomActiveHotelByTask[tid] = cf.hotel_id;
        if (cf.day) state.roomSelectedDayByTask[tid] = cf.day;
      }
      state.roomConflictModal = { taskId: tid, conflictId: cid };
      render();
      break;
    }

    case 'rm2-close-conflict-modal': {
      state.roomConflictModal = null;
      render();
      break;
    }

    case 'rm2-resolve-conflict': {
      const tid = target.getAttribute('data-id');
      const mode = target.getAttribute('data-mode');
      const sid = target.getAttribute('data-sid');
      const trid = target.getAttribute('data-trid');
      const rid = target.getAttribute('data-rid');
      const cday = target.getAttribute('data-cday');
      const rawGids = target.getAttribute('data-gids') || '';
      const guestIds = rawGids ? rawGids.split(',').map((x) => x.trim()).filter(Boolean) : [];
      const noteEl = mode === 'approve_mixed_gender' ? document.getElementById('rm2-mixed-approve-note') : null;
      const note = noteEl ? String(noteEl.value || '').trim() : '';
      if (!tid || !mode) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'resolve_stay_conflict',
          payload: { mode, stay_id: sid, target_room_id: trid, room_id: rid, conflict_day: cday, guest_ids: guestIds, note },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.roomConflictModal = null;
        showToast(mode === 'approve_mixed_gender' ? '已确认合规同住并留存记录' : '冲突已解决，视图已同步更新', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '解决冲突失败', 'alert');
      }
      break;
    }

    case 'rm2-close-day': {
      const tid = target.getAttribute('data-id');
      const day = target.getAttribute('data-day');
      const hid = target.getAttribute('data-hid') || state.roomActiveHotelByTask?.[tid] || '';
      if (!tid || !day) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'close_day',
          payload: { day, hotel_id: hid, force: false },
        });
        const ar = res?.structuredContent?.action_result || {};
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        if (ar.status === 'needs_audit' && Array.isArray(ar.unconfirmed) && ar.unconfirmed.length > 0) {
          const initRes = {};
          for (const u of ar.unconfirmed) initRes[u.stay_id] = 'checkin';
          state.roomDayCloseModal = { taskId: tid, day, hotelId: hid, unconfirmed: ar.unconfirmed, resolutions: initRes };
          render();
        } else {
          showToast(`${day.slice(5)} 已完成日结封账锁定`, 'check');
          render();
        }
      } catch (err) {
        showToast(err?.message || '封账失败', 'alert');
      }
      break;
    }

    case 'rm2-audit-pick': {
      const sid = target.getAttribute('data-sid');
      const val = target.getAttribute('data-val');
      if (state.roomDayCloseModal && sid && val) {
        state.roomDayCloseModal.resolutions[sid] = val;
        render();
      }
      break;
    }

    case 'rm2-confirm-close-day': {
      const tid = target.getAttribute('data-id');
      const dm = state.roomDayCloseModal;
      if (!tid || !dm) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'close_day',
          payload: { day: dm.day, hotel_id: dm.hotelId || '', resolutions: dm.resolutions, force: true },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.roomDayCloseModal = null;
        showToast(`${dm.day.slice(5)} 已核对并完成封账锁定`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '封账失败', 'alert');
      }
      break;
    }

    case 'rm2-close-dayclose-modal': {
      state.roomDayCloseModal = null;
      render();
      break;
    }

    case 'rm2-reopen-day': {
      const tid = target.getAttribute('data-id');
      const day = target.getAttribute('data-day');
      const hid = target.getAttribute('data-hid') || state.roomActiveHotelByTask?.[tid] || '';
      if (!tid || !day) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'reopen_day',
          payload: { day, hotel_id: hid },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast(`已解锁 ${day.slice(5)} 封账状态，可重新调整`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '解锁失败', 'alert');
      }
      break;
    }

    case 'open-trip-edit-modal': {
      const tid = target.getAttribute('data-id');
      const gid = target.getAttribute('data-gid');
      const dir = target.getAttribute('data-dir') === 'departure' ? 'departure' : 'arrival';
      if (!tid || !gid) return;
      const board = state.logisticsBoards?.[tid];
      const g = (board?.guests || []).find((x) => x.guest_id === gid);
      const tr = (board?.trips || []).find((x) => x.guest_id === gid && x.direction === dir);
      state.tripEditModal = {
        taskId: tid,
        guestId: gid,
        guestName: g?.name || gid,
        direction: dir,
        tripId: tr?.trip_id || '',
        trip_date: tr?.trip_date || '',
        transport_no: tr?.transport_no || '',
        trip_time: tr?.trip_time || '',
        route: tr?.route || '',
        remark: tr?.remark || '',
      };
      render();
      break;
    }

    case 'close-trip-edit-modal': {
      state.tripEditModal = null;
      render();
      break;
    }

    case 'set-trip-self-travel': {
      const lbl = target.getAttribute('data-label') || '自行前往';
      if (state.tripEditModal) {
        state.tripEditModal.transport_no = lbl;
        if (!String(state.tripEditModal.route || '').trim()) {
          state.tripEditModal.route = '自行安排';
        }
        render();
      }
      break;
    }

    case 'save-trip-edit-modal': {
      const tid = target.getAttribute('data-id');
      const tm = state.tripEditModal;
      if (!tid || !tm || tm.taskId !== tid) return;
      try {
        const res = await callAppTool('app_human_update_logistics', {
          task_id: tid,
          kind: 'trips',
          items: [{
            trip_id: tm.tripId || undefined,
            guest_id: tm.guestId,
            direction: tm.direction,
            trip_date: String(tm.trip_date || '').trim(),
            transport_no: String(tm.transport_no || '').trim(),
            trip_time: String(tm.trip_time || '').trim(),
            route: String(tm.route || '').trim(),
            remark: String(tm.remark || '').trim(),
          }],
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.tripEditModal = null;
        showToast('行程已更新并标记为人工确认', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '保存行程失败', 'alert');
      }
      break;
    }

    case 'toggle-sync-alerts-open': {
      state.syncAlertsOpen = !state.syncAlertsOpen;
      render();
      break;
    }

    case 'toggle-backfill-open': {
      state.backfillQueueOpen = !state.backfillQueueOpen;
      render();
      break;
    }

    case 'filter-trips-conflict': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      state.logisticsFilter[tid] = 'conflict';
      state.logisticsPage[tid] = 1;
      state.reconcileModal = null;
      render();
      break;
    }

    case 'resolve-sync-alert': {
      const tid = target.getAttribute('data-id');
      const aid = target.getAttribute('data-alert-id');
      if (!tid || !aid) return;
      try {
        const res = await callAppTool('app_resolve_sync_alert', { task_id: tid, alert_id: aid });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast('已核实并消除该条总表变更异常标', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '消标失败', 'alert');
      }
      break;
    }

    case 'resolve-all-sync-alerts': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      try {
        const res = await callAppTool('app_resolve_sync_alert', { task_id: tid, alert_id: '__ALL__' });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast('已全部确认消除变动提醒', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '全部确认失败', 'alert');
      }
      break;
    }

    case 'resolve-backfill-item': {
      const tid = target.getAttribute('data-id');
      const bfid = target.getAttribute('data-bf-id');
      if (!tid || !bfid) return;
      try {
        const res = await callAppTool('app_resolve_backfill', { task_id: tid, item_id: bfid });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast('已确认回写总表并消项', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '确认消项失败', 'alert');
      }
      break;
    }

    case 'open-reconcile-modal': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      state.reconcileModal = { taskId: tid };
      render();
      break;
    }

    case 'close-reconcile-modal': {
      state.reconcileModal = null;
      render();
      break;
    }

    case 'archive-orphan-guest': {
      const tid = target.getAttribute('data-id');
      const gid = target.getAttribute('data-gid');
      if (!tid || !gid) return;
      try {
        const res = await callAppTool('app_archive_logistics_guests', { task_id: tid, guest_ids: [gid] });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast('已归档移除该残留人员并同步释放未封账占用', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '归档移除失败', 'alert');
      }
      break;
    }

    case 'archive-all-orphan-guests': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      const orphans = state.logisticsBoards?.[tid]?.master_reconcile?.orphan_guests || [];
      const ids = orphans.filter((x) => !x.has_sealed_room).map((x) => x.guest_id);
      if (!ids.length) {
        showToast('没有可直接归档的残留人员', 'info');
        return;
      }
      try {
        const res = await callAppTool('app_archive_logistics_guests', { task_id: tid, guest_ids: ids });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.reconcileModal = null;
        showToast(`已一键归档 ${ids.length} 名总表外残留人员`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '批量归档失败', 'alert');
      }
      break;
    }

    case 'open-field-report': {
      const tid = target.getAttribute('data-id');
      const tab = target.getAttribute('data-tab') || 'transfers';
      if (!tid) return;
      state.fieldReportModal = { taskId: tid, sourceTab: tab, guestId: '', category: 'cancelled', note: '' };
      render();
      if (!state.logisticsBoards?.[tid]) {
        callAppTool('app_get_logistics_board', { task_id: tid }).then((res) => {
          if (res?.structuredContent?.logistics_board) {
            state.logisticsBoards[tid] = res.structuredContent.logistics_board;
            render();
          }
        }).catch(() => {});
      }
      break;
    }

    case 'sync-master-live': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      try {
        showToast('正在读取本地总表并同步…', 'bell');
        const res = await callAppTool('app_sync_master_live', { task_id: tid, force: true });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        if (sc?.task && Array.isArray(state.tasks)) {
          const idx = state.tasks.findIndex((x) => x.id === tid);
          if (idx >= 0) state.tasks[idx] = sc.task;
        }
        if (sc?.sync_info?.blocked) {
          state.reconcileModal = { taskId: tid };
          showToast('总表人数差异超过 20 人，请确认后再同步', 'alert');
        } else if (sc?.sync_info?.warning) {
          showToast(sc.sync_info.warning, 'alert');
        } else {
          const mCnt = sc?.sync_info?.master_count ?? sc?.logistics_board?.master_reconcile?.master_count;
          showToast(mCnt != null ? `总表已实时同步（共 ${mCnt} 人）` : '总表已实时同步', 'check');
        }
        render();
      } catch (err) {
        showToast(err?.message || '同步总表失败', 'alert');
      }
      break;
    }

    case 'confirm-mass-sync': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      try {
        showToast('正在备份台账并执行同步…', 'bell');
        const res = await callAppTool('app_sync_master_live', { task_id: tid, force: true, allow_mass_change: true });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        if (sc?.task && Array.isArray(state.tasks)) {
          const idx = state.tasks.findIndex((x) => x.id === tid);
          if (idx >= 0) state.tasks[idx] = sc.task;
        }
        if (sc?.sync_info?.warning) {
          showToast(sc.sync_info.warning, 'alert');
        } else {
          const mCnt = sc?.sync_info?.master_count ?? sc?.logistics_board?.master_reconcile?.master_count;
          showToast(mCnt != null ? `已备份并完成同步（共 ${mCnt} 人）` : '已备份并完成同步', 'check');
        }
        render();
      } catch (err) {
        showToast(err?.message || '确认同步失败', 'alert');
      }
      break;
    }

    case 'close-field-report': {
      state.fieldReportModal = null;
      render();
      break;
    }

    case 'submit-field-report': {
      const tid = target.getAttribute('data-id');
      const fm = state.fieldReportModal;
      if (!tid || !fm) return;
      if (!fm.guestId && !String(fm.note || '').trim()) {
        showToast('请先选择涉及人员或填写异动说明');
        return;
      }
      try {
        const res = await callAppTool('app_logistics_report_action', {
          task_id: tid,
          action: 'submit',
          payload: {
            guest_id: fm.guestId || '',
            source_tab: fm.sourceTab || 'transfers',
            category: fm.category || 'other',
            note: String(fm.note || '').trim(),
          },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        state.fieldReportModal = { ...fm, guestId: '', note: '' };
        showToast('异动已上报，所有协作者与总负责人已可见', 'check');
        render();
      } catch (err) {
        showToast(`上报失败：${err.message || err}`);
      }
      break;
    }

    case 'resolve-field-report':
    case 'dismiss-field-report': {
      const tid = target.getAttribute('data-id');
      const rid = target.getAttribute('data-rid');
      const applyCancel = target.getAttribute('data-cancel') === '1';
      if (!tid || !rid) return;
      try {
        const res = await callAppTool('app_logistics_report_action', {
          task_id: tid,
          action: action === 'dismiss-field-report' ? 'dismiss' : 'resolve',
          payload: { id: rid, apply_cancel: applyCancel },
        });
        const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
        if (nb) state.logisticsBoards[tid] = nb;
        showToast(applyCancel ? '已标为未成行并同步至各板块预警' : (action === 'dismiss-field-report' ? '已忽略该异动' : '已标记为已处理'), 'check');
        render();
      } catch (err) {
        showToast(`处理失败：${err.message || err}`);
      }
      break;
    }

    case 'rm2-clear-sel': {
      const tid = target.getAttribute('data-id');
      if (tid) {
        state.roomSelectedByTask[tid] = '';
        state.roomSelectedIdsByTask[tid] = [];
        render();
      }
      break;
    }

    case 'rm2-toggle-more-menu': {
      state.roomMoreMenuOpen = !state.roomMoreMenuOpen;
      if (!state.roomMoreMenuOpen) {
        state.roomClearMenuOpen = false;
        state.roomClearConfirmAll = false;
      } else {
        state.roomPoolFilterOpen = false;
      }
      render();
      break;
    }

    case 'rm2-toggle-clear-menu': {
      state.roomClearMenuOpen = !state.roomClearMenuOpen;
      if (!state.roomClearMenuOpen) state.roomClearConfirmAll = false;
      render();
      break;
    }

    case 'rm2-clear-exec': {
      const tid = target.getAttribute('data-id');
      const scope = target.getAttribute('data-scope') || 'day_hotel';
      const hid = target.getAttribute('data-hid') || '';
      const day = target.getAttribute('data-day') || '';
      if (!tid) return;
      if (scope === 'all_all' && !state.roomClearConfirmAll) {
        state.roomClearConfirmAll = true;
        render();
        return;
      }
      state.roomMoreMenuOpen = false;
      state.roomClearMenuOpen = false;
      state.roomClearConfirmAll = false;
      const payload = {};
      if (scope === 'day_hotel') { payload.hotel_id = hid; payload.day = day; }
      else if (scope === 'day_all') { payload.day = day; }
      else if (scope === 'all_hotel') { payload.hotel_id = hid; }
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'clear_unlocked',
          payload,
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const cnt = sc?.action_result?.cleared || 0;
        const lblMap = {
          day_hotel: `已清空当前酒店 ${day ? day.slice(5) : ''} 当日 ${cnt} 间未锁房`,
          day_all: `已清空全部酒店 ${day ? day.slice(5) : ''} 当日 ${cnt} 间未锁房`,
          all_hotel: `已清空当前酒店全期未封账 ${cnt} 间未锁房`,
          all_all: `已清空全部酒店全期未封账 ${cnt} 间未锁房`,
        };
        showToast(`${lblMap[scope] || `已清空 ${cnt} 间未锁房`}（锁定房与已封账日已保留）`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '清空失败', 'alert');
        render();
      }
      break;
    }

    case 'rm2-hotel-lock-all': {
      state.roomMoreMenuOpen = false;
      const tid = target.getAttribute('data-id');
      const hid = target.getAttribute('data-hid') || '';
      const lockNext = target.getAttribute('data-val') === '1';
      const board = state.logisticsBoards?.[tid];
      if (!tid || !hid || !board) return;
      const hotels = getEffectiveHotels(board);
      const hObj = hotels.find((h) => h.id === hid);
      const rids = (board.rooms || [])
        .filter((r) => (r.hotel_id ? r.hotel_id === hid : (hObj && (r.hotel_name || '主酒店') === hObj.name)))
        .map((r) => r.room_id);
      if (!rids.length) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'batch_set_lock',
          payload: { room_ids: rids, locked: lockNext },
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const hName = hObj?.name || '当前酒店';
        showToast(lockNext ? `已一键锁定「${hName}」全部 ${rids.length} 间房` : `已一键解锁「${hName}」全部 ${rids.length} 间房`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '酒店批量加锁失败', 'alert');
      }
      break;
    }

    case 'rm2-batch-op': {
      const tid = target.getAttribute('data-id');
      const op = target.getAttribute('data-op');
      const val = target.getAttribute('data-val');
      const rids = Array.isArray(state.roomSelectedIdsByTask?.[tid]) ? state.roomSelectedIdsByTask[tid] : [];
      if (!tid || !op || !rids.length) return;
      const payload = { room_ids: rids };
      if (op === 'batch_set_lock') payload.locked = val === '1';
      if (op === 'batch_checkin') {
        payload.checked_in = val === '1';
        const dAttr = target.getAttribute('data-day') || state.roomSelectedDayByTask?.[tid] || '';
        if (dAttr) payload.day = dAttr;
      }
      try {
        const res = await callAppTool('app_logistics_room_action', { task_id: tid, action: op, payload });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        if (op === 'batch_delete') {
          state.roomSelectedByTask[tid] = '';
          state.roomSelectedIdsByTask[tid] = [];
        }
        const tipMap = {
          batch_set_lock: payload.locked ? `已批量锁定 ${rids.length} 间房` : `已批量解锁 ${rids.length} 间房`,
          batch_checkin: `已批量确认入住 ${rids.length} 间房`,
          batch_delete: `已批量删除 ${rids.length} 间房`,
        };
        showToast(tipMap[op] || '批量操作完成', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '批量操作失败', 'alert');
      }
      break;
    }

    case 'rm2-batch-lock-type': {
      const tid = target.getAttribute('data-id');
      const rids = (target.getAttribute('data-rids') || '').split(',').map((s) => s.trim()).filter(Boolean);
      const lockNext = target.getAttribute('data-val') === '1';
      const rtName = target.getAttribute('data-rtname') || '该房型';
      if (!tid || !rids.length) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'batch_set_lock',
          payload: { room_ids: rids, locked: lockNext },
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        showToast(lockNext ? `已一键锁定全部${rtName}（${rids.length} 间）` : `已一键解锁全部${rtName}（${rids.length} 间）`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '房型批量加锁失败', 'alert');
      }
      break;
    }

    case 'rm2-open-picker': {
      const tid = target.getAttribute('data-id');
      const rid = target.getAttribute('data-rid');
      if (!tid || !rid) return;
      state.roomPickerModal = { taskId: tid, roomId: rid, query: '' };
      render();
      setTimeout(() => {
        const inp = document.getElementById('rm2PickerInput');
        if (inp) inp.focus();
      }, 20);
      break;
    }

    case 'rm2-close-picker': {
      state.roomPickerModal = null;
      render();
      break;
    }

    case 'rm2-pick-guest': {
      const tid = target.getAttribute('data-id');
      const rid = target.getAttribute('data-rid');
      const gid = target.getAttribute('data-gid');
      if (!tid || !rid || !gid) return;
      state.roomPickerModal = null;
      const pBoard = state.logisticsBoards?.[tid];
      const pTl = Array.isArray(pBoard?.timeline_days) ? pBoard.timeline_days : [];
      const pClosed = new Set(Array.isArray(pBoard?.closed_days) ? pBoard.closed_days : []);
      const pSelDay = state.roomSelectedDayByTask?.[tid] || pTl.find((d) => !pClosed.has(d)) || pTl[0] || '';
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'place_guest_stay',
          payload: { room_id: rid, guest_id: gid, from_day: pSelDay, check_cap: true },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast(pSelDay ? `已自 ${pSelDay.slice(5)} 起调入本房（此前历史不动）` : '已调入房间', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '调入失败', 'alert');
        render();
      }
      break;
    }

    case 'rm2-rm-slot': {
      const tid = target.getAttribute('data-id');
      const rid = target.getAttribute('data-rid');
      const pidxAttr = target.getAttribute('data-pidx');
      const idx = Number(target.getAttribute('data-idx'));
      if (!tid || !rid) return;
      const slotRow = target.closest('.rm2-slot-guest, .rm2-slot-ph');
      if (slotRow) slotRow.classList.add('is-removing');
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'remove_slot',
          payload: pidxAttr !== null ? { room_id: rid, placeholder_index: Number(pidxAttr) } : { room_id: rid, slot_index: idx },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        render();
      } catch (err) {
        showToast(err?.message || '移出失败', 'alert');
      }
      break;
    }

    case 'rm2-room-op': {
      const tid = target.getAttribute('data-id');
      const op = target.getAttribute('data-op');
      const rid = target.getAttribute('data-rid');
      if (!tid || !op || !rid) return;
      const opPayload = { room_id: rid };
      if (op === 'toggle_checkin') {
        const dAttr = target.getAttribute('data-day') || state.roomSelectedDayByTask?.[tid] || '';
        if (dAttr) opPayload.day = dAttr;
      }
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: op,
          payload: opPayload,
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        if (op === 'delete_room') {
          state.roomSelectedByTask[tid] = '';
          state.roomSelectedIdsByTask[tid] = [];
        }
        if (op === 'reduce_bed' && sc?.action_result?.status === 'ok') {
          const ar = sc.action_result;
          showToast(`已减少 ${ar.room_no || ''} 房 1 张加床（当前 ${ar.max_cap} 床），房内入住人未受影响`, 'check');
        }
        render();
      } catch (err) {
        showToast(err?.message || '房间操作失败', 'alert');
      }
      break;
    }

    case 'rm2-add-one-room': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'add_one_room',
          payload: {
            hotel_id: target.getAttribute('data-hid') || '',
            hotel_name: target.getAttribute('data-hname') || '',
            room_type_id: target.getAttribute('data-rtid') || '',
            room_type: target.getAttribute('data-rtname') || '标间',
            capacity: Number(target.getAttribute('data-cap') || 2),
            unit_price: Number(target.getAttribute('data-price') || 0),
          },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast('已新增 1 间房', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '新增房间失败', 'alert');
      }
      break;
    }

    case 'rm2-undo': {
      const tid = target.getAttribute('data-id');
      if (!tid) return;
      try {
        const res = await callAppTool('app_logistics_room_action', { task_id: tid, action: 'undo', payload: {} });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        if (sc?.action_result?.status === 'undone') {
          showToast('已撤回上一步排房操作', 'check');
        } else {
          showToast('暂无可撤回的操作', 'alert');
        }
        render();
      } catch (err) {
        showToast(err?.message || '撤回失败', 'alert');
      }
      break;
    }

    case 'rm2-clear-unlocked': {
      const tid = target.getAttribute('data-id');
      const hid = target.getAttribute('data-hid') || '';
      const day = target.getAttribute('data-day') || state.roomSelectedDayByTask?.[tid] || '';
      if (!tid) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'clear_unlocked',
          payload: { hotel_id: hid, day },
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const cnt = sc?.action_result?.cleared || 0;
        const dayLbl = day ? `${day.slice(5)} 当日` : '';
        showToast(`已清空${dayLbl} ${cnt} 间未锁房间（其他日期与锁定房未受影响）`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '清空失败', 'alert');
      }
      break;
    }

    case 'rm2-assign-hotel-batch': {
      const tid = target.getAttribute('data-id');
      const hid = target.getAttribute('data-hid') || '';
      if (!tid || !hid) return;
      const visibleIds = Array.from(document.querySelectorAll('.rm2-pool-list [data-rm2-drag-guest]'))
        .map((el) => el.getAttribute('data-rm2-drag-guest'))
        .filter(Boolean);
      if (visibleIds.length === 0) {
        showToast('未分店池中暂无可归入人员', 'alert');
        return;
      }
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'assign_guests_hotel',
          payload: { hotel_id: hid, guest_ids: visibleIds },
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        state.roomPoolScopeByTask[tid] = 'unassigned';
        const hCf = (sc?.logistics_board?.hotel_cap_conflicts || []).find((c) => c.hotel_id === hid);
        if (hCf) {
          showToast(`已归入 ${visibleIds.length} 人（提示：${hCf.hotel_name}当前超床缺 ${hCf.shortage} 床，请加订房间）`, 'alert');
        } else {
          showToast(`已将 ${visibleIds.length} 人归入当前酒店，可继续分配剩余未分店人员`, 'check');
        }
        render();
      } catch (err) {
        showToast(err?.message || '归入酒店失败', 'alert');
      }
      break;
    }

    case 'rm2-transfer-guest-hotel': {
      const tid = target.getAttribute('data-id');
      const gid = target.getAttribute('data-gid') || '';
      const hid = target.getAttribute('data-hid') || '';
      const day = target.getAttribute('data-day') || '';
      if (!tid || !gid || !hid) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'transfer_guest_hotel',
          payload: { guest_id: gid, hotel_id: hid, from_day: day },
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const ar = sc?.action_result || {};
        const hName = ar.hotel_name || '当前酒店';
        showToast(
          ar.mode === 'transfer' && day
            ? `已自 ${day.slice(5)} 起转入「${hName}」（此前住宿已保留）`
            : `已归入「${hName}」池`,
          'check',
        );
        render();
      } catch (err) {
        showToast(err?.message || '跨店调入失败', 'alert');
      }
      break;
    }

    case 'rm2-rough-assign': {
      const tid = target.getAttribute('data-id');
      const hid = target.getAttribute('data-hid') || '';
      const board = state.logisticsBoards?.[tid];
      if (!tid || !board) return;
      const tlDays = Array.isArray(board.timeline_days) && board.timeline_days.length ? board.timeline_days : [];
      const closedSet = new Set(Array.isArray(board.closed_days) ? board.closed_days : []);
      const defaultDay = tlDays.find((d) => !closedSet.has(d)) || tlDays[0] || '';
      const selDay = state.roomSelectedDayByTask?.[tid] && tlDays.includes(state.roomSelectedDayByTask[tid])
        ? state.roomSelectedDayByTask[tid]
        : defaultDay;
      if (selDay && closedSet.has(selDay)) {
        showToast(`${selDay.slice(5)} 已封账锁定，不可粗排`, 'alert');
        return;
      }
      const guestIds = Array.from(document.querySelectorAll('.rm2-pool-list [data-rm2-drag-guest]'))
        .map((el) => el.getAttribute('data-rm2-drag-guest'))
        .filter(Boolean);
      if (guestIds.length === 0) {
        showToast('本店当前待分池中暂无可排人员', 'alert');
        return;
      }
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'rough_assign',
          payload: { hotel_id: hid, guest_ids: guestIds, ...(selDay ? { day: selDay } : {}) },
        });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const ar = sc?.action_result || {};
        const placedCnt = Number(ar.placed || 0);
        const contCnt = Number(ar.continued || 0);
        const newCnt = Math.max(0, placedCnt - contCnt);
        const remCnt = Number(ar.remaining || 0);
        const genderBlocked = Number(ar.gender_blocked || 0);
        const lockedSkipped = Number(ar.locked_skipped || 0);
        const placedDesc = contCnt > 0
          ? (newCnt > 0 ? `原房续住 ${contCnt} 人 · 新排 ${newCnt} 人` : `原房续住 ${contCnt} 人`)
          : `粗排 ${placedCnt} 人`;
        if (placedCnt > 0 && remCnt === 0) {
          showToast(`已完成：${placedDesc}`, 'check');
        } else if (placedCnt > 0 && remCnt > 0) {
          const reason = genderBlocked > 0
            ? `其中 ${genderBlocked} 人因当前仅剩异性空床未排入（严禁异性混住）`
            : (lockedSkipped > 0 ? `已跳过 ${lockedSkipped} 间锁定房` : '空床已满');
          showToast(`${placedDesc}，剩余 ${remCnt} 人未排入（${reason}）`, 'check');
        } else if (genderBlocked > 0) {
          showToast(`当前酒店仅剩异性空床，${genderBlocked} 人未排入（严禁异性混住）`, 'alert');
        } else {
          showToast(lockedSkipped > 0 ? `当前酒店已无可用空床（已跳过 ${lockedSkipped} 间锁定房）` : '当前酒店已无可用空床', 'alert');
        }
        render();
      } catch (err) {
        showToast(err?.message || '自动粗排失败', 'alert');
      }
      break;
    }

    case 'rm2-open-hotel-modal': {
      state.roomMoreMenuOpen = false;
      const tid = target.getAttribute('data-id');
      const mode = target.getAttribute('data-mode') || 'add';
      const hid = target.getAttribute('data-hid') || '';
      const board = state.logisticsBoards?.[tid];
      if (!tid || !board) return;
      if (mode === 'add') {
        state.hotelConfigModal = {
          taskId: tid,
          mode: 'add',
          hotelId: '',
          confirmDelete: false,
          name: '',
          active_from: '',
          active_to: '',
          types: [
            { id: '', name: '套房', cap: 1, count: 1, unit_price: 880 },
            { id: '', name: '大床房', cap: 1, count: 10, unit_price: 420 },
            { id: '', name: '标间', cap: 2, count: 10, unit_price: 380 },
          ],
        };
      } else {
        const cfg = getEffectiveHotels(board);
        const h = cfg.find((x) => x.id === hid);
        const hRooms = (board.rooms || []).filter((r) => (r.hotel_id ? r.hotel_id === hid : (r.hotel_name || '主酒店') === h?.name));
        state.hotelConfigModal = {
          taskId: tid,
          mode: 'edit',
          hotelId: hid,
          confirmDelete: false,
          name: h?.name || '主酒店',
          active_from: h?.active_from || '',
          active_to: h?.active_to || '',
          types: (h?.roomTypes || []).map((t) => ({
            id: t.id,
            name: t.name,
            cap: t.cap,
            count: hRooms.filter((r) => (r.room_type_id ? r.room_type_id === t.id : r.room_type === t.name)).length || t.count || 1,
            unit_price: t.unit_price || 0,
          })),
        };
      }
      render();
      break;
    }

    case 'rm2-close-hotel-modal': {
      state.hotelConfigModal = null;
      render();
      break;
    }

    case 'rm2-hm-add-type': {
      if (state.hotelConfigModal) {
        state.hotelConfigModal.types.push({ id: '', name: '三人间', cap: 3, count: 2, unit_price: 500 });
        render();
      }
      break;
    }

    case 'rm2-hm-del-type': {
      const idx = Number(target.getAttribute('data-idx'));
      if (state.hotelConfigModal && state.hotelConfigModal.types.length > 1) {
        state.hotelConfigModal.types.splice(idx, 1);
        render();
      }
      break;
    }

    case 'rm2-hm-arm-del': {
      if (state.hotelConfigModal) {
        state.hotelConfigModal.confirmDelete = true;
        render();
      }
      break;
    }

    case 'rm2-hm-confirm-del': {
      const tid = target.getAttribute('data-id');
      const hm = state.hotelConfigModal;
      const board = state.logisticsBoards?.[tid];
      if (!tid || !hm || !board) return;
      const nextCfg = getEffectiveHotels(board).filter((h) => h.id !== hm.hotelId);
      try {
        const res = await callAppTool('app_save_hotels_config', { task_id: tid, hotels_config: nextCfg, sync_rooms: true });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.hotelConfigModal = null;
        state.roomSelectedByTask[tid] = '';
        showToast('已删除该酒店，原入住人员已退回待分房', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '删除酒店失败', 'alert');
      }
      break;
    }

    case 'rm2-hm-save': {
      const tid = target.getAttribute('data-id');
      const hm = state.hotelConfigModal;
      const board = state.logisticsBoards?.[tid];
      if (!tid || !hm || !board) return;
      const hName = (hm.name || '').trim();
      if (!hName) { showToast('请输入酒店名称', 'alert'); return; }
      const existingCfg = JSON.parse(JSON.stringify(getEffectiveHotels(board)));
      let afVal = String(hm.active_from || '').trim();
      let atVal = String(hm.active_to || '').trim();
      if (afVal && atVal && afVal > atVal) [afVal, atVal] = [atVal, afVal];
      let nextHotelId = hm.hotelId;
      if (hm.mode === 'add') {
        nextHotelId = `h_${Date.now()}`;
        existingCfg.push({
          id: nextHotelId,
          name: hName,
          billing_mode: 'room_nights',
          nights: 1,
          discount: 1.0,
          active_from: afVal,
          active_to: atVal,
          roomTypes: hm.types.map((t, i) => ({
            id: `${nextHotelId}_rt_${i + 1}`,
            name: (t.name || '标间').trim(),
            cap: Math.max(1, Number(t.cap) || 1),
            count: Math.max(1, Number(t.count) || 1),
            unit_price: Math.max(0, Number(t.unit_price) || 0),
            order: i + 1,
          })),
        });
      } else {
        const tgt = existingCfg.find((h) => h.id === hm.hotelId);
        if (tgt) {
          tgt.name = hName;
          tgt.active_from = afVal;
          tgt.active_to = atVal;
          tgt.roomTypes = hm.types.map((t, i) => ({
            id: t.id || `${tgt.id}_rt_${Date.now()}_${i}`,
            name: (t.name || '标间').trim(),
            cap: Math.max(1, Number(t.cap) || 1),
            count: Math.max(1, Number(t.count) || 1),
            unit_price: Math.max(0, Number(t.unit_price) || 0),
            order: i + 1,
          }));
        }
      }
      try {
        const res = await callAppTool('app_save_hotels_config', { task_id: tid, hotels_config: existingCfg, sync_rooms: true });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.roomActiveHotelByTask[tid] = nextHotelId;
        state.hotelConfigModal = null;
        showToast(`已保存「${hName}」酒店配置`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '保存酒店配置失败', 'alert');
      }
      break;
    }

    case 'rm2-open-fee-modal': {
      state.roomMoreMenuOpen = false;
      const tid = target.getAttribute('data-id');
      const hid = target.getAttribute('data-hid');
      const board = state.logisticsBoards?.[tid];
      const h = getEffectiveHotels(board).find((x) => x.id === hid);
      if (!tid || !hid) return;
      state.roomFeeModal = {
        taskId: tid,
        hotelId: hid,
        billing_mode: (!h?.billing_mode || h.billing_mode === 'checked_in') ? 'room_nights' : h.billing_mode,
        discount: h?.discount || 1.0,
      };
      render();
      break;
    }

    case 'rm2-close-fee-modal': {
      state.roomFeeModal = null;
      render();
      break;
    }

    case 'rm2-save-fee-settings': {
      const tid = target.getAttribute('data-id');
      const fm = state.roomFeeModal;
      const board = state.logisticsBoards?.[tid];
      if (!tid || !fm || !board) return;
      const cfg = JSON.parse(JSON.stringify(getEffectiveHotels(board)));
      const h = cfg.find((x) => x.id === fm.hotelId);
      if (h) {
        h.billing_mode = fm.billing_mode || 'room_nights';
        h.discount = Math.max(0.1, Math.min(1, Number(fm.discount || 1)));
      }
      try {
        const res = await callAppTool('app_save_hotels_config', { task_id: tid, hotels_config: cfg, sync_rooms: false });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        state.roomFeeModal = null;
        showToast('已保存房费核算口径', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '保存失败', 'alert');
      }
      break;
    }

    case 'auto-assign-logistics': {
      const tid = target.getAttribute('data-id');
      const kind = target.getAttribute('data-kind') || 'rooms';
      if (!tid) return;
      try {
        const res = await callAppTool('app_auto_assign_logistics', { task_id: tid, kind });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        const ar = sc?.assign_result || {};
        showToast(kind === 'rooms'
          ? `规则已粗排 ${ar.assigned_guests || 0} 人至 ${ar.created_rooms || 0} 间（已保护人工锁定项）`
          : `规则已粗排 ${ar.assigned_guests || 0} 人至 ${ar.created_tables || 0} 桌（已保护人工锁定项）`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '规则粗排失败', 'alert');
      }
      break;
    }

    case 'export-logistics-excel': {
      state.logisticsDataMenuOpen = false;
      const tid = target.getAttribute('data-id');
      const kind = target.getAttribute('data-kind') || 'all';
      if (!tid) return;
      if (state.isStandaloneWeb) {
        const a = document.createElement('a');
        a.href = `/api/download/export?task_id=${encodeURIComponent(tid)}&kind=${encodeURIComponent(kind)}`;
        a.download = '';
        document.body.appendChild(a);
        a.click();
        a.remove();
        state.logisticsExportMenuOpen = false;
        render();
        showToast('正在下载 Excel 表格…', 'check');
        break;
      }
      try {
        const res = await callAppTool('app_export_logistics_excel', { task_id: tid, kind });
        const paths = res?.structuredContent?.exported_paths || [];
        state.logisticsExportMenuOpen = false; render(); showToast(`已导出 ${paths.length} 份保障表格至「保障导出」目录`, 'check');
      } catch (err) {
        showToast(err?.message || '导出表格失败', 'alert');
      }
      break;
    }

    case 'set-logistics-dir': {
      const tid = target.getAttribute('data-id');
      const dir = target.getAttribute('data-dir') || 'arrival';
      if (!tid) return;
      state.logisticsTripsDir[tid] = dir;
      state.logisticsDateFilter[tid] = '';
      state.logisticsPage[tid] = 1;
      render();
      break;
    }

    case 'set-logistics-page': {
      const tid = target.getAttribute('data-id');
      const pg = Math.max(1, Number(target.getAttribute('data-page') || 1));
      if (!tid) return;
      state.logisticsPage[tid] = pg;
      render();
      break;
    }

    case 'dispatch-logistics-note': {
      const tid = target.getAttribute('data-id');
      const tab = target.getAttribute('data-tab') || 'trips';
      if (!tid) return;
      const key = `${tid}:${tab}`;
      const text = (state.logisticsNoteDrafts?.[key] || '').trim();
      const staged = state.drafts.projectStagedFiles?.[tid] || [];
      if (!text && staged.length === 0) {
        showToast('请先输入说明或添加截图/表格', 'alert');
        return;
      }
      try {
        const res = await callAppTool('app_dispatch_logistics_note', {
          task_id: tid,
          focus_tab: tab,
          text,
          staged_files: staged,
        });
        state.logisticsNoteDrafts[key] = '';
        state.drafts.projectStagedFiles[tid] = [];
        const sc = res?.structuredContent;
        if (sc?.rung_online) {
          showToast('已发往专属会话整理入库', 'bell');
        } else if (sc?.dispatch_prompt) {
          await copyText(sc.dispatch_prompt, '专属会话离线，已复制整理指令');
        }
        render();
      } catch (err) {
        showToast(err?.message || '发送失败', 'alert');
      }
      break;
    }

    case 'set-logistics-filter': {
      const tid = target.getAttribute('data-id');
      const flt = target.getAttribute('data-filter') || 'all';
      if (!tid) return;
      state.logisticsFilter = state.logisticsFilter || {};
      state.logisticsFilter[tid] = flt;
      state.logisticsPage[tid] = 1;
      render();
      break;
    }

    case 'toggle-logistics-colors': {
      state.logisticsColorOpen = !state.logisticsColorOpen;
      render();
      break;
    }

    case 'copy-transfer-notice': {
      const text = target.getAttribute('data-text') || '';
      if (text) await copyText(text, '已复制接送通知文案，可直接发微信群');
      break;
    }

    case 'unlock-field': {
      const tid = target.getAttribute('data-task-id');
      const entity = target.getAttribute('data-entity');
      const field = target.getAttribute('data-field');
      if (!tid || !entity || !field) return;
      try {
        await callAppTool('app_unlock_field', { task_id: tid, entity_key: entity, field });
        showToast(`已解锁「${entity} · ${field}」`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '解锁失败', 'alert');
      }
      break;
    }

    case 'detect-stage-columns': {
      const id = target.getAttribute('data-id');
      if (!id) return;
      try {
        const res = await callAppTool('app_detect_stage_columns', { task_id: id });
        const det = res?.structuredContent?.detected_stage_columns;
        if (det?.stage_columns && state.configDrafts[id]) {
          state.configDrafts[id].stage_columns = {
            L1: [...(det.stage_columns.L1 || [])],
            L2: [...(det.stage_columns.L2 || [])],
            L3: [...(det.stage_columns.L3 || [])],
            check: [...(det.stage_columns.check || [])],
            ignore: [...(det.stage_columns.ignore || [])],
          };
        }
        showToast(`已自动识别 ${(det?.headers || []).length} 列并按阶段归属`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '识别主表表头失败', 'alert');
      }
      break;
    }

    case 'save-project-config': {
      const id = target.getAttribute('data-id');
      if (id) await handleSaveProjectConfig(id);
      break;
    }

    case 'ask-delete-task':
      state.confirmDeleteTaskId = target.getAttribute('data-id') || '';
      render();
      break;

    case 'cancel-delete-task':
      state.confirmDeleteTaskId = '';
      render();
      break;

    case 'confirm-delete-task':
    case 'delete-task': {
      const id = target.getAttribute('data-id');
      state.quickMenuTaskId = '';
      state.confirmDeleteTaskId = '';
      try {
        await callAppTool('app_delete_task', { task_id: id });
        if (state.drawerTaskId === id) {
          state.drawerOpen = false;
          state.drawerTaskId = '';
        }
        showToast('已删除', 'trash');
        render();
      } catch (err) {
        showToast(err?.message || '删除失败', 'alert');
      }
      break;
    }

    /* Running Cancel */
    case 'cancel-running': {
      const id = target.getAttribute('data-id');
      try {
        await callAppTool('app_cancel_running', { task_id: id });
        showToast('已中止运行', 'stop');
        render();
      } catch (err) {
        showToast(err?.message || '中止失败', 'alert');
      }
      break;
    }

    /* Local Path Open */
    case 'open-local-path': {
      const p = target.getAttribute('data-path') || '';
      const reveal = target.getAttribute('data-reveal') === '1';
      if (!p) return;
      try {
        await callAppTool('app_open_local_path', { path: p, reveal });
      } catch (err) {
        showToast(err?.message || '无法打开本地路径', 'alert');
      }
      break;
    }

    /* Todo / 载物随笔 Actions */
    case 'set-todo-tab':
      state.todoTab = target.getAttribute('data-tab') || 'active';
      state.todoExpandedId = '';
      state.todoEditDraft = null;
      render();
      break;

    case 'set-suibi-filter':
      state.todoFilter = target.getAttribute('data-filter') || 'all';
      render();
      break;

    case 'set-suibi-new-type':
      state.todoNewType = target.getAttribute('data-type') || 'todo';
      render();
      break;

    case 'toggle-suibi-remind-pop':
      state.todoRemindPopoverOpen = !state.todoRemindPopoverOpen;
      render();
      break;

    case 'pick-remind-preset': {
      const preset = target.getAttribute('data-preset') || '';
      const val = computeRemindPresetIso(preset);
      if (val) {
        state.todoNewRemindAt = val;
        state.todoRemindPopoverOpen = false;
        render();
      }
      break;
    }

    case 'clear-suibi-new-remind':
      state.todoNewRemindAt = '';
      render();
      break;

    case 'create-todo':
      await handleCreateSuibi();
      break;

    case 'suibi-expand': {
      if (ev.target?.closest?.('button, input, textarea, select, a')) return;
      const id = target.getAttribute('data-id') || '';
      const t = getTask(id);
      if (!t || t.status === 'done') return;
      if (state.todoExpandedId && state.todoExpandedId !== id) {
        await flushSuibiAutoSave({ rerender: false });
      }
      suibiDirty = false;
      state.todoExpandedId = id;
      state.todoEditDraft = {
        id: t.id,
        title: t.title || '',
        body: t.body || '',
        item_type: t.item_type || ((Array.isArray(t.links) && t.links.length > 0) ? 'link' : 'todo'),
        remind_at: t.remind_at || '',
        pinned: Boolean(t.pinned),
      };
      render();
      break;
    }

    case 'suibi-collapse-check':
      if (ev.target?.closest?.('button, input, textarea, select, a, label')) return;
      await collapseSuibiEditor({ rerender: true });
      break;

    case 'suibi-collapse':
      await collapseSuibiEditor({ rerender: true });
      break;

    case 'suibi-edit-type': {
      const tp = target.getAttribute('data-type') || 'todo';
      if (state.todoEditDraft) {
        state.todoEditDraft.item_type = tp;
        suibiDirty = true;
        await flushSuibiAutoSave({ rerender: true });
      }
      break;
    }

    case 'suibi-edit-pin': {
      if (state.todoEditDraft) {
        state.todoEditDraft.pinned = !state.todoEditDraft.pinned;
        suibiDirty = true;
        await flushSuibiAutoSave({ rerender: true });
      }
      break;
    }

    case 'suibi-edit-clear-remind': {
      if (state.todoEditDraft) {
        state.todoEditDraft.remind_at = '';
        suibiDirty = true;
        await flushSuibiAutoSave({ rerender: true });
      }
      break;
    }

    case 'suibi-toggle-pin': {
      const id = target.getAttribute('data-id') || '';
      const t = getTask(id);
      if (!t) return;
      try {
        await callAppTool('app_update_task_meta', { task_id: id, pinned: !t.pinned });
        showToast(t.pinned ? '已取消置顶' : '已置顶到顶部', 'pin');
        render();
      } catch (err) {
        showToast(err?.message || '操作失败', 'alert');
      }
      break;
    }

    case 'suibi-copy': {
      const id = target.getAttribute('data-id') || '';
      const t = getTask(id);
      if (!t) return;
      await copyText(buildDiscussionPreview(t), '已复制全文与链接');
      break;
    }

    case 'open-external-url': {
      const url = target.getAttribute('data-url') || '';
      if (!url) return;
      try {
        await callAppTool('app_open_external_url', { url });
        showToast('已在默认浏览器中打开链接', 'external');
      } catch (err) {
        await copyText(url, '未能直接唤起浏览器，已复制链接');
      }
      break;
    }

    case 'snooze-reminder': {
      const id = target.getAttribute('data-id') || '';
      const mins = Number(target.getAttribute('data-mins') || 15);
      try {
        await callAppTool('app_snooze_reminder', { task_id: id, minutes: mins });
        showToast(`已推迟 ${mins} 分钟后再次弹窗提醒`, 'clock');
        render();
      } catch (err) {
        showToast(err?.message || '推迟失败', 'alert');
      }
      break;
    }

    case 'dismiss-reminder': {
      const id = target.getAttribute('data-id') || '';
      try {
        await callAppTool('app_dismiss_reminder', { task_id: id });
        render();
      } catch (err) {
        showToast(err?.message || '操作失败', 'alert');
      }
      break;
    }

    case 'test-reminder-toast': {
      try {
        const res = await callAppTool('app_test_reminder_toast', {});
        const sc = res?.structuredContent || {};
        if (sc.ok) {
          showToast('已发送 Windows 右下角系统通知，请留意屏幕右下角', 'bell');
        } else {
          showToast(sc.error || '发送系统通知失败，请检查 Windows 专注助手/通知权限', 'alert');
        }
      } catch (err) {
        showToast(err?.message || '测试提醒失败', 'alert');
      }
      break;
    }

    case 'toggle-todo-done': {
      const id = target.getAttribute('data-id');
      try {
        await callAppTool('app_toggle_done', { task_id: id });
        render();
      } catch (err) {
        showToast(err?.message || '更新失败', 'alert');
      }
      break;
    }

    case 'edit-todo-due':
      state.todoDueEditingId = target.getAttribute('data-id') || '';
      render();
      break;

    case 'open-handoff': {
      const tid = target.getAttribute('data-id') || '';
      const todo = getTask(tid);
      state.handoffTodoId = tid;
      const itype = String(todo?.item_type || '').toLowerCase();
      state.handoffTargetId = (itype === 'idea' || itype === 'link' || itype === 'note') ? '__chat__' : '__quick__';
      state.modal = 'handoff';
      render();
      break;
    }

    case 'pick-handoff-target':
      state.handoffTargetId = target.value || '__chat__';
      break;

    case 'confirm-handoff': {
      const todo = getTask(state.handoffTodoId);
      if (!todo) return;
      const targetId = state.handoffTargetId;
      const fullText = buildDiscussionPreview(todo);
      state.modal = null;
      if (targetId === '__chat__') {
        render();
        showToast('正在创建新讨论会话（Hydrogen High）…', 'messageCircle');
        try {
          const res = await callAppTool('app_spawn_ai_discussion', {
            task_id: todo.id,
            model: 'gemini-4-hydrogen-high',
          });
          const sr = res?.structuredContent?.spawn_result || {};
          if (sr.ok) {
            showToast(`已新开对话「${sr.title || '载物随笔讨论'}」（${sr.model || 'gemini-4-hydrogen-high'}）`, 'check');
          } else {
            await copyText(sr.fallback_prompt || fullText, `${sr.error || '已复制讨论开场白'}（新建对话后粘贴即可）`);
          }
          render();
        } catch (err) {
          await copyText(fullText, '已复制讨论内容，可在新对话粘贴探讨');
        }
      } else if (targetId === '__quick__') {
        state.drafts.quickText = todo.body || todo.links?.length ? fullText : todo.title;
        state.drafts.quickLinkedTodoId = todo.id;
        state.drafts.quickLinkedTodoTitle = todo.title;
        state.activeView = 'quick';
        showToast('已填入快捷处理输入框，补好要求或文件后派发即可', 'arrowRight');
        render();
      } else {
        const cur = state.drafts.projectNoteDrafts[targetId] || '';
        const appendTxt = todo.body || todo.links?.length ? fullText : todo.title;
        state.drafts.projectNoteDrafts[targetId] = cur ? `${cur}\n${appendTxt}` : appendTxt;
        state.activeView = 'project';
        state.activeProjectId = targetId;
        showToast('已填入长期项目说明框', 'arrowRight');
        render();
      }
      break;
    }

    /* Settings & Optimizer */
    case 'toggle-opt-sys-prompt':
      state.settingsForm.show_sys_prompt = !state.settingsForm.show_sys_prompt;
      render();
      break;

    case 'reset-opt-sys-prompt':
      state.settingsForm.system_prompt = state.promptOptimizer.default_system_prompt || '';
      showToast('已恢复默认意图优化规则（点保存后生效）', 'rotateCcw');
      render();
      break;

    case 'test-optimizer-conn': {
      const sf = state.settingsForm;
      sf.testing = true;
      sf.testResult = null;
      render();
      try {
        const res = await callAppTool('app_test_optimizer_connection', {
          base_url: sf.base_url.trim(),
          api_key: sf.api_key.trim(),
          model: sf.model.trim(),
        });
        sf.testResult = res?.structuredContent || { ok: false, error: '未收到响应' };
      } catch (err) {
        sf.testResult = { ok: false, error: err?.message || '连接异常' };
      } finally {
        sf.testing = false;
        render();
      }
      break;
    }

    case 'save-optimizer-settings': {
      const sf = state.settingsForm;
      const defaultSys = (state.promptOptimizer.default_system_prompt || '').trim();
      const draftSys = (sf.system_prompt || '').trim();
      const sysToSave = (!draftSys || draftSys === defaultSys) ? '' : draftSys;
      try {
        await callAppTool('app_save_optimizer_settings', {
          base_url: sf.base_url.trim(),
          api_key: sf.api_key.trim(),
          model: sf.model.trim() || 'gpt-4o-mini',
          clear_api_key: Boolean(sf.clear_api_key),
          system_prompt: sysToSave,
        });
        sf.api_key = '';
        sf.clear_api_key = false;
        sf.system_prompt = state.promptOptimizer.system_prompt || state.promptOptimizer.default_system_prompt || '';
        showToast('提示词优化配置已保存', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '保存失败', 'alert');
      }
      break;
    }

    /* Templates */
    case 'edit-template': {
      const tpl = (state.templates || []).find((x) => x.id === target.getAttribute('data-id'));
      if (tpl) {
        state.tplForm = { id: tpl.id, name: tpl.name, content: tpl.content };
        render();
      }
      break;
    }

    case 'toggle-tpl-form':
      state.tplFormOpen = !state.tplFormOpen;
      if (!state.tplFormOpen) state.tplForm = { id: '', name: '', content: '' };
      render();
      break;

    case 'reset-template-form':
      state.tplFormOpen = false;
      state.tplForm = { id: '', name: '', content: '' };
      render();
      break;

    case 'save-template': {
      const tf = state.tplForm;
      try {
        await callAppTool('app_save_template', {
          name: tf.name.trim(),
          content: tf.content.trim(),
          template_id: tf.id || '',
        });
        state.tplFormOpen = false;
        state.tplForm = { id: '', name: '', content: '' };
        showToast('模板已保存', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '保存失败', 'alert');
      }
      break;
    }

    case 'delete-template': {
      try {
        await callAppTool('app_delete_template', { template_id: target.getAttribute('data-id') });
        showToast('模板已删除', 'trash');
        render();
      } catch (err) {
        showToast(err?.message || '删除失败', 'alert');
      }
      break;
    }

    /* Playbooks & Archive */
    case 'copy-distill':
      await copyText(state.distillInstruction, '已复制蒸馏沉淀指令，粘贴到对应成熟会话运行即可');
      break;

    case 'edit-playbook': {
      const pb = (state.playbooks || []).find((p) => p.id === target.getAttribute('data-id'));
      if (pb) {
        state.editingPlaybookId = pb.id;
        state.pbForm = {
          name: pb.name || '',
          template_path: pb.template_path || '',
          keywords: (pb.keywords || []).join(', '),
          guardrail: pb.guardrail || '',
          steps: (pb.steps || []).join('\n'),
        };
        render();
      }
      break;
    }

    case 'toggle-pb-form':
      state.pbFormOpen = !state.pbFormOpen;
      if (!state.pbFormOpen) { state.editingPlaybookId = ''; state.pbForm = { name: '', template_path: '', keywords: '', guardrail: '', steps: '' }; }
      render();
      break;

    case 'reset-playbook-form':
      state.pbFormOpen = false;
      state.editingPlaybookId = '';
      state.pbForm = { name: '', template_path: '', keywords: '', guardrail: '', steps: '' };
      render();
      break;

    case 'save-playbook': {
      const pf = state.pbForm;
      try {
        await callAppTool('app_save_playbook', {
          playbook_id: state.editingPlaybookId || null,
          name: pf.name.trim(),
          template_path: pf.template_path.trim(),
          keywords: pf.keywords.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
          guardrail: pf.guardrail.trim(),
          steps: pf.steps.split('\n').map((s) => s.trim()).filter(Boolean),
        });
        state.pbFormOpen = false;
        state.editingPlaybookId = '';
        state.pbForm = { name: '', template_path: '', keywords: '', guardrail: '', steps: '' };
        showToast('经验规范已保存', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '保存失败', 'alert');
      }
      break;
    }

    case 'ask-delete-playbook':
      state.confirmDeletePbId = target.getAttribute('data-id') || '';
      render();
      break;

    case 'confirm-delete-playbook': {
      try {
        await callAppTool('app_delete_playbook', { playbook_id: target.getAttribute('data-id') });
        state.confirmDeletePbId = '';
        showToast('经验已删除', 'trash');
        render();
      } catch (err) {
        showToast(err?.message || '删除失败', 'alert');
      }
      break;
    }

    case 'set-archive-tab':
      state.archiveTab = target.getAttribute('data-tab') || 'quick';
      render();
      break;

    case 'restore-archived': {
      const id = target.getAttribute('data-id');
      try {
        await callAppTool('app_set_task_status', { task_id: id, status: 'todo' });
        showToast('已恢复为进行中', 'rotateCcw');
        render();
      } catch (err) {
        showToast(err?.message || '恢复失败', 'alert');
      }
      break;
    }

    case 'archive-project': {
      const id = target.getAttribute('data-id');
      if (!id) break;
      try {
        await callAppTool('app_set_task_status', { task_id: id, status: 'done' });
        if (state.drawerOpen && state.drawerTaskId === id) {
          state.drawerOpen = false;
          state.drawerTaskId = '';
        }
        if (state.activeView === 'project' && state.activeProjectId === id) {
          const rest = getProjects();
          if (rest.length > 0) {
            state.activeProjectId = rest[0].id;
          } else {
            state.activeProjectId = '';
            state.activeView = 'quick';
          }
        }
        showToast('已归档（可在左下角归档库恢复）', 'archive');
        render();
      } catch (err) {
        showToast(err?.message || '归档失败', 'alert');
      }
      break;
    }
  }
});

/* IME Composition Guard */
document.addEventListener('compositionstart', () => {
  imeGuard.composing = true;
});

document.addEventListener('compositionend', () => {
  imeGuard.composing = false;
  if (imeGuard.pendingRender) {
    imeGuard.pendingRender = false;
    if (!document.activeElement?.closest?.('.sb-card-editing, .suibi-composer')) {
      render();
    }
  }
  if (suibiDirty && state.todoEditDraft) {
    scheduleSuibiAutoSave();
  }
});

/* Non-disruptive Input Handlers (NEVER destroy focused inputs during typing) */
document.addEventListener('input', (ev) => {
  const el = ev.target;
  const field = el.getAttribute?.('data-field');

  if (field === 'quick-composer-text') {
    state.drafts.quickText = el.value;
    const btn = document.getElementById('quickSubmitBtn');
    if (btn) {
      const canSend = Boolean(el.value.trim()) || state.drafts.quickStagedFiles.length > 0;
      btn.classList.toggle('is-dim', !canSend);
    }
    return;
  }

  if (field === 'quick-tweak') {
    const id = el.getAttribute('data-id') || '';
    state.drafts.tweakDrafts[id] = el.value;
    const btn = document.querySelector(`[data-tweak-btn="${CSS.escape(id)}"]`);
    if (btn) btn.classList.toggle('active', Boolean(el.value.trim()));
    return;
  }

  if (field === 'project-append-text') {
    const id = el.getAttribute('data-id') || '';
    state.drafts.projectNoteDrafts[id] = el.value;
    const saveBtn = document.getElementById(`projSaveNoteBtn-${id}`);
    if (saveBtn) {
      const hasAny = Boolean(el.value.trim()) || (state.drafts.projectStagedFiles[id] || []).length > 0;
      saveBtn.classList.toggle('is-hidden', !hasAny);
    }
    return;
  }

  if (field === 'todo-new-text') {
    state.todoNewText = el.value;
    if (!state.todoNewType || state.todoNewType === 'todo' || state.todoNewType === 'link') {
      if (/https?:\/\/\S+/i.test(el.value)) {
        state.todoNewType = 'link';
      }
    }
    return;
  }

  if (field === 'suibi-edit-title' && state.todoEditDraft) {
    state.todoEditDraft.title = el.value;
    scheduleSuibiAutoSave();
    return;
  }

  if (field === 'suibi-edit-body' && state.todoEditDraft) {
    state.todoEditDraft.body = el.value;
    scheduleSuibiAutoSave();
    return;
  }

  if (field === 'todo-search') {
    state.todoSearch = el.value;
    if (!imeGuard.composing) updateTodoListDom();
    return;
  }

  if (field === 'node-dept') {
    state.deptDrafts[el.getAttribute('data-node-id') || ''] = el.value;
    return;
  }

  const cfgTask = el.getAttribute?.('data-cfg-task');
  const cfgTblIdx = el.getAttribute?.('data-cfg-table-idx');
  const cfgTblField = el.getAttribute?.('data-cfg-table-field');
  if (cfgTask && cfgTblIdx !== null && cfgTblIdx !== '' && cfgTblField) {
    const cfg = ensureProjectConfigDraft(getTask(cfgTask));
    const idxNum = Number(cfgTblIdx);
    if (cfg && cfg.linked_tables?.[idxNum]) {
      cfg.linked_tables[idxNum][cfgTblField] = el.value;
    }
    return;
  }

  const cfgField = el.getAttribute?.('data-cfg-field');
  if (cfgTask && cfgField && el.type !== 'checkbox' && el.tagName !== 'SELECT') {
    const cfg = ensureProjectConfigDraft(getTask(cfgTask));
    if (cfg) {
      cfg[cfgField] = el.value;
      if (cfgField === 'rename_template' || cfgField === 'title') {
        const previewEl = document.querySelector('.rename-preview-line code');
        if (previewEl) previewEl.textContent = renderRenamePreviewLocal(cfg.rename_template, cfg.title);
      }
    }
    return;
  }

  const npField = el.getAttribute?.('data-np-field');
  if (npField && el.type !== 'checkbox' && el.tagName !== 'SELECT') {
    state.newProjectForm[npField] = el.value;
    if (npField === 'rename_template' || npField === 'title') {
      const previewEl = document.querySelector('.modal-card .rename-preview-line code');
      if (previewEl) {
        previewEl.textContent = renderRenamePreviewLocal(state.newProjectForm.rename_template, state.newProjectForm.title);
      }
    }
    return;
  }

  const setField = el.getAttribute?.('data-set-field');
  if (setField && el.type !== 'checkbox') {
    state.settingsForm[setField] = el.value;
    return;
  }

  const tplField = el.getAttribute?.('data-tpl-field');
  if (tplField) {
    state.tplForm[tplField] = el.value;
    return;
  }

  const pbField = el.getAttribute?.('data-pb-field');
  if (pbField) {
    state.pbForm[pbField] = el.value;
  }
});

document.addEventListener('change', async (ev) => {
  const el = ev.target;
  if (el.id === 'hiddenFilePicker' && el.files?.length) {
    const targetId = state.filePickerTargetTaskId;
    state.filePickerTargetTaskId = null;
    if (targetId) {
      await stageFilesToProject(targetId, el.files);
    } else {
      await stageFilesToQuick(el.files);
    }
    el.value = '';
    return;
  }

  const field = el.getAttribute?.('data-field');
  if (field === 'todo-new-due') {
    state.todoNewDue = el.value;
    return;
  }
  if (field === 'todo-new-remind') {
    state.todoNewRemindAt = el.value;
    return;
  }
  if (field === 'suibi-edit-remind' && state.todoEditDraft) {
    state.todoEditDraft.remind_at = el.value;
    suibiDirty = true;
    await flushSuibiAutoSave({ rerender: false });
    return;
  }
  if (field === 'todo-inline-due') {
    const id = el.getAttribute('data-id') || '';
    state.todoDueEditingId = '';
    try {
      await callAppTool('app_update_task_meta', { task_id: id, due_at: el.value });
      render();
    } catch (err) {
      showToast(err?.message || '修改日期失败', 'alert');
    }
    return;
  }

  const cfgTask = el.getAttribute?.('data-cfg-task');
  const cfgTblIdx = el.getAttribute?.('data-cfg-table-idx');
  const cfgTblField = el.getAttribute?.('data-cfg-table-field');
  if (cfgTask && cfgTblIdx !== null && cfgTblIdx !== '' && cfgTblField) {
    const cfg = ensureProjectConfigDraft(getTask(cfgTask));
    const idxNum = Number(cfgTblIdx);
    if (cfg && cfg.linked_tables?.[idxNum]) {
      cfg.linked_tables[idxNum][cfgTblField] = el.value;
    }
    return;
  }

  const cfgField = el.getAttribute?.('data-cfg-field');
  if (cfgTask && cfgField && (el.type === 'checkbox' || el.tagName === 'SELECT' || el.type === 'date')) {
    const cfg = ensureProjectConfigDraft(getTask(cfgTask));
    if (cfg) {
      cfg[cfgField] = el.type === 'checkbox' ? el.checked : el.value;
      render();
    }
    return;
  }

  const npField = el.getAttribute?.('data-np-field');
  if (npField && (el.type === 'checkbox' || el.tagName === 'SELECT' || el.type === 'date')) {
    state.newProjectForm[npField] = el.type === 'checkbox' ? el.checked : el.value;
    render();
    return;
  }

  const setField = el.getAttribute?.('data-set-field');
  if (setField && el.type === 'checkbox') {
    state.settingsForm[setField] = el.checked;
  }
});

/* Keyboard Shortcuts (Strict IME Filtering) */
document.addEventListener('keydown', async (ev) => {
  if (ev.isComposing || imeGuard.composing || ev.keyCode === 229) return;
  const el = ev.target;
  const field = el?.getAttribute?.('data-field');

  if (ev.key === 'Escape') {
    hideTip();
    if (state.themeMenuOpen) {
      state.themeMenuOpen = false;
      render();
    } else if (state.quickMenuTaskId) {
      state.quickMenuTaskId = '';
      render();
    } else if (state.modal) {
      state.modal = null;
      render();
    } else if (state.drawerOpen) {
      state.drawerOpen = false;
      render();
    } else if (state.todoExpandedId) {
      await collapseSuibiEditor({ rerender: true });
    } else if (state.todoDueEditingId) {
      state.todoDueEditingId = '';
      render();
    }
    return;
  }

  if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
    if (field === 'quick-composer-text') {
      ev.preventDefault();
      await handleSubmitQuickComposer();
      return;
    }
    if (field === 'project-append-text') {
      ev.preventDefault();
      await handleDispatchProject(el.getAttribute('data-id') || '');
      return;
    }
    if (field === 'todo-new-text') {
      ev.preventDefault();
      await handleCreateSuibi();
      return;
    }
  }

  if (ev.key === 'Enter' && !ev.shiftKey) {
    if (field === 'quick-tweak') {
      ev.preventDefault();
      await handleQuickTweak(el.getAttribute('data-id') || '');
      return;
    }
    if (field === 'todo-new-text' && !state.todoNewText.includes('\n')) {
      ev.preventDefault();
      await handleCreateSuibi();
      return;
    }
    if (field === 'node-dept') {
      ev.preventDefault();
      const tid = el.getAttribute('data-task-id') || '';
      const nid = el.getAttribute('data-node-id') || '';
      const dept = (state.deptDrafts[nid] || '').trim();
      if (dept) {
        try {
          await callAppTool('app_rename_node_dept', { task_id: tid, node_id: nid, dept });
          state.editingDeptNodeId = '';
          delete state.deptDrafts[nid];
          render();
        } catch (err) {
          showToast(err?.message || '改名失败', 'alert');
        }
      }
      return;
    }
  }

  // Up/Down or J/K inside Quick Drawer when not typing in an input
  const isTyping = ['INPUT', 'TEXTAREA', 'SELECT'].includes(el?.tagName || '');
  if (!isTyping && state.drawerOpen && !state.modal) {
    const dt = getTask(state.drawerTaskId);
    if (dt && getTaskMode(dt) === 'quick') {
      let dir = 0;
      if (ev.key === 'ArrowUp' || ev.key === 'k') dir = -1;
      if (ev.key === 'ArrowDown' || ev.key === 'j') dir = 1;
      if (dir !== 0) {
        const qList = getQuickTasks();
        const curIdx = qList.findIndex((x) => x.id === dt.id);
        const nextIdx = curIdx + dir;
        if (nextIdx >= 0 && nextIdx < qList.length) {
          ev.preventDefault();
          state.drawerTaskId = qList[nextIdx].id;
          render();
        }
      }
    }
  }
});

/* Global Window Drag & Drop Overlay */
let dragDepth = 0;

function showGlobalDropOverlay(show) {
  document.getElementById('globalDropOverlay')?.classList.toggle('show', show);
}

window.addEventListener('dragenter', (ev) => {
  if (!ev.dataTransfer?.types?.includes('Files')) return;
  ev.preventDefault();
  dragDepth += 1;
  showGlobalDropOverlay(true);
});

window.addEventListener('dragover', (ev) => {
  if (!ev.dataTransfer?.types?.includes('Files')) return;
  ev.preventDefault();
});

window.addEventListener('dragleave', (ev) => {
  if (!ev.dataTransfer?.types?.includes('Files')) return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (dragDepth === 0 || !ev.relatedTarget) {
    dragDepth = 0;
    showGlobalDropOverlay(false);
  }
});

window.addEventListener('drop', async (ev) => {
  if (!ev.dataTransfer?.files?.length) return;
  ev.preventDefault();
  dragDepth = 0;
  showGlobalDropOverlay(false);

  if (state.activeView === 'project' && state.activeProjectId) {
    await stageFilesToProject(state.activeProjectId, ev.dataTransfer.files);
  } else {
    if (state.activeView === 'todo') state.activeView = 'quick';
    await stageFilesToQuick(ev.dataTransfer.files);
  }
});

/* v1.1.33: Global Ctrl+V clipboard image/file paste into AI composer */
window.addEventListener('paste', async (ev) => {
  const cd = ev.clipboardData;
  if (!cd) return;
  const rawFiles = [];
  if (cd.items && cd.items.length) {
    for (const item of Array.from(cd.items)) {
      if (item.kind === 'file') {
        const f = item.getAsFile();
        if (f) rawFiles.push(f);
      }
    }
  } else if (cd.files && cd.files.length) {
    rawFiles.push(...Array.from(cd.files));
  }
  if (!rawFiles.length) return;
  ev.preventDefault();
  const stamp = new Date().toISOString().replace(/[-:T.Z]/g, '').slice(0, 14);
  const namedFiles = rawFiles.map((f, idx) => {
    const ext = (f.type && f.type.includes('/')) ? f.type.split('/')[1].replace('jpeg', 'jpg') : 'png';
    const isGeneric = !f.name || /^image\.(png|jpe?g|webp|gif)$/i.test(f.name);
    if (!isGeneric) return f;
    try {
      return new File([f], `paste_${stamp}_${idx + 1}.${ext}`, { type: f.type || 'image/png' });
    } catch {
      return f;
    }
  });
  const zone = ev.target?.closest?.('[data-drop-zone="project"][data-task-id]');
  const zoneTid = zone?.getAttribute('data-task-id') || '';
  if (zoneTid) {
    await stageFilesToProject(zoneTid, namedFiles);
  } else if (state.activeView === 'project' && state.activeProjectId) {
    await stageFilesToProject(state.activeProjectId, namedFiles);
  } else {
    if (state.activeView === 'todo') state.activeView = 'quick';
    await stageFilesToQuick(namedFiles);
  }
});

window.addEventListener('focus', () => {
  refreshState(true);
});

/* 1s live stopwatch & adaptive polling */
setInterval(() => {
  document.querySelectorAll('[data-run-timer]').forEach((el) => {
    const started = el.getAttribute('data-run-timer');
    if (started) el.textContent = formatElapsed(started);
  });
}, 1000);

let pollTick = 0;
setInterval(() => {
  if (typeof document !== 'undefined' && document.hidden) return;
  if (state.isStandaloneWeb && state.auth?.loaded && !state.auth.authenticated) return;
  pollTick += 1;
  const hasRunning = state.tasks.some((t) => t.status === 'running');
  if (hasRunning || pollTick % 2 === 0) {
    refreshState(true);
  }
}, 2500);

/* MCP App Handshake */
function applyContextStyles(ctx) {
  if (!ctx) return;
  if (ctx.theme && !state.manualTheme) {
    state.theme = ctx.theme;
    applyDocumentTheme(ctx.theme);
  }
  if (ctx.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
}

app.ontoolresult = (result) => {
  if (result?.structuredContent) {
    applySnapshot(result.structuredContent);
    if (!imeGuard.composing) {
      render();
    } else {
      imeGuard.pendingRender = true;
    }
  }
};

app.onhostcontextchanged = (ctx) => {
  applyContextStyles(ctx);
  if (!imeGuard.composing) render();
};

async function bootstrap() {
  applyDocumentTheme(state.theme);
  render();
  if (state.isStandaloneWeb) {
    try {
      const meResp = await fetch('/api/auth/me');
      const me = await meResp.json();
      state.auth = {
        loaded: true,
        authenticated: Boolean(me.authenticated),
        isLocal: Boolean(me.is_local),
        isAdmin: Boolean(me.is_admin),
        lanEnabled: Boolean(me.lan_enabled),
        lanUrls: Array.isArray(me.lan_urls) ? me.lan_urls : [],
        port: Number(me.port || 28765),
        account: me.account || null,
      };
      if (!state.auth.authenticated) {
        document.title = 'zywoo工作节点 · 协作者登录';
        render();
        return;
      }
      document.title = state.auth.isAdmin
        ? 'zywoo工作节点 · 本地全屏工作台'
        : `zywoo工作节点 · ${state.auth.account?.display_name || '协作者'}`;
      state.canMessage = false;
      await refreshState(true);
      const qs = new URLSearchParams(window.location.search || '');
      let pid = qs.get('project') || '';
      let tab = qs.get('tab') || '';
      const projs = getProjects();
      if (!state.auth.isAdmin) {
        if (!pid || !getTask(pid)) {
          pid = projs[0]?.id || '';
        }
        const availTabs = ['overview', 'trips', 'transfers', 'rooms', 'meals'].filter((k) => getSubTabPerm(k) !== 'none');
        if (!tab || !availTabs.includes(tab)) {
          tab = availTabs[0] || 'overview';
        }
      }
      if (pid && getTask(pid)) {
        state.activeView = 'project';
        state.activeProjectId = pid;
        state.sidebarProjectExpanded = state.sidebarProjectExpanded || {};
        state.sidebarProjectExpanded[pid] = true;
        if (tab) {
          state.projectSubTab = state.projectSubTab || {};
          state.projectSubTab[pid] = tab;
          if (tab !== 'overview') {
            try {
              const bRes = await callAppTool('app_get_logistics_board', { task_id: pid, view: tab });
              if (bRes?.structuredContent?.logistics_board) {
                state.logisticsBoards[pid] = bRes.structuredContent.logistics_board;
              }
            } catch {
              // ignore initial board load error
            }
          }
        }
        render();
      }
    } catch (err) {
      showToast(err?.message || '本地工作台连接异常，请确认服务已启动', 'alert');
    }
    return;
  }
  try {
    await app.connect();
    const ctx = app.getHostContext();
    applyContextStyles(ctx);
    const caps = app.getHostCapabilities();
    state.canMessage = Boolean(caps?.message);
    await refreshState(true);
  } catch (err) {
    showToast(err?.message || '宿主连接异常', 'alert');
  }
}

window.addEventListener('pointerup', () => {
  document.querySelectorAll('textarea[data-resize-key]').forEach((ta) => {
    const k = ta.getAttribute('data-resize-key');
    if (k && ta.style.height) {
      saveTextareaHeight(k, ta.offsetHeight);
    }
  });
});

bootstrap();
function isComposerContentEmpty(key) {
  if (key === 'quick') {
    return !state.drafts.quickText.trim() && state.drafts.quickStagedFiles.length === 0 && !state.drafts.quickLinkedTodoId && !state.drafts.quickOriginalPrompt;
  }
  if (key === 'suibi') {
    return !state.todoNewText.trim() && !state.todoNewRemindAt && !state.todoRemindPopoverOpen;
  }
  if (key && key.startsWith('proj_')) {
    const pid = key.slice(5);
    return !(state.drafts.projectNoteDrafts[pid] || '').trim() && (state.drafts.projectStagedFiles[pid] || []).length === 0 && !state.drafts.projectOriginalPrompts?.[pid];
  }
  return true;
}

document.addEventListener('focusin', (ev) => {
  const ta = ev.target?.closest?.('.uc-textarea');
  if (!ta) return;
  const comp = ta.closest('.unified-composer');
  const key = comp?.getAttribute('data-composer-key');
  if (comp && key) {
    state.composerExpanded[key] = true;
    comp.classList.add('is-expanded');
  }
});

document.addEventListener('mousedown', (ev) => {
  if (state.filePickerActive) return;
  document.querySelectorAll('.unified-composer.is-expanded').forEach((comp) => {
    if (comp.contains(ev.target)) return;
    const key = comp.getAttribute('data-composer-key');
    if (key && isComposerContentEmpty(key)) {
      state.composerExpanded[key] = false;
      comp.classList.remove('is-expanded');
      const ta = comp.querySelector('.uc-textarea');
      if (ta) ta.style.height = '';
    }
  });
});

window.addEventListener('focus', () => {
  if (state.filePickerActive) {
    setTimeout(() => { state.filePickerActive = false; }, 250);
  }
});

  document.addEventListener('input', (ev) => {
    const el = ev.target;
    if (el && el.matches && el.matches('.cf-note-input[data-cf-note-id]')) {
      const cfId = el.getAttribute('data-cf-note-id');
      if (cfId) {
        state.conflictNotes = state.conflictNotes || {};
        state.conflictNotes[cfId] = el.value;
      }
    }
  });

  document.addEventListener('change', (ev) => {
    const el = ev.target;
    if (el && el.matches && el.matches('.stage-col-select[data-stage-col-task]')) {
      const tid = el.getAttribute('data-stage-col-task');
      const colName = el.getAttribute('data-stage-col-name');
      const targetBucket = el.value;
      const cfg = state.configDrafts?.[tid];
      if (!cfg || !colName || !targetBucket) return;
      const sc = cfg.stage_columns || { L1: [], L2: [], L3: [], check: [], ignore: [] };
      for (const k of ['L1', 'L2', 'L3', 'check', 'ignore']) {
        sc[k] = (sc[k] || []).filter((c) => c !== colName);
      }
      sc[targetBucket] = [...(sc[targetBucket] || []), colName];
      cfg.stage_columns = sc;
      cfg.dirty = true;
    }
  });

  document.addEventListener('click', (ev) => {
    if (state.stageMenuOpenId && !ev.target?.closest?.('.proj-stage-wrap')) {
      state.stageMenuOpenId = '';
      render();
    }
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && state.stageMenuOpenId) {
      state.stageMenuOpenId = '';
      render();
    }
  });

  document.addEventListener('change', async (ev) => {
    const el = ev.target;
    if (el && el.matches && el.matches('input[data-lg-color]')) {
      const tid = el.getAttribute('data-id');
      const key = el.getAttribute('data-lg-color');
      const val = el.value;
      if (!tid || !key || !val) return;
      try {
        const res = await callAppTool('app_set_logistics_colors', { task_id: tid, colors: { [key]: val } });
        if (state.logisticsBoards[tid] && res?.structuredContent?.colors) {
          state.logisticsBoards[tid].colors = res.structuredContent.colors;
          render();
        }
      } catch (err) {
        showToast(err?.message || '保存配色失败', 'alert');
      }
    }
  });
  document.addEventListener('input', (ev) => {
    const el = ev.target;
    if (el && el.matches && el.matches('.lg-search-input[data-lg-search-id]')) {
      if (imeGuard.composing) return;
      const tid = el.getAttribute('data-lg-search-id');
      if (tid) {
        state.logisticsSearch = state.logisticsSearch || {};
        state.logisticsSearch[tid] = el.value;
        render();
        const refocused = document.querySelector(`.lg-search-input[data-lg-search-id="${tid}"]`);
        if (refocused) {
          refocused.focus();
          const len = refocused.value.length;
          refocused.setSelectionRange(len, len);
        }
      }
    }
  });

  document.addEventListener('change', (ev) => {
    const el = ev.target;
    if (!el || !el.matches) return;
    if (el.matches('select[data-lg-dept-id]')) {
      const tid = el.getAttribute('data-lg-dept-id');
      state.logisticsDeptFilter[tid] = el.value;
      state.logisticsPage[tid] = 1;
      render();
    } else if (el.matches('select[data-lg-date-id]')) {
      const tid = el.getAttribute('data-lg-date-id');
      state.logisticsDateFilter[tid] = el.value;
      state.logisticsPage[tid] = 1;
      render();
    } else if (el.matches('select[data-lg-pagesize-id]')) {
      const tid = el.getAttribute('data-lg-pagesize-id');
      state.logisticsPageSize[tid] = Number(el.value);
      state.logisticsPage[tid] = 1;
      render();
    }
  });
  document.addEventListener('input', (ev) => {
    const el = ev.target;
    if (el && el.matches && el.matches('[data-tf-field]')) {
      const field = el.getAttribute('data-tf-field');
      const bid = el.getAttribute('data-block');
      if (field && bid) {
        const tid = state.activeProjectId;
        const board = state.logisticsBoards?.[tid];
        const existing = state.transferDraftByBlock[bid] || board?.transfer_plans?.[bid] || { mode: 'bus', bus_ids: [] };
        state.transferDraftByBlock[bid] = {
          mode: existing.mode || 'bus',
          bus_ids: Array.isArray(existing.bus_ids) ? existing.bus_ids.slice() : [],
          custom_vehicle: existing.custom_vehicle || '',
          depart_time: existing.depart_time || '',
          leader: existing.leader || '',
          note: existing.note || '',
          [field]: el.value,
        };
      }
      return;
    }
    if (el && el.matches && el.matches('[data-fr-field]')) {
      const field = el.getAttribute('data-fr-field');
      if (field && state.fieldReportModal) {
        state.fieldReportModal = { ...state.fieldReportModal, [field]: el.value };
      }
      return;
    }
    if (el && el.matches && el.matches('[data-te-field]')) {
      const field = el.getAttribute('data-te-field');
      if (field && state.tripEditModal) {
        state.tripEditModal = { ...state.tripEditModal, [field]: el.value };
      }
      return;
    }
        if (el && el.matches && el.matches('[data-tf-fleet-field]')) {
      const field = el.getAttribute('data-tf-fleet-field');
      if (field) {
        state.transferFleetDraft = { ...(state.transferFleetDraft || {}), [field]: el.value };
      }
      return;
    }
    if (el && el.matches && el.matches('.lg-composer-input[data-lg-note-key]')) {
      const k = el.getAttribute('data-lg-note-key');
      if (k) state.logisticsNoteDrafts[k] = el.value;
    }
  });
  document.addEventListener('keydown', (ev) => {
    const el = ev.target;
    if (ev.key === 'Enter' && el && el.matches && el.matches('input[data-tf-guest-note]')) {
      ev.preventDefault();
      el.blur();
    }
  });

// v1.1.3 Logistics & Rooms v2 interactive delegated listeners
(() => {
  let rm2DragGuest = null;
  let rm2DragEl = null;
  let lastHoverCard = null;
  let lastSwapSlot = null;
  let lastPoolOver = null;
  let rm2DragHotel = null;
  let rm2DragHotelEl = null;
  let lastHotelOver = null;
  let lastHotelSide = '';

  function clearRm2HotelDragVisuals() {
    if (rm2DragHotelEl) { rm2DragHotelEl.classList.remove('is-dragging'); rm2DragHotelEl = null; }
    if (lastHotelOver) { lastHotelOver.classList.remove('is-drop-before', 'is-drop-after'); lastHotelOver = null; }
    lastHotelSide = '';
  }

  function clearRm2DragVisuals() {
    if (rm2DragEl) { rm2DragEl.classList.remove('is-dragging'); rm2DragEl = null; }
    if (lastHoverCard) { lastHoverCard.classList.remove('is-snap-hover'); lastHoverCard = null; }
    if (lastSwapSlot) { lastSwapSlot.classList.remove('is-swap-target'); lastSwapSlot = null; }
    if (lastPoolOver) { lastPoolOver.classList.remove('is-drop-over'); lastPoolOver = null; }
    document.querySelectorAll('.rm2-card.is-drag-ready').forEach((c) => c.classList.remove('is-drag-ready'));
    clearRm2HotelDragVisuals();
  }

  function clearRm2Selection(tid) {
    const cur = state.roomSelectedIdsByTask[tid];
    if ((Array.isArray(cur) && cur.length > 0) || state.roomSelectedByTask[tid]) {
      state.roomSelectedIdsByTask[tid] = [];
      state.roomSelectedByTask[tid] = '';
      state.roomLastClickedByTask[tid] = '';
      render();
      return true;
    }
    return false;
  }

  // Prevent browser native Shift/Ctrl range text-selection from bleeding across the sidebar!
  document.addEventListener('mousedown', (e) => {
    const t = e.target;
    if (!t || !t.closest) return;
    if ((e.shiftKey || e.ctrlKey || e.metaKey) && t.closest('[data-rm2-canvas]') && !t.closest('input,textarea,select')) {
      e.preventDefault();
    }
  });

  // Esc clears room selection cleanly when no modal is open
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (state.hotelConfigModal || state.roomPickerModal || state.roomFeeModal || state.modal) return;
    const tid = state.activeProjectId;
    if (tid && state.activeView === 'project' && state.projectSubTab?.[tid] === 'rooms') {
      clearRm2Selection(tid);
    }
  });

  // Double-click empty bed -> open quick picker; double-click pool guest when 1 room selected -> quick place
  document.addEventListener('dblclick', async (e) => {
    const t = e.target;
    if (!t || !t.closest) return;
    const emptySlot = t.closest('[data-rm2-empty-slot]');
    if (emptySlot) {
      const tid = emptySlot.getAttribute('data-task-id');
      const rid = emptySlot.getAttribute('data-rm2-empty-slot');
      if (tid && rid) {
        const b = state.logisticsBoards?.[tid];
        const tl = Array.isArray(b?.timeline_days) ? b.timeline_days : [];
        const cSet = new Set(Array.isArray(b?.closed_days) ? b.closed_days : []);
        const dSel = state.roomSelectedDayByTask?.[tid] || tl.find((d) => !cSet.has(d)) || tl[0] || '';
        if (dSel && cSet.has(dSel)) {
          showToast(`${dSel.slice(5)} 已封账锁定，不可调入人员`, 'alert');
          return;
        }
        state.roomPickerModal = { taskId: tid, roomId: rid, query: '' };
        render();
        const inp = document.getElementById('rm2PickerInput');
        if (inp) inp.focus();
      }
      return;
    }
    const poolChip = t.closest('.rm2-guest-chip[data-rm2-drag-guest]');
    if (poolChip) {
      const tid = poolChip.getAttribute('data-task-id');
      const gid = poolChip.getAttribute('data-rm2-drag-guest');
      const selIds = Array.isArray(state.roomSelectedIdsByTask[tid]) ? state.roomSelectedIdsByTask[tid] : [];
      const targetRid = selIds.length === 1 ? selIds[0] : (state.roomSelectedByTask[tid] || '');
      if (tid && gid && targetRid) {
        const b = state.logisticsBoards?.[tid];
        const tl = Array.isArray(b?.timeline_days) ? b.timeline_days : [];
        const cSet = new Set(Array.isArray(b?.closed_days) ? b.closed_days : []);
        const dSel = state.roomSelectedDayByTask?.[tid] || tl.find((d) => !cSet.has(d)) || tl[0] || '';
        if (dSel && cSet.has(dSel)) {
          showToast(`${dSel.slice(5)} 已封账锁定，不可排入`, 'alert');
          return;
        }
        poolChip.classList.add('is-dragging');
        try {
          const res = await callAppTool('app_logistics_room_action', {
            task_id: tid,
            action: 'place_guest_stay',
            payload: { room_id: targetRid, guest_id: gid, from_day: dSel, check_cap: true },
          });
          if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
          render();
        } catch (err) {
          poolChip.classList.remove('is-dragging');
          showToast(err?.message || '快速入房失败', 'alert');
        }
      }
    }
  });

  document.addEventListener('click', (e) => {
    const t = e.target;
    if (!t || !t.closest) return;
    if ((state.roomMoreMenuOpen || state.roomClearMenuOpen) && !t.closest('.rm2-more-wrap') && !t.closest('.rm2-clear-wrap')) {
      state.roomMoreMenuOpen = false;
      state.roomClearMenuOpen = false;
      state.roomClearConfirmAll = false;
      render();
    }
    if (state.roomPoolFilterOpen && !t.closest('.rm2-pool-filter-wrap')) {
      state.roomPoolFilterOpen = false;
      render();
    }
  const tfBd = e.target.closest?.('[data-tf-backdrop-close]');
  if (tfBd && e.target === tfBd) {
    const bdKind = tfBd.getAttribute('data-tf-backdrop-close');
    if (bdKind === 'fleet') {
      state.transferFleetModalOpen = false;
      state.transferFleetEditId = null;
      state.transferFleetDeleteConfirmId = null;
      render();
      return;
    }
    if (bdKind === 'missing') {
      state.transferMissingModalOpen = false;
      render();
      return;
    }
  }
  const lgBd = e.target.closest?.('[data-lg-backdrop-close]');
  if (lgBd && e.target === lgBd) {
    const k = lgBd.getAttribute('data-lg-backdrop-close');
    if (k === 'field-report') {
      state.fieldReportModal = null;
      render();
      return;
    }
    if (k === 'trip-edit') {
      state.tripEditModal = null;
      render();
      return;
    }
    if (k === 'reconcile') {
      state.reconcileModal = null;
      render();
      return;
    }
  }
    if (state.transferPaletteMenuOpen && !e.target.closest?.('.tf-pal-wrap')) {
    state.transferPaletteMenuOpen = false;
    render();
  }
    if (t.hasAttribute && t.hasAttribute('data-rm2-backdrop-close')) {
      const kind = t.getAttribute('data-rm2-backdrop-close');
      if (kind === 'hotel') state.hotelConfigModal = null;
      else if (kind === 'picker') state.roomPickerModal = null;
      else if (kind === 'fee') state.roomFeeModal = null;
      else if (kind === 'stay') state.roomStayModal = null;
      else if (kind === 'conflict') state.roomConflictModal = null;
      else if (kind === 'dayclose') state.roomDayCloseModal = null;
      render();
      return;
    }
    if (t.closest('[data-action]') || t.closest('[data-stop-prop]') || t.closest('input,select,.rm2-ctx-bar,.rm2-cell-top')) return;
    const card = t.closest('[data-rm2-room-card]');
    if (card) {
      const tid = card.getAttribute('data-task-id');
      const rid = card.getAttribute('data-rm2-room-card');
      if (tid && rid) {
        if (e.shiftKey || e.ctrlKey || e.metaKey) {
          try { window.getSelection()?.removeAllRanges(); } catch (_) {}
        }
        const cur = Array.isArray(state.roomSelectedIdsByTask[tid]) ? [...state.roomSelectedIdsByTask[tid]] : (state.roomSelectedByTask[tid] ? [state.roomSelectedByTask[tid]] : []);
        if (e.shiftKey && state.roomLastClickedByTask[tid]) {
          const allCards = Array.from(document.querySelectorAll(`[data-rm2-room-card][data-task-id="${tid}"]`)).map((el) => el.getAttribute('data-rm2-room-card'));
          const i1 = allCards.indexOf(state.roomLastClickedByTask[tid]);
          const i2 = allCards.indexOf(rid);
          if (i1 >= 0 && i2 >= 0) {
            const lo = Math.min(i1, i2);
            const hi = Math.max(i1, i2);
            const range = allCards.slice(lo, hi + 1);
            const merged = e.ctrlKey || e.metaKey ? Array.from(new Set([...cur, ...range])) : range;
            state.roomSelectedIdsByTask[tid] = merged;
            state.roomSelectedByTask[tid] = merged.length === 1 ? merged[0] : '';
          }
        } else if (e.ctrlKey || e.metaKey) {
          const idx = cur.indexOf(rid);
          if (idx >= 0) cur.splice(idx, 1);
          else cur.push(rid);
          state.roomSelectedIdsByTask[tid] = cur;
          state.roomSelectedByTask[tid] = cur.length === 1 ? cur[0] : '';
          state.roomLastClickedByTask[tid] = rid;
        } else {
          const sameSole = cur.length === 1 && cur[0] === rid;
          state.roomSelectedIdsByTask[tid] = sameSole ? [] : [rid];
          state.roomSelectedByTask[tid] = sameSole ? '' : rid;
          state.roomLastClickedByTask[tid] = sameSole ? '' : rid;
        }
        render();
      }
      return;
    }
    // Clicking blank space in the rooms canvas clears selection!
    const canvas = t.closest('[data-rm2-canvas]');
    if (canvas) {
      const tid = canvas.getAttribute('data-rm2-canvas');
      if (tid) clearRm2Selection(tid);
    }
  });

  document.addEventListener('input', (e) => {
    const el = e.target;
    if (!el || !el.matches) return;
    if (el.matches('[data-worker-field]')) {
      const field = el.getAttribute('data-worker-field');
      if (!state.logisticsWorkerDraft) state.logisticsWorkerDraft = {};
      state.logisticsWorkerDraft[field] = el.type === 'checkbox' ? el.checked : el.value;
      return;
    }
    if (el.matches('input[data-flight-cache-search]')) {
      const rawQ = String(el.value || '');
      state.logisticsFlightCacheQuery = rawQ;
      const q = rawQ.trim().toLowerCase();
      const pop = el.closest('.lg-worker-popover');
      if (pop) {
        const items = pop.querySelectorAll('[data-cache-item]');
        let visible = 0;
        items.forEach((node) => {
          const hay = node.getAttribute('data-cache-hay') || '';
          const match = !q || hay.includes(q);
          node.style.display = match ? '' : 'none';
          if (match) visible += 1;
        });
        const lbl = pop.querySelector('[data-cache-count-label]');
        if (lbl) lbl.textContent = q ? `匹配 ${visible} / ${items.length} 条` : `已缓存 ${items.length} 条`;
      }
      return;
    }
    if (el.matches('input[data-colmap-key]')) {
      const tid = el.getAttribute('data-id');
      const k = el.getAttribute('data-colmap-key');
      if (tid && k) {
        state.logisticsColMapDraft[tid] = { ...(state.logisticsBoards?.[tid]?.trip_column_map || {}), ...(state.logisticsColMapDraft[tid] || {}), [k]: el.value.toUpperCase() };
      }
      return;
    }
    if (el.matches('input[data-rm2-search-id]')) {
      const tid = el.getAttribute('data-rm2-search-id');
      if (tid) {
        const rawVal = el.value;
        state.roomSearchByTask[tid] = rawVal;
        const q = rawVal.trim().toLowerCase();
        let autoLocateRid = '';
        if (q) {
          const board = state.logisticsBoards?.[tid];
          if (board) {
            const guests = Array.isArray(board.guests) ? board.guests : [];
            const rooms = Array.isArray(board.rooms) ? board.rooms : [];
            const hotels = getEffectiveHotels(board);
            const stays = Array.isArray(board.room_stays) ? board.room_stays : [];
            const tlDays = Array.isArray(board.timeline_days) ? board.timeline_days : [];
            const curDay = state.roomSelectedDayByTask?.[tid] || tlDays[0] || '';
            const roomById = {};
            for (const rm of rooms) roomById[rm.room_id] = rm;
            const locMap = {};
            for (const st of stays) {
              const rm = roomById[st.room_id];
              if (!rm) continue;
              const rmHid = rm.hotel_id || (hotels.find((h) => h.name === (rm.hotel_name || '主酒店'))?.id || '');
              const coversCur = Boolean(curDay && st.check_in <= curDay && curDay < st.check_out);
              if (!locMap[st.guest_id] || coversCur) {
                locMap[st.guest_id] = {
                  roomId: rm.room_id,
                  hotelId: rmHid,
                  rtKey: rm.room_type_id || rm.room_type || '',
                  checkIn: st.check_in || '',
                  coversCur,
                };
              }
            }
            const activeG = guests.filter((g) => g.attendance_status !== 'cancelled');
            const matchesGuest = (g) => {
              const tail = String(g?.id_card || '').trim().slice(-4);
              return `${g.name || ''}${tail} ${g.dept || ''}`.toLowerCase().includes(q);
            };
            const poolHit = activeG.some((g) => !locMap[g.guest_id] && matchesGuest(g));
            if (!poolHit) {
              const seatedHit = activeG.find((g) => locMap[g.guest_id] && matchesGuest(g));
              if (seatedHit) {
                const loc = locMap[seatedHit.guest_id];
                if (loc.hotelId && state.roomActiveHotelByTask[tid] !== loc.hotelId) {
                  state.roomActiveHotelByTask[tid] = loc.hotelId;
                }
                if (!loc.coversCur && loc.checkIn) {
                  state.roomSelectedDayByTask[tid] = loc.checkIn;
                }
                if (loc.rtKey && state.roomCollapsedTypesByTask?.[tid]?.[loc.rtKey]) {
                  state.roomCollapsedTypesByTask[tid][loc.rtKey] = false;
                }
                autoLocateRid = loc.roomId;
              }
            }
          }
        }
        render();
        const ref = document.querySelector(`input[data-rm2-search-id="${tid}"]`);
        if (ref) { ref.focus(); ref.setSelectionRange(ref.value.length, ref.value.length); }
        if (autoLocateRid) {
          requestAnimationFrame(() => {
            const cardEl = document.querySelector(`[data-rm2-room-card="${autoLocateRid}"]`);
            if (cardEl) cardEl.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
          });
        }
      }
      return;
    }
    if (el.id === 'rm2PickerInput' && state.roomPickerModal) {
      state.roomPickerModal.query = el.value;
      render();
      const ref = document.getElementById('rm2PickerInput');
      if (ref) { ref.focus(); ref.setSelectionRange(ref.value.length, ref.value.length); }
      return;
    }
    if (el.matches('input[data-hm-field="name"]') && state.hotelConfigModal) {
      state.hotelConfigModal.name = el.value;
      return;
    }
    if (el.matches('input[data-hm-field="nights"]') && state.hotelConfigModal) {
      state.hotelConfigModal.nights = Math.max(1, Number(el.value || 1));
      return;
    }
    if (el.matches('input[data-hm-idx]') && state.hotelConfigModal) {
      const idx = Number(el.getAttribute('data-hm-idx'));
      const tf = el.getAttribute('data-hm-tf');
      if (state.hotelConfigModal.types[idx]) {
        state.hotelConfigModal.types[idx][tf] = tf === 'name' ? el.value : Number(el.value || 0);
        if (tf === 'cap' || tf === 'count') {
          const capEl = document.getElementById('rm2HmCapTotal');
          if (capEl) {
            const total = (state.hotelConfigModal.types || []).reduce((acc, t) => acc + (Number(t.cap) || 0) * (Number(t.count) || 0), 0);
            capEl.textContent = String(total);
          }
        }
      }
      return;
    }
    if (el.matches('[data-fee-field]') && state.roomFeeModal) {
      const fld = el.getAttribute('data-fee-field');
      state.roomFeeModal[fld] = fld === 'billing_mode' ? el.value : Number(el.value || 1);
      render();
    }
  });

  document.addEventListener('change', async (e) => {
    const el = e.target;
    if (!el || !el.matches) return;
    if (el.matches('[data-worker-field]')) {
      const field = el.getAttribute('data-worker-field');
      if (!state.logisticsWorkerDraft) state.logisticsWorkerDraft = {};
      state.logisticsWorkerDraft[field] = el.type === 'checkbox' ? el.checked : el.value;
      return;
    }
    if (el.matches('select[data-lg-att-id]')) {
      const tid = el.getAttribute('data-lg-att-id');
      if (tid) { state.logisticsAttFilter[tid] = el.value || ''; state.logisticsPage[tid] = 1; render(); }
      return;
    }
    if (el.matches('select[data-fr-field]')) {
      const field = el.getAttribute('data-fr-field');
      if (field && state.fieldReportModal) {
        state.fieldReportModal = { ...state.fieldReportModal, [field]: el.value };
      }
      return;
    }
        if (el.matches('select[data-tf-guest-ov]')) {
      const tid = el.getAttribute('data-id');
      const bid = el.getAttribute('data-block');
      const gid = el.getAttribute('data-gid');
      const mode = el.value;
      if (tid && bid && gid) {
        if (mode === 'clear_block') {
          callAppTool('app_logistics_transfer_action', {
            task_id: tid,
            action: 'save_block_plan',
            payload: { block_id: bid, clear: true },
          }).then((res) => {
            const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
            if (nb) state.logisticsBoards[tid] = nb;
            delete state.transferDraftByBlock[bid];
            showToast('已恢复为待安排');
            render();
          }).catch((err) => showToast(`更新失败：${err.message || err}`));
          return;
        }
        const existingNote = state.logisticsBoards?.[tid]?.transfer_guest_overrides?.[`${bid}::${gid}`]?.note || '';
        callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'set_guest_override',
          payload: { block_id: bid, guest_id: gid, mode, note: mode === 'follow' ? '' : existingNote },
        }).then((res) => {
          const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
          if (nb) state.logisticsBoards[tid] = nb;
          render();
        }).catch((err) => showToast(`更新失败：${err.message || err}`));
      }
      return;
    }
    if (el.matches('input[data-tf-guest-note]')) {
      const tid = el.getAttribute('data-id');
      const bid = el.getAttribute('data-block');
      const gid = el.getAttribute('data-gid');
      const mode = el.getAttribute('data-mode') || 'car';
      const note = String(el.value || '').trim();
      if (tid && bid && gid) {
        callAppTool('app_logistics_transfer_action', {
          task_id: tid,
          action: 'set_guest_override',
          payload: { block_id: bid, guest_id: gid, mode, note },
        }).then((res) => {
          const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
          if (nb) state.logisticsBoards[tid] = nb;
          showToast('已保存单人备注');
          render();
        }).catch((err) => showToast(`保存备注失败：${err.message || err}`));
      }
      return;
    }
    if (el.matches('select[data-lg-flight-id]')) {
      const tid = el.getAttribute('data-lg-flight-id');
      if (tid) { state.logisticsFlightFilter[tid] = el.value || ''; state.logisticsPage[tid] = 1; render(); }
      return;
    }
    if (el.matches('select[data-lg-tf-id]')) {
      const tid = el.getAttribute('data-lg-tf-id');
      if (tid) { state.logisticsTransferFilter[tid] = el.value || ''; state.logisticsPage[tid] = 1; render(); }
      return;
    }
    if (el.matches('select[data-rm2-dept-id]')) {
      const tid = el.getAttribute('data-rm2-dept-id');
      if (tid) {
        state.roomDeptFilterByTask[tid] = el.value || '';
        render();
      }
      return;
    }
    if (el.matches('select[data-att-guest]')) {
      const tid = el.getAttribute('data-id');
      const gid = el.getAttribute('data-att-guest');
      const st = el.value;
      if (!tid || !gid) return;
      try {
        const res = await callAppTool('app_update_guest_attendance', {
          task_id: tid,
          guest_id: gid,
          attendance_status: st,
          release_assignments: false,
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast(st === 'cancelled' ? '已标为未成行（行程已留痕，如有占房/接机请点上方核实释放）' : '已更新参会状态', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '更新参会状态失败', 'alert');
      }
      return;
    }
    if (el.matches('input[data-rm2-room-no]')) {
      const tid = el.getAttribute('data-task-id');
      const rid = el.getAttribute('data-rm2-room-no');
      const rno = el.value.trim();
      if (!tid || !rid || !rno) return;
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: tid,
          action: 'rename_room',
          payload: { room_id: rid, room_no: rno },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[tid] = res.structuredContent.logistics_board;
        showToast(`房号已更新为 ${rno}`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '修改房号失败', 'alert');
      }
      return;
    }
    if (el.matches('select[data-hm-field]') && state.hotelConfigModal) {
      const fld = el.getAttribute('data-hm-field');
      if (fld === 'active_from' || fld === 'active_to') {
        state.hotelConfigModal[fld] = el.value || '';
      }
      return;
    }
    if (el.matches('select[data-fee-field]') && state.roomFeeModal) {
      state.roomFeeModal.billing_mode = el.value;
      render();
    }
  });

  document.addEventListener('dragstart', (e) => {
    const hotelBtn = e.target?.closest?.('[data-rm2-drag-hotel]');
    if (hotelBtn) {
      rm2DragHotel = {
        taskId: hotelBtn.getAttribute('data-task-id'),
        hotelId: hotelBtn.getAttribute('data-rm2-drag-hotel'),
      };
      rm2DragHotelEl = hotelBtn;
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', rm2DragHotel.hotelId || '');
      }
      requestAnimationFrame(() => {
        if (rm2DragHotelEl) rm2DragHotelEl.classList.add('is-dragging');
      });
      return;
    }
    const chip = e.target?.closest?.('[data-rm2-drag-guest]');
    if (!chip) return;
    rm2DragGuest = {
      taskId: chip.getAttribute('data-task-id'),
      guestId: chip.getAttribute('data-rm2-drag-guest'),
    };
    rm2DragEl = chip;
    if (e.dataTransfer) {
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', rm2DragGuest.guestId || '');
    }
    requestAnimationFrame(() => {
      if (rm2DragEl) rm2DragEl.classList.add('is-dragging');
      document.querySelectorAll('.rm2-card').forEach((c) => c.classList.add('is-drag-ready'));
    });
  });

  document.addEventListener('dragend', () => {
    rm2DragGuest = null;
    rm2DragHotel = null;
    clearRm2DragVisuals();
  });

  document.addEventListener('dragover', (e) => {
    if (rm2DragHotel) {
      const targetHotel = e.target?.closest?.('[data-rm2-drag-hotel]');
      if (targetHotel && targetHotel.getAttribute('data-rm2-drag-hotel') !== rm2DragHotel.hotelId) {
        e.preventDefault();
        if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
        const rect = targetHotel.getBoundingClientRect();
        const side = e.clientX < rect.left + rect.width / 2 ? 'before' : 'after';
        if (lastHotelOver && lastHotelOver !== targetHotel) {
          lastHotelOver.classList.remove('is-drop-before', 'is-drop-after');
        }
        targetHotel.classList.toggle('is-drop-before', side === 'before');
        targetHotel.classList.toggle('is-drop-after', side === 'after');
        lastHotelOver = targetHotel;
        lastHotelSide = side;
      } else if (lastHotelOver) {
        lastHotelOver.classList.remove('is-drop-before', 'is-drop-after');
        lastHotelOver = null;
        lastHotelSide = '';
      }
      return;
    }
    if (!rm2DragGuest) return;
    const dropHotelTab = e.target?.closest?.('[data-rm2-drag-hotel]');
    if (dropHotelTab) {
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
      document.querySelectorAll('.rm2-hotel-tab.is-guest-drop').forEach((el) => {
        if (el !== dropHotelTab) el.classList.remove('is-guest-drop');
      });
      dropHotelTab.classList.add('is-guest-drop');
      if (lastHoverCard) { lastHoverCard.classList.remove('is-snap-hover'); lastHoverCard = null; }
      if (lastPoolOver) { lastPoolOver.classList.remove('is-drop-over'); lastPoolOver = null; }
      return;
    }
    document.querySelectorAll('.rm2-hotel-tab.is-guest-drop').forEach((el) => el.classList.remove('is-guest-drop'));
    const targetSlot = e.target?.closest?.('[data-rm2-drop-guest]');
    const validSwap = targetSlot && targetSlot.getAttribute('data-rm2-drop-guest') !== rm2DragGuest.guestId ? targetSlot : null;
    if (lastSwapSlot && lastSwapSlot !== validSwap) {
      lastSwapSlot.classList.remove('is-swap-target');
      lastSwapSlot = null;
    }
    if (validSwap) {
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
      if (lastSwapSlot !== validSwap) {
        validSwap.classList.add('is-swap-target');
        lastSwapSlot = validSwap;
      }
      const card = validSwap.closest('[data-rm2-room-card]');
      if (lastHoverCard && lastHoverCard !== card) {
        lastHoverCard.classList.remove('is-snap-hover');
        lastHoverCard = null;
      }
      if (card && lastHoverCard !== card) {
        card.classList.add('is-snap-hover');
        lastHoverCard = card;
      }
      if (lastPoolOver) { lastPoolOver.classList.remove('is-drop-over'); lastPoolOver = null; }
      return;
    }
    const card = e.target?.closest?.('[data-rm2-room-card]');
    if (card) {
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
      if (lastHoverCard && lastHoverCard !== card) lastHoverCard.classList.remove('is-snap-hover');
      if (lastHoverCard !== card) {
        card.classList.add('is-snap-hover');
        lastHoverCard = card;
      }
      if (lastPoolOver) { lastPoolOver.classList.remove('is-drop-over'); lastPoolOver = null; }
      return;
    }
    if (lastHoverCard) { lastHoverCard.classList.remove('is-snap-hover'); lastHoverCard = null; }
    const pool = e.target?.closest?.('[data-rm2-pool-drop]');
    if (pool) {
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';
      if (lastPoolOver !== pool) {
        if (lastPoolOver) lastPoolOver.classList.remove('is-drop-over');
        pool.classList.add('is-drop-over');
        lastPoolOver = pool;
      }
    } else if (lastPoolOver) {
      lastPoolOver.classList.remove('is-drop-over');
      lastPoolOver = null;
    }
  });

  document.addEventListener('drop', async (e) => {
    if (rm2DragHotel) {
      const { taskId, hotelId } = rm2DragHotel;
      const targetHotel = e.target?.closest?.('[data-rm2-drag-hotel]');
      const side = lastHotelSide || 'before';
      rm2DragHotel = null;
      clearRm2HotelDragVisuals();
      if (targetHotel && taskId && hotelId) {
        const tgtHid = targetHotel.getAttribute('data-rm2-drag-hotel');
        if (tgtHid && tgtHid !== hotelId) {
          e.preventDefault();
          const board = state.logisticsBoards?.[taskId];
          if (!board) return;
          const cfg = JSON.parse(JSON.stringify(getEffectiveHotels(board)));
          const fromIdx = cfg.findIndex((h) => h.id === hotelId);
          const toIdxRaw = cfg.findIndex((h) => h.id === tgtHid);
          if (fromIdx >= 0 && toIdxRaw >= 0 && fromIdx !== toIdxRaw) {
            const [moved] = cfg.splice(fromIdx, 1);
            let insertIdx = cfg.findIndex((h) => h.id === tgtHid);
            if (side === 'after') insertIdx += 1;
            cfg.splice(insertIdx, 0, moved);
            board.hotels_config = cfg;
            render();
            try {
              const res = await callAppTool('app_save_hotels_config', { task_id: taskId, hotels_config: cfg, sync_rooms: false });
              if (res?.structuredContent?.logistics_board) state.logisticsBoards[taskId] = res.structuredContent.logistics_board;
              showToast('已调整酒店排序', 'check');
              render();
            } catch (err) {
              showToast(err?.message || '酒店排序保存失败', 'alert');
            }
          }
        }
      }
      return;
    }
    if (!rm2DragGuest) return;
    const { taskId, guestId } = rm2DragGuest;
    const dropHotelTab = e.target?.closest?.('[data-rm2-drag-hotel]');
    const targetSlot = e.target?.closest?.('[data-rm2-drop-guest]');
    const card = e.target?.closest?.('[data-rm2-room-card]');
    const pool = e.target?.closest?.('[data-rm2-pool-drop]');
    rm2DragGuest = null;
    clearRm2DragVisuals();
    document.querySelectorAll('.rm2-hotel-tab.is-guest-drop').forEach((el) => el.classList.remove('is-guest-drop'));

    const dropBoard = state.logisticsBoards?.[taskId];
    const dropTl = Array.isArray(dropBoard?.timeline_days) ? dropBoard.timeline_days : [];
    const dropClosed = new Set(Array.isArray(dropBoard?.closed_days) ? dropBoard.closed_days : []);
    const dropSelDay = state.roomSelectedDayByTask?.[taskId] || dropTl.find((d) => !dropClosed.has(d)) || dropTl[0] || '';

    if (dropHotelTab && taskId && guestId) {
      const tgtHid = dropHotelTab.getAttribute('data-rm2-drag-hotel');
      if (tgtHid) {
        e.preventDefault();
        try {
          const res = await callAppTool('app_logistics_room_action', {
            task_id: taskId,
            action: 'transfer_guest_hotel',
            payload: { guest_id: guestId, hotel_id: tgtHid, from_day: dropSelDay },
          });
          const sc = res?.structuredContent;
          if (sc?.logistics_board) state.logisticsBoards[taskId] = sc.logistics_board;
          const ar = sc?.action_result || {};
          const hName = ar.hotel_name || '目标酒店';
          showToast(
            ar.mode === 'transfer' && dropSelDay
              ? `已自 ${dropSelDay.slice(5)} 起转入「${hName}」（此前住宿保留原房）`
              : `已归入「${hName}」待分池`,
            'check',
          );
          render();
        } catch (err) {
          showToast(err?.message || '换店操作失败', 'alert');
        }
        return;
      }
    }

    if (targetSlot && taskId && guestId) {
      const tgtGid = targetSlot.getAttribute('data-rm2-drop-guest');
      const tgtRid = targetSlot.getAttribute('data-rm2-drop-room');
      if (tgtGid && tgtGid !== guestId) {
        e.preventDefault();
        try {
          const res = await callAppTool('app_logistics_room_action', {
            task_id: taskId,
            action: 'swap_guests',
            payload: { source_guest_id: guestId, target_guest_id: tgtGid, target_room_id: tgtRid, day: dropSelDay },
          });
          const sc = res?.structuredContent;
          if (sc?.logistics_board) state.logisticsBoards[taskId] = sc.logistics_board;
          const dLbl = dropSelDay ? `自 ${dropSelDay.slice(5)} 起` : '';
          showToast(sc?.action_result?.mode === 'room_to_room' ? `已${dLbl}互换两人房间（此前历史不动）` : `已${dLbl}替换入房（原住人员自当日起退回待分）`, 'check');
          render();
        } catch (err) {
          showToast(err?.message || '互换房间失败', 'alert');
        }
        return;
      }
    }

    if (card && taskId && guestId) {
      e.preventDefault();
      const rid = card.getAttribute('data-rm2-room-card');
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: taskId,
          action: 'place_guest_stay',
          payload: { room_id: rid, guest_id: guestId, from_day: dropSelDay },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[taskId] = res.structuredContent.logistics_board;
        if (res?.structuredContent?.action_result?.moved_from_other && dropSelDay) {
          showToast(`已自 ${dropSelDay.slice(5)} 起换房（此前历史不动）`, 'check');
        }
        render();
      } catch (err) {
        showToast(err?.message || '分房失败', 'alert');
      }
    } else if (pool && taskId && guestId) {
      e.preventDefault();
      try {
        const res = await callAppTool('app_logistics_room_action', {
          task_id: taskId,
          action: 'remove_guest_from_all',
          payload: { guest_id: guestId },
        });
        if (res?.structuredContent?.logistics_board) state.logisticsBoards[taskId] = res.structuredContent.logistics_board;
        showToast('已退回待分房列表', 'check');
        render();
      } catch (err) {
        showToast(err?.message || '退回失败', 'alert');
      }
    }
  });
})();


/* Sidebar Drag Resize (v1.1.4) */
(() => {
  let dragging = false;
  let startX = 0;
  let startW = 232;
  let sbEl = null;

  document.addEventListener('pointerdown', (e) => {
    const handle = e.target?.closest?.('[data-sb-resize="1"]');
    if (!handle || state.sidebarCollapsed || window.innerWidth < 640) return;
    sbEl = document.querySelector('.sidebar');
    if (!sbEl) return;
    dragging = true;
    startX = e.clientX;
    startW = sbEl.getBoundingClientRect().width || state.sidebarWidth || 232;
    sbEl.classList.add('is-resizing');
    e.preventDefault();
  });

  window.addEventListener('pointermove', (e) => {
    if (!dragging || !sbEl) return;
    const nextW = Math.max(176, Math.min(340, Math.round(startW + (e.clientX - startX))));
    sbEl.style.width = `${nextW}px`;
    state.sidebarWidth = nextW;
  });

  window.addEventListener('pointerup', () => {
    if (!dragging) return;
    dragging = false;
    if (sbEl) {
      sbEl.classList.remove('is-resizing');
      saveSidebarWidth(sbEl.getBoundingClientRect().width || state.sidebarWidth);
      sbEl = null;
    }
  });

  document.addEventListener('dblclick', (e) => {
    const handle = e.target?.closest?.('[data-sb-resize="1"]');
    if (!handle || state.sidebarCollapsed) return;
    const w = saveSidebarWidth(232);
    const el = document.querySelector('.sidebar');
    if (el) el.style.width = `${w}px`;
  });
})();


/* Rooms Pool Drag Resize */
(() => {
  let dragging = false;
  let startX = 0;
  let startW = 216;
  let poolEl = null;

  document.addEventListener('pointerdown', (e) => {
    const handle = e.target?.closest?.('[data-rm2-pool-resize="1"]');
    if (!handle) return;
    poolEl = handle.closest('.rm2-pool');
    if (!poolEl) return;
    dragging = true;
    startX = e.clientX;
    startW = poolEl.getBoundingClientRect().width || state.roomPoolWidth || 216;
    poolEl.classList.add('is-resizing');
    e.preventDefault();
  });

  window.addEventListener('pointermove', (e) => {
    if (!dragging || !poolEl) return;
    const nextW = Math.max(164, Math.min(360, Math.round(startW + (e.clientX - startX))));
    poolEl.style.width = `${nextW}px`;
    state.roomPoolWidth = nextW;
  });

  window.addEventListener('pointerup', () => {
    if (!dragging) return;
    dragging = false;
    if (poolEl) {
      poolEl.classList.remove('is-resizing');
      saveRoomPoolWidth(poolEl.getBoundingClientRect().width || state.roomPoolWidth);
      poolEl = null;
    }
  });

  document.addEventListener('dblclick', (e) => {
    const handle = e.target?.closest?.('[data-rm2-pool-resize="1"]');
    if (!handle) return;
    const w = saveRoomPoolWidth(216);
    const el = handle.closest('.rm2-pool');
    if (el) el.style.width = `${w}px`;
  });
})();


/* Rooms Hotel Tabs horizontal wheel scroll (v1.1.25) & Transfers chart wheel zoom (v1.1.49) */
document.addEventListener('wheel', (e) => {
  const tabs = e.target?.closest?.('.rm2-hotel-tabs');
  if (tabs && tabs.scrollWidth > tabs.clientWidth && Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
    tabs.scrollLeft += e.deltaY;
    e.preventDefault();
    return;
  }
  const tfCanvas = e.target?.closest?.('[data-tf-zoom-canvas="1"]');
  if (tfCanvas && !e.shiftKey && Math.abs(e.deltaY) >= Math.abs(e.deltaX)) {
    e.preventDefault();
    const cur = Number(state.transferChartZoom || 1);
    const step = e.deltaY < 0 ? 0.1 : -0.1;
    const next = Math.round(Math.max(0.6, Math.min(2.2, cur + step)) * 100) / 100;
    if (next !== cur) {
      const plot = tfCanvas.querySelector('.tf-plot-area');
      const prevRatio = plot && plot.scrollWidth > plot.clientWidth
        ? plot.scrollLeft / (plot.scrollWidth - plot.clientWidth)
        : 0;
      state.transferChartZoom = next;
      render();
      const newPlot = document.querySelector('[data-tf-zoom-canvas="1"] .tf-plot-area');
      if (newPlot && newPlot.scrollWidth > newPlot.clientWidth) {
        newPlot.scrollLeft = prevRatio * (newPlot.scrollWidth - newPlot.clientWidth);
      }
    }
  }
}, { passive: false });

/* Rooms Shortcuts: Esc exits Gantt Fullscreen + Ctrl+Z Undo (v1.1.25) */
document.addEventListener('keydown', async (e) => {
  if (e.key === 'Escape' && state.roomGanttFullscreen) {
    state.roomGanttFullscreen = false;
    render();
    return;
  }
  if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.key.toLowerCase() !== 'z') return;
  const tag = (e.target?.tagName || '').toLowerCase();
  if (tag === 'input' || tag === 'textarea' || tag === 'select' || e.target?.isContentEditable) return;
  if (state.activeView !== 'project' || !state.activeProjectId) return;
  if (state.projectSubTab?.[state.activeProjectId] !== 'rooms') return;
  const board = state.logisticsBoards?.[state.activeProjectId];
  if (!board || !board.room_undo_depth) return;
  e.preventDefault();
  try {
    const res = await callAppTool('app_logistics_room_action', { task_id: state.activeProjectId, action: 'undo', payload: {} });
    if (res?.structuredContent?.logistics_board) state.logisticsBoards[state.activeProjectId] = res.structuredContent.logistics_board;
    showToast('已撤回上一步排房操作', 'check');
    render();
  } catch (err) {
    showToast(err?.message || '撤回失败', 'alert');
  }
});

document.addEventListener('input', (ev) => {
  const el = ev.target;
  if (!el || !el.getAttribute) return;
  const lk = el.getAttribute('data-lan-login');
  if (lk) {
    state.lanLoginForm = { ...(state.lanLoginForm || {}), [lk]: el.value, error: '' };
    return;
  }
  const dk = el.getAttribute('data-lan-draft');
  if (dk && state.lanAccountDraft) {
    state.lanAccountDraft[dk] = el.value;
  }
});

document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Enter' && ev.target?.getAttribute?.('data-lan-login')) {
    const btn = document.querySelector('[data-action="lan-login-submit"]');
    if (btn) btn.click();
  }
});

// v1.1.42 Quiet background board refresh for LAN multi-user collaboration
(() => {
  let _quietRefreshing = false;
  async function quietRefreshBoard() {
    if (_quietRefreshing || document.hidden) return;
    const isWeb = Boolean(window.__ZYWOO_WEB_MODE__ || (location.protocol.startsWith('http') && !window.parent?.postMessage));
    if (!isWeb && !state.lanMode) return;
    const tid = state.activeProjectId;
    const sub = state.projectSubTab?.[tid] || 'overview';
    if (!tid || sub === 'overview') return;
    const ae = document.activeElement;
    if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.tagName === 'SELECT')) return;
    if (state.fieldReportModal || state.hotelConfigModal || state.roomStayModal || state.roomDayCloseModal || state.transferFleetModalOpen) return;
    _quietRefreshing = true;
    try {
      const res = await callAppTool('app_get_logistics_board', { task_id: tid, view: sub });
      const nb = res?.structuredContent?.logistics_board || res?.logistics_board;
      if (nb) {
        state.logisticsBoards[tid] = nb;
        render();
      }
    } catch {}
    finally { _quietRefreshing = false; }
  }
  setInterval(quietRefreshBoard, 25000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) quietRefreshBoard(); });
})();


// v1.1.47 Live Master Excel watcher (on window focus + 15s foreground poll)
let _masterWatchBusy = false;
async function pollActiveMasterFileLive() {
  if (_masterWatchBusy) return;
  if (document.visibilityState !== 'visible') return;
  if (state.activeView !== 'project' || !state.activeProjectId) return;
  const tid = state.activeProjectId;
  const proj = (state.tasks || []).find((x) => x.id === tid);
  if (!proj || proj.running_state === 'running') return;
  _masterWatchBusy = true;
  try {
    const res = await callAppTool('app_sync_master_live', { task_id: tid, force: false });
    const sc = res?.structuredContent;
    if (sc?.sync_info?.changed) {
      if (sc.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
      if (sc.task && Array.isArray(state.tasks)) {
        const idx = state.tasks.findIndex((x) => x.id === tid);
        if (idx >= 0) state.tasks[idx] = sc.task;
      }
      const mCnt = sc.sync_info.master_count;
      showToast(`检测到总表已更新，已自动同步（${mCnt} 人）`, 'check');
      render();
    } else if (!state.logisticsBoards?.[tid]) {
      const bRes = await callAppTool('app_get_logistics_board', { task_id: tid });
      if (bRes?.structuredContent?.logistics_board) {
        state.logisticsBoards[tid] = bRes.structuredContent.logistics_board;
        render();
      }
    }
  } catch (_) {
    // ignore transient poll errors (e.g. Excel momentarily locking file)
  } finally {
    _masterWatchBusy = false;
  }
}
window.addEventListener('focus', () => { pollActiveMasterFileLive(); });
setInterval(() => { pollActiveMasterFileLive(); }, 15000);

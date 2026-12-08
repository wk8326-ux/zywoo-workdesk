import { App, applyHostStyleVariables } from '@modelcontextprotocol/ext-apps';
import { icon } from './icons.js';
import { applyDocumentTheme, applySnapshot, buildDiscussionPreview, copyText, formatElapsed, getQuickTasks, getSnapshotSig, getTask, getTaskMode, imeGuard, renderRenamePreviewLocal, resetProjectTransientViewState, saveTextareaHeight, showToast, state, todayIso, toggleProjSummaryDefaultExpanded, toggleSidebarCollapsed } from './state.js';
import { ensureProjectConfigDraft, renderDrawer, renderGlobalDropOverlay, renderModal } from './views/overlays.js';
import { renderProjectView } from './views/project.js';
import { renderQuickView } from './views/quick.js';
import { renderSidebar } from './views/sidebar.js';
import { renderTodoListHtml, renderTodoView } from './views/todo.js';

const app = new App(
  { name: 'zywoo-node', version: '1.0.0' },
  {},
  { autoResize: false },
);

async function callAppTool(name, args = {}) {
  const res = await app.callServerTool({ name, arguments: args });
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
}

/* Refresh State with IME Protection */
async function refreshState(silent = true) {
  if (state.isSyncing) return;
  state.isSyncing = true;
  try {
    const prevSig = getSnapshotSig();
    await callAppTool('app_get_state', {});
    const newSig = getSnapshotSig();
    if (!silent || newSig !== prevSig) {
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
      const sbEl = document.querySelector('.sidebar');
      if (sbEl) {
        sbEl.classList.toggle('is-collapsed', state.sidebarCollapsed);
        const cBtn = document.getElementById('sbCollapseBtn');
        if (cBtn) {
          cBtn.innerHTML = state.sidebarCollapsed ? icon('panelLeftOpen') : icon('panelLeftClose');
          cBtn.setAttribute('data-tip', state.sidebarCollapsed ? '展开左侧导航' : '收起左侧导航');
        }
        sbEl.querySelectorAll('[data-collapsed-tip]').forEach((el) => {
          const tipVal = state.sidebarCollapsed
            ? (el.getAttribute('data-collapsed-tip') || '')
            : (el.getAttribute('data-expanded-tip') || '');
          el.setAttribute('data-tip', tipVal);
        });
      } else {
        render();
      }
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
        resetProjectTransientViewState();
        state.activeView = 'project';
        state.activeProjectId = pid;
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

    case 'open-modal': {
      const m = target.getAttribute('data-modal');
      state.modal = m;
      if (m === 'settings') {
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
      if (!tid) return;
      try {
        const res = await callAppTool('app_approve_logistics_blue', { task_id: tid });
        const sc = res?.structuredContent;
        if (sc?.logistics_board) state.logisticsBoards[tid] = sc.logistics_board;
        showToast(`已一键通过 ${sc?.approve_result?.approved || 0} 项 AGY 整理记录`, 'check');
        render();
      } catch (err) {
        showToast(err?.message || '批量通过失败', 'alert');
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
      const tid = target.getAttribute('data-id');
      const kind = target.getAttribute('data-kind') || 'all';
      if (!tid) return;
      try {
        const res = await callAppTool('app_export_logistics_excel', { task_id: tid, kind });
        const paths = res?.structuredContent?.exported_paths || [];
        showToast(`已导出 ${paths.length} 份保障表格至「保障导出」目录`, 'check');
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
    if (el && el.matches && el.matches('.lg-composer-input[data-lg-note-key]')) {
      const k = el.getAttribute('data-lg-note-key');
      if (k) state.logisticsNoteDrafts[k] = el.value;
    }
  });

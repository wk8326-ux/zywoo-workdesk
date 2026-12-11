export const APP_VERSION = 'v1.1.57';
import { icon } from './icons.js';

export function applyDocumentTheme(theme) {
  const tid = (theme === 'light') ? 'paper-amber' : (theme === 'dark' || !theme ? 'obsidian' : theme); const isLt = ['paper-amber','slate-blue','birch-emerald','parchment-ochre'].includes(tid); document.documentElement.setAttribute('data-theme', tid); document.documentElement.setAttribute('data-scheme', isLt ? 'light' : 'dark');
}

export const state = {
  tasks: [],
  playbooks: [],
  templates: [],
  promptOptimizer: {
    base_url: '',
    model: 'gpt-4o-mini',
    has_api_key: false,
    masked_api_key: '',
    system_prompt: '',
    default_system_prompt: '',
  },
  distillInstruction: '',
  quickRunnerOnline: false,
  quickRunnerBatch: { count: 0, max: 5, rotated_count: 0 },
  dataDir: '',
  canMessage: false,
  isStandaloneWeb: (() => {
    try {
      if (typeof window !== 'undefined' && window.__ZYWOO_STANDALONE_WEB__) return true;
      const host = typeof location !== 'undefined' ? location.hostname : '';
      return (host === '127.0.0.1' || host === 'localhost') && window.self === window.top;
    } catch {
      return false;
    }
  })(),
  theme: (() => { try { return localStorage.getItem('zywoo_theme_preset_v1') || 'obsidian'; } catch { return 'obsidian'; } })(),
  themeMenuOpen: false,
  auth: {
    loaded: false,
    authenticated: true,
    isLocal: true,
    isAdmin: true,
    lanEnabled: false,
    lanUrls: [],
    port: 28765,
    account: null,
  },
  lanAccess: { enabled: false, accounts: [] },
  projectHotels: {},
  lanRuntime: { enabled: false, bind_host: '127.0.0.1', port: 28765, lan_urls: [] },
  settingsModalTab: 'general', // 'general' | 'lan'
  lanAccountDraft: null,
  lanLoginForm: { username: '', password: '', error: '', submitting: false },
  manualTheme: false,
  isSyncing: false,

  /* Navigation & Drawer (L1 / L2 Separation) */
  activeView: 'quick', // 'quick' | 'todo' | 'project'
  activeProjectId: '',
  sidebarCollapsed: loadSidebarCollapsed(),
  sidebarWidth: loadSidebarWidth(),
  sidebarProjectExpanded: {},
  lgSessionExpandedByTask: {},
  projSummaryDefaultExpanded: loadProjSummaryDefaultExpanded(),
  projSummaryExpandedOverride: {}, // taskId -> boolean
  projSelectedNodeByTask: {}, // taskId -> timeline node id (empty = latest)
  mobileNavOpen: false,
  drawerOpen: false,
  drawerTaskId: '',
  drawerTab: 'report',
  drawerPinned: false,
  logAccordionOpen: false,
  projTimelineExpanded: {},
  composerExpanded: {},
  filePickerActive: false, // 'report' | 'history' | 'config' (for project)

  /* Modals */
  modal: null, // null | 'settings' | 'templates' | 'playbooks' | 'archive' | 'new-project' | 'handoff'
  handoffTodoId: '',
  handoffTargetId: '__chat__', // '__chat__' | '__quick__' | projectId
  handoffModel: 'gemini-4-hydrogen-high',

  /* Ephemeral UI states */
  dueReminders: [],
  todoTab: 'active', // 'active' | 'done'
  todoFilter: 'all', // 'all' | 'todo' | 'idea' | 'note' | 'link' | 'remind'
  todoSearch: '',
  todoNewText: '',
  todoNewType: 'todo',
  todoNewDue: '',
  todoNewRemindAt: '',
  todoRemindPopoverOpen: false,
  todoExpandedId: '',
  todoEditDraft: null, // { id, title, body, item_type, remind_at, pinned }
  todoDueEditingId: '',
  quickMenuTaskId: '',
  openConflictSubmitId: '',
  conflictChoices: {},
  conflictNotes: {},
  stageMenuOpenId: '',
  passiveGapsExpanded: {},
  projectSubTab: {},
  logisticsBoards: {},
  logisticsFilter: {},
  logisticsSearch: {},
  logisticsColorOpen: false,
  logisticsTripsDir: {},
  logisticsDeptFilter: {},
  logisticsDateFilter: {},
  logisticsAttFilter: {},
  logisticsFlightFilter: {},
  logisticsTransferFilter: {},
  logisticsPage: {},
  logisticsPageSize: {},
  logisticsNoteDrafts: {},
  logisticsColMapOpen: false,
  logisticsWorkerConfigOpen: false,
  logisticsWorkerDraft: null,
  logisticsApplyingTemplates: false,
  logisticsSyncingAll: false,
  logisticsSettingsOpen: false,
  logisticsSettingsTab: 'colmap',
  logisticsColMapDraft: {},
  logisticsExportMenuOpen: false,
  roomActiveHotelByTask: {},
  roomPoolCollapsedByTask: {},
  roomSelectedByTask: {},
  roomSelectedIdsByTask: {},
  roomLastClickedByTask: {},
  roomSearchByTask: {},
  roomSexFilterByTask: {},
  roomDeptFilterByTask: {},
  roomRoleFilterByTask: {},
  roomPoolWidth: loadRoomPoolWidth(),
  roomViewModeByTask: {},
  roomSelectedDayByTask: {},
  roomPoolScopeByTask: {},
  roomFocusFilterByTask: {},
  roomCollapsedTypesByTask: {},
  roomGanttZoomByTask: {},
  roomGanttFullscreen: false,
  roomExpandedTimelineGroups: {},
  roomPickerModal: null,
  hotelConfigModal: null,
  roomFeeModal: null,
  roomStayModal: null,
  roomConflictModal: null,
  roomDayCloseModal: null,
  roomClearMenuOpen: false,
  roomClearConfirmAll: false,
  roomMoreMenuOpen: false,
  roomPoolFilterOpen: false,
  transferViewModeByTask: {},
  transferSelectedDayByTask: {},
  transferSelectedBlockByTask: {},
  transferPalette: (() => { try { return localStorage.getItem('zywoo_transfer_palette_v1') || 'violet'; } catch { return 'violet'; } })(),
  transferChartZoom: 1,
  transferFleetModalOpen: false,
  transferPaletteMenuOpen: false,
  transferScatterOpenByTask: {},
  transferDraftByBlock: {},
  transferFleetDraft: { name: '', seats: '45', plate: '', driver: '', phone: '' },
  transferFleetEditId: null,
  transferFleetDeleteConfirmId: null,
  transferMissingModalOpen: false,
  fieldReportModal: null,
  tripEditModal: null,
  reconcileModal: null,
  syncAlertsOpen: false,
  backfillQueueOpen: false,
  deptDrafts: {},
  editingDeptNodeId: '',

  /* Multi-view Independent Drafts */
  drafts: {
    quickText: '',
    quickOriginalPrompt: '',
    quickOriginalCollapsed: true,
    quickShowOriginalHint: false,
    quickRoute: 'copy', // 'copy' | 'inplace'
    quickStagedFiles: [],
    quickOptimisticFiles: [],
    quickLinkedTodoId: '',
    quickLinkedTodoTitle: '',
    isOptimizing: false,

    projectNoteDrafts: {},
    projectOriginalPrompts: {},
    optimizingProjectId: '', // taskId -> string
    projectStagedFiles: {}, // taskId -> staged[]
    projectOptimisticFiles: {}, // taskId -> opt[]
    tweakDrafts: {}, // taskId -> string
  },

  /* Drawer Project Config Form Draft */
  configDrafts: {}, // taskId -> { title, start_at, due_at, workspace_dir, playbook_id, auto_rename_enabled, rename_template, rename_field_regex, session_label, linked_tables, scanned_tables, new_table_path, new_table_role }
  snapshotsByTask: {}, // taskId -> snapshot[]
  loadingSnapshotsTaskId: '',
  confirmRollbackKey: '',
  confirmDeleteTaskId: '',
  auditExpandedByTask: {}, // taskId -> string[]
  auditRawExpanded: {}, // rawKey -> boolean

  /* Modal forms */
  newProjectForm: {
    title: '',
    start_at: '',
    due_at: '',
    workspace_dir: '',
    playbook_id: '',
    auto_rename_enabled: false,
    rename_template: '{部门}{时间}',
    rename_field_regex: '',
    session_label: '',
  },
  settingsForm: {
    base_url: '',
    api_key: '',
    model: 'gpt-4o-mini',
    clear_api_key: false,
    system_prompt: '',
    show_sys_prompt: false,
    testing: false,
    testResult: null, // { ok, latency_ms, reply, error }
  },
  tplFormOpen: false,
  pbFormOpen: false,
  tplForm: {
    id: '',
    name: '',
    content: '',
  },
  editingPlaybookId: '',
  confirmDeletePbId: '',
  pbForm: {
    name: '',
    template_path: '',
    keywords: '',
    guardrail: '',
    steps: '',
  },

  filePickerTargetTaskId: null, // null -> quick composer, string -> projectId
  archiveTab: 'quick', // 'quick' | 'project'
  textareaHeights: loadTextareaHeights(), // { quick?: number, project?: number }
};

export function loadTextareaHeights() {
  try {
    const raw = localStorage.getItem('zywoo_ta_heights_v1');
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') return parsed;
    }
  } catch {
    // ignore storage errors in sandboxed iframes
  }
  return {};
}

export function loadSidebarCollapsed() {
  try {
    return localStorage.getItem('zywoo_sb_collapsed_v1') === '1';
  } catch {
    return false;
  }
}
export function toggleSidebarCollapsed() {
  state.sidebarCollapsed = !state.sidebarCollapsed;
  try {
    localStorage.setItem('zywoo_sb_collapsed_v1', state.sidebarCollapsed ? '1' : '0');
  } catch {
    // ignore
  }
}

export function loadSidebarWidth() {
  try {
    const n = Number(localStorage.getItem('zywoo_sb_width_v1'));
    if (Number.isFinite(n) && n >= 176 && n <= 340) return Math.round(n);
  } catch {
    // ignore
  }
  return 232;
}
export function saveSidebarWidth(px) {
  const w = Math.max(176, Math.min(340, Math.round(Number(px) || 232)));
  state.sidebarWidth = w;
  try {
    localStorage.setItem('zywoo_sb_width_v1', String(w));
  } catch {
    // ignore
  }
  return w;
}

export function loadRoomPoolWidth() {
  try {
    const n = Number(localStorage.getItem('zywoo_rm2_pool_w_v1'));
    if (Number.isFinite(n) && n >= 164 && n <= 360) return Math.round(n);
  } catch {
    // ignore
  }
  return 216;
}
export function saveRoomPoolWidth(px) {
  const w = Math.max(164, Math.min(360, Math.round(Number(px) || 216)));
  state.roomPoolWidth = w;
  try {
    localStorage.setItem('zywoo_rm2_pool_w_v1', String(w));
  } catch {
    // ignore
  }
  return w;
}

export function loadProjSummaryDefaultExpanded() {
  try {
    return localStorage.getItem('zywoo_proj_summary_default_expanded_v1') === '1';
  } catch {
    return false;
  }
}
export function toggleProjSummaryDefaultExpanded() {
  state.projSummaryDefaultExpanded = !state.projSummaryDefaultExpanded;
  try {
    localStorage.setItem(
      'zywoo_proj_summary_default_expanded_v1',
      state.projSummaryDefaultExpanded ? '1' : '0',
    );
  } catch {
    // ignore
  }
  return state.projSummaryDefaultExpanded;
}
export function resetProjectTransientViewState() {
  state.projSelectedNodeByTask = {};
  state.projSummaryExpandedOverride = {};
}
export function saveTextareaHeight(key, heightPx) {
  if (!key || !Number.isFinite(heightPx) || heightPx < 48 || heightPx > 480) return;
  const rounded = Math.round(heightPx);
  if (state.textareaHeights[key] === rounded) return;
  state.textareaHeights[key] = rounded;
  try {
    localStorage.setItem('zywoo_ta_heights_v1', JSON.stringify(state.textareaHeights));
  } catch {
    // ignore
  }
}

/* Global Chinese IME Composition Lock */
export const imeGuard = {
  composing: false,
  pendingRender: false,
};

export let lastSnapshotSig = '';
export function getSnapshotSig() {
  return lastSnapshotSig;
}
export function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
export function baseName(p) {
  const s = String(p || '').replace(/\\/g, '/');
  const idx = s.lastIndexOf('/');
  return idx >= 0 ? s.slice(idx + 1) : s;
}
export function todayIso() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}
export function formatBytes(bytes) {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}
export function formatElapsed(isoStr) {
  if (!isoStr) return '00:00';
  const ts = Date.parse(isoStr);
  if (Number.isNaN(ts)) return '00:00';
  const sec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  const mm = String(Math.floor(sec / 60)).padStart(2, '0');
  const ss = String(sec % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}
export function getDueDisplay(dueStr, isDone = false) {
  const s = String(dueStr || '').trim();
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:\s+(\d{2}:\d{2}))?$/.exec(s);
  if (!m) return null;

  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  const timePart = m[4] || '';
  const mm = m[2];
  const dd = m[3];
  const yy = String(year).slice(-2);

  const now = new Date();
  const todayMidnight = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const dueMidnight = new Date(year, month - 1, day).getTime();
  const diffDays = Math.round((dueMidnight - todayMidnight) / 86400000);
  const crossYear = year !== now.getFullYear();

  if (isDone) {
    return { label: crossYear ? `${yy}-${mm}-${dd}` : `${mm}-${dd}`, cls: 'due-calm' };
  }
  if (diffDays < 0) {
    return { label: `逾期 ${Math.abs(diffDays)}d`, cls: 'due-urgent' };
  }
  if (diffDays === 0) {
    return { label: timePart ? `今天 ${timePart}` : '今天', cls: 'due-urgent' };
  }
  if (diffDays === 1) {
    return { label: timePart ? `明天 ${timePart}` : '明天', cls: 'due-soon' };
  }
  if (diffDays <= 7) {
    return { label: timePart ? `${mm}-${dd} ${timePart}` : `${mm}-${dd}`, cls: 'due-near' };
  }
  return { label: crossYear ? `${yy}-${mm}-${dd}` : `${mm}-${dd}`, cls: 'due-calm' };
}
export function formatRemindLabel(remindAt) {
  const raw = String(remindAt || '').trim();
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(raw);
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  const timePart = m[4];
  const now = new Date();
  const remMs = Date.parse(`${m[1]}-${m[2]}-${m[3]}T${timePart}:00`);
  const todayMidnight = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const remMidnight = new Date(year, month - 1, day).getTime();
  const diffDays = Math.round((remMidnight - todayMidnight) / 86400000);
  const isDue = !Number.isNaN(remMs) && remMs <= Date.now();
  let dayLabel = `${m[2]}-${m[3]}`;
  if (diffDays === 0) dayLabel = '今天';
  else if (diffDays === 1) dayLabel = '明天';
  else if (diffDays === -1) dayLabel = '昨天';
  return {
    label: `${dayLabel} ${timePart}`,
    isDue,
  };
}
export function getUrlDomain(url) {
  try {
    const u = new URL(String(url || '').trim());
    return u.hostname.replace(/^www\./, '') || url;
  } catch {
    return String(url || '').slice(0, 32);
  }
}
export function buildDiscussionPreview(todo) {
  if (!todo) return '';
  const parts = [`主题：${todo.title || ''}`];
  if (todo.body) parts.push(`\n详细记录：\n${todo.body}`);
  if (Array.isArray(todo.links) && todo.links.length > 0) {
    parts.push(`\n相关链接：\n${todo.links.map((u) => `- ${u}`).join('\n')}`);
  }
  return parts.join('\n').trim();
}
export function calcCycleProgress(startAt, dueAt) {
  const sMatch = /^(\d{4}-\d{2}-\d{2})/.exec(String(startAt || '').trim());
  const dMatch = /^(\d{4}-\d{2}-\d{2})/.exec(String(dueAt || '').trim());
  if (!sMatch || !dMatch) return null;
  const startMs = Date.parse(`${sMatch[1]}T00:00:00`);
  const endMs = Date.parse(`${dMatch[1]}T23:59:59`);
  if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs <= startMs) return null;
  const nowMs = Date.now();
  const pct = Math.max(4, Math.min(100, Math.round(((nowMs - startMs) / (endMs - startMs)) * 100)));
  const overdue = nowMs > endMs;
  const daysLeft = Math.ceil((endMs - nowMs) / 86400000);
  return {
    pct,
    overdue,
    label: overdue ? `超期 ${Math.abs(daysLeft)} 天` : daysLeft <= 1 ? '即将截止' : `余 ${daysLeft} 天`,
    rangeText: `${sMatch[1].slice(5)} ~ ${dMatch[1].slice(5)}`,
  };
}
export function renderRenamePreviewLocal(template, projectTitle = '', sampleDept = '公益三部一局', origName = '报名表.xlsx') {
  const tpl = String(template || '').trim() || '{部门}{时间}';
  const d = new Date();
  const yy = String(d.getFullYear()).slice(-2);
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  const hh = String(d.getHours()).padStart(2, '0');
  const mi = String(d.getMinutes()).padStart(2, '0');
  const cleanOrig = String(origName || '报名表.xlsx').replace(/\.[^.]+$/, '') || '报名表';
  const cleanProj = String(projectTitle || '项目').replace(/[<>:"/\\|?*\s]+/g, '') || '项目';
  const map = {
    '时间': `${yy}${mm}${dd}${hh}${mi}`,
    '日期': `${yy}${mm}${dd}`,
    '原名': cleanOrig,
    '项目': cleanProj,
    '部门': sampleDept || '公益三部一局',
  };
  const stem = tpl.replace(/\{([^{}]+)\}/g, (_, k) => {
    const key = String(k || '').trim();
    if (map[key]) return map[key];
    const colM = key.match(/^(?:第\s*)?([A-Za-z]{1,2})\s*列$|^列\s*([A-Za-z]{1,2})$/);
    if (colM) {
      const colName = (colM[1] || colM[2] || '').toUpperCase();
      return `${colName}列值`;
    }
    return `[${key}]`;
  }).replace(/[<>:"/\\|?*]+/g, '').trim();
  return `${stem || cleanOrig}.xlsx`;
}
export function getTask(taskId) {
  return state.tasks.find((t) => t.id === taskId) || null;
}
export function getPlaybook(pbId) {
  return state.playbooks.find((p) => p.id === pbId) || null;
}
export function getTaskMode(task) {
  if (!task) return 'personal';
  if (task.task_mode) return task.task_mode;
  if (task.playbook_id || task.workspace_dir || (task.linked_tables && task.linked_tables.length) || task.force_dedicated) {
    return 'dedicated';
  }
  const tl = Array.isArray(task.timeline) ? task.timeline : [];
  if (task.force_quick || task.linked_todo_id || tl.some((n) => n.kind === 'file')) {
    return 'quick';
  }
  return 'personal';
}
export function getProjects() {
  return state.tasks.filter((t) => getTaskMode(t) === 'dedicated' && t.status !== 'done');
}
export function getArchivedProjects() {
  return state.tasks.filter((t) => getTaskMode(t) === 'dedicated' && t.status === 'done');
}
export function getQuickTasks() {
  return state.tasks.filter((t) => getTaskMode(t) === 'quick' && t.status !== 'done');
}
export function getArchivedQuickTasks() {
  return state.tasks.filter((t) => getTaskMode(t) === 'quick' && t.status === 'done');
}
export function getTodoTasks(includeDone = false) {
  return state.tasks.filter((t) => getTaskMode(t) === 'personal' && (includeDone ? t.status === 'done' : t.status !== 'done'));
}
export function getPendingReviewCount() {
  return state.tasks.filter((t) => getTaskMode(t) === 'quick' && t.status === 'review').length;
}
export function syncPageTitle() {
  const n = getPendingReviewCount();
  document.title = n > 0 ? `(${n}) zywoo工作节点 ${APP_VERSION}` : `zywoo工作节点 ${APP_VERSION}`;
}
export function getTaskSummaryPreview(summary) {
  const s = String(summary || '').trim();
  if (!s) return '';
  return s.replace(/\s+/g, ' ');
}
export function getMasterTables(task) {
  const linked = Array.isArray(task?.linked_tables) ? task.linked_tables : [];
  const masters = linked.filter((x) => x.role === 'master');
  if (masters.length > 0) return masters;
  if (task?.master_file) {
    return [{ id: 'tbl_master', path: task.master_file, name: baseName(task.master_file), role: 'master', stats_delta: task.stats_delta || '' }];
  }
  return [];
}
export function applySnapshot(snap) {
  if (!snap || typeof snap !== 'object') return;
  if (Array.isArray(snap.tasks)) {
    const prevMeta = new Map(
      (state.tasks || []).map((t) => [
        t.id,
        {
          vLen: Array.isArray(t.versions) ? t.versions.length : 0,
          summary: String(t.ai_summary || ''),
        },
      ]),
    );
    state.tasks = snap.tasks;
    for (const t of state.tasks) {
      const prev = prevMeta.get(t.id);
      const curVLen = Array.isArray(t.versions) ? t.versions.length : 0;
      const curSummary = String(t.ai_summary || '');
      if (prev && (curVLen > prev.vLen || (curSummary && curSummary !== prev.summary))) {
        delete state.projSelectedNodeByTask[t.id];
      }
      if (Array.isArray(t.conflicts) && t.conflicts.length > 0) {
        for (const c of t.conflicts) {
          if (!state.conflictChoices[c.id]) {
            state.conflictChoices[c.id] = c.option_a || '保留手改';
          }
        }
      }
    }
  }
  if (Array.isArray(snap.playbooks)) {
    state.playbooks = snap.playbooks;
  }
  if (Array.isArray(snap.templates)) {
    state.templates = snap.templates;
  }
  if (snap.lan_access && typeof snap.lan_access === 'object') {
    state.lanAccess = {
      enabled: Boolean(snap.lan_access.enabled),
      accounts: Array.isArray(snap.lan_access.accounts) ? snap.lan_access.accounts : [],
    };
  }
  if (snap.project_hotels && typeof snap.project_hotels === 'object') {
    state.projectHotels = snap.project_hotels;
  }
  if (snap.lan_runtime && typeof snap.lan_runtime === 'object') {
    state.lanRuntime = snap.lan_runtime;
  }
  if (snap.prompt_optimizer && typeof snap.prompt_optimizer === 'object') {
    state.promptOptimizer = snap.prompt_optimizer;
  }
  if (typeof snap.distill_instruction === 'string' && snap.distill_instruction) {
    state.distillInstruction = snap.distill_instruction;
  }
  if (typeof snap.quick_runner_online === 'boolean') {
    state.quickRunnerOnline = snap.quick_runner_online;
  }
  if (snap.quick_runner_batch && typeof snap.quick_runner_batch === 'object') {
    state.quickRunnerBatch = {
      count: Number(snap.quick_runner_batch.count || 0),
      max: Number(snap.quick_runner_batch.max || 5),
      rotated_count: Number(snap.quick_runner_batch.rotated_count || 0),
    };
  }
  if (typeof snap.data_dir === 'string') {
    state.dataDir = snap.data_dir;
  }
  if (Array.isArray(snap.snapshots) && snap.task_id) {
    state.snapshotsByTask[snap.task_id] = snap.snapshots;
  }
  if (Array.isArray(snap.due_reminders)) {
    state.dueReminders = snap.due_reminders;
  }

  // Deep-link view / task navigation
  if (snap.requested_view && ['quick', 'todo', 'project'].includes(snap.requested_view)) {
    state.activeView = snap.requested_view;
  }
  if (snap.requested_task_id) {
    const req = getTask(snap.requested_task_id);
    if (req) {
      const m = getTaskMode(req);
      if (m === 'dedicated') {
        state.activeView = 'project';
        state.activeProjectId = req.id;
      } else if (m === 'quick') {
        state.activeView = 'quick';
        state.drawerOpen = true;
        state.drawerTaskId = req.id;
      } else {
        state.activeView = 'todo';
      }
    }
  }

  if (snap.created_task_id) {
    const created = getTask(snap.created_task_id);
    if (created && getTaskMode(created) === 'dedicated') {
      state.activeView = 'project';
      state.activeProjectId = created.id;
    }
  }

  const activeProjects = getProjects();
  if (state.activeView === 'project' && (!state.activeProjectId || !activeProjects.some((p) => p.id === state.activeProjectId))) {
    state.activeProjectId = activeProjects[0]?.id || '';
    if (!state.activeProjectId) state.activeView = 'quick';
  } else if (!state.activeProjectId && activeProjects.length > 0) {
    state.activeProjectId = activeProjects[0].id;
  }

  if (state.drawerOpen && state.drawerTaskId && !getTask(state.drawerTaskId)) {
    state.drawerOpen = false;
    state.drawerTaskId = '';
  }

  syncPageTitle();
  lastSnapshotSig = JSON.stringify({
    t: state.tasks,
    p: state.playbooks,
    tpl: state.templates,
    po: state.promptOptimizer,
    q: state.quickRunnerOnline,
    qb: state.quickRunnerBatch.count,
    dr: state.dueReminders,
  });
}

/* Toast with optional 5-second Undo Action */
export function showToast(msg, iconName = 'check', opts = {}) {
  const wrap = document.getElementById('toastWrap');
  if (!wrap) return;
  const { undoLabel = '', onUndo = null, duration = undoLabel ? 5000 : 2500 } = opts;
  const el = document.createElement('div');
  el.className = 'toast';
  const msgHtml = `<span class="toast-ico">${icon(iconName)}</span><span class="toast-msg">${esc(msg)}</span>`;
  el.innerHTML = undoLabel && typeof onUndo === 'function'
    ? `${msgHtml}<button type="button" class="toast-undo">${esc(undoLabel)}</button>`
    : msgHtml;

  let dismissed = false;
  const dismiss = () => {
    if (dismissed) return;
    dismissed = true;
    el.style.opacity = '0';
    el.style.transition = 'opacity 0.16s ease';
    setTimeout(() => el.remove(), 180);
  };

  if (undoLabel && typeof onUndo === 'function') {
    el.querySelector('.toast-undo')?.addEventListener('click', async () => {
      dismiss();
      try {
        await onUndo();
      } catch (e) {
        showToast(e?.message || '撤销失败', 'alert');
      }
    });
  }

  wrap.appendChild(el);
  setTimeout(dismiss, duration);
}
export async function copyText(text, toastMsg = '已复制') {
  const val = String(text || '');
  if (!val) return;
  try {
    await navigator.clipboard.writeText(val);
    showToast(toastMsg, 'copy');
  } catch {
    const ta = document.createElement('textarea');
    ta.value = val;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
    showToast(toastMsg, 'copy');
  }
}

function _mdInline(raw) {
  let s = esc(raw);
  s = s.replace(/`([^`]+)`/g, '<code class="md-code">$1</code>');
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  return s;
}

function _splitTableRow(line) {
  let t = line.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|')) t = t.slice(0, -1);
  return t.split('|').map((c) => c.trim());
}

function _isTableSep(line) {
  const t = line.trim();
  if (!t.includes('|') || !t.includes('-')) return false;
  const cells = _splitTableRow(t);
  return cells.length >= 2 && cells.every((c) => /^:?-{2,}:?$/.test(c));
}

export function renderMarkdownLite(rawText) {
  const src = String(rawText || '').replace(/\r\n?/g, '\n').trim();
  if (!src) return '';
  const lines = src.split('\n');
  const out = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) {
      i += 1;
      continue;
    }

    // Markdown table: header row + separator row
    if (trimmed.includes('|') && i + 1 < lines.length && _isTableSep(lines[i + 1])) {
      const headers = _splitTableRow(trimmed);
      const aligns = _splitTableRow(lines[i + 1]).map((c) => {
        if (c.startsWith(':') && c.endsWith(':')) return 'center';
        if (c.endsWith(':')) return 'right';
        return 'left';
      });
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].trim().includes('|') && !lines[i].trim().startsWith('```')) {
        bodyRows.push(_splitTableRow(lines[i]));
        i += 1;
      }
      const thead = headers
        .map((h, idx) => `<th style="text-align:${aligns[idx] || 'left'}">${_mdInline(h)}</th>`)
        .join('');
      const tbody = bodyRows
        .map((r) => {
          const first = String(r[0] || '');
          const isTotal = /^(合计|总计|小计|汇总)/.test(first);
          const tds = headers
            .map((_, idx) => {
              const cellVal = r[idx] !== undefined ? r[idx] : '';
              const isNum = /^[+\-±]?\d+(?:[.,/]\d+)*(?:人|条|个|%)?$/.test(cellVal);
              const al = aligns[idx] || (isNum ? 'right' : 'left');
              return `<td class="${isNum ? 'tabular' : ''}" style="text-align:${al}">${_mdInline(cellVal)}</td>`;
            })
            .join('');
          return `<tr class="${isTotal ? 'is-total' : ''}">${tds}</tr>`;
        })
        .join('');
      out.push(`<div class="md-table-wrap"><table class="md-table"><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table></div>`);
      continue;
    }

    // Compact heading
    const hm = trimmed.match(/^#{1,4}\s+(.+)$/);
    if (hm) {
      out.push(`<div class="md-heading">${_mdInline(hm[1])}</div>`);
      i += 1;
      continue;
    }

    // Unordered list
    if (/^[-*•]\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(`<li>${_mdInline(lines[i].trim().replace(/^[-*•]\s+/, ''))}</li>`);
        i += 1;
      }
      out.push(`<ul class="md-list">${items.join('')}</ul>`);
      continue;
    }

    // Ordered list
    if (/^\d+[.)、]\s+/.test(trimmed)) {
      const items = [];
      while (i < lines.length && /^\d+[.)、]\s+/.test(lines[i].trim())) {
        items.push(`<li>${_mdInline(lines[i].trim().replace(/^\d+[.)、]\s+/, ''))}</li>`);
        i += 1;
      }
      out.push(`<ol class="md-list is-ordered">${items.join('')}</ol>`);
      continue;
    }

    // Normal paragraph (merge consecutive plain lines)
    const para = [];
    while (i < lines.length) {
      const cur = lines[i].trim();
      if (!cur) break;
      if (/^#{1,4}\s+/.test(cur) || /^[-*•]\s+/.test(cur) || /^\d+[.)、]\s+/.test(cur)) break;
      if (cur.includes('|') && i + 1 < lines.length && _isTableSep(lines[i + 1])) break;
      para.push(_mdInline(cur));
      i += 1;
    }
    if (para.length) {
      out.push(`<p class="md-p">${para.join('<br/>')}</p>`);
    }
  }

  return `<div class="md-body">${out.join('')}</div>`;
}

export function isLanGuest() {
  return Boolean(state.isStandaloneWeb && state.auth && !state.auth.isAdmin);
}

export function getSubTabPerm(subtab) {
  if (!isLanGuest()) return 'edit';
  const perms = state.auth?.account?.permissions || {};
  return String(perms[subtab] || 'none').toLowerCase();
}

export function canEditSubTab(subtab) {
  return getSubTabPerm(subtab) === 'edit';
}

export function getAllowedHotelIds() {
  if (!isLanGuest()) return null;
  const list = state.auth?.account?.allowed_hotels;
  if (!Array.isArray(list) || list.length === 0) return null;
  return new Set(list.map((x) => String(x || '').trim()).filter(Boolean));
}

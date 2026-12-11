import { icon } from '../icons.js';
import {calcCycleProgress, esc, getArchivedProjects, getArchivedQuickTasks, getPendingReviewCount, getProjects, getQuickTasks, getSubTabPerm, getTodoTasks, isLanGuest, state, APP_VERSION } from '../state.js';

const SUB_ICONS = {
  overview: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`,
  trips: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"/></svg>`,
  transfers: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M8 6v6"/><path d="M15 6v6"/><path d="M2 12h19.6"/><path d="M18 18h3s.5-1.7.8-2.8c.1-.4.2-.8.2-1.2 0-.4-.1-.8-.2-1.2l-1.4-5C20.1 6.8 19.1 6 18 6H4a2 2 0 0 0-2 2v10h3"/><circle cx="7" cy="18" r="2"/><path d="M9 18h5"/><circle cx="16" cy="18" r="2"/></svg>`,
  rooms: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M2 4v16"/><path d="M2 8h18a2 2 0 0 1 2 2v10"/><path d="M2 17h20"/><path d="M6 8v9"/></svg>`,
  meals: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2"/><path d="M7 2v20"/><path d="M21 15V2v0a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3Zm0 0v7"/></svg>`,
};

export const THEME_PRESETS = [
  { id: 'obsidian', scheme: 'dark', name: '黑曜石 · 战术琥珀', sub: 'Matte Obsidian', bg: '#0e0f11', accent: '#f59e0b' },
  { id: 'cobalt', scheme: 'dark', name: '冷石深灰 · 电钴蓝', sub: 'Deep Slate', bg: '#0b0d11', accent: '#3b82f6' },
  { id: 'sage', scheme: 'dark', name: '北欧玄武 · 鼠尾草绿', sub: 'Nordic Basalt', bg: '#0e1111', accent: '#10b981' },
  { id: 'caramel', scheme: 'dark', name: '钛度纸墨 · 焦糖铜橙', sub: 'Titanium Paper', bg: '#11100f', accent: '#f97316' },
  { id: 'paper-amber', scheme: 'light', name: '暖纸墨 · 战术黄褐', sub: 'Warm Paper', bg: '#f6f6f4', accent: '#b45309' },
  { id: 'slate-blue', scheme: 'light', name: '冷晶石 · 极客电蓝', sub: 'Cool Slate', bg: '#f8fafc', accent: '#2563eb' },
  { id: 'birch-emerald', scheme: 'light', name: '北欧白桦 · 浅苔翡翠', sub: 'Nordic Birch', bg: '#f7f8f7', accent: '#059669' },
  { id: 'parchment-ochre', scheme: 'light', name: '羊皮稿纸 · 焦糖赭石', sub: 'Parchment Ochre', bg: '#f8f6f0', accent: '#c2410c' },
];

export function renderCycleRingSvg(prog, { isRunning = false, hasConflicts = false } = {}) {
  const r = 5.5;
  const c = 2 * Math.PI * r;
  const pct = prog ? Math.max(8, Math.min(100, 100 - prog.pct)) : 0;
  const dashOffset = prog ? (c * (1 - pct / 100)).toFixed(2) : c.toFixed(2);
  const strokeCls = prog?.overdue
    ? 'is-overdue'
    : hasConflicts
      ? 'is-alert'
      : isRunning
        ? 'is-running'
        : prog && prog.pct >= 80
          ? 'is-soon'
          : 'is-normal';

  return `
    <span class="proj-ring-ico ${strokeCls}">
      <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <circle cx="8" cy="8" r="${r}" class="ring-track" stroke-width="1.6" />
        ${prog ? `
          <circle
            cx="8"
            cy="8"
            r="${r}"
            class="ring-arc"
            stroke-width="1.6"
            stroke-linecap="round"
            stroke-dasharray="${c.toFixed(2)}"
            stroke-dashoffset="${dashOffset}"
            transform="rotate(-90 8 8)"
          />
        ` : ''}
        ${isRunning ? '<circle cx="8" cy="8" r="2" class="ring-core-pulse" />' : ''}
        ${!isRunning && hasConflicts ? '<circle cx="8" cy="8" r="2" class="ring-core-alert" />' : ''}
      </svg>
    </span>
  `;
}
export function renderSidebar() {
  const projects = getProjects();
  const quickCount = getQuickTasks().length;
  const reviewCount = getPendingReviewCount();
  const todoCount = getTodoTasks(false).length;
  const dueRemindCount = (state.dueReminders || []).length;
  const archivedCount = getArchivedQuickTasks().length + getArchivedProjects().length;
  const tplCount = (state.templates || []).length;
  const pbCount = (state.playbooks || []).length;
  const onlineProjCount = projects.filter((p) => p.doorbell_online).length;
  const collapsed = Boolean(state.sidebarCollapsed);
  const lanGuest = isLanGuest();
  const curTheme = THEME_PRESETS.find((x) => x.id === state.theme) || THEME_PRESETS[0];

  const projectRows = projects
    .map((p) => {
      const isActive = state.activeView === 'project' && state.activeProjectId === p.id;
      const isRunning = p.status === 'running';
      const hasConflicts = (p.conflicts || []).length > 0;
      const prog = calcCycleProgress(p.start_at, p.due_at);
      const statusHint = isRunning
        ? 'AI 处理中'
        : hasConflicts
          ? '存在冲突待裁决'
          : prog
            ? `${prog.rangeText} · ${prog.label}`
            : (p.doorbell_online ? '专属会话在线' : '专属会话离线');
      const tipText = `${p.title}（${statusHint}）`;

      return `
        <div class="nav-proj-wrap ${isActive ? 'active' : ''}">
          <button
            type="button"
            class="nav-item nav-proj-row ${isActive ? 'active' : ''}"
            data-action="select-project"
            data-id="${esc(p.id)}"
            data-expanded-tip="${esc(statusHint)}"
            data-collapsed-tip="${esc(tipText)}"
            data-tip="${esc(collapsed ? tipText : statusHint)}"
          >
            <span class="nav-ico">${renderCycleRingSvg(prog, { isRunning, hasConflicts: hasConflicts || (p.timeline || []).some((n) => n.needs_dept) })}</span>
            <span class="nav-label">${esc(p.title)}</span>
          </button>
          ${!lanGuest ? `          <button
            type="button"
            class="icon-btn-sm nav-proj-archive"
            data-action="archive-project"
            data-id="${esc(p.id)}"
            data-tip="归档此项目（可在归档库恢复）"
          >
            ${icon('archive')}
          </button>` : ''}
        </div>
        ${isActive && (state.sidebarProjectExpanded?.[p.id] !== false) ? (() => {
          const curSub = state.projectSubTab?.[p.id] || 'overview';
          const lgc = state.logisticsBoards?.[p.id]?.counts;
          const items = [
            { key: 'overview', label: '总览与对话', badge: '', hasDot: false },
            { key: 'trips', label: '航班信息', badge: lgc && lgc.missing_trip > 0 ? `缺 ${lgc.missing_trip}` : '', hasDot: Boolean(lgc && lgc.missing_trip > 0) },
            { key: 'transfers', label: '接送机', badge: '', hasDot: false },
            { key: 'rooms', label: '住宿分房', badge: lgc && lgc.unassigned_room > 0 ? `待分 ${lgc.unassigned_room}` : '', hasDot: Boolean(lgc && lgc.unassigned_room > 0) },
            { key: 'meals', label: '用餐排桌', badge: '', hasDot: false },
          ].filter((it) => !lanGuest || getSubTabPerm(it.key) !== 'none').map((it) => {
            if (lanGuest && getSubTabPerm(it.key) === 'read' && !it.badge) {
              return { ...it, badge: '只读' };
            }
            return it;
          });
          return `
            <div class="sb-proj-subnav">
              ${items.map((it) => `
                <button
                  type="button"
                  class="sb-proj-subitem ${curSub === it.key ? 'is-active' : ''}"
                  data-action="set-project-subtab"
                  data-id="${esc(p.id)}"
                  data-subtab="${it.key}"
                  data-tip="${collapsed ? esc(it.badge ? `${it.label}（${it.badge}）` : it.label) : ''}"
                >
                  <span class="sb-sub-ico">${SUB_ICONS[it.key]}${it.hasDot ? '<i class="sb-sub-dot"></i>' : ''}</span>
                  <span class="sb-sub-label">${it.label}</span>
                  ${it.badge ? `<span class="sb-sub-badge tabular">${it.badge}</span>` : ''}
                </button>
              `).join('')}
            </div>
          `;
        })() : ''}
      `;
    })
    .join('');

  const quickCollapsedTip = `快捷处理${reviewCount > 0 ? `（${reviewCount} 项待验收）` : ''}`;
  const suibiCollapsedTip = `载物随笔（${todoCount} 条）`;
  const telemetryTip = state.quickRunnerOnline
    ? `快办守护在线（本班 ${state.quickRunnerBatch.count}/${state.quickRunnerBatch.max}），长期项目专席在线 ${onlineProjCount}/${projects.length}`
    : '快办会话当前离线 · 点击复制静默守护接入指令';

  return `
    ${state.mobileNavOpen ? `<div class="sb-mobile-backdrop" data-action="close-mobile-nav"></div>` : ''}
    <aside class="sidebar ${collapsed ? 'is-collapsed' : ''} ${state.mobileNavOpen ? 'mobile-open' : ''}"${!collapsed && state.sidebarWidth ? ` style="width:${state.sidebarWidth}px"` : ''}>
      <div class="sb-header">
        <div class="sb-brand" data-tip="zywoo工作节点 ${APP_VERSION}">
          <span class="brand-dot">${icon('nodeLogo')}</span>
          <span class="brand-text">zywoo工作节点</span>
          <span class="brand-ver">${APP_VERSION}</span>
        </div>
        <button
          type="button"
          class="icon-btn sb-collapse-btn"
          id="sbCollapseBtn"
          data-action="toggle-sidebar"
          data-tip="${collapsed ? '展开左侧导航' : '收起左侧导航'}"
        >
          ${collapsed ? icon('panelLeftOpen') : icon('panelLeftClose')}
        </button>
      </div>

      <div class="sb-scroll">
        ${!lanGuest ? `
        <div class="sb-section-head first">
          <span>AI 工作台</span>
        </div>

        <button
          type="button"
          class="nav-item nav-quick ${state.activeView === 'quick' ? 'active' : ''}"
          data-action="switch-view"
          data-view="quick"
          data-expanded-tip=""
          data-collapsed-tip="${esc(quickCollapsedTip)}"
          data-tip="${collapsed ? esc(quickCollapsedTip) : ''}"
        >
          <span class="nav-ico">${icon('zap')}${reviewCount > 0 ? '<span class="nav-ico-dot is-ready"></span>' : ''}</span>
          <span class="nav-label">快捷处理</span>
          <span class="nav-trail">
            ${reviewCount > 0
              ? `<span class="nav-count-quiet is-ready tabular" data-tip="${reviewCount} 项待验收">${reviewCount}</span>`
              : (quickCount > 0 ? `<span class="nav-count-quiet tabular">${quickCount}</span>` : '')}
          </span>
        </button>

        <div class="sb-rail-sep" aria-hidden="true"></div>
        ` : ''}

        <div class="sb-section-head sb-proj-head ${lanGuest ? 'first' : ''}">
          <span>长期项目</span>
          ${!lanGuest ? `
          <button type="button" class="icon-btn-sm sb-add-proj" data-action="open-new-project" data-tip="新建长期项目">
            ${icon('plus')}
          </button>
          ` : ''}
        </div>

        <div class="sb-proj-list">
          ${projectRows || '<div class="sb-empty-hint">暂无活跃项目</div>'}
        </div>

${!lanGuest ? `
        <div class="sb-group-sep" aria-hidden="true"></div>

        <div class="sb-personal">
          <div class="sb-section-head personal-head">
            <span>个人随记</span>
          </div>
          <button
            type="button"
            class="nav-item nav-suibi ${state.activeView === 'todo' ? 'active' : ''}"
            data-action="switch-view"
            data-view="todo"
            data-expanded-tip=""
            data-collapsed-tip="${esc(suibiCollapsedTip)}"
            data-tip="${collapsed ? esc(suibiCollapsedTip) : ''}"
          >
            <span class="nav-ico">${icon('feather')}${dueRemindCount > 0 ? '<span class="nav-ico-dot"></span>' : ''}</span>
            <span class="nav-label">载物随笔</span>
            <span class="nav-trail">
              ${dueRemindCount > 0
                ? `<span class="nav-count-quiet is-alert tabular" data-tip="${dueRemindCount} 条提醒已到点">${dueRemindCount}</span>`
                : (todoCount > 0 ? `<span class="nav-count-quiet tabular">${todoCount}</span>` : '')}
            </span>
          </button>
        </div>

        <div class="sb-group-sep" aria-hidden="true"></div>

        <div class="sb-resources">
          <div class="sb-section-head personal-head">
            <span>资源库</span>
          </div>
          <button
            type="button"
            class="nav-item nav-res-item"
            data-action="open-modal"
            data-modal="archive"
            data-expanded-tip=""
            data-collapsed-tip="历史归档（${archivedCount}）"
            data-tip="${collapsed ? `历史归档（${archivedCount}）` : ''}"
          >
            <span class="nav-ico">${icon('archive')}</span>
            <span class="nav-label">历史归档</span>
            <span class="nav-trail">
              ${archivedCount > 0 ? `<span class="nav-count-quiet tabular">${archivedCount}</span>` : ''}
            </span>
          </button>
          <button
            type="button"
            class="nav-item nav-res-item"
            data-action="open-modal"
            data-modal="templates"
            data-expanded-tip=""
            data-collapsed-tip="短词模板（${tplCount}）"
            data-tip="${collapsed ? `短词模板（${tplCount}）` : ''}"
          >
            <span class="nav-ico">${icon('sliders')}</span>
            <span class="nav-label">短词模板</span>
            <span class="nav-trail">
              ${tplCount > 0 ? `<span class="nav-count-quiet tabular">${tplCount}</span>` : ''}
            </span>
          </button>
          <button
            type="button"
            class="nav-item nav-res-item"
            data-action="open-modal"
            data-modal="playbooks"
            data-expanded-tip=""
            data-collapsed-tip="经验规范（${pbCount}）"
            data-tip="${collapsed ? `经验规范（${pbCount}）` : ''}"
          >
            <span class="nav-ico">${icon('layers')}</span>
            <span class="nav-label">经验规范</span>
            <span class="nav-trail">
              ${pbCount > 0 ? `<span class="nav-count-quiet tabular">${pbCount}</span>` : ''}
            </span>
          </button>
        </div>
      </div>

      <div class="sb-telemetry-wrap">
        <button
          type="button"
          class="sb-telemetry ${state.quickRunnerOnline ? 'is-online' : 'is-offline'}"
          data-action="${state.quickRunnerOnline ? 'switch-view' : 'copy-connect-quick'}"
          data-view="quick"
          data-tip="${esc(telemetryTip)}"
        >
          <span class="telemetry-dot ${state.quickRunnerOnline ? 'is-online' : ''}"></span>
          <span class="telemetry-label">${state.quickRunnerOnline ? `守护在线 · ${state.quickRunnerBatch.count}/${state.quickRunnerBatch.max}` : '守护离线 · 点击接入'}</span>
          <span class="telemetry-meta tabular">${onlineProjCount}/${projects.length}</span>
        </button>
      </div>
      ` : ''}

      <div class="sb-footer">
        <div class="theme-menu-anchor">
          <button
            type="button"
            class="theme-swatch-btn ${state.themeMenuOpen ? 'is-open' : ''}"
            id="themeToggleBtn"
            data-action="toggle-theme-menu"
            data-tip="配色方案：${esc(curTheme.name)}"
          >
            <span class="swatch-dot" style="background:${curTheme.bg};">
              <span class="swatch-dot-core" style="background:${curTheme.accent};"></span>
            </span>
          </button>
          ${state.themeMenuOpen ? `
            <div class="theme-popover" role="menu" aria-label="配色方案">
              <div class="theme-pop-group">深色模式</div>
              ${THEME_PRESETS.filter((tp) => tp.scheme === 'dark').map((tp) => `
                <button
                  type="button"
                  class="theme-opt ${curTheme.id === tp.id ? 'active' : ''}"
                  data-action="select-theme"
                  data-theme-id="${tp.id}"
                >
                  <span class="swatch-dot" style="background:${tp.bg};">
                    <span class="swatch-dot-core" style="background:${tp.accent};"></span>
                  </span>
                  <span class="theme-opt-info">
                    <span class="theme-opt-name">${esc(tp.name)}</span>
                    <span class="theme-opt-sub">${esc(tp.sub)}</span>
                  </span>
                  ${curTheme.id === tp.id ? `<span class="theme-opt-chk">${icon('checkSm')}</span>` : ''}
                </button>
              `).join('')}
              <div class="theme-pop-group has-sep">浅色模式</div>
              ${THEME_PRESETS.filter((tp) => tp.scheme === 'light').map((tp) => `
                <button
                  type="button"
                  class="theme-opt ${curTheme.id === tp.id ? 'active' : ''}"
                  data-action="select-theme"
                  data-theme-id="${tp.id}"
                >
                  <span class="swatch-dot" style="background:${tp.bg};">
                    <span class="swatch-dot-core" style="background:${tp.accent};"></span>
                  </span>
                  <span class="theme-opt-info">
                    <span class="theme-opt-name">${esc(tp.name)}</span>
                    <span class="theme-opt-sub">${esc(tp.sub)}</span>
                  </span>
                  ${curTheme.id === tp.id ? `<span class="theme-opt-chk">${icon('checkSm')}</span>` : ''}
                </button>
              `).join('')}
            </div>
          ` : ''}
        </div>
        ${!state.isStandaloneWeb ? `
          <button type="button" class="icon-btn" data-action="open-local-web" data-tip="在浏览器中全屏打开（共享本地实时数据）">
            ${icon('external')}
          </button>
        ` : ''}
        ${!lanGuest ? `
          <button type="button" class="icon-btn" data-action="open-modal" data-modal="settings" data-tip="工作台设置（含局域网共享与权限）">
            ${icon('settings')}
          </button>
        ` : `
          <div class="lan-user-chip" title="${esc(state.auth?.account?.display_name || state.auth?.account?.username || '协作者')}">
            <span class="lan-user-name">${esc(state.auth?.account?.display_name || state.auth?.account?.username || '协作者')}</span>
            <button type="button" class="icon-btn-sm" data-action="lan-logout" data-tip="${state.auth?.isLocal ? '退出预览并返回本机管理员' : '退出登录'}">${icon('close')}</button>
          </div>
        `}
      </div>
      <div class="sb-resize-handle" data-sb-resize="1" title="拖拽调整侧边栏宽度（双击恢复默认）"></div>
    </aside>

    <header class="mobile-topbar">
      <button type="button" class="icon-btn" data-action="toggle-mobile-nav">${icon('menu')}</button>
      <div class="mobile-tabs">
        ${!lanGuest ? `<button type="button" class="m-tab ${state.activeView === 'quick' ? 'active' : ''}" data-action="switch-view" data-view="quick">快捷${reviewCount > 0 ? ` (${reviewCount})` : ''}</button>` : ''}
        ${projects.length > 0 ? `<button type="button" class="m-tab ${state.activeView === 'project' ? 'active' : ''}" data-action="select-project" data-id="${esc(state.activeProjectId || projects[0].id)}">项目</button>` : ''}
        ${!lanGuest ? `<button type="button" class="m-tab ${state.activeView === 'todo' ? 'active' : ''}" data-action="switch-view" data-view="todo">随笔</button>` : ''}
      </div>
      <div class="mobile-actions">
        ${!state.isStandaloneWeb ? `<button type="button" class="icon-btn" data-action="open-local-web" data-tip="在浏览器中全屏打开">${icon('external')}</button>` : ''}
        ${!lanGuest ? `<button type="button" class="icon-btn" data-action="open-modal" data-modal="settings">${icon('settings')}</button>` : `<button type="button" class="icon-btn" data-action="lan-logout" data-tip="退出登录">${icon('close')}</button>`}
      </div>
    </header>
  `;
}

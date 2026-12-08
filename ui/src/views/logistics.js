import { icon } from '../icons.js';
import { esc, state } from '../state.js';

const DEFAULT_COLORS = {
  agent_pending: '#38bdf8',
  human_edited: '#f59e0b',
  conflict: '#ef4444',
};

function getColors(board) {
  return { ...DEFAULT_COLORS, ...(board?.colors || {}) };
}

function stateBorderStyle(reviewState, hasConflict, colors) {
  if (hasConflict) return `border-left: 3px solid ${colors.conflict};`;
  if (reviewState === 'human_edited') return `border-left: 3px solid ${colors.human_edited};`;
  if (reviewState === 'agent_pending') return `border-left: 3px solid ${colors.agent_pending};`;
  return '';
}

function stateDot(reviewState, hasConflict, colors, tipText = '') {
  if (hasConflict) return `<span class="lg-dot" style="background:${colors.conflict}" data-tip="${esc(tipText || '规则检出冲突/异常')}"></span>`;
  if (reviewState === 'human_edited') return `<span class="lg-dot" style="background:${colors.human_edited}" data-tip="人工微调已锁定"></span>`;
  if (reviewState === 'agent_pending') return `<span class="lg-dot" style="background:${colors.agent_pending}" data-tip="AGY 刚整理待过目"></span>`;
  return `<span class="lg-dot is-ok" data-tip="已确认"></span>`;
}

function buildTransferWechatText(tf, guestMap, tripMap) {
  const dirLabel = tf.direction === 'pickup' ? '接机' : '送机';
  const lines = [
    `【${dirLabel}通知 · ${tf.label || tf.transfer_id}】`,
    tf.depart_time ? `发车时间：${tf.depart_time}` : '',
    tf.pickup_point ? `集合地点：${tf.pickup_point}` : '',
    tf.driver_name || tf.driver_phone ? `司机：${tf.driver_name || ''} ${tf.driver_phone || ''}`.trim() : '',
    '乘车名单：',
  ].filter(Boolean);
  for (const sl of (tf.slots || [])) {
    if (sl.type === 'placeholder') {
      lines.push(`- [${sl.label || '预留占位'}]`);
      continue;
    }
    const g = guestMap[sl.guest_id] || {};
    const tr = tripMap[sl.guest_id] || {};
    const extra = [tr.transport_no, tr.trip_time || tr.eta, g.mobile].filter(Boolean).join(' · ');
    lines.push(`- ${g.name || sl.guest_id}${extra ? `（${extra}）` : ''}`);
  }
  return lines.join('\n');
}

function renderDomainInputBar(project, activeTab) {
  const isRunning = project.status === 'running';
  const draft = state.logisticsNoteDrafts?.[`${project.id}:${activeTab}`] || '';
  const staged = state.drafts.projectStagedFiles?.[project.id] || [];
  const placeholderMap = {
    trips: '粘贴零碎航班微信文字，或附机票截图，直接发给 AGY 规范入库…',
    rooms: '输入特殊合住/单住/房号要求（如：A和B住一屋），直接发给 AGY 整理…',
    meals: '输入用餐/忌口/排桌要求，直接发给 AGY 整理…',
  };
  return `
    <div class="lg-composer" data-drop-zone="project" data-task-id="${esc(project.id)}">
      ${staged.length > 0 ? `
        <div class="lg-staged-row">
          ${staged.map((sf, idx) => `
            <span class="file-chip">
              <span class="file-chip-ico">${icon('sheet')}</span>
              <span class="file-chip-name">${esc(sf.preview_name || sf.orig_name)}</span>
              <button type="button" class="chip-x" data-action="proj-unstage" data-id="${esc(project.id)}" data-idx="${idx}">${icon('close')}</button>
            </span>
          `).join('')}
        </div>
      ` : ''}
      <div class="lg-composer-row">
        <button type="button" class="icon-btn" data-action="pick-files" data-target="${esc(project.id)}" data-tip="添加截图或表格">${icon('paperclip')}</button>
        <input
          type="text"
          class="lg-composer-input"
          data-lg-note-key="${esc(project.id)}:${esc(activeTab)}"
          value="${esc(draft)}"
          placeholder="${esc(placeholderMap[activeTab] || placeholderMap.trips)}"
        />
        <button type="button" class="btn-primary" ${isRunning ? 'disabled' : ''} data-action="dispatch-logistics-note" data-id="${esc(project.id)}" data-tab="${esc(activeTab)}">
          ${isRunning ? `${icon('loader')} <span>运行</span>` : `${icon('send')} <span>发送</span>`}
        </button>
      </div>
    </div>
  `;
}

export function renderLogisticsSubView(project, activeTab) {
  const board = state.logisticsBoards?.[project.id];
  if (!board) {
    return `
      <div class="lg-loading-card">
        <span>正在加载保障台账…</span>
        <button type="button" class="btn-secondary btn-xs" data-action="reload-logistics-board" data-id="${esc(project.id)}">刷新</button>
      </div>
    `;
  }

  const colors = getColors(board);
  const counts = board.counts || {};
  const guests = Array.isArray(board.guests) ? board.guests : [];
  const trips = Array.isArray(board.trips) ? board.trips : [];
  const transfers = Array.isArray(board.transfers) ? board.transfers : [];
  const rooms = Array.isArray(board.rooms) ? board.rooms : [];
  const meals = Array.isArray(board.meals) ? board.meals : [];
  const conflicts = Array.isArray(board.conflicts) ? board.conflicts : [];
  const colorOpen = Boolean(state.logisticsColorOpen);

  const guestMap = {};
  for (const g of guests) guestMap[g.guest_id] = g;
  const arrTripByGuest = {};
  const depTripByGuest = {};
  for (const tr of trips) {
    if (tr.direction === 'departure') depTripByGuest[tr.guest_id] = tr;
    else arrTripByGuest[tr.guest_id] = tr;
  }
  const pickupByGuest = {};
  const dropoffByGuest = {};
  for (const tf of transfers) {
    const tgtMap = tf.direction === 'dropoff' ? dropoffByGuest : pickupByGuest;
    for (const sl of (tf.slots || [])) {
      if (sl.type === 'guest') tgtMap[sl.guest_id] = tf;
    }
  }
  const conflictsByTarget = {};
  for (const c of conflicts) {
    if (!conflictsByTarget[c.target_id]) conflictsByTarget[c.target_id] = [];
    conflictsByTarget[c.target_id].push(c.desc);
  }

  const toolbarHtml = `
    <div class="lg-toolbar">
      <div class="lg-legend-group">
        <button type="button" class="lg-color-trigger" data-action="toggle-logistics-colors" data-tip="点击自定义蓝/黄/红三色标识">
          <span class="lg-dot" style="background:${colors.agent_pending}"></span><span>AGY待过目 ${counts.blue_pending || 0}</span>
          <span class="lg-dot" style="background:${colors.human_edited}"></span><span>人工锁定 ${counts.yellow_locked || 0}</span>
          <span class="lg-dot" style="background:${colors.conflict}"></span><span>规则冲突 ${counts.red_conflicts || 0}</span>
        </button>
        ${colorOpen ? `
          <div class="lg-color-popover">
            <label class="lg-color-item"><span>AGY 整理</span><input type="color" data-lg-color="agent_pending" data-id="${esc(project.id)}" value="${esc(colors.agent_pending)}" /></label>
            <label class="lg-color-item"><span>人工微调</span><input type="color" data-lg-color="human_edited" data-id="${esc(project.id)}" value="${esc(colors.human_edited)}" /></label>
            <label class="lg-color-item"><span>冲突异常</span><input type="color" data-lg-color="conflict" data-id="${esc(project.id)}" value="${esc(colors.conflict)}" /></label>
          </div>
        ` : ''}
      </div>
      <div class="lg-toolbar-actions">
        <button type="button" class="btn-secondary btn-xs" data-action="sync-logistics-guests" data-id="${esc(project.id)}" data-tip="从主汇总表直接同步最新人员">${icon('refresh')} <span>同步</span></button>
        ${(counts.blue_pending || 0) > 0 ? `
          <button type="button" class="btn-primary btn-xs" data-action="approve-logistics-blue" data-id="${esc(project.id)}" data-tip="一键确认全部 AGY 整理项">${icon('check')} <span>通过 ${counts.blue_pending}</span></button>
        ` : ''}
        <button type="button" class="btn-secondary btn-xs" data-action="export-logistics-excel" data-id="${esc(project.id)}" data-kind="all" data-tip="导出派车单/分房表/排桌表 Excel">${icon('external')} <span>导出</span></button>
      </div>
    </div>
  `;

  if (guests.length === 0) {
    return `
      <section class="lg-panel">
        ${toolbarHtml}
        <div class="lg-empty">
          <div class="meta-caption">保障台账暂无人员，点击上方「同步」直接从项目主汇总表导入名单。</div>
        </div>
        ${renderDomainInputBar(project, activeTab)}
      </section>
    `;
  }

  let bodyHtml = '';

  if (activeTab === 'trips') {
    const dir = state.logisticsTripsDir?.[project.id] || 'arrival';
    const filterKey = state.logisticsFilter?.[project.id] || 'all';
    const deptFilter = state.logisticsDeptFilter?.[project.id] || '';
    const dateFilter = state.logisticsDateFilter?.[project.id] || '';
    const searchQ = (state.logisticsSearch?.[project.id] || '').trim().toLowerCase();
    const pageSize = Number(state.logisticsPageSize?.[project.id] || 50);
    const curPage = Math.max(1, Number(state.logisticsPage?.[project.id] || 1));

    const tripMap = dir === 'departure' ? depTripByGuest : arrTripByGuest;
    const tfMap = dir === 'departure' ? dropoffByGuest : pickupByGuest;
    const dirLabel = dir === 'departure' ? '返程' : '去程';
    const tfLabel = dir === 'departure' ? '送机' : '接机';

    const allDepts = Array.from(new Set(guests.map((g) => g.dept || '').filter(Boolean))).sort();
    const allDates = Array.from(new Set(
      Object.values(tripMap).map((tr) => tr.trip_date || '').filter(Boolean)
    )).sort();

    const rows = guests.map((g) => {
      const tr = tripMap[g.guest_id] || null;
      const tf = tfMap[g.guest_id] || null;
      const missingTrip = !tr || !tr.transport_no;
      const missingTransfer = !missingTrip && !tf;
      const isBlue = g.review_state === 'agent_pending' || tr?.review_state === 'agent_pending';
      const isYellow = g.review_state === 'human_edited' || tr?.review_state === 'human_edited';
      const cfMsgs = [
        ...(conflictsByTarget[g.guest_id] || []),
        ...(tf ? (conflictsByTarget[tf.transfer_id] || []) : []),
      ];
      const hasConflict = cfMsgs.length > 0;
      const rowState = isYellow ? 'human_edited' : (isBlue ? 'agent_pending' : 'confirmed');
      return { g, tr, tf, missingTrip, missingTransfer, isBlue, hasConflict, cfTip: cfMsgs.join('；'), rowState };
    });

    const filtered = rows.filter((r) => {
      if (deptFilter && (r.g.dept || '') !== deptFilter) return false;
      if (dateFilter && (r.tr?.trip_date || '') !== dateFilter) return false;
      if (filterKey === 'missing_trip' && !r.missingTrip) return false;
      if (filterKey === 'missing_transfer' && !r.missingTransfer) return false;
      if (filterKey === 'blue' && !r.isBlue) return false;
      if (filterKey === 'conflict' && !r.hasConflict) return false;
      if (searchQ) {
        const hay = `${r.g.name} ${r.g.dept} ${r.tr?.transport_no || ''} ${r.tr?.route || ''} ${r.tr?.remark || ''}`.toLowerCase();
        if (!hay.includes(searchQ)) return false;
      }
      return true;
    });

    const totalFiltered = filtered.length;
    const totalPages = pageSize > 0 ? Math.max(1, Math.ceil(totalFiltered / pageSize)) : 1;
    const safePage = Math.min(curPage, totalPages);
    const pagedRows = pageSize > 0
      ? filtered.slice((safePage - 1) * pageSize, safePage * pageSize)
      : filtered;

    const dirTransfers = transfers.filter((t) => (dir === 'departure' ? t.direction === 'dropoff' : t.direction !== 'dropoff'));

    bodyHtml = `
      <div class="lg-filter-bar">
        <div class="lg-filter-left">
          <div class="lg-dir-switch">
            <button type="button" class="lg-dir-btn ${dir === 'arrival' ? 'is-active' : ''}" data-action="set-logistics-dir" data-id="${esc(project.id)}" data-dir="arrival">去程</button>
            <button type="button" class="lg-dir-btn ${dir === 'departure' ? 'is-active' : ''}" data-action="set-logistics-dir" data-id="${esc(project.id)}" data-dir="departure">返程</button>
          </div>
          <div class="lg-filter-pills">
            <button type="button" class="lg-pill ${filterKey === 'all' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="all">全部 ${rows.length}</button>
            <button type="button" class="lg-pill ${filterKey === 'missing_trip' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="missing_trip">缺${dirLabel} ${rows.filter((x) => x.missingTrip).length}</button>
            <button type="button" class="lg-pill ${filterKey === 'missing_transfer' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="missing_transfer">未派${tfLabel} ${rows.filter((x) => x.missingTransfer).length}</button>
            <button type="button" class="lg-pill ${filterKey === 'blue' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="blue">待过目 ${rows.filter((x) => x.isBlue).length}</button>
            <button type="button" class="lg-pill ${filterKey === 'conflict' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="conflict">有冲突 ${rows.filter((x) => x.hasConflict).length}</button>
          </div>
        </div>
        <div class="lg-filter-right">
          <select class="lg-select" data-lg-dept-id="${esc(project.id)}">
            <option value="">全部部门</option>
            ${allDepts.map((d) => `<option value="${esc(d)}" ${deptFilter === d ? 'selected' : ''}>${esc(d)}</option>`).join('')}
          </select>
          <select class="lg-select" data-lg-date-id="${esc(project.id)}">
            <option value="">全部日期</option>
            ${allDates.map((d) => `<option value="${esc(d)}" ${dateFilter === d ? 'selected' : ''}>${esc(d)}</option>`).join('')}
          </select>
          <input type="text" class="lg-search-input" data-lg-search-id="${esc(project.id)}" value="${esc(state.logisticsSearch?.[project.id] || '')}" placeholder="搜姓名 / 航班号 / 备注…" />
        </div>
      </div>

      <div class="md-table-wrap lg-table-scroll">
        <table class="md-table lg-table is-sticky">
          <thead>
            <tr>
              <th>状态</th>
              <th>姓名</th>
              <th>部门</th>
              <th>${dirLabel}日期</th>
              <th>航班/车次</th>
              <th>时间</th>
              <th>出发-到达</th>
              <th>${tfLabel}安排</th>
              <th>备注</th>
            </tr>
          </thead>
          <tbody>
            ${pagedRows.length ? pagedRows.map((r) => `
              <tr style="${stateBorderStyle(r.rowState, r.hasConflict, colors)}">
                <td>${stateDot(r.rowState, r.hasConflict, colors, r.cfTip)}</td>
                <td><strong>${esc(r.g.name)}</strong></td>
                <td>${esc(r.g.dept || '—')}</td>
                <td class="tabular">${esc(r.tr?.trip_date || '—')}</td>
                <td class="tabular">${r.tr?.transport_no ? esc(r.tr.transport_no) : '<span class="meta-caption">未填</span>'}</td>
                <td class="tabular">${esc(r.tr?.trip_time || '—')}</td>
                <td>${esc(r.tr?.route || r.tr?.terminal || '—')}</td>
                <td>${r.tf ? esc(r.tf.label || r.tf.transfer_id) : '<span class="meta-caption">未派车</span>'}</td>
                <td class="lg-remark-cell">${esc(r.tr?.remark || r.tr?.source_note || '—')}</td>
              </tr>
            `).join('') : `<tr><td colspan="9" class="meta-caption" style="text-align:center;padding:16px;">当前筛选条件下暂无人员</td></tr>`}
          </tbody>
        </table>
      </div>

      <div class="lg-pager">
        <span class="meta-caption tabular">显示 ${pagedRows.length} / 共 ${totalFiltered} 人</span>
        <div class="lg-pager-ctrl">
          <select class="lg-select" data-lg-pagesize-id="${esc(project.id)}">
            <option value="50" ${pageSize === 50 ? 'selected' : ''}>50条/页</option>
            <option value="100" ${pageSize === 100 ? 'selected' : ''}>100条/页</option>
            <option value="0" ${pageSize === 0 ? 'selected' : ''}>全部</option>
          </select>
          ${totalPages > 1 ? `
            <button type="button" class="btn-ghost-xs" ${safePage <= 1 ? 'disabled' : ''} data-action="set-logistics-page" data-id="${esc(project.id)}" data-page="${safePage - 1}">上一页</button>
            <span class="meta-caption tabular">${safePage} / ${totalPages}</span>
            <button type="button" class="btn-ghost-xs" ${safePage >= totalPages ? 'disabled' : ''} data-action="set-logistics-page" data-id="${esc(project.id)}" data-page="${safePage + 1}">下一页</button>
          ` : ''}
        </div>
      </div>

      ${dirTransfers.length > 0 ? `
        <div class="lg-subhead"><span>${tfLabel}车次（${dirTransfers.length}）</span></div>
        <div class="lg-card-grid">
          ${dirTransfers.map((tf) => {
            const hasCf = Boolean(conflictsByTarget[tf.transfer_id]?.length);
            const wxText = buildTransferWechatText(tf, guestMap, tripMap);
            return `
              <div class="lg-card" style="${stateBorderStyle(tf.review_state, hasCf, colors)}">
                <div class="lg-card-head">
                  <div class="lg-card-title">${stateDot(tf.review_state, hasCf, colors, (conflictsByTarget[tf.transfer_id] || []).join('；'))} <span>${esc(tf.label || tf.transfer_id)}</span></div>
                  <span class="meta-caption tabular">${(tf.slots || []).length}/${tf.capacity}</span>
                </div>
                <div class="lg-card-meta">${esc([tf.depart_time, tf.pickup_point, tf.driver_name, tf.driver_phone].filter(Boolean).join(' · ') || '待补充发车信息')}</div>
                <div class="lg-slot-chips">
                  ${(tf.slots || []).map((sl) => sl.type === 'placeholder'
                    ? `<span class="lg-slot-chip is-placeholder">${esc(sl.label)}</span>`
                    : `<span class="lg-slot-chip">${esc(guestMap[sl.guest_id]?.name || sl.guest_id)}</span>`
                  ).join('')}
                </div>
                <div class="lg-card-foot">
                  <button type="button" class="btn-ghost-xs" data-action="copy-transfer-notice" data-text="${esc(wxText)}">复制通知</button>
                </div>
              </div>
            `;
          }).join('')}
        </div>
      ` : ''}
    `;
  } else if (activeTab === 'rooms') {
    bodyHtml = `
      <div class="lg-filter-bar">
        <span class="meta-caption">已排 ${rooms.length} 间 · 待分房 ${counts.unassigned_room || 0} 人（下一步将单独定制多酒店房型配额与拖拽画布）</span>
        <button type="button" class="btn-secondary btn-xs" data-action="auto-assign-logistics" data-id="${esc(project.id)}" data-kind="rooms">${icon('sparkles')} <span>粗排</span></button>
      </div>
      <div class="lg-card-grid">
        ${rooms.length ? rooms.map((rm) => {
          const hasCf = Boolean(conflictsByTarget[rm.room_id]?.length);
          return `
            <div class="lg-card" style="${stateBorderStyle(rm.review_state, hasCf, colors)}">
              <div class="lg-card-head">
                <div class="lg-card-title">${stateDot(rm.review_state, hasCf, colors)} <span>${esc(rm.hotel_name)} · ${esc(rm.room_no || rm.room_type)}</span></div>
                <span class="meta-caption tabular">${(rm.slots || []).length}/${rm.capacity}</span>
              </div>
              <div class="lg-slot-chips">
                ${(rm.slots || []).map((sl) => sl.type === 'placeholder'
                  ? `<span class="lg-slot-chip is-placeholder">${esc(sl.label)}</span>`
                  : `<span class="lg-slot-chip">${esc(guestMap[sl.guest_id]?.name || sl.guest_id)}</span>`
                ).join('')}
              </div>
              ${rm.source_note ? `<div class="lg-card-meta">${esc(rm.source_note)}</div>` : ''}
            </div>
          `;
        }).join('') : `<div class="meta-caption">尚未排房，可点击右上「粗排」或在下方直接向 AGY 发送合住/单住需求。</div>`}
      </div>
    `;
  } else if (activeTab === 'meals') {
    bodyHtml = `
      <div class="lg-filter-bar">
        <span class="meta-caption">已排 ${meals.length} 桌（默认 10 人/桌）</span>
        <button type="button" class="btn-secondary btn-xs" data-action="auto-assign-logistics" data-id="${esc(project.id)}" data-kind="meals">${icon('sparkles')} <span>粗排</span></button>
      </div>
      <div class="lg-card-grid">
        ${meals.length ? meals.map((ml) => {
          const hasCf = Boolean(conflictsByTarget[ml.meal_id]?.length);
          return `
            <div class="lg-card" style="${stateBorderStyle(ml.review_state, hasCf, colors)}">
              <div class="lg-card-head">
                <div class="lg-card-title">${stateDot(ml.review_state, hasCf, colors)} <span>${esc(ml.meal_slot)} · ${esc(ml.table_no || ml.meal_id)}</span></div>
                <span class="meta-caption tabular">${(ml.slots || []).length}/${ml.capacity}</span>
              </div>
              <div class="lg-slot-chips">
                ${(ml.slots || []).map((sl) => sl.type === 'placeholder'
                  ? `<span class="lg-slot-chip is-placeholder">${esc(sl.label)}</span>`
                  : `<span class="lg-slot-chip">${esc(guestMap[sl.guest_id]?.name || sl.guest_id)}</span>`
                ).join('')}
              </div>
              ${ml.source_note ? `<div class="lg-card-meta">${esc(ml.source_note)}</div>` : ''}
            </div>
          `;
        }).join('') : `<div class="meta-caption">尚未排桌，点击右上「粗排」或在下方直接向 AGY 发送排桌/忌口要求。</div>`}
      </div>
    `;
  }

  return `
    <section class="lg-panel">
      ${toolbarHtml}
      ${bodyHtml}
      ${renderDomainInputBar(project, activeTab)}
    </section>
  `;
}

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

function stateDot(reviewState, hasConflict, colors) {
  if (hasConflict) return `<span class="lg-dot" style="background:${colors.conflict}" data-tip="规则检出冲突/异常"></span>`;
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
    const extra = [tr.transport_no, tr.eta, g.mobile].filter(Boolean).join(' · ');
    lines.push(`- ${g.name || sl.guest_id}${extra ? `（${extra}）` : ''}`);
  }
  return lines.join('\n');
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
  const transferByGuest = {};
  for (const tf of transfers) {
    for (const sl of (tf.slots || [])) {
      if (sl.type === 'guest') transferByGuest[sl.guest_id] = tf;
    }
  }
  const conflictTargetSet = new Set(conflicts.map((c) => c.target_id));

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
        <button type="button" class="btn-secondary btn-xs" data-action="sync-logistics-guests" data-id="${esc(project.id)}" data-tip="从主汇总表直接同步最新人员（不限阶段）">${icon('refresh')} <span>同步</span></button>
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
          <div class="meta-caption">保障台账暂无人员，点击上方「同步」直接从项目主汇总表导入名单（测试期不限 L1/L3 阶段）。</div>
        </div>
      </section>
    `;
  }

  let bodyHtml = '';

  if (activeTab === 'trips') {
    const filterKey = state.logisticsFilter?.[project.id] || 'all';
    const searchQ = (state.logisticsSearch?.[project.id] || '').trim().toLowerCase();

    const rows = guests.map((g) => {
      const arr = arrTripByGuest[g.guest_id] || null;
      const dep = depTripByGuest[g.guest_id] || null;
      const tf = transferByGuest[g.guest_id] || null;
      const missingTrip = !arr || !arr.transport_no;
      const missingTransfer = !missingTrip && !tf;
      const isBlue = g.review_state === 'agent_pending' || arr?.review_state === 'agent_pending' || dep?.review_state === 'agent_pending';
      const isYellow = g.review_state === 'human_edited' || arr?.review_state === 'human_edited' || dep?.review_state === 'human_edited';
      const hasConflict = conflictTargetSet.has(g.guest_id) || (tf && conflictTargetSet.has(tf.transfer_id));
      const rowState = isYellow ? 'human_edited' : (isBlue ? 'agent_pending' : 'confirmed');
      return { g, arr, dep, tf, missingTrip, missingTransfer, isBlue, hasConflict, rowState };
    });

    const filtered = rows.filter((r) => {
      if (filterKey === 'missing_trip' && !r.missingTrip) return false;
      if (filterKey === 'missing_transfer' && !r.missingTransfer) return false;
      if (filterKey === 'blue' && !r.isBlue) return false;
      if (filterKey === 'conflict' && !r.hasConflict) return false;
      if (searchQ) {
        const hay = `${r.g.name} ${r.g.dept} ${r.arr?.transport_no || ''} ${r.dep?.transport_no || ''}`.toLowerCase();
        if (!hay.includes(searchQ)) return false;
      }
      return true;
    });

    const tripConflicts = conflicts.filter((c) => c.module === 'trips' || c.module === 'transfers');

    bodyHtml = `
      <div class="lg-filter-bar">
        <div class="lg-filter-pills">
          <button type="button" class="lg-pill ${filterKey === 'all' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="all">全部 ${rows.length}</button>
          <button type="button" class="lg-pill ${filterKey === 'missing_trip' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="missing_trip">缺航班 ${counts.missing_trip || 0}</button>
          <button type="button" class="lg-pill ${filterKey === 'missing_transfer' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="missing_transfer">未派车 ${counts.unassigned_pickup || 0}</button>
          <button type="button" class="lg-pill ${filterKey === 'blue' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="blue">待过目 ${rows.filter((x) => x.isBlue).length}</button>
          <button type="button" class="lg-pill ${filterKey === 'conflict' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="conflict">有冲突 ${rows.filter((x) => x.hasConflict).length}</button>
        </div>
        <input type="text" class="lg-search-input" data-lg-search-id="${esc(project.id)}" value="${esc(state.logisticsSearch?.[project.id] || '')}" placeholder="搜姓名 / 部门 / 航班号…" />
      </div>

      ${tripConflicts.length > 0 ? `
        <div class="lg-alert-strip" style="border-left: 3px solid ${colors.conflict};">
          <div class="lg-alert-title">行程与接送提醒（${tripConflicts.length}）</div>
          <ul class="lg-alert-list">
            ${tripConflicts.slice(0, 8).map((c) => `<li>${esc(c.desc)}</li>`).join('')}
          </ul>
        </div>
      ` : ''}

      <div class="md-table-wrap">
        <table class="md-table lg-table">
          <thead>
            <tr>
              <th>状态</th>
              <th>姓名</th>
              <th>部门</th>
              <th>去程航班/车次</th>
              <th>到达时间</th>
              <th>航站楼</th>
              <th>返程</th>
              <th>接机安排</th>
            </tr>
          </thead>
          <tbody>
            ${filtered.length ? filtered.map((r) => `
              <tr style="${stateBorderStyle(r.rowState, r.hasConflict, colors)}">
                <td>${stateDot(r.rowState, r.hasConflict, colors)}</td>
                <td><strong>${esc(r.g.name)}</strong></td>
                <td>${esc(r.g.dept || '—')}</td>
                <td class="tabular">${r.arr?.transport_no ? esc(r.arr.transport_no) : '<span class="meta-caption">未填</span>'}</td>
                <td class="tabular">${esc(r.arr?.eta || '—')}</td>
                <td>${esc(r.arr?.terminal || '—')}</td>
                <td class="tabular">${esc(r.dep?.transport_no || r.dep?.eta || '—')}</td>
                <td>${r.tf ? esc(r.tf.label || r.tf.transfer_id) : '<span class="meta-caption">未派车</span>'}</td>
              </tr>
            `).join('') : `<tr><td colspan="8" class="meta-caption" style="text-align:center;padding:16px;">当前筛选条件下暂无人员</td></tr>`}
          </tbody>
        </table>
      </div>

      ${transfers.length > 0 ? `
        <div class="lg-subhead"><span>接送机车次（${transfers.length}）</span></div>
        <div class="lg-card-grid">
          ${transfers.map((tf) => {
            const hasCf = conflictTargetSet.has(tf.transfer_id);
            const wxText = buildTransferWechatText(tf, guestMap, arrTripByGuest);
            return `
              <div class="lg-card" style="${stateBorderStyle(tf.review_state, hasCf, colors)}">
                <div class="lg-card-head">
                  <div class="lg-card-title">${stateDot(tf.review_state, hasCf, colors)} <span>${esc(tf.label || tf.transfer_id)}</span></div>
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
        <span class="meta-caption">已排 ${rooms.length} 间 · 待分房 ${counts.unassigned_room || 0} 人（下一步将开放拖拽换房、房号编辑与单住占位）</span>
        <button type="button" class="btn-secondary btn-xs" data-action="auto-assign-logistics" data-id="${esc(project.id)}" data-kind="rooms">${icon('sparkles')} <span>粗排</span></button>
      </div>
      <div class="lg-card-grid">
        ${rooms.length ? rooms.map((rm) => {
          const hasCf = conflictTargetSet.has(rm.room_id);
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
        }).join('') : `<div class="meta-caption">尚未排房，可点击右上「粗排」按同部门同性别生成初始方案，或在对话中让 AGY 录入特殊合住需求。</div>`}
      </div>
    `;
  } else if (activeTab === 'meals') {
    bodyHtml = `
      <div class="lg-filter-bar">
        <span class="meta-caption">已排 ${meals.length} 桌（默认 10 人/桌；下一步将开放拖拽换桌与预留空位）</span>
        <button type="button" class="btn-secondary btn-xs" data-action="auto-assign-logistics" data-id="${esc(project.id)}" data-kind="meals">${icon('sparkles')} <span>粗排</span></button>
      </div>
      <div class="lg-card-grid">
        ${meals.length ? meals.map((ml) => {
          const hasCf = conflictTargetSet.has(ml.meal_id);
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
        }).join('') : `<div class="meta-caption">尚未排桌，点击右上「粗排」按同部门自动分桌。</div>`}
      </div>
    `;
  }

  return `
    <section class="lg-panel">
      ${toolbarHtml}
      ${bodyHtml}
    </section>
  `;
}

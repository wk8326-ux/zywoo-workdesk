import { icon } from '../icons.js';
import { renderTransfersSubView } from './transfers.js';
import { canEditSubTab, esc, formatElapsed, getAllowedHotelIds, isLanGuest, renderMarkdownLite, state } from '../state.js';

const ICON_LOCK_CLOSED = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>`;
const ICON_LOCK_OPEN = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.6-1.6"/></svg>`;
const ICON_PLUS_SM = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>`;
const ICON_FILTER = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/></svg>';
const ICON_FILTER_X = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M13.013 3H2l8 9.46V19l4 2v-8.54l.9-1.055"/><path d="m22 3-5 5"/><path d="m17 3 5 5"/></svg>';
const ICON_MORE = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/></svg>';
const ICON_FOLD_LEFT = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="11 17 6 12 11 7"/><polyline points="18 17 13 12 18 7"/></svg>';
const ICON_VIEW_CARDS = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.2"/><rect x="14" y="3" width="7" height="7" rx="1.2"/><rect x="3" y="14" width="7" height="7" rx="1.2"/><rect x="14" y="14" width="7" height="7" rx="1.2"/></svg>';
const ICON_VIEW_GANTT = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="6" x2="14" y2="6"/><line x1="8" y1="12" x2="20" y2="12"/><line x1="6" y1="18" x2="16" y2="18"/></svg>';
const ICON_CHECK_SM = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
const ICON_UNDO = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/></svg>`;
const ICON_CALC = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="2" width="16" height="20" rx="2"/><line x1="8" y1="6" x2="16" y2="6"/><line x1="8" y1="10" x2="8.01" y2="10"/><line x1="12" y1="10" x2="12.01" y2="10"/><line x1="16" y1="10" x2="16.01" y2="10"/><line x1="8" y1="14" x2="8.01" y2="14"/><line x1="12" y1="14" x2="12.01" y2="14"/><line x1="16" y1="14" x2="16.01" y2="14"/><line x1="8" y1="18" x2="16" y2="18"/></svg>`;
const ICON_CLOUD = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/></svg>`;
const ICON_PH = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M5 20a7 7 0 0 1 14 0"/><line x1="18" y1="5" x2="22" y2="5"/></svg>`;
const ICON_BED_PLUS = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M2 17v-5a2 2 0 0 1 2-2h11a3 3 0 0 1 3 3v4"/><path d="M2 14h16"/><path d="M2 17v2M18 17v2"/><path d="M19 4v6M16 7h6"/></svg>`;
const ICON_BED_MINUS = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M2 17v-5a2 2 0 0 1 2-2h11a3 3 0 0 1 3 3v4"/><path d="M2 14h16"/><path d="M2 17v2M18 17v2"/><path d="M16 7h6"/></svg>`;
const ICON_CLOSE_SM = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>`;
const ICON_CLEAR = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>`;
const ICON_POOL_COLLAPSE = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>`;
const ICON_POOL_EXPAND = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>`;
const ICON_REPACK = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14h6v6"/><path d="M20 10h-6V4"/><path d="M14 10l7-7"/><path d="M3 21l7-7"/></svg>`;
const ICON_EXPAND_FS = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>`;
const ICON_EXIT_FS = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 14 10 14 10 20"/><polyline points="20 10 14 10 14 4"/><line x1="14" y1="10" x2="21" y2="3"/><line x1="3" y1="21" x2="10" y2="14"/></svg>`;

const DEFAULT_COLORS = {
  agent_pending: '#38bdf8',
  human_edited: '#f59e0b',
  conflict: '#ef4444',
};

function getColors(board) {
  return { ...DEFAULT_COLORS, ...(board?.colors || {}) };
}

function getDuplicateNameSet(guests) {
  const counts = {};
  for (const g of guests) {
    const nm = String(g.name || '').trim();
    if (nm) counts[nm] = (counts[nm] || 0) + 1;
  }
  const dups = new Set();
  for (const [k, v] of Object.entries(counts)) if (v > 1) dups.add(k);
  return dups;
}

function getIdLast4(g) {
  const raw = String(g?.id_card || '').trim();
  return raw.length >= 4 ? raw.slice(-4) : '';
}

function formatGuestDisplay(g, dupSet) {
  if (!g) return '';
  const nm = String(g.name || '').trim();
  if (!dupSet.has(nm)) return nm;
  const tail = getIdLast4(g);
  return tail ? `${nm}${tail}` : `${nm}(${g.dept || ''})`;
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

function renderLinkageBanner(project, cancelledOccupied) {
  if (!Array.isArray(cancelledOccupied) || cancelledOccupied.length === 0) return '';
  return `
    <div class="lg-linkage-banner">
      <div class="lg-linkage-head">
        <span>联动待核实（${cancelledOccupied.length} 人已标为未成行，仍占接机或床位）</span>
      </div>
      <div class="lg-linkage-list">
        ${cancelledOccupied.map((item) => {
          const occ = [
            item.transfers?.length ? `接送：${item.transfers.join('、')}` : '',
            item.rooms?.length ? `住宿：${item.rooms.join('、')}` : '',
          ].filter(Boolean).join(' · ');
          return `
            <div class="lg-linkage-row">
              <span><strong>${esc(item.name)}</strong>${item.dept ? `（${esc(item.dept)}）` : ''} 仍占 ${esc(occ)}</span>
              <button type="button" class="btn-secondary btn-xs" data-action="release-cancelled-guest" data-id="${esc(project.id)}" data-gid="${esc(item.guest_id)}">一键移出接机并退房</button>
            </div>
          `;
        }).join('')}
      </div>
    </div>
  `;
}

const REPORT_CAT_LABEL = {
  cancelled: '临时未成行',
  flight_change: '航班/车次变更',
  hotel_change: '住宿/同住变更',
  other: '其他现场异动',
};

function renderSyncFreshnessBanner(project, board) {
  const versions = Array.isArray(project?.versions) ? project.versions : [];
  const latestV = versions.length ? Number(versions[versions.length - 1]?.version || versions.length) : 0;
  const syncedV = Number(board?.synced_master_version || 0);
  if (!(latestV > 0 && syncedV > 0 && latestV > syncedV)) return '';
  const lanGuest = isLanGuest();
  return `
    <div class="lg-freshness-banner">
      <span>总表已更新至 <strong>v${latestV}</strong>，当前保障台账停留在 <strong>v${syncedV}</strong>，可能存在名单或行程滞后</span>
      ${lanGuest
        ? '<span class="meta-caption">请联系管理员同步</span>'
        : `<button type="button" class="btn-primary btn-xs" ${state.logisticsSyncingAll ? 'disabled' : ''} data-action="sync-trips-all" data-id="${esc(project.id)}">立即同步</button>`}
    </div>
  `;
}


function renderMasterReconcileBar(project, board) {
  const rec = board?.master_reconcile;
  if (!rec || !rec.has_baseline) return '';
  const orphans = Array.isArray(rec.orphan_guests) ? rec.orphan_guests : [];
  const diff = Number(rec.diff || 0);
  if (!rec.has_mismatch && orphans.length === 0 && diff === 0) return '';
  const masterCnt = Number(rec.master_count || 0);
  const activeCnt = Number(rec.confirmed_count ?? rec.active_count ?? 0);
  const previewNames = orphans.slice(0, 3).map((x) => `${x.name}${x.dept ? `(${x.dept})` : ''}`).join('、');
  const moreTxt = orphans.length > 3 ? ` 等 ${orphans.length} 人` : '';
  const detailTxt = orphans.length
    ? `多出 ${orphans.length} 人：${previewNames}${moreTxt}`
    : (diff > 0 ? `台账比总表多 ${diff} 人` : `台账比总表少 ${Math.abs(diff)} 人`);
  return `
    <div class="lg-reconcile-bar">
      <div class="lg-reconcile-left">
        <span class="lg-reconcile-badge">人数校核异常</span>
        <span>总表 <strong>${masterCnt}</strong> 人，当前台账 <strong>${activeCnt}</strong> 人（${esc(detailTxt)}）</span>
      </div>
      <button type="button" class="btn-secondary btn-xs" data-action="open-reconcile-modal" data-id="${esc(project.id)}">查看差异并清理</button>
    </div>
  `;
}


function renderMasterSyncAlertsBar(project, board, activeTab) {
  const alerts = Array.isArray(board?.master_sync_alerts) ? board.master_sync_alerts : [];
  if (!alerts.length) return '';
  const open = Boolean(state.syncAlertsOpen);
  const canEditTrips = canEditSubTab('trips');
  return `
    <div class="lg-sync-alerts-box">
      <div class="lg-sync-alerts-head">
        <div class="lg-reconcile-left">
          <span class="lg-reconcile-badge is-info">总表已自动同步</span>
          <span>有 <strong>${alerts.length}</strong> 条总表变动（删人已自动标未成行 / 改签已覆盖），请核实并补备注</span>
        </div>
        <div style="display:flex;gap:6px;align-items:center;">
          ${activeTab === 'trips' ? `<button type="button" class="btn-secondary btn-xs" data-action="filter-trips-conflict" data-id="${esc(project.id)}">筛选异常行</button>` : ''}
          <button type="button" class="btn-secondary btn-xs" data-action="toggle-sync-alerts-open">${open ? '收起明细' : '查看明细'}</button>
        </div>
      </div>
      ${open ? `
        <div class="lg-sync-alerts-list">
          ${alerts.map((a) => `
            <div class="lg-reconcile-row">
              <div class="lg-reconcile-info">
                <div class="lg-reconcile-name">
                  <strong>${esc(a.name || '')}</strong>
                  <span class="meta-caption">${esc(a.dept || '')}</span>
                  <span class="lg-rec-tag ${a.kind === 'master_removed' ? 'is-danger' : 'is-warn'}">${a.kind === 'master_removed' ? '总表剔除→已标未成行' : '总表行程变更'}</span>
                </div>
                <div class="meta-caption">${esc(a.summary || '')}</div>
              </div>
              ${canEditTrips ? `
                <button type="button" class="btn-secondary btn-xs" data-action="resolve-sync-alert" data-id="${esc(project.id)}" data-alert-id="${esc(a.id)}">已核实消标</button>
              ` : ''}
            </div>
          `).join('')}
        </div>
      ` : ''}
    </div>
  `;
}

function renderMasterBackfillBar(project, board) {
  const bfList = Array.isArray(board?.master_backfill_queue) ? board.master_backfill_queue : [];
  if (!bfList.length) return '';
  const open = Boolean(state.backfillQueueOpen);
  const _ah = getAllowedHotelIds(); const canConfirm = canEditSubTab('trips') && !(Array.isArray(_ah) && _ah.length > 0);
  return `
    <div class="passive-gaps-strip is-backfill-strip" style="margin-bottom:8px;">
      <button type="button" class="passive-gaps-toggle" data-action="toggle-backfill-open" data-id="${esc(project.id)}">
        <span>已静默记录 <strong>${bfList.length}</strong> 条行程变动，待总表负责人确认回写（更新总表后自动消项）</span>
        <span>${open ? '收起' : '查看'}</span>
      </button>
      ${open ? `
        <ul class="passive-gaps-list">
          ${bfList.map((b) => `
            <li class="bf-item-row">
              <span>${esc(b.summary || '')}</span>
              ${canConfirm ? `<button type="button" class="btn-ghost-xs" data-action="resolve-backfill-item" data-id="${esc(project.id)}" data-bf-id="${esc(b.id)}">总表已确认</button>` : ''}
            </li>
          `).join('')}
        </ul>
      ` : ''}
    </div>
  `;
}

function renderFieldReportsStrip(project, board, activeTab) {
  const reports = Array.isArray(board?.field_reports) ? board.field_reports : [];
  const pendingCnt = reports.filter((r) => r && r.status === 'pending').length;
  if (pendingCnt === 0) return '';
  return `
    <div class="lg-report-strip">
      <div class="lg-report-strip-left">
        <button type="button" class="lg-report-alert-btn tabular" data-action="open-field-report" data-id="${esc(project.id)}" data-tab="${esc(activeTab)}">现场异动待核实 · ${pendingCnt} 条</button>
      </div>
      <button type="button" class="btn-secondary btn-xs" data-action="open-field-report" data-id="${esc(project.id)}" data-tab="${esc(activeTab)}">立即处理</button>
    </div>
  `;
}

export function renderFieldReportsModal(project, board) {
  const fm = state.fieldReportModal;
  if (!fm || fm.taskId !== project.id) return '';
  const guests = Array.isArray(board?.guests) ? board.guests : [];
  const reports = Array.isArray(board?.field_reports) ? board.field_reports : [];
  const lanGuest = isLanGuest();
  const pending = reports.filter((r) => r && r.status === 'pending');
  const handled = reports.filter((r) => r && r.status !== 'pending').slice(0, 12);
  return `
    <div class="modal-backdrop" data-lg-backdrop-close="field-report">
      <div class="modal-card lg-report-modal" data-stop-prop="1">
        <div class="modal-head">
          <h3>现场异动上报与同步</h3>
          <button type="button" class="icon-btn-sm" data-action="close-field-report">${icon('close')}</button>
        </div>
        <div class="modal-body">
          <div class="lg-report-form">
            <div class="lg-report-form-grid">
              <select class="lg-select" data-fr-field="guestId">
                <option value="">选择涉及人员（可选）</option>
                ${guests.map((g) => `<option value="${esc(g.guest_id)}" ${fm.guestId === g.guest_id ? 'selected' : ''}>${esc(g.name)}${g.dept ? ` · ${esc(g.dept)}` : ''}${g.attendance_status === 'cancelled' ? ' [已未成行]' : ''}</option>`).join('')}
              </select>
              <select class="lg-select" data-fr-field="category">
                <option value="cancelled" ${fm.category === 'cancelled' ? 'selected' : ''}>临时未成行</option>
                <option value="flight_change" ${fm.category === 'flight_change' ? 'selected' : ''}>航班/车次变更</option>
                <option value="hotel_change" ${fm.category === 'hotel_change' ? 'selected' : ''}>住宿/同住变更</option>
                <option value="other" ${fm.category === 'other' ? 'selected' : ''}>其他现场异动</option>
              </select>
            </div>
            <div class="lg-report-form-row">
              <input type="text" class="tf-input" data-fr-field="note" value="${esc(fm.note || '')}" placeholder="简述情况（如：王总临时取消行程，不用接机和留房）" />
              <button type="button" class="btn-primary btn-xs" data-action="submit-field-report" data-id="${esc(project.id)}">提交</button>
            </div>
          </div>

          <div class="lg-report-sec-title">待处理异动（${pending.length}）</div>
          ${pending.length === 0 ? `<div class="meta-caption" style="padding:10px 0;">当前无待处理的现场异动</div>` : `
            <div class="lg-report-list">
              ${pending.map((r) => `
                <div class="lg-report-item is-pending">
                  <div class="lg-report-item-main">
                    <div class="lg-report-item-head">
                      <span class="lg-cat-badge is-${esc(r.category)}">${esc(REPORT_CAT_LABEL[r.category] || '异动')}</span>
                      <strong>${esc(r.guest_name)}</strong>
                      ${r.dept ? `<span class="meta-caption">${esc(r.dept)}</span>` : ''}
                      <span class="meta-caption tabular">由 ${esc(r.reporter)} · ${esc(String(r.created_at || '').slice(5, 16).replace('T', ' '))}</span>
                    </div>
                    ${r.note ? `<div class="lg-report-item-note">${esc(r.note)}</div>` : ''}
                  </div>
                  ${!lanGuest ? `
                    <div class="lg-report-item-acts">
                      ${r.category === 'cancelled' && r.guest_id ? `<button type="button" class="btn-primary btn-xs" data-action="resolve-field-report" data-id="${esc(project.id)}" data-rid="${esc(r.id)}" data-cancel="1">标未成行</button>` : ''}
                      <button type="button" class="btn-secondary btn-xs" data-action="resolve-field-report" data-id="${esc(project.id)}" data-rid="${esc(r.id)}" data-cancel="0">已处理</button>
                      <button type="button" class="btn-ghost-xs" data-action="dismiss-field-report" data-id="${esc(project.id)}" data-rid="${esc(r.id)}">忽略</button>
                    </div>
                  ` : ''}
                </div>
              `).join('')}
            </div>
          `}

          ${handled.length > 0 ? `
            <div class="lg-report-sec-title" style="margin-top:12px;">最近已处理（${handled.length}）</div>
            <div class="lg-report-list is-handled">
              ${handled.map((r) => `
                <div class="lg-report-item">
                  <div class="lg-report-item-main">
                    <div class="lg-report-item-head">
                      <span class="lg-cat-badge">${esc(REPORT_CAT_LABEL[r.category] || '异动')}</span>
                      <strong>${esc(r.guest_name)}</strong>
                      <span class="meta-caption">${r.status === 'resolved' ? '已处理' : '已忽略'} · ${esc(r.reporter)}</span>
                    </div>
                    ${r.note ? `<div class="lg-report-item-note">${esc(r.note)}</div>` : ''}
                  </div>
                </div>
              `).join('')}
            </div>
          ` : ''}
        </div>
      </div>
    </div>
  `;
}

function renderExportMenu(project, activeTab) {
  const labelMap = { trips: '导出航班表', transfers: '导出派车单', rooms: '导出分房表', meals: '导出排桌表' };
  const curKind = activeTab === 'trips' ? 'trips' : activeTab === 'transfers' ? 'transfers' : activeTab === 'rooms' ? 'rooms' : 'meals';
  return `
    <button type="button" class="btn-secondary btn-xs" data-action="export-logistics-excel" data-id="${esc(project.id)}" data-kind="${curKind}" data-tip="${labelMap[activeTab] || '导出当前板块表格'}">${icon('external')} <span>${labelMap[activeTab] || '导出'}</span></button>
  `;
}

function renderGlobalSessionBar(project) {
  const isRunning = project.status === 'running';
  const summary = String(project.ai_summary || '').trim();
  const expanded = Boolean(state.lgSessionExpandedByTask?.[project.id]);
  const conflictsCnt = Array.isArray(project.conflicts) ? project.conflicts.length : 0;
  const preview = summary ? summary.replace(/\s+/g, ' ') : '';

  let statusHtml = '';
  if (isRunning) {
    statusHtml = `
      <span class="lg-session-dot is-running"></span>
      <span class="lg-session-title">AGY 正在处理…</span>
      <span class="meta-caption tabular" data-run-timer="${esc(project.running_since || '')}">${formatElapsed(project.running_since)}</span>
    `;
  } else if (preview) {
    statusHtml = `
      <span class="lg-session-dot ${project.doorbell_online ? 'is-online' : ''}"></span>
      <span class="lg-session-preview" title="${esc(preview)}">${esc(preview)}</span>
    `;
  } else {
    statusHtml = `
      <span class="lg-session-dot ${project.doorbell_online ? 'is-online' : ''}"></span>
      <span class="meta-caption">专属会话${project.doorbell_online ? '在线' : '离线'} · 在下方发送或点「AGY 清洗未识别」后结果将同步显示于此</span>
    `;
  }

  return `
    <div class="lg-session-bar ${isRunning ? 'is-running' : ''} ${expanded ? 'is-expanded' : ''}">
      <div class="lg-session-head">
        <div class="lg-session-main">${statusHtml}</div>
        <div class="lg-session-actions">
          ${conflictsCnt > 0 ? `<button type="button" class="btn-ghost-xs lg-session-alert" data-action="set-project-subtab" data-id="${esc(project.id)}" data-subtab="overview">待裁决 ${conflictsCnt}</button>` : ''}
          ${summary ? `<button type="button" class="btn-ghost-xs" data-action="toggle-lg-session-expand" data-id="${esc(project.id)}">${expanded ? '收起回复' : '展开回复'}</button>` : ''}
          <button type="button" class="btn-ghost-xs" data-action="reload-logistics-board" data-id="${esc(project.id)}" data-tip="刷新当前保障台账">${icon('refresh')}</button>
          <button type="button" class="btn-ghost-xs" data-action="set-project-subtab" data-id="${esc(project.id)}" data-subtab="overview">总览</button>
        </div>
      </div>
      ${expanded && summary ? `<div class="lg-session-body">${renderMarkdownLite(summary)}</div>` : ''}
    </div>
  `;
}

function renderDomainInputBar(project, activeTab) {
  if (isLanGuest()) return '';
  const isRunning = project.status === 'running';
  const draft = state.logisticsNoteDrafts?.[`${project.id}:${activeTab}`] || '';
  const staged = state.drafts.projectStagedFiles?.[project.id] || [];
  const placeholderMap = {
    trips: '粘贴零碎航班微信文字，或附机票截图，直接发给 AGY 规范入库…',
    transfers: '输入接送机排车要求、大巴车牌或司机信息，直接发给 AGY 整理…',
    rooms: '输入特殊合住/单住/房号要求（如：A和B住一屋），直接发给 AGY 整理…',
    meals: '输入用餐/忌口/排桌要求，直接发给 AGY 整理…',
  };
  return `
    ${renderGlobalSessionBar(project)}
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

function renderRoleBadge(g) {
  if (!g || Number(g.is_staff || 0) !== 1) return '';
  return '<span class="rm2-staff-ico" title="工作人员"><svg viewBox="0 0 24 24" width="13" height="13" fill="currentColor" aria-hidden="true"><circle cx="12" cy="7.5" r="4.3"/><path d="M4 20.5c0-3.9 3.6-6.5 8-6.5s8 2.6 8 6.5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z"/></svg></span>';
}

export function getEffectiveHotels(board) {
  const cfg = Array.isArray(board.hotels_config) ? board.hotels_config : [];
  if (cfg.length > 0) return cfg;
  // Backward-compatible fallback if rooms exist before hotel_config was created
  const rooms = Array.isArray(board.rooms) ? board.rooms : [];
  if (!rooms.length) return [];
  const byHotel = new Map();
  for (const rm of rooms) {
    const hName = rm.hotel_name || '主酒店';
    const hid = rm.hotel_id || `legacy_${hName}`;
    if (!byHotel.has(hid)) {
      byHotel.set(hid, { id: hid, name: hName, billing_mode: 'checked_in', nights: 1, discount: 1.0, roomTypes: [] });
    }
    const h = byHotel.get(hid);
    const rtName = rm.room_type || '标间';
    const rtid = rm.room_type_id || `${hid}_${rtName}`;
    if (!h.roomTypes.some((t) => t.id === rtid)) {
      h.roomTypes.push({ id: rtid, name: rtName, cap: Number(rm.capacity || 2), count: 0, unit_price: Number(rm.unit_price || 0), order: h.roomTypes.length + 1 });
    }
  }
  return Array.from(byHotel.values());
}

function getRoomVisualState(rm, guestMap) {
  const maxCap = Number(rm.capacity || 2) + Number(rm.extra_cap || 0);
  const slots = Array.isArray(rm.slots) ? rm.slots : [];
  if (slots.length > maxCap) return 'conflict';
  const sexes = new Set();
  for (const sl of slots) {
    if (sl.type === 'guest') {
      const g = guestMap[sl.guest_id];
      if (g && (g.gender === '男' || g.gender === '女')) sexes.add(g.gender);
    }
  }
  const isLocked = Boolean(rm.locked) || rm.review_state === 'human_edited';
  if (sexes.size > 1 && !isLocked) return 'conflict';
  const hasPlaceholder = slots.some((sl) => sl.type === 'placeholder');
  if (isLocked || Number(rm.extra_cap || 0) > 0 || hasPlaceholder) return 'locked';
  if (slots.length === 0) return 'empty';
  if (slots.length < maxCap) return 'partial';
  return 'full';
}

function formatShortYmd(ymd) {
  return ymd && ymd.length >= 10 ? `${ymd.slice(5, 7)}/${ymd.slice(8, 10)}` : (ymd || '');
}

function getWeekdayCn(ymd) {
  if (!ymd || ymd.length < 10) return '';
  const dt = new Date(`${ymd}T00:00:00`);
  if (Number.isNaN(dt.getTime())) return '';
  return ['日', '一', '二', '三', '四', '五', '六'][dt.getDay()] || '';
}

function addDaysYmd(ymd, delta) {
  if (!ymd || ymd.length < 10) return ymd || '';
  const dt = new Date(`${ymd}T00:00:00`);
  if (Number.isNaN(dt.getTime())) return ymd;
  dt.setDate(dt.getDate() + delta);
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, '0');
  const d = String(dt.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function renderRoomsV2(project, board, guestMap) {
  const canEditRooms = canEditSubTab('rooms');
  const allowedHotelIds = getAllowedHotelIds();
  const isHotelRestricted = Boolean(allowedHotelIds && allowedHotelIds.size > 0);
  const otherHotelLocked = board.other_hotel_locked_guests || {};
  const guests = Array.isArray(board.guests) ? board.guests : [];
  const rooms = Array.isArray(board.rooms) ? board.rooms : [];
  const stays = Array.isArray(board.room_stays) ? board.room_stays : [];
  const globalClosedDays = Array.isArray(board.closed_days) ? board.closed_days : [];
  const closedByHotel = (board.closed_days_by_hotel && typeof board.closed_days_by_hotel === 'object') ? board.closed_days_by_hotel : {};
  const timelineDays = Array.isArray(board.timeline_days) && board.timeline_days.length
    ? board.timeline_days
    : [new Date().toISOString().slice(0, 10)];
  const tripWindows = board.guest_trip_windows || {};
  const stayConflicts = Array.isArray(board.stay_conflicts) ? board.stay_conflicts : [];
  const mixedApprovals = (board.mixed_gender_approvals && typeof board.mixed_gender_approvals === 'object') ? board.mixed_gender_approvals : {};
  const hotelCapConflicts = Array.isArray(board.hotel_cap_conflicts) ? board.hotel_cap_conflicts : [];
  const hotelCapCfById = Object.fromEntries(hotelCapConflicts.map((c) => [c.hotel_id, c]));
  const hotelNightStats = board.hotel_night_stats || {};

  const dupSet = getDuplicateNameSet(guests);
  const hotels = getEffectiveHotels(board);
  const activeHotelId = state.roomActiveHotelByTask?.[project.id] && hotels.some((h) => h.id === state.roomActiveHotelByTask[project.id])
    ? state.roomActiveHotelByTask[project.id]
    : (hotels[0]?.id || '');
  const activeHotel = hotels.find((h) => h.id === activeHotelId) || null;
  const closedDays = activeHotel
    ? Array.from(new Set([...globalClosedDays, ...(Array.isArray(closedByHotel[activeHotel.id]) ? closedByHotel[activeHotel.id] : [])]))
    : globalClosedDays;
  const closedSet = new Set(closedDays);
  const poolCollapsed = Boolean(state.roomPoolCollapsedByTask?.[project.id]);
  const selectedRoomId = state.roomSelectedByTask?.[project.id] || '';
  const searchQ = (state.roomSearchByTask?.[project.id] || '').trim().toLowerCase();
  const sexFilter = state.roomSexFilterByTask?.[project.id] || '';
  const rawDeptVal = state.roomDeptFilterByTask?.[project.id];
  const deptFilters = Array.isArray(rawDeptVal) ? rawDeptVal.filter(Boolean) : (rawDeptVal ? [rawDeptVal] : []);
  const roleFilter = state.roomRoleFilterByTask?.[project.id] || '';

  const isDayActiveForHotel = (d, h) => {
    if (!h) return true;
    const af = String(h.active_from || '').trim();
    const at = String(h.active_to || '').trim();
    if (af && d < af) return false;
    if (at && d > at) return false;
    return true;
  };

  const viewMode = state.roomViewModeByTask?.[project.id] || 'cards';
  const isGanttFs = Boolean(state.roomGanttFullscreen) && viewMode === 'gantt';
  const activeHotelRoomIds = activeHotel
    ? new Set(rooms.filter((r) => (r.hotel_id ? r.hotel_id === activeHotel.id : (r.hotel_name || '主酒店') === activeHotel.name)).map((r) => r.room_id))
    : new Set();
  const hotelHasStayOnDay = (d) => stays.some((st) => activeHotelRoomIds.has(st.room_id) && st.check_in <= d && d < st.check_out);
  const hotelActiveDays = timelineDays.filter((d) => isDayActiveForHotel(d, activeHotel));
  const defaultDay = hotelActiveDays.find((d) => !closedSet.has(d))
    || hotelActiveDays[0]
    || timelineDays.find((d) => !closedSet.has(d))
    || timelineDays[0];
  const rawSelectedDay = state.roomSelectedDayByTask?.[project.id];
  const selectedDay = rawSelectedDay && timelineDays.includes(rawSelectedDay) && (isDayActiveForHotel(rawSelectedDay, activeHotel) || hotelHasStayOnDay(rawSelectedDay))
    ? rawSelectedDay
    : defaultDay;
  const isSelectedDayClosed = closedSet.has(selectedDay);
  const poolScope = state.roomPoolScopeByTask?.[project.id] || 'day';
  const focusFilter = state.roomFocusFilterByTask?.[project.id] || '';
  const collapsedTypes = state.roomCollapsedTypesByTask?.[project.id] || {};
  const ganttZoom = state.roomGanttZoomByTask?.[project.id] || 'all';
  const nextDayStr = addDaysYmd(selectedDay, 1);

  const roomById = {};
  for (const rm of rooms) roomById[rm.room_id] = rm;

  // Map guest_id -> stays list & quick location map
  const staysByGuest = {};
  const staysByRoom = {};
  for (const st of stays) {
    (staysByGuest[st.guest_id] ||= []).push(st);
    (staysByRoom[st.room_id] ||= []).push(st);
  }
  const locMap = {};
  for (const rm of rooms) {
    const rmHid = rm.hotel_id || (hotels.find((h) => h.name === (rm.hotel_name || '主酒店'))?.id || '');
    const rmStays = staysByRoom[rm.room_id] || [];
    for (const st of rmStays) {
      if (!locMap[st.guest_id] || (st.check_in <= selectedDay && selectedDay < st.check_out)) {
        locMap[st.guest_id] = {
          roomId: rm.room_id,
          roomNo: rm.room_no || rm.room_id,
          hotelId: rmHid,
          hotelName: rm.hotel_name || '',
          stayId: st.stay_id,
          checkIn: st.check_in,
          checkOut: st.check_out,
        };
      }
    }
  }

  const activeGuests = guests.filter((g) => g.attendance_status !== 'cancelled');
  const allHotelNamesMap = board.all_hotel_names && typeof board.all_hotel_names === 'object' ? board.all_hotel_names : {};
  const hotelNameById = { ...allHotelNamesMap };
  for (const h of hotels) hotelNameById[h.id] = h.name;
  const validHotelIdSet = new Set(Object.keys(hotelNameById));
  const getGuestHotelId = (g) => {
    const h = String(g.assigned_hotel_id || '').trim();
    return h && validHotelIdSet.has(h) ? h : '';
  };

  // Global unassigned hotel pool (assigned_hotel_id === '') vs Current hotel unassigned-for-day pool vs Other hotels pool
  const unassignedHotelPool = activeGuests.filter((g) => !getGuestHotelId(g));
  const otherHotelPool = activeGuests.filter((g) => {
    const gh = getGuestHotelId(g);
    return Boolean(gh && activeHotelId && gh !== activeHotelId);
  });
  const currentHotelPool = activeGuests.filter((g) => {
    if (!activeHotelId || getGuestHotelId(g) !== activeHotelId) return false;
    const gFrom = String(g.assigned_hotel_from || '').trim();
    if (gFrom && selectedDay && selectedDay < gFrom) return false;
    const w = tripWindows[g.guest_id];
    const needsDay = !w || (w.check_in <= selectedDay && selectedDay < w.check_out);
    if (!needsDay) return false;
    const gStays = staysByGuest[g.guest_id] || [];
    return !gStays.some((st) => st.check_in <= selectedDay && selectedDay < st.check_out);
  });
  const savedScope = state.roomPoolScopeByTask?.[project.id];
  const effectivePoolScope = (savedScope === 'hotel' || savedScope === 'unassigned' || savedScope === 'other')
    ? savedScope
    : (currentHotelPool.length > 0 || unassignedHotelPool.length === 0 ? 'hotel' : 'unassigned');

  const poolBase = (effectivePoolScope === 'unassigned'
    ? unassignedHotelPool
    : (effectivePoolScope === 'other' ? otherHotelPool : currentHotelPool))
    .slice()
    .sort((a, b) => {
      const wa = tripWindows[a.guest_id]?.check_in || '';
      const wb = tripWindows[b.guest_id]?.check_in || '';
      return wa.localeCompare(wb) || (Number(b.is_staff || 0) - Number(a.is_staff || 0)) || (a.dept || '').localeCompare(b.dept || '', 'zh-CN');
    });

  const poolDeptCounts = {};
  for (const g of poolBase) {
    const dp = g.dept || '';
    if (dp) poolDeptCounts[dp] = (poolDeptCounts[dp] || 0) + 1;
  }
  const poolDepts = Object.keys(poolDeptCounts).sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const effectiveDeptFilters = deptFilters.filter((d) => poolDepts.includes(d));
  if (deptFilters.length !== effectiveDeptFilters.length && state.roomDeptFilterByTask) {
    state.roomDeptFilterByTask[project.id] = effectiveDeptFilters;
  }
  const hasPoolFilter = Boolean(sexFilter || effectiveDeptFilters.length || roleFilter || searchQ);
  const unassignedFiltered = poolBase.filter((g) => {
    if (sexFilter && g.gender !== sexFilter) return false;
    if (effectiveDeptFilters.length && !effectiveDeptFilters.includes(g.dept || '')) return false;
    if (roleFilter === 'staff' && Number(g.is_staff || 0) !== 1) return false;
    if (roleFilter === 'client' && Number(g.is_staff || 0) === 1) return false;
    if (searchQ) {
      const hay = `${g.name}${getIdLast4(g)} ${g.dept || ''}`.toLowerCase();
      if (!hay.includes(searchQ)) return false;
    }
    return true;
  });

  const matchedSeatedGuests = searchQ
    ? activeGuests.filter((g) => {
        const loc = locMap[g.guest_id];
        if (!loc) return false;
        if (activeHotelId && loc.hotelId && loc.hotelId !== activeHotelId) return false;
        const hay = `${g.name}${getIdLast4(g)} ${g.dept || ''}`.toLowerCase();
        return hay.includes(searchQ);
      })
    : [];
  const matchedOtherHotelGuests = searchQ && activeHotelId
    ? activeGuests.filter((g) => {
        const ghid = getGuestHotelId(g);
        const loc = locMap[g.guest_id];
        const inOtherHotel = (ghid && ghid !== activeHotelId) || (loc && loc.hotelId && loc.hotelId !== activeHotelId);
        if (!inOtherHotel) return false;
        const hay = `${g.name}${getIdLast4(g)} ${g.dept || ''}`.toLowerCase();
        return hay.includes(searchQ);
      })
    : [];
  const matchedSeatedGuestIds = new Set(matchedSeatedGuests.map((g) => g.guest_id));
  const matchedSeatedRoomIds = new Set(matchedSeatedGuests.map((g) => locMap[g.guest_id]?.roomId).filter(Boolean));

  const hotelRooms = activeHotel
    ? rooms.filter((r) => (r.hotel_id ? r.hotel_id === activeHotel.id : (r.hotel_name || '主酒店') === activeHotel.name))
    : [];

  const rawSelIds = Array.isArray(state.roomSelectedIdsByTask?.[project.id]) && state.roomSelectedIdsByTask[project.id].length
    ? state.roomSelectedIdsByTask[project.id]
    : (selectedRoomId ? [selectedRoomId] : []);
  const hotelRoomIdSet = new Set(hotelRooms.map((r) => r.room_id));
  const selectedIds = rawSelIds.filter((id) => hotelRoomIdSet.has(id));
  const selectedIdSet = new Set(selectedIds);
  const selectedRoom = selectedIds.length === 1 ? (hotelRooms.find((r) => r.room_id === selectedIds[0]) || null) : null;

  // Per-day room helpers for activeHotel
  const dayConflictsAll = stayConflicts.filter((c) => c.day === selectedDay);
  const dayConflictByRoom = {};
  for (const c of dayConflictsAll) {
    if (!dayConflictByRoom[c.room_id]) dayConflictByRoom[c.room_id] = c;
  }

  let focusCntConflict = 0;
  let focusCntUnconfirmed = 0;
  let focusCntArriving = 0;
  let focusCntDeparting = 0;
  let focusCntEmpty = 0;
  const roomDayMeta = {};
  for (const rm of hotelRooms) {
    const maxCap = Number(rm.capacity || 2) + Number(rm.extra_cap || 0);
    const activeStays = (staysByRoom[rm.room_id] || []).filter((st) => st.check_in <= selectedDay && selectedDay < st.check_out);
    const placeholders = (rm.slots || []).filter((sl) => sl.type === 'placeholder');
    const hasConflict = Boolean(dayConflictByRoom[rm.room_id]);
    const hasUnconfirmed = activeStays.some((st) => (st.check_in === selectedDay || st.check_out === nextDayStr) && !(st.checked_in_days || []).includes(selectedDay));
    const hasArriving = activeStays.some((st) => st.check_in === selectedDay);
    const hasDeparting = activeStays.some((st) => st.check_out === nextDayStr);
    const hasEmpty = activeStays.length + placeholders.length < maxCap;
    if (hasConflict) focusCntConflict += 1;
    if (hasUnconfirmed) focusCntUnconfirmed += 1;
    if (hasArriving) focusCntArriving += 1;
    if (hasDeparting) focusCntDeparting += 1;
    if (hasEmpty) focusCntEmpty += 1;
    roomDayMeta[rm.room_id] = { activeStays, placeholders, maxCap, hasConflict, hasUnconfirmed, hasArriving, hasDeparting, hasEmpty };
  }

  const undoDepth = Number(board.room_undo_depth || 0);
  const rmExportOpen = Boolean(state.logisticsExportMenuOpen);
  const hotelTabsBar = `
    <div class="lg-toolbar rm2-topbar rm2-topbar-v2">
      <div class="rm2-hotel-cluster">
        <div class="rm2-hotel-tabs">
          ${hotels.map((h) => {
            const hRms = rooms.filter((r) => (r.hotel_id ? r.hotel_id === h.id : (r.hotel_name || '主酒店') === h.name));
            const hCap = hRms.reduce((s, r) => s + Number(r.capacity || 2) + Number(r.extra_cap || 0), 0);
            const hDayGuests = hRms.reduce((s, r) => s + (staysByRoom[r.room_id] || []).filter((st) => st.check_in <= selectedDay && selectedDay < st.check_out).length, 0);
            const hDayUsedRms = hRms.filter((r) => (staysByRoom[r.room_id] || []).some((st) => st.check_in <= selectedDay && selectedDay < st.check_out)).length;
            const nStat = hotelNightStats[h.id] || hotelNightStats[h.name] || { total_room_nights: 0 };
            const hCf = hotelCapCfById[h.id] || null;
            return `
              <button type="button" class="rm2-hotel-tab rm2-hotel-card ${h.id === activeHotelId ? 'is-active' : ''} ${hCf ? 'has-cap-conflict' : ''}" draggable="true" data-rm2-drag-hotel="${esc(h.id)}" data-task-id="${esc(project.id)}" data-action="rm2-select-hotel" data-id="${esc(project.id)}" data-hid="${esc(h.id)}" title="${esc(h.name)}（可拖拽调整顺序 · 全期 ${nStat.total_room_nights || 0} 间夜${(h.active_from || h.active_to) ? ` · 周期 ${formatShortYmd(h.active_from || timelineDays[0])}–${formatShortYmd(h.active_to || timelineDays[timelineDays.length - 1])}` : ''}${hCf ? ` · ${hCf.desc}` : ''}）">
                <span class="rm2-hotel-name">${esc(h.name)}${hCf ? `<span class="rm2-hotel-overcap-badge tabular">缺${hCf.shortage}床</span>` : ''}</span>
                <span class="rm2-hotel-stat"><span>入住</span><strong class="tabular">${hDayGuests}/${hCap}</strong></span>
                <span class="rm2-hotel-stat"><span>房间</span><strong class="tabular">${hDayUsedRms}/${hRms.length}</strong></span>
              </button>
            `;
          }).join('')}
          ${(canEditRooms && !isHotelRestricted) ? `          <button type="button" class="rm2-hotel-add-btn" data-action="rm2-open-hotel-modal" data-id="${esc(project.id)}" data-mode="add" data-tip="添加新酒店与房型配额">${ICON_PLUS_SM}</button>` : ''}
        </div>
      </div>
      <div class="lg-toolbar-actions rm2-room-tools">
        ${activeHotel ? (() => {
          const allHotelLocked = hotelRooms.length > 0 && hotelRooms.every((r) => Boolean(r.locked));
          const moreOpen = Boolean(state.roomMoreMenuOpen);
          const clearSubOpen = Boolean(state.roomClearMenuOpen);
          const confirmAll = Boolean(state.roomClearConfirmAll);
          const roughCnt = unassignedFiltered.length;
          const isAssignMode = effectivePoolScope === 'unassigned';
          const roughDisabled = isAssignMode ? (roughCnt === 0) : (roughCnt === 0 || isSelectedDayClosed);
          const roughLbl = isAssignMode
            ? `归入本店 (${roughCnt}人)`
            : (hasPoolFilter ? `粗排筛选 (${roughCnt}人)` : `粗排当日 (${roughCnt}人)`);
          const roughTip = isAssignMode
            ? (roughCnt === 0 ? '未分店池暂无可归入人员' : `将左侧筛选出的 ${roughCnt} 人归属到「${esc(activeHotel.name)}」专属池`)
            : (roughDisabled
              ? (isSelectedDayClosed ? `${formatShortYmd(selectedDay)} 已封账，不可粗排` : '本店当日待分池已清零')
              : `对「${esc(activeHotel.name)}」池内可见的 ${roughCnt} 人执行粗排（优先原房续住 · 男女分开 · 同部门优先）`);
          return `
            ${!canEditRooms ? '<span class="lan-ro-pill">只读模式</span>' : ''}
            ${(canEditRooms && effectivePoolScope !== 'other') ? `<button type="button" class="lg-act-btn is-primary" ${roughDisabled ? 'disabled' : ''} data-action="${isAssignMode ? 'rm2-assign-hotel-batch' : 'rm2-rough-assign'}" data-id="${esc(project.id)}" data-hid="${esc(activeHotel.id)}" data-tip="${roughTip}"><span>${roughLbl}</span></button>` : ''}
            ${(canEditRooms && !isHotelRestricted) ? `<button type="button" class="lg-act-btn is-secondary" ${undoDepth === 0 ? 'disabled' : ''} data-action="rm2-undo" data-id="${esc(project.id)}" data-tip="${undoDepth > 0 ? `撤销上一步排房操作（可撤 ${undoDepth} 步 · Ctrl+Z）` : '暂无可撤销的排房操作'}">${ICON_UNDO}<span>撤回</span></button>` : ''}
            <button type="button" class="lg-act-btn is-secondary" data-action="export-logistics-excel" data-id="${esc(project.id)}" data-kind="rooms" data-tip="导出分房表">${icon('external')}<span>导出</span></button>
            ${canEditRooms ? `<div class="rm2-more-wrap">
              <button type="button" class="lg-ico-step ${moreOpen ? 'is-active' : ''}" data-action="rm2-toggle-more-menu" data-tip="酒店配置、费用测算、锁定与清空">${ICON_MORE}</button>
              ${moreOpen ? `
                <div class="rm2-more-menu" data-stop-prop="1">
                  <button type="button" class="rm2-more-item" data-action="rm2-open-hotel-modal" data-id="${esc(project.id)}" data-mode="edit" data-hid="${esc(activeHotel.id)}">${icon('sliders')}<span>酒店与房型设置</span></button>
                  <button type="button" class="rm2-more-item" data-action="rm2-open-fee-modal" data-id="${esc(project.id)}" data-hid="${esc(activeHotel.id)}">${ICON_CALC}<span>房费核算计算器</span></button>
                  <div class="rm2-more-sep"></div>
                  <button type="button" class="rm2-more-item" ${hotelRooms.length === 0 ? 'disabled' : ''} data-action="rm2-hotel-lock-all" data-id="${esc(project.id)}" data-hid="${esc(activeHotel.id)}" data-val="${allHotelLocked ? '0' : '1'}">${allHotelLocked ? ICON_LOCK_OPEN : ICON_LOCK_CLOSED}<span>${allHotelLocked ? `解锁本酒店全部 (${hotelRooms.length}间)` : `锁定本酒店全部 (${hotelRooms.length}间)`}</span></button>
                  <button type="button" class="rm2-more-item is-danger ${clearSubOpen ? 'is-expanded' : ''}" data-action="rm2-toggle-clear-menu">${ICON_CLEAR}<span>清空未锁定房间 ${clearSubOpen ? '▾' : '▸'}</span></button>
                  ${clearSubOpen ? `
                    <div class="rm2-more-subclear">
                      <button type="button" class="rm2-clear-opt" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-clear-exec" data-id="${esc(project.id)}" data-scope="day_hotel" data-hid="${esc(activeHotel.id)}" data-day="${esc(selectedDay)}">
                        <span>1. 清空当前</span>
                        <small>${formatShortYmd(selectedDay)} · ${esc(activeHotel.name)}</small>
                      </button>
                      ${!isHotelRestricted ? `<button type="button" class="rm2-clear-opt" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-clear-exec" data-id="${esc(project.id)}" data-scope="day_all" data-day="${esc(selectedDay)}">
                        <span>2. 清空当日入住</span>
                        <small>${formatShortYmd(selectedDay)} · 全部酒店</small>
                      </button>` : ''}
                      <button type="button" class="rm2-clear-opt" data-action="rm2-clear-exec" data-id="${esc(project.id)}" data-scope="all_hotel" data-hid="${esc(activeHotel.id)}">
                        <span>3. 清空当前酒店全期</span>
                        <small>全部未封账日 · ${esc(activeHotel.name)}</small>
                      </button>
                      ${!isHotelRestricted ? `<button type="button" class="rm2-clear-opt is-danger ${confirmAll ? 'is-armed' : ''}" data-action="rm2-clear-exec" data-id="${esc(project.id)}" data-scope="all_all">
                        <span>${confirmAll ? '确认：全部清空？' : '4. 全部清空'}</span>
                        <small>${confirmAll ? '再次点击立即清空全部未封账日' : '全部酒店 · 全部未封账日'}</small>
                      </button>` : ''}
                    </div>
                  ` : ''}
                </div>
              ` : ''}
            </div>` : ''}
          `;
        })() : `
          <button type="button" class="lg-act-btn is-secondary" data-action="export-logistics-excel" data-id="${esc(project.id)}" data-kind="rooms" data-tip="导出分房表">${icon('external')}<span>导出</span></button>
        `}
      </div>
    </div>
  `;

  // Precompute per-day stats & Smart Collapse Segments (v1.1.58: mid-trip hotel switch counts each day by actual stay or assigned_hotel_from)
  const activeGuestIdSet = new Set(activeGuests.map((g) => g.guest_id));
  const hotelAssignedGuests = activeHotelId ? activeGuests.filter((g) => getGuestHotelId(g) === activeHotelId) : [];
  const hotelHasAnyStays = Boolean(activeHotelId && stays.some((st) => activeGuestIdSet.has(st.guest_id) && activeHotelRoomIds.has(st.room_id)));
  const useHotelScopedStats = Boolean(activeHotelId && (isHotelRestricted || hotelAssignedGuests.length > 0 || hotelHasAnyStays));
  const dayStatsMap = {};
  for (const d of timelineDays) {
    const anyStayOnDaySet = new Set();
    const assignedSet = new Set();
    for (const st of stays) {
      if (!activeGuestIdSet.has(st.guest_id) || !(st.check_in <= d && d < st.check_out)) continue;
      anyStayOnDaySet.add(st.guest_id);
      if (!useHotelScopedStats || activeHotelRoomIds.has(st.room_id)) {
        assignedSet.add(st.guest_id);
      }
    }
    let expectedOnDay = 0;
    if (useHotelScopedStats) {
      // 1. Guests actually staying in this hotel on day d always belong to this hotel's expected count on day d
      const expectedSet = new Set(assignedSet);
      // 2. Plus guests assigned to this hotel (respecting assigned_hotel_from) who have NO stay anywhere on day d
      for (const g of hotelAssignedGuests) {
        if (anyStayOnDaySet.has(g.guest_id)) continue;
        const gFrom = String(g.assigned_hotel_from || '').trim();
        if (gFrom && d < gFrom) continue;
        const w = tripWindows[g.guest_id];
        if (!w || (w.check_in <= d && d < w.check_out)) {
          expectedSet.add(g.guest_id);
        }
      }
      expectedOnDay = expectedSet.size;
    } else {
      const expectedSet = new Set(assignedSet);
      for (const g of activeGuests) {
        const w = tripWindows[g.guest_id];
        if (!w || (w.check_in <= d && d < w.check_out)) {
          expectedSet.add(g.guest_id);
        }
      }
      expectedOnDay = expectedSet.size;
    }
    dayStatsMap[d] = { expectedOnDay, assignedOnDay: assignedSet.size };
  }

  const expandedTlGroups = state.roomExpandedTimelineGroups || {};
  const buildTimelineSegments = () => {
    if (!activeHotel || timelineDays.length <= 2) {
      return timelineDays.map((d) => ({ type: 'day', day: d }));
    }
    const hasWindow = Boolean(String(activeHotel.active_from || '').trim() || String(activeHotel.active_to || '').trim());
    const segs = [];
    if (hasWindow) {
      let buf = [];
      const flushBuf = () => {
        if (!buf.length) return;
        const containsSel = buf.includes(selectedDay);
        if (buf.length >= 2 && !containsSel) {
          const gKey = `${project.id}_${activeHotel.id}_inact_${buf[0]}`;
          if (expandedTlGroups[gKey]) {
            segs.push({ type: 'fold_btn', gKey, label: `收起非周期 (${buf.length}天)` });
            for (const bd of buf) segs.push({ type: 'day', day: bd });
          } else {
            segs.push({ type: 'capsule', kind: 'inactive', gKey, days: [...buf] });
          }
        } else {
          for (const bd of buf) segs.push({ type: 'day', day: bd });
        }
        buf = [];
      };
      for (const d of timelineDays) {
        if (!isDayActiveForHotel(d, activeHotel)) buf.push(d);
        else { flushBuf(); segs.push({ type: 'day', day: d }); }
      }
      flushBuf();
      return segs;
    }

    // Full-cycle hotel: when > 7 days, focus core ~7-day peak window and collapse leading/trailing sparse runs
    if (timelineDays.length <= 7) {
      return timelineDays.map((d) => ({ type: 'day', day: d }));
    }
    const peakExp = Math.max(...timelineDays.map((d) => dayStatsMap[d]?.expectedOnDay || 0), 1);
    const sparseThresh = Math.max(5, Math.floor(peakExp * 0.15));
    const coreIdxs = [];
    timelineDays.forEach((d, idx) => {
      if ((dayStatsMap[d]?.expectedOnDay || 0) >= sparseThresh) coreIdxs.push(idx);
    });
    if (!coreIdxs.length) {
      return timelineDays.map((d) => ({ type: 'day', day: d }));
    }
    // Keep up to ~7 days centered on core peak (departures wrap up in 1-2 days, so include short tail)
    const lastCore = coreIdxs[coreIdxs.length - 1];
    const coreEnd = (timelineDays.length - 1 - lastCore) <= 3 ? (timelineDays.length - 1) : Math.min(timelineDays.length - 1, lastCore + 1);
    const coreStart = Math.max(0, Math.min(coreIdxs[0], coreEnd - 6));

    const leadDays = timelineDays.slice(0, coreStart);
    const midDays = timelineDays.slice(coreStart, coreEnd + 1);
    const tailDays = timelineDays.slice(coreEnd + 1);

    if (leadDays.length >= 3 && !leadDays.includes(selectedDay)) {
      const gKey = `${project.id}_${activeHotel.id}_lead`;
      if (expandedTlGroups[gKey]) {
        segs.push({ type: 'fold_btn', gKey, label: `◂ 收起先遣 (${leadDays.length}天)` });
        for (const d of leadDays) segs.push({ type: 'day', day: d });
      } else {
        const maxLead = Math.max(...leadDays.map((d) => dayStatsMap[d]?.expectedOnDay || 0));
        const kind = (maxLead <= 2 && leadDays.length >= 7) ? 'anomaly' : 'sparse';
        segs.push({ type: 'capsule', kind, gKey, days: leadDays, maxExpected: maxLead });
      }
    } else {
      for (const d of leadDays) segs.push({ type: 'day', day: d });
    }

    for (const d of midDays) segs.push({ type: 'day', day: d });

    if (tailDays.length >= 3 && !tailDays.includes(selectedDay)) {
      const gKey = `${project.id}_${activeHotel.id}_tail`;
      if (expandedTlGroups[gKey]) {
        for (const d of tailDays) segs.push({ type: 'day', day: d });
        segs.push({ type: 'fold_btn', gKey, label: `收起尾期 (${tailDays.length}天) ▸` });
      } else {
        const maxTail = Math.max(...tailDays.map((d) => dayStatsMap[d]?.expectedOnDay || 0));
        segs.push({ type: 'capsule', kind: 'sparse', gKey, days: tailDays, maxExpected: maxTail });
      }
    } else {
      for (const d of tailDays) segs.push({ type: 'day', day: d });
    }
    return segs;
  };
  const timelineSegments = buildTimelineSegments();

  // Lightweight precision Calendar Timeline Strip + View Switcher + Day Close
  const calendarRailHtml = activeHotel ? `
    <div class="rm2-cal-rail">
      <div class="rm2-cal-days">
        ${timelineSegments.map((seg) => {
          if (seg.type === 'fold_btn') {
            return `<button type="button" class="lg-ico-step rm2-cal-fold-ico" data-action="rm2-toggle-tl-group" data-gkey="${esc(seg.gKey)}" data-tip="${esc(seg.label)}">${ICON_FOLD_LEFT}</button>`;
          }
          if (seg.type === 'capsule') {
            const rangeTxt = `${formatShortYmd(seg.days[0])}–${formatShortYmd(seg.days[seg.days.length - 1])}`;
            if (seg.kind === 'inactive') {
              return `
                <button type="button" class="rm2-cal-capsule" data-action="rm2-toggle-tl-group" data-gkey="${esc(seg.gKey)}" title="点击展开这 ${seg.days.length} 天非「${esc(activeHotel.name)}」周期日期">
                  <span class="rm2-cap-top tabular">${rangeTxt} ▸</span>
                  <span class="rm2-cap-sub">${seg.days.length}天 · 非本酒店周期</span>
                </button>
              `;
            }
            const isAnom = seg.kind === 'anomaly';
            return `
              <button type="button" class="rm2-cal-capsule ${isAnom ? 'is-anomaly' : 'is-sparse'}" data-action="rm2-toggle-tl-group" data-gkey="${esc(seg.gKey)}" title="点击展开这 ${seg.days.length} 天查看或排房">
                <span class="rm2-cap-top tabular">${isAnom ? '疑似错填/先遣' : '先遣稀疏期'} ${rangeTxt} ▸</span>
                <span class="rm2-cap-sub tabular">${seg.days.length}天 · 仅 ${seg.maxExpected} 人</span>
              </button>
            `;
          }
          const d = seg.day;
          const isClosed = closedSet.has(d);
          const isActive = d === selectedDay;
          const isHotelDay = isDayActiveForHotel(d, activeHotel);
          const hasHotelStays = hotelHasStayOnDay(d);
          const isDisabledDay = !isHotelDay && !hasHotelStays;
          const expectedOnDay = dayStatsMap[d]?.expectedOnDay || 0;
          const assignedOnDay = dayStatsMap[d]?.assignedOnDay || 0;
          const pct = expectedOnDay > 0 ? Math.min(100, Math.round((assignedOnDay / expectedOnDay) * 100)) : (assignedOnDay > 0 ? 100 : 0);
          const isOverAssigned = assignedOnDay > expectedOnDay;
          const isDoneDay = !isOverAssigned && expectedOnDay > 0 && assignedOnDay === expectedOnDay;
          const hasUnassigned = expectedOnDay > 0 && assignedOnDay < expectedOnDay;
          const hasC = stayConflicts.some((c) => c.day === d) || isOverAssigned;
          const inactiveTip = !isHotelDay
            ? (hasHotelStays ? ` · 非「${activeHotel?.name || '本酒店'}」周期（已有排房可查看）` : ` · 非「${activeHotel?.name || '本酒店'}」入住周期`)
            : '';
          const overTip = isOverAssigned
            ? ` · 异常：实分比应住多 ${assignedOnDay - expectedOnDay} 人（请核对行程时间或跨店归属）`
            : '';
          return `
            <button type="button" class="rm2-cal-day ${isActive ? 'is-active' : ''} ${isClosed ? 'is-closed' : ''} ${!isHotelDay ? 'is-hotel-inactive' : ''} ${isDoneDay ? 'is-done' : ''} ${isOverAssigned ? 'is-over-assigned' : ''} ${hasUnassigned ? 'has-pending' : ''} ${hasC ? 'has-conflict' : ''}" ${isDisabledDay ? 'disabled' : ''} data-action="rm2-select-day" data-id="${esc(project.id)}" data-day="${esc(d)}" title="${esc(d)}（周${getWeekdayCn(d)}）· 已分房 ${assignedOnDay} / 应住 ${expectedOnDay} 人${overTip}${isClosed ? ' · 已封账锁定' : ''}${hasC && !isOverAssigned ? ' · 有排房冲突' : ''}${inactiveTip}">
              ${hasC ? '<span class="rm2-cal-cf-dot"></span>' : ''}
              <span class="rm2-cal-md tabular">${formatShortYmd(d)}<small>周${getWeekdayCn(d)}</small></span>
              <span class="rm2-cal-sub tabular">${isClosed ? `${ICON_LOCK_CLOSED} ` : ''}${assignedOnDay}/${expectedOnDay}</span>
              <span class="rm2-cal-bar"><i style="width:${pct}%"></i></span>
            </button>
          `;
        }).join('')}
      </div>
      <div class="rm2-cal-actions">
        ${stayConflicts.length > 0 ? `
          <button type="button" class="rm2-cal-cf-btn" data-action="rm2-open-conflict" data-id="${esc(project.id)}" data-cid="${esc(stayConflicts[0].conflict_id)}">
            <span class="rm2-cf-dot-inline"></span>${stayConflicts.length} 冲突
          </button>
        ` : ''}
        <div class="rm2-view-seg rm2-view-seg-ico">
          <button type="button" class="rm2-view-btn rm2-view-ico ${viewMode === 'cards' ? 'is-active' : ''}" data-action="rm2-set-view" data-id="${esc(project.id)}" data-mode="cards" data-tip="按日卡片">${ICON_VIEW_CARDS}</button>
          <button type="button" class="rm2-view-btn rm2-view-ico ${viewMode === 'gantt' ? 'is-active' : ''}" data-action="rm2-set-view" data-id="${esc(project.id)}" data-mode="gantt" data-tip="房态甘特（只读总览）">${ICON_VIEW_GANTT}</button>
        </div>
        ${viewMode === 'gantt' ? `
          ${timelineDays.length > 7 ? `
            <div class="rm2-view-seg">
              <button type="button" class="rm2-view-btn ${ganttZoom === 'all' ? 'is-active' : ''}" data-action="rm2-gantt-zoom" data-id="${esc(project.id)}" data-zoom="all">智能 (${timelineDays.length}天)</button>
              <button type="button" class="rm2-view-btn ${ganttZoom === 'week' ? 'is-active' : ''}" data-action="rm2-gantt-zoom" data-id="${esc(project.id)}" data-zoom="week">聚焦7天</button>
            </div>
          ` : ''}
          <button type="button" class="lg-ico-step ${isGanttFs ? 'is-active' : ''}" data-action="rm2-toggle-gantt-fs" data-tip="${isGanttFs ? '退出沉浸全屏 (Esc)' : '甘特图沉浸全屏'}">${isGanttFs ? ICON_EXIT_FS : ICON_EXPAND_FS}</button>
        ` : (canEditRooms ? (isSelectedDayClosed ? `
          <button type="button" class="rm2-close-day-btn is-closed" data-action="rm2-reopen-day" data-id="${esc(project.id)}" data-hid="${esc(activeHotel.id)}" data-day="${esc(selectedDay)}" data-tip="解除「${esc(activeHotel.name)}」${formatShortYmd(selectedDay)} 封账锁定以便修改">${ICON_LOCK_CLOSED} 解锁重审</button>
        ` : `
          <button type="button" class="rm2-close-day-btn" data-action="rm2-close-day" data-id="${esc(project.id)}" data-hid="${esc(activeHotel.id)}" data-day="${esc(selectedDay)}" data-tip="仅封账锁定「${esc(activeHotel.name)}」${formatShortYmd(selectedDay)}，不影响其他酒店">${ICON_CHECK_SM} 本店封账</button>
        `) : '')}
      </div>
    </div>
  ` : '';

  const renderHotelModalOnly = () => {
    if (!(state.hotelConfigModal && state.hotelConfigModal.taskId === project.id)) return '';
    const hm = state.hotelConfigModal;
    const totalCapEst = (hm.types || []).reduce((s, t) => s + (Number(t.cap) || 0) * (Number(t.count) || 0), 0);
    return `
      <div class="rm2-modal-backdrop" data-rm2-backdrop-close="hotel">
        <div class="rm2-modal" data-stop-prop="1">
          <div class="rm2-modal-head">
            <span>${hm.mode === 'add' ? '添加酒店与房型配额' : '酒店与房型设置'}</span>
            <button type="button" class="btn-ghost-xs" data-action="rm2-close-hotel-modal">关闭</button>
          </div>
          <div class="rm2-field-row">
            <div class="rm2-field" style="flex:1.4;">
              <label class="meta-caption">酒店名称</label>
              <input type="text" class="rm2-input" data-hm-field="name" value="${esc(hm.name || '')}" placeholder="例如：客户酒店" />
            </div>
            <div class="rm2-field" style="flex:1;">
              <label class="meta-caption">启用首晚（可选）</label>
              <select class="lg-select" data-hm-field="active_from">
                <option value="">不限（全周期）</option>
                ${timelineDays.map((d) => `<option value="${esc(d)}" ${hm.active_from === d ? 'selected' : ''}>${formatShortYmd(d)} 周${getWeekdayCn(d)}</option>`).join('')}
              </select>
            </div>
            <div class="rm2-field" style="flex:1;">
              <label class="meta-caption">启用末晚（可选）</label>
              <select class="lg-select" data-hm-field="active_to">
                <option value="">不限（全周期）</option>
                ${timelineDays.map((d) => `<option value="${esc(d)}" ${hm.active_to === d ? 'selected' : ''}>${formatShortYmd(d)} 周${getWeekdayCn(d)}</option>`).join('')}
              </select>
            </div>
          </div>
          <div class="rm2-field">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <label class="meta-caption">房型配置（名称 / 人数 / 房间数 / 单价元）</label>
              <button type="button" class="btn-ghost-xs" data-action="rm2-hm-add-type">+ 新增房型</button>
            </div>
            <div class="rm2-hm-grid rm2-hm-head meta-caption">
              <span>房型名称</span><span>人/间</span><span>房间数</span><span>单价(元)</span><span></span>
            </div>
            <div class="rm2-hm-list">
              ${(hm.types || []).map((t, idx) => `
                <div class="rm2-hm-grid">
                  <input type="text" class="rm2-input" data-hm-idx="${idx}" data-hm-tf="name" value="${esc(t.name)}" />
                  <input type="number" min="1" max="6" class="rm2-input tabular" data-hm-idx="${idx}" data-hm-tf="cap" value="${t.cap}" />
                  <input type="number" min="1" max="200" class="rm2-input tabular" data-hm-idx="${idx}" data-hm-tf="count" value="${t.count}" />
                  <input type="number" min="0" step="10" class="rm2-input tabular" data-hm-idx="${idx}" data-hm-tf="unit_price" value="${t.unit_price || 0}" />
                  <button type="button" class="btn-ghost-xs" data-action="rm2-hm-del-type" data-idx="${idx}">×</button>
                </div>
              `).join('')}
            </div>
          </div>
          <div class="rm2-modal-foot">
            <div style="display:flex;align-items:center;gap:8px;">
              ${hm.mode === 'edit' ? (
                hm.confirmDelete
                  ? `<button type="button" class="btn-ghost-danger btn-xs" data-action="rm2-hm-confirm-del" data-id="${esc(project.id)}">确认删除此酒店？</button>`
                  : `<button type="button" class="btn-ghost-danger btn-xs" data-action="rm2-hm-arm-del">删除酒店</button>`
              ) : ''}
              <span class="meta-caption tabular">可住 <strong id="rm2HmCapTotal">${totalCapEst}</strong> 人</span>
            </div>
            <div style="display:flex;gap:6px;">
              <button type="button" class="btn-secondary btn-xs" data-action="rm2-close-hotel-modal">取消</button>
              <button type="button" class="btn-primary btn-xs" data-action="rm2-hm-save" data-id="${esc(project.id)}">保存配置</button>
            </div>
          </div>
        </div>
      </div>
    `;
  };

  if (!activeHotel) {
    return `
      ${hotelTabsBar}
      ${renderLinkageBanner(project, board.cancelled_occupied)}
      <div class="lg-empty">
        <div class="meta-caption">尚未配置酒店与房型配额。点击上方「+ 添加酒店」输入酒店名称、房型、核定人数与房间数量，即可开始可视化分房。</div>
      </div>
      ${renderHotelModalOnly()}
    `;
  }

  const contextBarHtml = (viewMode === 'gantt' || !canEditRooms) ? '' : selectedIds.length > 1 ? `
    <div class="rm2-context-bar is-selected">
      <div class="rm2-stats tabular">
        <span>已多选 <strong>${selectedIds.length}</strong> 间</span>
        <span class="meta-caption">Shift 连选 · Ctrl 多选</span>
      </div>
      <div class="rm2-sel-actions">
        <button type="button" class="lg-ico-step" data-action="rm2-batch-op" data-id="${esc(project.id)}" data-op="batch_set_lock" data-val="1" data-tip="批量锁定选中房间（粗排跳过）">${ICON_LOCK_CLOSED}</button>
        <button type="button" class="lg-ico-step" data-action="rm2-batch-op" data-id="${esc(project.id)}" data-op="batch_set_lock" data-val="0" data-tip="批量解锁选中房间">${ICON_LOCK_OPEN}</button>
        <button type="button" class="lg-ico-step" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-batch-op" data-id="${esc(project.id)}" data-op="batch_checkin" data-val="1" data-day="${esc(selectedDay)}" data-tip="${isSelectedDayClosed ? '已封账日期不可修改入住状态' : `批量确认 ${formatShortYmd(selectedDay)} 实际入住`}">${ICON_CHECK_SM}</button>
        <button type="button" class="lg-ico-step is-danger" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-batch-op" data-id="${esc(project.id)}" data-op="batch_delete" data-tip="${isSelectedDayClosed ? '已封账日期不可删房' : `批量删除选中的 ${selectedIds.length} 间房`}">${ICON_CLEAR}</button>
        <button type="button" class="lg-ico-step" data-action="rm2-clear-sel" data-id="${esc(project.id)}" data-tip="取消选中">${ICON_CLOSE_SM}</button>
      </div>
    </div>
  ` : selectedRoom ? `
    <div class="rm2-context-bar is-selected">
      <div class="rm2-stats tabular">
        <span>已选中 <strong>${esc(selectedRoom.room_no || selectedRoom.room_id)}</strong></span>
        <span>${esc(selectedRoom.room_type)} · 核定 ${selectedRoom.capacity}人${Number(selectedRoom.extra_cap || 0) > 0 ? `（+${selectedRoom.extra_cap}）` : ''}</span>
      </div>
      <div class="rm2-sel-actions">
        <button type="button" class="lg-ico-step" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-room-op" data-id="${esc(project.id)}" data-op="add_placeholder" data-rid="${esc(selectedRoom.room_id)}" data-tip="设为单住占位">${ICON_PH}</button>
        <button type="button" class="lg-ico-step" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-room-op" data-id="${esc(project.id)}" data-op="extra_bed" data-rid="${esc(selectedRoom.room_id)}" data-tip="增加床位 (+1)">${ICON_BED_PLUS}</button>
        ${Number(selectedRoom.extra_cap || 0) > 0 ? `<button type="button" class="lg-ico-step" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-room-op" data-id="${esc(project.id)}" data-op="reduce_bed" data-rid="${esc(selectedRoom.room_id)}" data-tip="减少床位 (-1)">${ICON_BED_MINUS}</button>` : ''}
        <button type="button" class="lg-ico-step ${(roomDayMeta[selectedRoom.room_id]?.activeStays?.length > 0 && roomDayMeta[selectedRoom.room_id].activeStays.every((s) => (s.checked_in_days || []).includes(selectedDay))) ? 'is-ok' : ''}" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-room-op" data-id="${esc(project.id)}" data-op="toggle_checkin" data-rid="${esc(selectedRoom.room_id)}" data-day="${esc(selectedDay)}" data-tip="${isSelectedDayClosed ? '已封账日期不可修改入住状态' : `切换本房 ${formatShortYmd(selectedDay)} 全员入住确认`}">${ICON_CHECK_SM}</button>
        <button type="button" class="lg-ico-step ${selectedRoom.locked ? 'is-active' : ''}" data-action="rm2-room-op" data-id="${esc(project.id)}" data-op="toggle_lock" data-rid="${esc(selectedRoom.room_id)}" data-tip="${selectedRoom.locked ? '解锁房间' : '锁定房间（粗排跳过）'}">${selectedRoom.locked ? ICON_LOCK_CLOSED : ICON_LOCK_OPEN}</button>
        <button type="button" class="lg-ico-step is-danger" ${isSelectedDayClosed ? 'disabled' : ''} data-action="rm2-room-op" data-id="${esc(project.id)}" data-op="delete_room" data-rid="${esc(selectedRoom.room_id)}" data-tip="删除此房间">${ICON_CLEAR}</button>
        <button type="button" class="lg-ico-step" data-action="rm2-clear-sel" data-id="${esc(project.id)}" data-tip="取消选中">${ICON_CLOSE_SM}</button>
      </div>
    </div>
  ` : '';

  const sortedTypes = [...(activeHotel.roomTypes || [])].sort((a, b) => (a.order || 0) - (b.order || 0));

  // Modals (Picker / Hotel Config / Fee Calculator / Stay Edit & Split / Conflict Resolver / Day Close Audit)
  let modalsHtml = '';
  if (state.roomPickerModal && state.roomPickerModal.taskId === project.id) {
    const pRoom = rooms.find((r) => r.room_id === state.roomPickerModal.roomId);
    if (pRoom) {
      const pq = (state.roomPickerModal.query || '').trim().toLowerCase();
      const candidates = activeGuests.filter((g) => {
        if (!pq) return true;
        return `${g.name}${getIdLast4(g)} ${g.dept || ''} ${g.gender || ''}`.toLowerCase().includes(pq);
      }).sort((a, b) => (locMap[a.guest_id] ? 1 : 0) - (locMap[b.guest_id] ? 1 : 0) || (a.dept || '').localeCompare(b.dept || '', 'zh-CN'));
      modalsHtml += `
        <div class="rm2-modal-backdrop" data-rm2-backdrop-close="picker">
          <div class="rm2-modal rm2-modal-sm" data-stop-prop="1">
            <div class="rm2-modal-head">
              <span>调入人员至 ${esc(pRoom.room_no || pRoom.room_id)}</span>
              <button type="button" class="btn-ghost-xs" data-action="rm2-close-picker">关闭</button>
            </div>
            <input type="text" class="rm2-input" id="rm2PickerInput" value="${esc(state.roomPickerModal.query || '')}" placeholder="搜索姓名 / 部门 / 身份证后4位…" />
            <div class="rm2-picker-list">
              ${candidates.length ? candidates.map((g) => {
                const loc = locMap[g.guest_id];
                const isHere = loc && loc.roomId === pRoom.room_id;
                const dotCls = g.gender === '男' ? 'male' : 'female';
                const disp = formatGuestDisplay(g, dupSet);
                const w = tripWindows[g.guest_id];
                const spanTxt = w ? `${formatShortYmd(w.check_in)}-${formatShortYmd(w.check_out)}` : '';
                const locTxt = isHere ? '已在本房' : loc ? `调离 ${loc.hotelName} ${loc.roomNo}` : (spanTxt || '待分房');
                return `
                  <button type="button" class="rm2-picker-item" data-action="rm2-pick-guest" data-id="${esc(project.id)}" data-rid="${esc(pRoom.room_id)}" data-gid="${esc(g.guest_id)}" ${isHere ? 'disabled' : ''}>
                    <span class="rm2-name-row"><i class="rm2-sex-dot ${dotCls}"></i>${renderRoleBadge(g)}<span class="tabular">${esc(disp)}</span><span class="meta-caption">${esc(g.dept || '')}</span></span>
                    <span class="rm2-picker-loc ${loc && !isHere ? 'is-move' : ''}">${esc(locTxt)}</span>
                  </button>
                `;
              }).join('') : `<div class="meta-caption" style="text-align:center;padding:16px 0;">无匹配人员</div>`}
            </div>
          </div>
        </div>
      `;
    }
  }

  modalsHtml += renderHotelModalOnly();

  if (state.roomFeeModal && state.roomFeeModal.taskId === project.id) {
    const fm = state.roomFeeModal;
    const feeHotel = hotels.find((h) => h.id === fm.hotelId) || activeHotel;
    const fRooms = rooms.filter((r) => (r.hotel_id ? r.hotel_id === feeHotel.id : (r.hotel_name || '主酒店') === feeHotel.name));
    const rawMode = fm.billing_mode || 'room_nights';
    const mode = rawMode === 'checked_in' ? 'room_nights' : rawMode;
    const discount = Math.max(0.1, Math.min(1, Number(fm.discount || 1)));
    const hNStat = hotelNightStats[feeHotel.id] || hotelNightStats[feeHotel.name] || { closed_room_nights: 0, planned_room_nights: 0, total_room_nights: 0 };
    const hotelSpanDays = timelineDays.filter((d) => isDayActiveForHotel(d, feeHotel));
    const cycleNights = Math.max(1, hotelSpanDays.length || timelineDays.length);
    let grandTotal = 0;
    const breakdownRows = (feeHotel.roomTypes || []).map((rt) => {
      const rtRms = fRooms.filter((r) => (r.room_type_id ? r.room_type_id === rt.id : r.room_type === rt.name));
      const bookedCnt = rtRms.length;
      let actualRoomNights = 0;
      let closedRoomNights = 0;
      for (const r of rtRms) {
        const rStays = staysByRoom[r.room_id] || [];
        for (const d of timelineDays) {
          const hasPh = (r.slots || []).some((sl) => sl.type === 'placeholder');
          const occupied = rStays.some((st) => st.check_in <= d && d < st.check_out) || (hasPh && isDayActiveForHotel(d, feeHotel));
          if (occupied) {
            actualRoomNights += 1;
            if (closedSet.has(d)) closedRoomNights += 1;
          }
        }
      }
      const billNights = mode === 'booked'
        ? (bookedCnt * cycleNights)
        : mode === 'closed_nights'
          ? closedRoomNights
          : actualRoomNights;
      const price = Number(rt.unit_price || 0);
      const sub = billNights * price * discount;
      grandTotal += sub;
      return { name: rt.name, price, bookedCnt, billNights, sub };
    });
    const colLabel = mode === 'booked'
      ? `计费间夜 (×${cycleNights}晚)`
      : mode === 'closed_nights'
        ? '已封账间夜'
        : '实际排房间夜';

    modalsHtml += `
      <div class="rm2-modal-backdrop" data-rm2-backdrop-close="fee">
        <div class="rm2-modal" data-stop-prop="1">
          <div class="rm2-modal-head">
            <span>房费核算 · ${esc(feeHotel.name)}</span>
            <button type="button" class="btn-ghost-xs" data-action="rm2-close-fee-modal">关闭</button>
          </div>
          <div class="meta-caption tabular" style="padding:4px 0 8px;">时间轴自动核算：已封账 <strong>${hNStat.closed_room_nights || 0}</strong> 间夜 · 预估 <strong>${hNStat.planned_room_nights || 0}</strong> 间夜 · 合计 <strong>${hNStat.total_room_nights || 0}</strong> 间夜（周期 ${cycleNights} 晚）</div>
          <div class="rm2-fee-controls" style="grid-template-columns:1.6fr 1fr;">
            <label class="rm2-field">
              <span class="meta-caption">计费口径（自动按时间轴计算）</span>
              <select class="lg-select" data-fee-field="billing_mode">
                <option value="room_nights" ${mode === 'room_nights' ? 'selected' : ''}>按实际排房/实住间夜数</option>
                <option value="closed_nights" ${mode === 'closed_nights' ? 'selected' : ''}>仅按已封账实住间夜数</option>
                <option value="booked" ${mode === 'booked' ? 'selected' : ''}>按预定全房 × 酒店周期（${cycleNights}晚）</option>
              </select>
            </label>
            <label class="rm2-field">
              <span class="meta-caption">折扣 (0.1~1)</span>
              <input type="number" min="0.1" max="1" step="0.05" class="rm2-input tabular" data-fee-field="discount" value="${discount}" />
            </label>
          </div>
          <table class="md-table lg-table tabular">
            <thead>
              <tr><th>房型</th><th>单价</th><th>预定</th><th>${colLabel}</th><th>小计(元)</th></tr>
            </thead>
            <tbody>
              ${breakdownRows.map((b) => `
                <tr>
                  <td>${esc(b.name)}</td>
                  <td>${b.price > 0 ? `¥${b.price}` : '未填'}</td>
                  <td>${b.bookedCnt}间</td>
                  <td><strong>${b.billNights}</strong></td>
                  <td><strong>¥${b.sub.toFixed(0)}</strong></td>
                </tr>
              `).join('')}
            </tbody>
          </table>
          <div class="rm2-modal-foot">
            <span class="tabular" style="font-size:13px;">预计总房费：<strong style="font-size:15px;">¥${grandTotal.toFixed(0)}</strong>（${(discount * 10).toFixed(1)}折）</span>
            <div style="display:flex;gap:6px;">
              <button type="button" class="btn-secondary btn-xs" data-action="rm2-close-fee-modal">关闭</button>
              <button type="button" class="btn-primary btn-xs" data-action="rm2-save-fee-settings" data-id="${esc(project.id)}">保存核算口径</button>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  // Stay Edit & Split Hotel Modal
  if (state.roomStayModal && state.roomStayModal.taskId === project.id) {
    const st = stays.find((x) => x.stay_id === state.roomStayModal.stayId);
    if (st) {
      const g = guestMap[st.guest_id] || { name: st.guest_id };
      const rm = roomById[st.room_id] || { room_no: st.room_id };
      const splitDays = timelineDays.filter((d) => d > st.check_in && d < st.check_out && !closedSet.has(d));
      const refSplitDay = splitDays[0] || st.check_in;
      const otherRooms = rooms
        .filter((r) => r.room_id !== st.room_id)
        .map((r) => {
          const cap = Number(r.capacity || 2) + Number(r.extra_cap || 0);
          const occStays = (staysByRoom[r.room_id] || []).filter((s) => s.check_in <= refSplitDay && refSplitDay < s.check_out);
          const occ = occStays.length;
          const locked = Boolean(r.locked);
          let statusTxt = '空房';
          let sortKey = 0;
          if (locked) { statusTxt = '已锁'; sortKey = 3; }
          else if (occ >= cap) { statusTxt = '已满'; sortKey = 2; }
          else if (occ > 0) {
            const firstSex = (guestMap[occStays[0].guest_id]?.gender === '男') ? '男' : '女';
            statusTxt = `${occ}/${cap}·${firstSex}`;
            sortKey = 1;
          }
          return { r, statusTxt, sortKey };
        })
        .sort((a, b) => a.sortKey - b.sortKey);
      const startChoices = Array.from(new Set([...timelineDays, st.check_in])).sort();
      const endChoices = Array.from(new Set([...timelineDays.slice(1), addDaysYmd(timelineDays[timelineDays.length - 1], 1), st.check_out])).sort();
      modalsHtml += `
        <div class="rm2-modal-backdrop" data-rm2-backdrop-close="stay">
          <div class="rm2-modal rm2-modal-sm" data-stop-prop="1">
            <div class="rm2-modal-head">
              <span>入住段设置 · ${esc(g.name)}（${esc(rm.room_no || rm.room_id)} 房）</span>
              <button type="button" class="btn-ghost-xs" data-action="rm2-close-stay-modal">关闭</button>
            </div>
            <div class="rm2-field-row">
              <div class="rm2-field" style="flex:1;">
                <label class="meta-caption">入住日期（首晚）</label>
                <select class="lg-select" id="rm2StayEditIn">
                  ${startChoices.map((d) => `<option value="${esc(d)}" ${d === st.check_in ? 'selected' : ''}>${formatShortYmd(d)} (周${getWeekdayCn(d)})</option>`).join('')}
                </select>
              </div>
              <div class="rm2-field" style="flex:1;">
                <label class="meta-caption">退房日期（离店日）</label>
                <select class="lg-select" id="rm2StayEditOut">
                  ${endChoices.map((d) => `<option value="${esc(d)}" ${d === st.check_out ? 'selected' : ''}>${formatShortYmd(d)} (周${getWeekdayCn(d)})</option>`).join('')}
                </select>
              </div>
            </div>
            ${(canEditRooms && splitDays.length > 0 && otherRooms.length > 0) ? `
              <div class="rm2-split-box">
                <div class="meta-caption" style="margin-bottom:6px;color:var(--text-1);font-weight:600;">中途换酒店 / 换房（拆段）</div>
                <div class="rm2-field-row">
                  <div class="rm2-field" style="flex:1;">
                    <label class="meta-caption">从哪天起切换</label>
                    <select class="lg-select" id="rm2StaySplitDay">
                      ${splitDays.map((d) => `<option value="${esc(d)}">${formatShortYmd(d)} 起</option>`).join('')}
                    </select>
                  </div>
                  <div class="rm2-field" style="flex:1.4;">
                    <label class="meta-caption">目标酒店房间</label>
                    <select class="lg-select" id="rm2StaySplitRoom">
                      ${otherRooms.map(({ r, statusTxt }) => `<option value="${esc(r.room_id)}">${esc(r.hotel_name || '')} ${esc(r.room_no || r.room_id)} · ${esc(r.room_type)} [${statusTxt}]</option>`).join('')}
                    </select>
                  </div>
                </div>
                <div style="display:flex;justify-content:flex-end;margin-top:8px;">
                  <button type="button" class="btn-secondary btn-xs" data-action="rm2-exec-split-stay" data-id="${esc(project.id)}" data-sid="${esc(st.stay_id)}">执行拆段换房</button>
                </div>
              </div>
            ` : ''}
            <div class="rm2-modal-foot">
              ${canEditRooms ? `<button type="button" class="btn-ghost-danger btn-xs" data-action="rm2-remove-stay" data-id="${esc(project.id)}" data-sid="${esc(st.stay_id)}">移回待分房</button>` : '<span class="lan-ro-pill">只读模式</span>'}
              <div style="display:flex;gap:6px;">
                <button type="button" class="btn-secondary btn-xs" data-action="rm2-close-stay-modal">关闭</button>
                ${canEditRooms ? `<button type="button" class="btn-primary btn-xs" data-action="rm2-save-stay-dates" data-id="${esc(project.id)}" data-sid="${esc(st.stay_id)}">保存日期</button>` : ''}
              </div>
            </div>
          </div>
        </div>
      `;
    }
  }

  // Conflict Resolver Modal
  if (state.roomConflictModal && state.roomConflictModal.taskId === project.id) {
    const cf = stayConflicts.find((c) => c.conflict_id === state.roomConflictModal.conflictId) || stayConflicts[0];
    if (cf) {
      const cfStays = stays.filter((s) => (cf.stay_ids || []).includes(s.stay_id));
      const targetStay = cfStays[cfStays.length - 1];
      const earlyStay = cfStays[0];
      const targetSex = targetStay ? ((guestMap[targetStay.guest_id]?.gender === '男') ? '男' : '女') : '';
      const freeRm = rooms.find((r) => {
        if (r.room_id === cf.room_id || r.locked) return false;
        if (cf.hotel_id && r.hotel_id && r.hotel_id !== cf.hotel_id) return false;
        const cap = Number(r.capacity || 2) + Number(r.extra_cap || 0);
        const dayStays = (staysByRoom[r.room_id] || []).filter((s) => s.check_in <= cf.day && cf.day < s.check_out);
        if (dayStays.length >= cap) return false;
        if (targetSex && dayStays.some((s) => ((guestMap[s.guest_id]?.gender === '男') ? '男' : '女') !== targetSex)) return false;
        return true;
      });
      const cfTitle = cf.kind === 'mixed_gender'
        ? '男女混住冲突'
        : cf.kind === 'double_booked'
          ? '重复排房冲突'
          : cf.kind === 'trip_mismatch'
            ? '行程时间与入住冲突'
            : cf.kind === 'hotel_mismatch'
              ? '房间酒店与归属不符'
              : '超员撞床冲突';
      modalsHtml += `
        <div class="rm2-modal-backdrop" data-rm2-backdrop-close="conflict">
          <div class="rm2-modal rm2-modal-sm" data-stop-prop="1">
            <div class="rm2-modal-head">
              <span style="color:#fca5a5;">${cfTitle} · ${esc(cf.room_no || '')}（${formatShortYmd(cf.day)} 晚）</span>
              <button type="button" class="btn-ghost-xs" data-action="rm2-close-conflict-modal">关闭</button>
            </div>
            <div class="rm2-split-box">
              <div class="meta-caption" style="color:var(--text-2);line-height:1.6;">
                ${cf.kind === 'trip_mismatch'
                  ? `该人员航班/行程在店窗口为 <strong>${formatShortYmd(cf.trip_check_in)}–${formatShortYmd(cf.trip_check_out)}</strong>，当前占房为 <strong>${formatShortYmd(cf.stay_check_in)}–${formatShortYmd(cf.stay_check_out)}</strong>（含行程外日期 ${esc((cf.mismatch_days || []).map(formatShortYmd).join('、'))}）：<br/>`
                  : cf.kind === 'hotel_mismatch'
                    ? `该人员当前归属「<strong>${esc(hotelNameById[cf.expected_hotel_id] || cf.expected_hotel_id || '其他酒店')}</strong>」，但占用「<strong>${esc(cf.hotel_name || '')}</strong>」房间：<br/>`
                    : `核定 ${cf.cap} 床，当前重叠 ${cf.count} 人：<br/>`}
                ${cfStays.map((s) => {
                  const g = guestMap[s.guest_id] || { name: s.guest_id };
                  return `• <strong>${esc(g.name)}</strong>（${esc(g.gender || '未填')} · ${formatShortYmd(s.check_in)}–${formatShortYmd(s.check_out)}）`;
                }).join('<br/>')}
              </div>
            </div>
            ${!canEditRooms ? '<div class="meta-caption" style="padding:8px 0;">当前为只读权限，请联系管理员或对应酒店负责人处理。</div>' : `<div class="rm2-solve-list">
              ${cf.kind === 'mixed_gender' ? `
                <div class="rm2-solve-note-box">
                  <label class="meta-caption" for="rm2-mixed-approve-note">同住确认说明（留档便于后续核查；分开后将自动清除）</label>
                  <input type="text" id="rm2-mixed-approve-note" class="rm2-input" value="夫妻/家属同住已确认" placeholder="如：夫妻同住 / 家属同行" />
                  <button type="button" class="rm2-solve-btn is-confirm-ok" data-action="rm2-resolve-conflict" data-id="${esc(project.id)}" data-mode="approve_mixed_gender" data-rid="${esc(cf.room_id)}" data-cday="${esc(cf.day)}" data-gids="${esc((cf.guest_ids || []).join(','))}">
                    <span><strong>确认合规同住（夫妻/家属）并留档</strong><small>消除本房混住告警并记录说明；若后续分房，该记录自动清空</small></span>
                    <span class="rm2-solve-tag">确认留档</span>
                  </button>
                </div>
              ` : ''}
              ${freeRm && targetStay ? `
                <button type="button" class="rm2-solve-btn" data-action="rm2-resolve-conflict" data-id="${esc(project.id)}" data-mode="move_whole" data-sid="${esc(targetStay.stay_id)}" data-trid="${esc(freeRm.room_id)}">
                  <span><strong>方案 1：将 ${esc((guestMap[targetStay.guest_id] || {}).name || '')} 整体改排至空房 ${esc(freeRm.room_no || freeRm.room_id)}</strong><small>全程连住不换房（推荐）</small></span>
                  <span class="rm2-solve-tag">一键执行</span>
                </button>
              ` : ''}
              ${freeRm && earlyStay && earlyStay.check_in < cf.day ? `
                <button type="button" class="rm2-solve-btn" data-action="rm2-resolve-conflict" data-id="${esc(project.id)}" data-mode="split_night" data-sid="${esc(earlyStay.stay_id)}" data-cday="${esc(cf.day)}" data-trid="${esc(freeRm.room_id)}">
                  <span><strong>方案 2：仅将 ${esc((guestMap[earlyStay.guest_id] || {}).name || '')} ${formatShortYmd(cf.day)} 起拆段移至 ${esc(freeRm.room_no || freeRm.room_id)}</strong><small>保留此前已住记录，仅调冲突起止段</small></span>
                  <span class="rm2-solve-tag">拆段过渡</span>
                </button>
              ` : ''}
              ${cf.kind === 'overcap' ? `
                <button type="button" class="rm2-solve-btn" data-action="rm2-resolve-conflict" data-id="${esc(project.id)}" data-mode="extra_bed" data-rid="${esc(cf.room_id)}">
                  <span><strong>方案 3：${esc(cf.room_no)} 房临时加床（+1 床位）</strong><small>核定容量 ${cf.cap} → ${cf.cap + 1} 床</small></span>
                  <span class="rm2-solve-tag">加床解决</span>
                </button>
              ` : ''}
              ${cf.kind === 'double_booked' && targetStay ? `
                <button type="button" class="rm2-solve-btn" data-action="rm2-remove-stay" data-id="${esc(project.id)}" data-sid="${esc(targetStay.stay_id)}">
                  <span><strong>删除重复入住段（${formatShortYmd(targetStay.check_in)}–${formatShortYmd(targetStay.check_out)}）</strong><small>保留另一段正常排房，一键消除重复</small></span>
                  <span class="rm2-solve-tag">一键去重</span>
                </button>
              ` : ''}
              ${cf.kind === 'trip_mismatch' && targetStay ? `
                <button type="button" class="rm2-solve-btn is-confirm-ok" data-action="rm2-align-stay-trip" data-id="${esc(project.id)}" data-sid="${esc(targetStay.stay_id)}" data-ci="${esc(cf.trip_check_in)}" data-co="${esc(cf.trip_check_out)}">
                  <span><strong>按行程对齐入住日期（${formatShortYmd(cf.trip_check_in)}–${formatShortYmd(cf.trip_check_out)}）</strong><small>自动裁去不在店日期，保留封账已锁晚</small></span>
                  <span class="rm2-solve-tag">一键对齐</span>
                </button>
                <button type="button" class="rm2-solve-btn" data-action="rm2-remove-stay" data-id="${esc(project.id)}" data-sid="${esc(targetStay.stay_id)}">
                  <span><strong>移出当前房间</strong><small>将该人员退回待分池重新安排</small></span>
                  <span class="rm2-solve-tag">移出房间</span>
                </button>
              ` : ''}
              ${cf.kind === 'hotel_mismatch' && targetStay ? `
                <button type="button" class="rm2-solve-btn" data-action="rm2-remove-stay" data-id="${esc(project.id)}" data-sid="${esc(targetStay.stay_id)}">
                  <span><strong>移出「${esc(cf.hotel_name || '当前酒店')}」房间</strong><small>释放床位，人员保留在原归属酒店待分池</small></span>
                  <span class="rm2-solve-tag">移出房间</span>
                </button>
              ` : ''}
            </div>`}
          </div>
        </div>
      `;
    }
  }

  // Night Audit / Pre-Day-Close Modal
  if (state.roomDayCloseModal && state.roomDayCloseModal.taskId === project.id) {
    const dm = state.roomDayCloseModal;
    const unconf = dm.unconfirmed || [];
    const resMap = dm.resolutions || {};
    modalsHtml += `
      <div class="rm2-modal-backdrop" data-rm2-backdrop-close="dayclose">
        <div class="rm2-modal" data-stop-prop="1">
          <div class="rm2-modal-head">
            <span>日结封账前核对 · ${formatShortYmd(dm.day)} 晚</span>
            <button type="button" class="btn-ghost-xs" data-action="rm2-close-dayclose-modal">取消</button>
          </div>
          <div class="meta-caption" style="padding-bottom:6px;">
            当日还有 <strong>${unconf.length}</strong> 位已排房人员尚未确认实际入住，请逐一指定处理方式后再封账：
          </div>
          <div class="rm2-audit-list">
            ${unconf.map((u) => {
              const cur = resMap[u.stay_id] || 'checkin';
              return `
                <div class="rm2-audit-row">
                  <div class="rm2-audit-info">
                    <strong>${esc(u.name)}</strong>
                    <span class="meta-caption">${esc(u.hotel_name)} ${esc(u.room_no)} · ${esc(u.dept)}</span>
                  </div>
                  <div class="rm2-audit-opts">
                    <button type="button" class="lg-pill ${cur === 'checkin' ? 'is-active' : ''}" data-action="rm2-audit-pick" data-sid="${esc(u.stay_id)}" data-val="checkin">确认已到</button>
                    <button type="button" class="lg-pill ${cur === 'defer_next_day' ? 'is-active' : ''}" data-action="rm2-audit-pick" data-sid="${esc(u.stay_id)}" data-val="defer_next_day">顺延明日</button>
                    <button type="button" class="lg-pill ${cur === 'release' ? 'is-active' : ''}" data-action="rm2-audit-pick" data-sid="${esc(u.stay_id)}" data-val="release">取消释房</button>
                  </div>
                </div>
              `;
            }).join('')}
          </div>
          <div class="rm2-modal-foot">
            <span class="meta-caption">封账后当日将变为历史只读（可随时解锁重审）</span>
            <div style="display:flex;gap:6px;">
              <button type="button" class="btn-secondary btn-xs" data-action="rm2-close-dayclose-modal">返回检查</button>
              <button type="button" class="btn-primary btn-xs" data-action="rm2-confirm-close-day" data-id="${esc(project.id)}">确认处理并封账</button>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  // Render View A: Daily Cards OR View B: Gantt Matrix
  let boardBodyHtml = '';
  if (viewMode === 'gantt') {
    const selIdx = Math.max(0, timelineDays.indexOf(selectedDay));
    const ganttCols = (ganttZoom === 'week' && timelineDays.length > 7)
      ? timelineDays.slice(Math.max(0, selIdx - 2), Math.min(timelineDays.length, Math.max(0, selIdx - 2) + 7)).map((d) => ({ type: 'day', day: d }))
      : timelineSegments.filter((s) => s.type === 'day' || s.type === 'capsule');
    const colCount = ganttCols.length;
    const dayToColIdx = {};
    ganttCols.forEach((col, cIdx) => {
      if (col.type === 'day') dayToColIdx[col.day] = cIdx;
      else if (col.type === 'capsule') {
        for (const cd of col.days) dayToColIdx[cd] = cIdx;
      }
    });

    boardBodyHtml = `
      <div class="rm2-gantt-wrap">
        <div class="rm2-gantt-head" style="grid-template-columns:136px repeat(${colCount}, minmax(56px, 1fr));">
          <div class="rm2-gantt-corner">房间 / 房型</div>
          ${ganttCols.map((col) => {
            if (col.type === 'capsule') {
              const isInact = col.kind === 'inactive';
              const isAnom = col.kind === 'anomaly';
              return `
                <button type="button" class="rm2-gantt-dcol rm2-gantt-cap-col ${isInact ? 'is-hotel-inactive' : (isAnom ? 'is-anomaly' : 'is-sparse')}" data-action="rm2-toggle-tl-group" data-gkey="${esc(col.gKey)}" title="点击展开这 ${col.days.length} 天">
                  <span class="tabular">${isInact ? '非周期' : (isAnom ? '疑似错填' : '先遣期')} ▸</span>
                  <small class="tabular">${col.days.length}天</small>
                </button>
              `;
            }
            const d = col.day;
            const isC = stayConflicts.some((c) => c.day === d && (c.hotel_id === activeHotel.id || c.hotel_name === activeHotel.name));
            const isHDay = isDayActiveForHotel(d, activeHotel);
            const isDisG = !isHDay && !hotelHasStayOnDay(d);
            return `
              <button type="button" class="rm2-gantt-dcol ${d === selectedDay ? 'is-selected' : ''} ${closedSet.has(d) ? 'is-closed' : ''} ${!isHDay ? 'is-hotel-inactive' : ''} ${isC ? 'has-conflict' : ''}" ${isDisG ? 'disabled' : ''} data-action="rm2-select-day" data-id="${esc(project.id)}" data-day="${esc(d)}">
                <span class="tabular">${formatShortYmd(d)}</span>
                <small>${closedSet.has(d) ? '已封' : `周${getWeekdayCn(d)}`}</small>
              </button>
            `;
          }).join('')}
        </div>
        ${hotelRooms.map((rm) => {
          const maxCap = Number(rm.capacity || 2) + Number(rm.extra_cap || 0);
          const rmStays = (staysByRoom[rm.room_id] || []).slice().sort((a, b) => a.check_in.localeCompare(b.check_in));
          const rmConflicts = stayConflicts.filter((c) => c.room_id === rm.room_id);
          const laneEnds = [];
          const placedBars = [];
          for (const st of rmStays) {
            let minCol = null;
            let maxCol = null;
            for (const td of timelineDays) {
              if (st.check_in <= td && td < st.check_out && dayToColIdx[td] !== undefined) {
                const ci = dayToColIdx[td];
                if (minCol === null || ci < minCol) minCol = ci;
                if (maxCol === null || ci > maxCol) maxCol = ci;
              }
            }
            if (minCol === null || maxCol === null) continue;
            const sCol = minCol;
            const eCol = maxCol + 1;
            let lane = laneEnds.findIndex((endC) => endC <= sCol);
            if (lane === -1) {
              lane = laneEnds.length;
              laneEnds.push(eCol);
            } else {
              laneEnds[lane] = eCol;
            }
            placedBars.push({
              st,
              lane,
              leftPct: (sCol / colCount) * 100,
              widthPct: Math.max(1, ((eCol - sCol) / colCount) * 100),
            });
          }
          const laneCnt = Math.max(maxCap, laneEnds.length);
          const rowH = Math.max(48, laneCnt * 25 + 10);
          return `
            <div class="rm2-gantt-row is-readonly" style="grid-template-columns:136px 1fr;min-height:${rowH}px;">
              <div class="rm2-gantt-rlabel">
                <span class="tabular" style="font-weight:600;font-size:12px;">${esc(rm.room_no || rm.room_id)}</span>
                <span class="meta-caption">${esc(rm.room_type)} · ${maxCap}床</span>
              </div>
              <div class="rm2-gantt-track" style="grid-template-columns:repeat(${colCount}, 1fr);min-height:${rowH}px;">
                ${ganttCols.map((col) => {
                  if (col.type === 'capsule') {
                    const isInact = col.kind === 'inactive';
                    return `<div class="rm2-gantt-cell rm2-gantt-cap-cell ${isInact ? 'is-hotel-inactive' : 'is-sparse'}"></div>`;
                  }
                  const d = col.day;
                  const isCf = rmConflicts.some((c) => c.day === d);
                  const isHCell = isDayActiveForHotel(d, activeHotel);
                  return `<div class="rm2-gantt-cell ${d === selectedDay ? 'is-selected' : ''} ${closedSet.has(d) ? 'is-closed' : ''} ${!isHCell ? 'is-hotel-inactive' : ''} ${isCf ? 'is-conflict' : ''}"></div>`;
                }).join('')}
                <div class="rm2-gantt-bars">
                  ${placedBars.map(({ st, lane, leftPct, widthPct }) => {
                    const g = guestMap[st.guest_id] || { name: st.guest_id, gender: '' };
                    const isStaff = Number(g.is_staff || 0) === 1;
                    const isOver = lane >= maxCap;
                    const cls = isOver ? 'is-conflict' : isStaff ? 'is-staff' : (g.gender === '男' ? 'sex-male' : 'sex-female');
                    const gAllStays = stays.filter((s2) => s2.guest_id === st.guest_id && s2.room_id !== st.room_id);
                    const nextOther = gAllStays.find((s2) => s2.check_in === st.check_out);
                    const prevOther = gAllStays.find((s2) => s2.check_out === st.check_in);
                    const otherRmTo = nextOther ? rooms.find((r2) => r2.room_id === nextOther.room_id) : null;
                    const otherRmFrom = prevOther ? rooms.find((r2) => r2.room_id === prevOther.room_id) : null;
                    const isDiffHotel = (oRm) => oRm && (oRm.hotel_id ? oRm.hotel_id !== activeHotel.id : oRm.hotel_name !== activeHotel.name);
                    let sw = '';
                    if (otherRmFrom) sw = isDiffHotel(otherRmFrom) ? '←换店' : '←换房';
                    else if (otherRmTo) sw = isDiffHotel(otherRmTo) ? '换店→' : '换房→';
                    const nightsCnt = Math.max(1, Math.round((new Date(`${st.check_out}T00:00:00`) - new Date(`${st.check_in}T00:00:00`)) / 86400000));
                    return `
                      <div class="rm2-gbar is-readonly ${cls} ${matchedSeatedGuestIds.has(st.guest_id) ? 'is-search-hit' : ''}" style="left:calc(${leftPct}% + 2px);width:calc(${widthPct}% - 4px);top:${lane * 25 + 3}px;" title="${esc(g.name)} · ${formatShortYmd(st.check_in)} 入住 – ${formatShortYmd(st.check_out)} 退房（${nightsCnt}晚）${sw ? ` · ${sw}` : ''}">
                        <span class="rm2-gbar-name"><i class="rm2-sex-dot ${g.gender === '男' ? 'male' : 'female'}"></i>${renderRoleBadge(g)}${esc(formatGuestDisplay(g, dupSet))}</span>
                        ${sw ? `<span class="rm2-gbar-sub">${sw}</span>` : ''}
                      </div>
                    `;
                  }).join('')}
                  ${rmConflicts.map((c) => {
                    const cCol = dayToColIdx[c.day];
                    if (cCol === undefined) return '';
                    const leftPct = (cCol / colCount) * 100;
                    return `<span class="rm2-gantt-cf-pill is-readonly" style="left:calc(${leftPct}% + 4px);" title="该日存在排房冲突，请切回「每日卡片」处理">冲突</span>`;
                  }).join('')}
                </div>
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `;
  } else {
    // View A: Daily Cards with Focus Filter Bar & Front-Desk Check-In
    const focusBarHtml = `
      <div class="rm2-focus-bar rm2-focus-ul">
        <div class="rm2-ul-tabs">
          <button type="button" class="rm2-ul-tab ${focusFilter === '' ? 'is-active' : ''}" data-action="rm2-focus-filter" data-id="${esc(project.id)}" data-focus="">全部 <span class="num tabular">${hotelRooms.length}</span></button>
          <button type="button" class="rm2-ul-tab ${focusFilter === 'conflict' ? 'is-active' : ''} ${focusCntConflict > 0 ? 'is-warn' : ''}" data-action="rm2-focus-filter" data-id="${esc(project.id)}" data-focus="conflict">冲突 <span class="num tabular">${focusCntConflict}</span></button>
          <button type="button" class="rm2-ul-tab ${focusFilter === 'unconfirmed' ? 'is-active' : ''}" data-action="rm2-focus-filter" data-id="${esc(project.id)}" data-focus="unconfirmed">待确认 <span class="num tabular">${focusCntUnconfirmed}</span></button>
          <button type="button" class="rm2-ul-tab ${focusFilter === 'arriving' ? 'is-active' : ''}" data-action="rm2-focus-filter" data-id="${esc(project.id)}" data-focus="arriving">今日到 <span class="num tabular">${focusCntArriving}</span></button>
          <button type="button" class="rm2-ul-tab ${focusFilter === 'departing' ? 'is-active' : ''}" data-action="rm2-focus-filter" data-id="${esc(project.id)}" data-focus="departing">明日退 <span class="num tabular">${focusCntDeparting}</span></button>
          <button type="button" class="rm2-ul-tab ${focusFilter === 'empty' ? 'is-active' : ''}" data-action="rm2-focus-filter" data-id="${esc(project.id)}" data-focus="empty">有空床 <span class="num tabular">${focusCntEmpty}</span></button>
        </div>
        ${isSelectedDayClosed ? `<span class="rm2-sealed-note">${ICON_LOCK_CLOSED} ${formatShortYmd(selectedDay)} 已封账只读</span>` : ''}
      </div>
    `;

    boardBodyHtml = `
      ${focusBarHtml}
      ${sortedTypes.map((rt) => {
        const allRtRooms = hotelRooms.filter((r) => (r.room_type_id ? r.room_type_id === rt.id : r.room_type === rt.name));
        const rtRooms = allRtRooms.filter((r) => {
          const m = roomDayMeta[r.room_id];
          if (!m) return true;
          if (focusFilter === 'conflict') return m.hasConflict;
          if (focusFilter === 'unconfirmed') return m.hasUnconfirmed;
          if (focusFilter === 'arriving') return m.hasArriving;
          if (focusFilter === 'departing') return m.hasDeparting;
          if (focusFilter === 'empty') return m.hasEmpty;
          return true;
        });
        if (focusFilter && rtRooms.length === 0) return '';
        const rtCap = allRtRooms.reduce((s, r) => s + Number(r.capacity || 2) + Number(r.extra_cap || 0), 0);
        const rtGuests = allRtRooms.reduce((s, r) => s + (roomDayMeta[r.room_id]?.activeStays.length || 0), 0);
        const isTypeCollapsed = Boolean(collapsedTypes[rt.id || rt.name]);
        return `
          <div class="rm2-band">
            <div class="rm2-band-head">
              <button type="button" class="rm2-band-title rm2-band-toggle" data-action="rm2-toggle-type-fold" data-id="${esc(project.id)}" data-rtkey="${esc(rt.id || rt.name)}">
                <span class="rm2-fold-caret">${isTypeCollapsed ? '▸' : '▾'}</span>
                <span>${esc(rt.name)}</span>
                <span class="meta-caption tabular">${rt.cap}人/间 · ${rtRooms.length}间 · ${formatShortYmd(selectedDay)}住 ${rtGuests}人/${rtCap}床${Number(rt.unit_price || 0) > 0 ? ` · ¥${rt.unit_price}/晚` : ''}</span>
              </button>
              <div class="rm2-band-actions">
                ${canEditRooms && Number(rt.cap || 1) >= 2 && allRtRooms.length >= 2 && !isSelectedDayClosed ? `
                  <button type="button" class="btn-ghost-xs rm2-repack-btn" data-action="rm2-repack-type" data-id="${esc(project.id)}" data-hid="${esc(activeHotel.id)}" data-rtid="${esc(rt.id)}" data-rtname="${esc(rt.name)}" data-tip="将本房型内未锁定的散落单人房按同性/同部门重新拼满，腾出整间空房">${ICON_REPACK} 重排拼房</button>
                ` : ''}
                ${canEditRooms && allRtRooms.length > 0 ? (() => {
                  const allLocked = allRtRooms.every((r) => Boolean(r.locked));
                  const ridsStr = allRtRooms.map((r) => r.room_id).join(',');
                  return `<button type="button" class="rm2-ico-btn ${allLocked ? 'is-locked' : ''}" data-action="rm2-batch-lock-type" data-id="${esc(project.id)}" data-rids="${esc(ridsStr)}" data-val="${allLocked ? '0' : '1'}" data-rtname="${esc(rt.name)}" data-tip="${allLocked ? `一键解锁全部${rt.name}` : `一键锁定全部${rt.name}（粗排跳过）`}">${allLocked ? ICON_LOCK_CLOSED : ICON_LOCK_OPEN}</button>`;
                })() : ''}
                ${canEditRooms ? `<button type="button" class="btn-ghost-xs" data-action="rm2-add-one-room" data-id="${esc(project.id)}" data-hid="${esc(activeHotel.id)}" data-hname="${esc(activeHotel.name)}" data-rtid="${esc(rt.id)}" data-rtname="${esc(rt.name)}" data-cap="${rt.cap}" data-price="${rt.unit_price || 0}">+ 新增房间</button>` : ''}
              </div>
            </div>
            ${isTypeCollapsed ? '' : `
              <div class="rm2-grid">
                ${rtRooms.map((rm) => {
                  const meta = roomDayMeta[rm.room_id];
                  const maxCap = meta.maxCap;
                  const activeStays = meta.activeStays;
                  const placeholders = meta.placeholders;
                  const emptySlots = Math.max(0, maxCap - activeStays.length - placeholders.length);
                  const isDense = maxCap > 2 || (activeStays.length + placeholders.length) > 2;
                  const isSel = selectedIdSet.has(rm.room_id);
                  const isLocked = Boolean(rm.locked);
                  const dayCf = dayConflictByRoom[rm.room_id];
                  const isActionableStay = (st) => st.check_in === selectedDay || st.check_out === nextDayStr;
                  const allArrived = activeStays.length > 0 && activeStays.some(isActionableStay) && activeStays.every((st) => !isActionableStay(st) || (st.checked_in_days || []).includes(selectedDay));
                  const vState = dayCf ? 'conflict' : (isLocked ? 'locked' : activeStays.length === 0 ? 'empty' : activeStays.length < maxCap ? 'partial' : 'full');
                  return `
                    <div class="rm2-cell ${isSel ? 'is-selected' : ''} ${isLocked ? 'is-locked' : ''} ${allArrived ? 'is-checked-in' : ''}">
                      <div class="rm2-cell-top">
                        <div class="rm2-cell-no-wrap">
                          <input type="text" class="rm2-no-input tabular" ${!canEditRooms ? "disabled" : ""} data-rm2-room-no="${esc(rm.room_id)}" data-task-id="${esc(project.id)}" value="${esc(rm.room_no || rm.room_id)}" title="点击修改房号" />
                          ${Number(rm.extra_cap || 0) > 0 ? `<span class="rm2-extra-badge tabular" title="已临时加床 +${rm.extra_cap}（总 ${maxCap} 床）">+${rm.extra_cap}</span>` : ''}
                        </div>
                        <div class="rm2-head-btns">
                          <button type="button" class="rm2-ico-btn ${isLocked ? 'is-locked' : ''}" ${!canEditRooms ? "disabled" : ""} data-action="rm2-room-op" data-id="${esc(project.id)}" data-op="toggle_lock" data-rid="${esc(rm.room_id)}" data-tip="${isLocked ? '已锁定（粗排跳过）' : '锁定房间'}">${isLocked ? ICON_LOCK_CLOSED : ICON_LOCK_OPEN}</button>

                        </div>
                      </div>
                      <div
                        class="rm2-card state-${vState} ${isSel ? 'is-selected' : ''} ${allArrived ? 'is-checked-in' : ''} ${dayCf ? 'is-conflict-room' : ''} ${matchedSeatedRoomIds.has(rm.room_id) ? 'is-search-hit-room' : ''}"
                        data-rm2-room-card="${esc(rm.room_id)}"
                        data-task-id="${esc(project.id)}"
                      >
                        <div class="rm2-slots ${isDense ? 'is-dense' : ''}">
                          ${activeStays.map((st, idx) => {
                            const g = guestMap[st.guest_id] || { name: st.guest_id, gender: '' };
                            const sexCls = g.gender === '男' ? 'sex-male' : (g.gender === '女' ? 'sex-female' : '');
                            const disp = formatGuestDisplay(g, dupSet);
                            const isCheckedToday = (st.checked_in_days || []).includes(selectedDay);
                            const isSearchHit = matchedSeatedGuestIds.has(st.guest_id);
                            const isOverflow = idx >= maxCap;
                            const isArrDay = st.check_in === selectedDay;
                            const isDepDay = st.check_out === nextDayStr;
                            let ciCls = 'is-mid';
                            let ciInner = '';
                            let ciTitle = '续住中（无需重复确认）';
                            let ciDisabled = true;
                            if (isArrDay) {
                              ciCls = `is-arrival ${isCheckedToday ? 'is-done' : ''}`;
                              ciInner = isCheckedToday ? ICON_CHECK_SM : '到';
                              ciTitle = isCheckedToday
                                ? (st.switched_from ? `已确认换房入住（原 ${st.switched_from}，点击取消）` : '已确认入住（点击取消）')
                                : (st.switched_from ? `换房入住（原 ${st.switched_from}）· 点击确认入住` : (isDepDay ? '当日入住 · 次日退房（点击确认入住）' : '今日到达 · 点击确认入住'));
                              ciDisabled = isSelectedDayClosed || !canEditRooms;
                            } else if (isDepDay) {
                              ciCls = `is-checkout ${isCheckedToday ? 'is-done' : ''}`;
                              ciInner = isCheckedToday ? ICON_CHECK_SM : '退';
                              ciTitle = isCheckedToday
                                ? (st.switched_to ? `已确认换房退房（次日换至 ${st.switched_to}，点击取消）` : '已确认退房（点击取消）')
                                : (st.switched_to ? `换房退房（次日换至 ${st.switched_to}）· 点击确认退房` : '明日退房 · 点击确认明日正常退房（不会提前退房）');
                              ciDisabled = isSelectedDayClosed || !canEditRooms;
                            }
                            const swNote = st.switched_from ? ` · 原${st.switched_from}换入` : (st.switched_to ? ` · 次日换至${st.switched_to}` : '');
                            return `
                              <div class="rm2-slot-guest ${sexCls} ${isSearchHit ? 'is-search-hit' : ''} ${isOverflow ? 'is-overflow-slot' : ''}" draggable="${(isSelectedDayClosed || !canEditRooms) ? 'false' : 'true'}" data-rm2-drag-guest="${esc(st.guest_id)}" data-rm2-drop-guest="${esc(st.guest_id)}" data-rm2-drop-room="${esc(rm.room_id)}" data-task-id="${esc(project.id)}">
                                <button type="button" class="rm2-ci-dot ${ciCls}" ${ciDisabled ? 'disabled' : ''} ${ciDisabled ? '' : `data-action="rm2-toggle-stay-ci" data-id="${esc(project.id)}" data-sid="${esc(st.stay_id)}" data-day="${esc(selectedDay)}"`} title="${esc(ciTitle)}">${ciInner}</button>
                                <span class="rm2-slot-txt rm2-slot-clickable" data-action="rm2-open-stay-modal" data-id="${esc(project.id)}" data-sid="${esc(st.stay_id)}" title="${esc([g.name, g.mobile ? `手机:${g.mobile}` : '', g.inviter ? `邀请人:${g.inviter}` : '', `${formatShortYmd(st.check_in)}–${formatShortYmd(st.check_out)}${swNote}`].filter(Boolean).join(' · '))}">${renderRoleBadge(g)}<span class="rm2-slot-name tabular">${esc(disp)}</span></span>
                                ${(!isSelectedDayClosed && canEditRooms) ? `<button type="button" class="rm2-slot-x" data-action="rm2-remove-stay" data-id="${esc(project.id)}" data-sid="${esc(st.stay_id)}" title="移出房间">×</button>` : ''}
                              </div>
                            `;
                          }).join('')}
                          ${placeholders.map((sl, idx) => `
                            <div class="rm2-slot-ph">
                              <span class="rm2-slot-txt">${esc(sl.label || '单住占位')}</span>
                              ${(!isSelectedDayClosed && canEditRooms) ? `<button type="button" class="rm2-slot-x" data-action="rm2-rm-slot" data-id="${esc(project.id)}" data-rid="${esc(rm.room_id)}" data-pidx="${idx}" title="移除占位">×</button>` : ''}
                            </div>
                          `).join('')}
                          ${Array.from({ length: emptySlots }).map(() => `<div class="rm2-slot-empty" data-rm2-empty-slot="${esc(rm.room_id)}" data-task-id="${esc(project.id)}">空床</div>`).join('')}
                          ${dayCf ? `<button type="button" class="rm2-cf-inline-btn" data-action="rm2-open-conflict" data-id="${esc(project.id)}" data-cid="${esc(dayCf.conflict_id)}">${dayCf.kind === 'mixed_gender' ? '混住' : dayCf.kind === 'trip_mismatch' ? '行程外' : dayCf.kind === 'hotel_mismatch' ? '跨店' : dayCf.kind === 'double_booked' ? '重排' : `撞床 ${dayCf.count}/${dayCf.cap}`} · 解决</button>` : (() => {
                            if (activeStays.length < 2) return '';
                            const pk = `${rm.room_id}|${activeStays.map((s) => s.guest_id).sort().join(',')}`;
                            const mgApp = mixedApprovals[pk];
                            if (!mgApp) return '';
                            const ts = String(mgApp.approved_at || '').slice(0, 16).replace('T', ' ');
                            return `<div class="rm2-mg-approved-tag" title="${esc(`${mgApp.note || '夫妻/家属同住已确认'}${ts ? ` · 确认于 ${ts}` : ''}`)}">✓ ${esc(mgApp.note || '夫妻/家属同住已确认')}</div>`;
                          })()}
                        </div>
                      </div>
                    </div>
                  `;
                }).join('')}
              </div>
            `}
          </div>
        `;
      }).join('')}
      ${focusFilter && sortedTypes.every((rt) => {
        const allRtRooms = hotelRooms.filter((r) => (r.room_type_id ? r.room_type_id === rt.id : r.room_type === rt.name));
        return !allRtRooms.some((r) => {
          const m = roomDayMeta[r.room_id];
          if (!m) return true;
          if (focusFilter === 'conflict') return m.hasConflict;
          if (focusFilter === 'unconfirmed') return m.hasUnconfirmed;
          if (focusFilter === 'arriving') return m.hasArriving;
          if (focusFilter === 'departing') return m.hasDeparting;
          if (focusFilter === 'empty') return m.hasEmpty;
          return true;
        });
      }) ? `
        <div class="rm2-focus-empty">
          <span class="meta-caption">当前筛选条件下暂无符合的房间</span>
          <button type="button" class="btn-secondary btn-xs" data-action="rm2-focus-filter" data-id="${esc(project.id)}" data-focus="">显示全部房间</button>
        </div>
      ` : ''}
    `;
  }

  return `
    ${renderLinkageBanner(project, board.cancelled_occupied)}
    <div class="rm2-split rm2-split-top ${poolCollapsed ? 'is-pool-collapsed' : ''} ${isGanttFs ? 'is-gantt-fullscreen' : ''}">
      ${poolCollapsed ? `
        <button type="button" class="rm2-pool-expand-rail" data-action="rm2-toggle-pool" data-id="${esc(project.id)}" data-tip="展开待分房列表">
          <span class="rm2-expand-arrow">${ICON_POOL_EXPAND}</span>
        </button>
      ` : `
        <aside class="rm2-pool" style="width:${state.roomPoolWidth || 216}px">
          <div class="rm2-pool-head">
            <div class="rm2-pool-scope-tabs">
              <button type="button" class="rm2-scope-tab ${effectivePoolScope === 'hotel' ? 'is-active' : ''}" data-action="rm2-pool-scope" data-id="${esc(project.id)}" data-scope="hotel" title="归属当前酒店且 ${formatShortYmd(selectedDay)} 待排房的人员">本店 <strong class="tabular">${currentHotelPool.length}</strong></button>
              <button type="button" class="rm2-scope-tab ${effectivePoolScope === 'unassigned' ? 'is-active' : ''} ${unassignedHotelPool.length > 0 ? 'has-unassigned' : ''}" data-action="rm2-pool-scope" data-id="${esc(project.id)}" data-scope="unassigned" title="尚未分配酒店的全局待分池">未分店 <strong class="tabular">${unassignedHotelPool.length}</strong></button>
              ${(isHotelRestricted || otherHotelPool.length > 0) ? `<button type="button" class="rm2-scope-tab ${effectivePoolScope === 'other' ? 'is-active' : ''}" data-action="rm2-pool-scope" data-id="${esc(project.id)}" data-scope="other" title="已分配到其他酒店的人员（可查看归属并协调调入本店）">他店 <strong class="tabular">${otherHotelPool.length}</strong></button>` : ''}
            </div>
            <button type="button" class="rm2-pool-collapse-btn" data-action="rm2-toggle-pool" data-id="${esc(project.id)}" data-tip="向左收起待分房列表">${ICON_POOL_COLLAPSE}</button>
          </div>
          ${(() => {
            const activePoolFilters = [];
            for (const d of effectiveDeptFilters) activePoolFilters.push({ kind: 'dept', label: d, value: d });
            if (sexFilter) activePoolFilters.push({ kind: 'sex', label: sexFilter, value: sexFilter });
            if (roleFilter) activePoolFilters.push({ kind: 'role', label: roleFilter === 'staff' ? '员工' : '客户', value: roleFilter });
            const popOpen = Boolean(state.roomPoolFilterOpen);
            return `
              <div class="rm2-pool-filter-wrap">
                <div class="rm2-pool-search-box">
                  <input type="text" class="rm2-input rm2-pool-search-inp" data-rm2-search-id="${esc(project.id)}" value="${esc(state.roomSearchByTask?.[project.id] || '')}" placeholder="搜姓名 / 尾号…" title="支持搜姓名、部门或身份证尾号（已入房自动定位）" />
                  <button type="button" class="rm2-pool-funnel-btn ${activePoolFilters.length ? 'has-filter' : ''} ${popOpen ? 'is-open' : ''}" data-action="rm2-toggle-pool-filter" data-tip="筛选部门（支持多选）/ 性别 / 身份">
                    ${ICON_FILTER}
                    ${activePoolFilters.length ? `<span class="rm2-funnel-cnt tabular">${activePoolFilters.length}</span>` : ''}
                  </button>
                </div>
                ${activePoolFilters.length ? `
                  <div class="rm2-pool-chips">
                    ${activePoolFilters.map((f) => `
                      <span class="rm2-filter-chip">${esc(f.label)}<button type="button" data-action="${f.kind === 'dept' ? 'rm2-toggle-dept-filter' : f.kind === 'sex' ? 'rm2-sex-filter' : 'rm2-role-filter'}" data-id="${esc(project.id)}" ${f.kind === 'dept' ? `data-dept="${esc(f.value)}"` : f.kind === 'sex' ? `data-sex="${esc(sexFilter)}"` : `data-role="${esc(roleFilter)}"`} title="移除此筛选">×</button></span>
                    `).join('')}
                  </div>
                ` : ''}
                ${popOpen ? `
                  <div class="rm2-pool-popover" data-stop-prop="1">
                    <div class="rm2-pop-row">
                      <div class="rm2-pop-label-row">
                        <span class="rm2-pop-label">部门（可多选${effectiveDeptFilters.length ? ` · 已选${effectiveDeptFilters.length}` : ''}）</span>
                        ${effectiveDeptFilters.length ? `<button type="button" class="rm2-pop-mini-btn" data-action="rm2-clear-dept-filter" data-id="${esc(project.id)}">清空</button>` : ''}
                      </div>
                      <div class="rm2-dept-checklist">
                        ${poolDepts.length ? poolDepts.map((d) => {
                          const checked = effectiveDeptFilters.includes(d);
                          return `
                            <button type="button" class="rm2-dept-opt ${checked ? 'is-checked' : ''}" data-action="rm2-toggle-dept-filter" data-id="${esc(project.id)}" data-dept="${esc(d)}">
                              <span class="rm2-dept-chk">${checked ? '✓' : ''}</span>
                              <span class="rm2-dept-name">${esc(d)}</span>
                              <span class="rm2-dept-cnt tabular">${poolDeptCounts[d] || 0}</span>
                            </button>
                          `;
                        }).join('') : '<span class="meta-caption" style="padding:4px 6px;">当前池无可选部门</span>'}
                      </div>
                    </div>
                    <div class="rm2-pop-row">
                      <span class="rm2-pop-label">性别</span>
                      <div class="rm2-pop-seg">
                        <button type="button" class="${!sexFilter ? 'is-active' : ''}" data-action="rm2-sex-filter" data-id="${esc(project.id)}" data-sex="">不限</button>
                        <button type="button" class="${sexFilter === '男' ? 'is-active' : ''}" data-action="rm2-sex-filter" data-id="${esc(project.id)}" data-sex="男">男</button>
                        <button type="button" class="${sexFilter === '女' ? 'is-active' : ''}" data-action="rm2-sex-filter" data-id="${esc(project.id)}" data-sex="女">女</button>
                      </div>
                    </div>
                    <div class="rm2-pop-row">
                      <span class="rm2-pop-label">身份</span>
                      <div class="rm2-pop-seg">
                        <button type="button" class="${!roleFilter ? 'is-active' : ''}" data-action="rm2-role-filter" data-id="${esc(project.id)}" data-role="">不限</button>
                        <button type="button" class="${roleFilter === 'client' ? 'is-active' : ''}" data-action="rm2-role-filter" data-id="${esc(project.id)}" data-role="client">客户</button>
                        <button type="button" class="${roleFilter === 'staff' ? 'is-active' : ''}" data-action="rm2-role-filter" data-id="${esc(project.id)}" data-role="staff">员工</button>
                      </div>
                    </div>
                    <div class="rm2-pop-foot">
                      <button type="button" class="btn-ghost-xs" data-action="rm2-filter-reset" data-id="${esc(project.id)}">重置</button>
                      <button type="button" class="btn-primary btn-xs" data-action="rm2-toggle-pool-filter">完成</button>
                    </div>
                  </div>
                ` : ''}
              </div>
            `;
          })()}
          <div class="rm2-pool-list" data-rm2-pool-drop="${esc(project.id)}">
            ${unassignedFiltered.length ? unassignedFiltered.map((g) => {
              const sexCls = g.gender === '男' ? 'sex-male' : 'sex-female';
              const dotCls = g.gender === '男' ? 'male' : 'female';
              const disp = formatGuestDisplay(g, dupSet);
              const w = tripWindows[g.guest_id];
              const spanTxt = w ? `${formatShortYmd(w.check_in)}–${formatShortYmd(w.check_out)} · ${w.nights}晚` : '';
              if (effectivePoolScope === 'other') {
                const ghid = getGuestHotelId(g);
                const hLabel = hotelNameById[ghid] || '其他酒店';
                const lockedBy = otherHotelLocked[g.guest_id] || '';
                return `
                  <div class="rm2-guest-chip ${sexCls} is-other-hotel-card">
                    <div class="rm2-name-row" style="justify-content:space-between;gap:4px;">
                      <span style="display:flex;align-items:center;gap:4px;min-width:0;">
                        <i class="rm2-sex-dot ${dotCls}"></i>
                        ${renderRoleBadge(g)}
                        <span class="rm2-name-txt tabular">${esc(disp)}</span>
                      </span>
                      ${canEditRooms ? (lockedBy
                        ? `<span class="lan-lock-pill" title="已在「${esc(lockedBy)}」锁房，请联系该酒店解锁">已锁</span>`
                        : `<button type="button" class="btn-ghost-xs rm2-transfer-btn" data-action="rm2-transfer-guest-hotel" data-id="${esc(project.id)}" data-gid="${esc(g.guest_id)}" data-hid="${esc(activeHotelId)}" data-day="${esc(selectedDay)}" title="将 ${esc(g.name)} 调入「${esc(activeHotel?.name || '本店')}」">调入</button>`
                      ) : ''}
                    </div>
                    <div class="rm2-guest-dept-row">
                      <span class="rm2-guest-dept">${esc(hLabel)}${g.dept ? ` · ${esc(g.dept)}` : ''}</span>
                      ${spanTxt ? `<span class="rm2-stay-span tabular">${spanTxt}</span>` : ''}
                    </div>
                  </div>
                `;
              }
              return `
                <div class="rm2-guest-chip ${sexCls}" draggable="${(isSelectedDayClosed || !canEditRooms) ? 'false' : 'true'}" data-rm2-drag-guest="${esc(g.guest_id)}" data-task-id="${esc(project.id)}">
                  <div class="rm2-name-row">
                    <i class="rm2-sex-dot ${dotCls}"></i>
                    ${renderRoleBadge(g)}
                    <span class="rm2-name-txt tabular">${esc(disp)}</span>
                    ${g.attendance_status === 'delayed' ? '<span class="rm2-late-tag">晚到</span>' : ''}
                  </div>
                  <div class="rm2-guest-dept-row">
                    <span class="rm2-guest-dept">${esc(g.dept || '')}</span>
                    ${spanTxt ? `<span class="rm2-stay-span tabular">${spanTxt}</span>` : ''}
                  </div>
                </div>
              `;
            }).join('') : ((!matchedSeatedGuests.length && !matchedOtherHotelGuests.length) ? `<div class="meta-caption" style="text-align:center;padding:16px 4px;">${hasPoolFilter ? '未找到匹配人员' : (effectivePoolScope === 'unassigned' ? '全部人员已分配酒店' : `本店 ${formatShortYmd(selectedDay)} 待分已清零`)}</div>` : '')}
            ${matchedSeatedGuests.length ? `
              <div class="rm2-seated-hits">
                <div class="rm2-seated-hits-title">本店已入房（点击定位）</div>
                ${matchedSeatedGuests.map((g) => {
                  const loc = locMap[g.guest_id];
                  const dotCls = g.gender === '男' ? 'male' : 'female';
                  const disp = formatGuestDisplay(g, dupSet);
                  return `
                    <button type="button" class="rm2-seated-hit-btn" data-action="rm2-locate-guest" data-id="${esc(project.id)}" data-hid="${esc(loc.hotelId)}" data-rid="${esc(loc.roomId)}" data-day="${esc(loc.checkIn || '')}">
                      <span class="rm2-name-row"><i class="rm2-sex-dot ${dotCls}"></i>${renderRoleBadge(g)}<span class="rm2-name-txt tabular">${esc(disp)}</span></span>
                      <span class="rm2-seated-loc tabular">${esc(loc.roomNo)}</span>
                    </button>
                  `;
                }).join('')}
              </div>
            ` : ''}
            ${matchedOtherHotelGuests.length ? `
              <div class="rm2-seated-hits rm2-other-hotel-hits">
                <div class="rm2-seated-hits-title">其他酒店（可调入本店）</div>
                ${matchedOtherHotelGuests.map((g) => {
                  const loc = locMap[g.guest_id];
                  const ghid = getGuestHotelId(g);
                  const hLabel = loc?.hotelName || hotelNameById[ghid] || '其他酒店';
                  const dotCls = g.gender === '男' ? 'male' : 'female';
                  const disp = formatGuestDisplay(g, dupSet);
                  return `
                    <div class="rm2-other-hit-row">
                      <div class="rm2-other-hit-info">
                        <span class="rm2-name-row"><i class="rm2-sex-dot ${dotCls}"></i>${renderRoleBadge(g)}<span class="rm2-name-txt tabular">${esc(disp)}</span></span>
                        <span class="rm2-seated-loc tabular">${esc(hLabel)}${loc?.roomNo ? ` · ${esc(loc.roomNo)}` : ' · 待排房'}</span>
                      </div>
                      ${canEditRooms ? `<button type="button" class="btn-ghost-xs rm2-transfer-btn" data-action="rm2-transfer-guest-hotel" data-id="${esc(project.id)}" data-gid="${esc(g.guest_id)}" data-hid="${esc(activeHotelId)}" data-day="${esc(selectedDay)}" title="从 ${formatShortYmd(selectedDay)} 起调入「${esc(activeHotel?.name || '本店')}」">调入</button>` : ''}
                    </div>
                  `;
                }).join('')}
              </div>
            ` : ''}
          </div>
          <div class="rm2-pool-resize" data-rm2-pool-resize="1" title="拖拽调整待分房区宽度（双击恢复默认）"></div>
        </aside>
      `}

      <div class="rm2-main">
        ${hotelTabsBar}
        ${activeHotelId && hotelCapCfById[activeHotelId] ? (() => {
          const acf = hotelCapCfById[activeHotelId];
          return `
            <div class="rm2-hotel-cap-alert">
              <div class="rm2-hotel-cap-alert-txt">
                <span class="rm2-cf-dot-inline"></span>
                <strong>床位不足提醒：</strong>
                <span>「${esc(acf.hotel_name)}」${acf.day ? `${formatShortYmd(acf.day)} 峰值` : ''}已分配 <strong class="tabular">${acf.count}</strong> 人，现有仅 <strong class="tabular">${acf.cap}</strong> 床（缺 <strong class="tabular">${acf.shortage}</strong> 床），请及时加订房间。</span>
              </div>
              ${canEditRooms ? `<button type="button" class="btn-secondary btn-xs" data-action="rm2-open-hotel-modal" data-id="${esc(project.id)}" data-mode="edit" data-hid="${esc(activeHotelId)}">加订房间 / 调房型</button>` : ''}
            </div>
          `;
        })() : ''}
        ${calendarRailHtml}
        <div class="rm2-canvas ${state.roomHotelSwitching ? 'is-hotel-switching' : ''} ${isSelectedDayClosed ? 'is-day-closed' : ''} ${contextBarHtml ? 'has-float-bar' : ''}" data-rm2-canvas="${esc(project.id)}">
          ${boardBodyHtml}
        </div>
        ${contextBarHtml}
      </div>
    </div>
    ${modalsHtml}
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
  const meals = Array.isArray(board.meals) ? board.meals : [];
  const conflicts = Array.isArray(board.conflicts) ? board.conflicts : [];

  const guestMap = {};
  for (const g of guests) guestMap[g.guest_id] = g;

  if (guests.length === 0) {
    return `
      <section class="lg-panel">
        <div class="lg-toolbar">
          <span class="meta-caption">保障台账尚未同步名单</span>
          <div class="lg-toolbar-actions">
            ${!isLanGuest() ? `<button type="button" class="btn-primary btn-xs" ${state.logisticsSyncingAll ? 'disabled' : ''} data-action="sync-trips-all" data-id="${esc(project.id)}">${state.logisticsSyncingAll ? icon('loader') : icon('refresh')} <span>一键同步主表</span></button>` : '<span class="lan-ro-pill">等待管理员同步</span>'}
          </div>
        </div>
        <div class="lg-empty">
          <div class="meta-caption">点击右上角「从主表同步名单」导入人员后，即可开始行程清洗与分房。</div>
        </div>
        ${renderDomainInputBar(project, activeTab)}
      </section>
    `;
  }

  if (activeTab === 'rooms') {
    return `
      <section class="lg-panel rm2-panel">
        ${renderSyncFreshnessBanner(project, board)}
        ${renderFieldReportsStrip(project, board, 'rooms')}
        ${renderRoomsV2(project, board, guestMap)}
        ${renderDomainInputBar(project, 'rooms')}
      </section>
    `;
  }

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

  let bodyHtml = '';

  if (activeTab === 'trips') {
    const canEditTrips = canEditSubTab('trips');
    const dir = state.logisticsTripsDir?.[project.id] || 'arrival';
    const filterKey = state.logisticsFilter?.[project.id] || 'all';
    const deptFilter = state.logisticsDeptFilter?.[project.id] || '';
    const dateFilter = state.logisticsDateFilter?.[project.id] || '';
    const flightFilter = state.logisticsFlightFilter?.[project.id] || '';
    const tfFilter = state.logisticsTransferFilter?.[project.id] || '';
    const searchQ = (state.logisticsSearch?.[project.id] || '').trim().toLowerCase();
    const hasColFilter = Boolean(deptFilter || dateFilter || flightFilter || tfFilter);
    const pageSize = Number(state.logisticsPageSize?.[project.id] ?? 50);
    const curPage = Math.max(1, Number(state.logisticsPage?.[project.id] || 1));

    const tripMap = dir === 'departure' ? depTripByGuest : arrTripByGuest;
    const tfMap = dir === 'departure' ? dropoffByGuest : pickupByGuest;
    const assignedTfSet = new Set(Array.isArray(board.transfer_assigned_gids?.[dir]) ? board.transfer_assigned_gids[dir] : []);
    const dirLabel = dir === 'departure' ? '返程' : '去程';
    const tfLabel = dir === 'departure' ? '送机' : '接机';

    const allDepts = Array.from(new Set(guests.map((g) => g.dept || '').filter(Boolean))).sort();
    const allDates = Array.from(new Set(Object.values(tripMap).map((tr) => tr.trip_date || '').filter(Boolean))).sort();
    const effDeptFilter = deptFilter && allDepts.includes(deptFilter) ? deptFilter : '';
    const effDateFilter = dateFilter && allDates.includes(dateFilter) ? dateFilter : '';

    const rows = guests.map((g) => {
      const tr = tripMap[g.guest_id] || null;
      const tf = tfMap[g.guest_id] || null;
      const att = g.attendance_status || 'confirmed';
      const missingTrip = att !== 'cancelled' && (!tr || !tr.transport_no);
      const hasTf = Boolean(tf || assignedTfSet.has(g.guest_id));
      const missingTransfer = att !== 'cancelled' && !missingTrip && !hasTf;
      const isDirty = att !== 'cancelled' && Boolean(tr && tr.parse_status === 'dirty' && !tr.transport_no);
      const isPendingTicket = att !== 'cancelled' && Boolean(tr && tr.parse_status === 'pending_ticket' && !tr.transport_no);
      const isBlue = tr?.review_state === 'agent_pending';
      const cfMsgs = [
        ...(conflictsByTarget[g.guest_id] || []),
        ...(tf ? (conflictsByTarget[tf.transfer_id] || []) : []),
      ];
      const hasConflict = cfMsgs.length > 0;
      return { g, tr, tf, att, missingTrip, missingTransfer, isDirty, isPendingTicket, isBlue, hasConflict, cfTip: cfMsgs.join('；') };
    });

    const filtered = rows.filter((r) => {
      if (effDeptFilter && (r.g.dept || '') !== effDeptFilter) return false;
      if (effDateFilter && (r.tr?.trip_date || '') !== effDateFilter) return false;
      if (flightFilter === 'clean' && !r.tr?.transport_no) return false;
      if (flightFilter === 'pending_ticket' && !r.isPendingTicket) return false;
      if (flightFilter === 'dirty' && !r.isDirty) return false;
      if (flightFilter === 'empty' && (r.tr?.transport_no || r.isDirty || r.isPendingTicket)) return false;
      if (tfFilter === 'assigned' && !r.tf) return false;
      if (tfFilter === 'unassigned' && r.tf) return false;
      if (filterKey === 'all' && r.att === 'cancelled') return false;
      if (filterKey === 'missing_trip' && !r.missingTrip) return false;
      if (filterKey === 'missing_transfer' && !r.missingTransfer) return false;
      if (filterKey === 'dirty' && !r.isDirty) return false;
      if (filterKey === 'pending_ticket' && !r.isPendingTicket) return false;
      if (filterKey === 'conflict' && !r.hasConflict) return false;
      if (filterKey === 'cancelled' && r.att !== 'cancelled') return false;
      if (searchQ) {
        const hay = `${r.g.name} ${r.g.dept || ''} ${r.tr?.transport_no || ''} ${r.tr?.route || ''} ${r.tr?.remark || ''}`.toLowerCase();
        if (!hay.includes(searchQ)) return false;
      }
      return true;
    });

    const totalFiltered = filtered.length;
    const totalPages = pageSize > 0 ? Math.max(1, Math.ceil(totalFiltered / pageSize)) : 1;
    const safePage = Math.min(curPage, totalPages);
    const pagedRows = pageSize > 0 ? filtered.slice((safePage - 1) * pageSize, safePage * pageSize) : filtered;
    const dirTransfers = transfers.filter((t) => (dir === 'departure' ? t.direction === 'dropoff' : t.direction !== 'dropoff'));

    const colMap = { ...(board.trip_column_map || {}), ...(state.logisticsColMapDraft?.[project.id] || {}) };
    const dirtyCnt = Number(board.dirty_trips_count || 0);
    const dirtyArr = Number(board.dirty_arrival_count || 0);
    const dirtyDep = Number(board.dirty_departure_count || 0);
    const tripsBlue = Number(counts.trips_blue_pending || 0);
    const menuOpen = Boolean(state.logisticsExportMenuOpen);
    const workerCfg = board.worker_config || { worker_url: '', has_token: false, configured: false, proxy_url: 'http://127.0.0.1:10808', enable_12306: true, cache_count: 0, cached_flights: [], multi_pending_count: 0 };
    const cachedFlights = Array.isArray(workerCfg.cached_flights) ? workerCfg.cached_flights : [];
    const multiPending = Number(workerCfg.multi_pending_count || 0);
    const workerDraft = state.logisticsWorkerDraft || {
      worker_url: workerCfg.worker_url || '',
      worker_token: '',
      train_worker_url: workerCfg.train_worker_url || '',
      train_worker_token: '',
      proxy_url: workerCfg.proxy_url ?? 'http://127.0.0.1:10808',
      enable_12306: workerCfg.enable_12306 !== false,
      insecure_ssl: workerCfg.insecure_ssl !== false,
    };
    const settingsOpen = Boolean(state.logisticsSettingsOpen);
    const settingsTab = state.logisticsSettingsTab || 'colmap';
    const isSyncing = Boolean(state.logisticsSyncingAll || state.logisticsApplyingTemplates);
    const tripsToolbarHtml = `
      <div class="lg-toolbar lg-toolbar-v2">
        <div class="lg-toolbar-left">
          <div class="lg-dir-switch">
            <button type="button" class="lg-dir-btn ${dir === 'arrival' ? 'is-active' : ''}" data-action="set-logistics-dir" data-id="${esc(project.id)}" data-dir="arrival">去程</button>
            <button type="button" class="lg-dir-btn ${dir === 'departure' ? 'is-active' : ''}" data-action="set-logistics-dir" data-id="${esc(project.id)}" data-dir="departure">返程</button>
          </div>
          <span class="meta-caption tabular">有效 ${rows.filter((x) => x.att !== 'cancelled').length} 人${rows.some((x) => x.att === 'cancelled') ? `（未成行 ${rows.filter((x) => x.att === 'cancelled').length}）` : ''} · 缺${dirLabel} ${rows.filter((x) => x.missingTrip).length}${rows.some((x) => x.hasConflict) ? ` · 异常 ${rows.filter((x) => x.hasConflict).length}` : ''}</span>
        </div>
        <div class="lg-toolbar-actions lg-actions-v2">
          ${!canEditTrips ? `<span class="lan-ro-pill">只读模式</span><button type="button" class="lg-act-btn is-secondary" data-action="export-logistics-excel" data-id="${esc(project.id)}" data-kind="trips" data-tip="导出航班汇总表">${icon('external')}<span>导出</span></button>` : `
          <div class="lg-worker-wrap">
            <button type="button" class="lg-act-btn ${multiPending > 0 ? 'is-warn-soft' : 'is-secondary'} ${state.logisticsWorkerConfigOpen ? 'is-active' : ''}" data-action="toggle-worker-config" data-id="${esc(project.id)}" data-tip="查看本地航班缓存与多航段核对（已缓存 ${workerCfg.cache_count || 0} 条${multiPending > 0 ? ` · ${multiPending} 个多航段待核对` : ''}）">
              ${ICON_CLOUD}
              <span>${multiPending > 0 ? `航班库 · ${multiPending} 待核对` : `航班库${workerCfg.cache_count ? ` (${workerCfg.cache_count})` : ''}`}</span>
            </button>
            ${state.logisticsWorkerConfigOpen ? `
              <div class="lg-colmap-popover lg-worker-popover" data-stop-prop="1">
                <div class="lg-wp-head">
                  <span class="lg-colmap-title" style="margin:0;">本地航班库与多航段核对</span>
                  <span class="meta-caption tabular" data-cache-count-label="1">已缓存 ${cachedFlights.length} 条</span>
                </div>
                ${cachedFlights.length > 0 ? `
                  <input type="text" class="rm2-input lg-cache-search" data-flight-cache-search="1" value="${esc(state.logisticsFlightCacheQuery || '')}" placeholder="搜航班号 / 车次 / 航线 / 日期…" />
                  <div class="lg-cache-list">
                    ${cachedFlights.map((cf) => {
                      const cands = Array.isArray(cf.candidates) ? cf.candidates : [];
                      const isRef = state.logisticsRefreshingFlight === cf.transport_no;
                      const isTrain = cf.transport_type === 'train' || cf.source === '12306';
                      const srcLabel = isTrain ? '12306' : 'Worker';
                      const dateList = Array.isArray(cf.dates) && cf.dates.length ? cf.dates : (cf.trip_date ? [cf.trip_date] : []);
                      const dateBadge = dateList.map((d) => String(d).slice(5).replace('-', '/')).join('、');
                      const searchHay = `${cf.transport_no || ''} ${cf.airline || ''} ${cf.route || ''} ${dateList.join(' ')} ${srcLabel}`.toLowerCase();
                      const qCache = String(state.logisticsFlightCacheQuery || '').trim().toLowerCase();
                      const hideStyle = qCache && !searchHay.includes(qCache) ? 'display:none;' : '';
                      return `
                        <div class="lg-cache-item ${cf.needs_review ? 'is-review' : ''}" data-cache-item="1" data-cache-hay="${esc(searchHay)}" style="${hideStyle}">
                          <div class="lg-cache-head">
                            <div class="lg-cache-id">
                              <span class="lg-cache-code tabular">${esc(cf.transport_no)}</span>
                              <span class="lg-cache-src ${isTrain ? 'is-train' : ''}">${srcLabel}</span>
                              ${dateBadge ? `<span class="lg-cache-date tabular">${esc(dateBadge)}</span>` : ''}
                              ${cf.airline && !isTrain ? `<span class="lg-cache-airline">${esc(cf.airline)}</span>` : ''}
                              ${cf.needs_review
                                ? '<span class="lg-cache-pill is-warn">多航段待核对</span>'
                                : (cf.is_multi && cf.confirmed ? '<span class="lg-cache-pill is-ok">已统一</span>' : '')}
                            </div>
                            <button type="button" class="lg-cache-ref-btn ${isRef ? 'is-spin' : ''}" ${isRef ? 'disabled' : ''} data-action="refresh-cached-flight" data-id="${esc(project.id)}" data-code="${esc(cf.transport_no)}" data-date="${esc(cf.trip_date || '')}" data-tip="强制重抓此班次（绕过缓存拉齐最新时刻）">${isRef ? icon('loader') : icon('refresh')}</button>
                          </div>
                          ${cands.length > 1 ? `
                            <div class="lg-cache-cands">
                              ${cands.map((c) => {
                                const isSel = c.key === cf.active_key;
                                return `
                                  <button type="button" class="lg-cache-cand ${isSel ? 'is-selected' : ''}" data-action="select-flight-segment" data-id="${esc(project.id)}" data-code="${esc(cf.transport_no)}" data-dep-st="${esc(c.dep_station || '')}" data-arr-st="${esc(c.arr_station || '')}" data-dep-tm="${esc(c.dep_time || '')}" data-arr-tm="${esc(c.arr_time || '')}">
                                    <i class="lg-cache-radio"></i>
                                    <span class="lg-cache-tm tabular">${esc(c.trip_time || '—')}</span>
                                    <span class="lg-cache-rt">${esc(c.route || '—')}</span>
                                    ${c.is_full ? '<span class="lg-cache-tag">全程</span>' : ''}
                                  </button>
                                `;
                              }).join('')}
                            </div>
                          ` : `
                            <div class="lg-cache-single">
                              <span class="lg-cache-tm tabular">${esc(cf.trip_time || '—')}</span>
                              <span class="lg-cache-rt">${esc(cf.route || '—')}</span>
                            </div>
                          `}
                        </div>
                      `;
                    }).join('')}
                  </div>
                ` : `
                  <div class="meta-caption" style="padding:18px 8px;text-align:center;">暂无权威缓存；点击「同步」后将自动通过 Worker 拉取并缓存航班与车次时刻</div>
                `}
              </div>
            ` : ''}
          </div>

          <div class="lg-colmap-wrap">
            <button type="button" class="lg-act-btn is-secondary ${settingsOpen ? 'is-active' : ''}" data-action="toggle-logistics-settings" data-id="${esc(project.id)}" data-tip="原表列映射与航班查询接口配置">
              ${icon('sliders')}
              <span>配置</span>
            </button>
            ${settingsOpen ? `
              <div class="lg-colmap-popover lg-worker-popover" data-stop-prop="1">
                <div class="lg-wp-head">
                  <span class="lg-colmap-title" style="margin:0;">行程同步配置</span>
                  <span class="meta-caption">${workerCfg.configured ? 'Worker 已就绪' : 'Worker 未配置'}</span>
                </div>
                <div class="lg-wp-tabs">
                  <button type="button" class="lg-wp-tab ${settingsTab === 'colmap' ? 'is-active' : ''}" data-action="set-logistics-settings-tab" data-tab="colmap">原表列映射</button>
                  <button type="button" class="lg-wp-tab ${settingsTab === 'worker' ? 'is-active' : ''}" data-action="set-logistics-settings-tab" data-tab="worker">航班接口 (Worker)</button>
                </div>
                ${settingsTab === 'colmap' ? `
                  <div class="meta-caption" style="margin-bottom:8px;">绑定原表列字母（只读原表，绝不修改原表；留空则按表头自动识别）</div>
                  <div class="lg-colmap-grid">
                    <label><span>去程时间列</span><input type="text" maxlength="3" class="rm2-input tabular" data-colmap-key="arr_time_col" data-id="${esc(project.id)}" value="${esc(colMap.arr_time_col || '')}" placeholder="如 T" /></label>
                    <label><span>去程航班列</span><input type="text" maxlength="3" class="rm2-input tabular" data-colmap-key="arr_no_col" data-id="${esc(project.id)}" value="${esc(colMap.arr_no_col || '')}" placeholder="如 U" /></label>
                    <label><span>返程时间列</span><input type="text" maxlength="3" class="rm2-input tabular" data-colmap-key="dep_time_col" data-id="${esc(project.id)}" value="${esc(colMap.dep_time_col || '')}" placeholder="如 V" /></label>
                    <label><span>返程航班列</span><input type="text" maxlength="3" class="rm2-input tabular" data-colmap-key="dep_no_col" data-id="${esc(project.id)}" value="${esc(colMap.dep_no_col || '')}" placeholder="如 W" /></label>
                    <label><span>备注列</span><input type="text" maxlength="3" class="rm2-input tabular" data-colmap-key="remark_col" data-id="${esc(project.id)}" value="${esc(colMap.remark_col || '')}" placeholder="如 Y" /></label>
                  </div>
                  <div class="lg-colmap-foot">
                    <span class="meta-caption">保存后将立即执行一次同步</span>
                    <button type="button" class="btn-primary btn-xs" ${isSyncing ? 'disabled' : ''} data-action="sync-trips-all" data-id="${esc(project.id)}">保存并同步</button>
                  </div>
                ` : `
                  <div class="lg-worker-fields">
                    <label>
                      <span>航班 Worker 地址</span>
                      <input type="text" class="rm2-input" data-worker-field="worker_url" value="${esc(workerDraft.worker_url || '')}" placeholder="https://flight-lookup.xxx.workers.dev" />
                    </label>
                    <label>
                      <span>航班密钥（AUTH_TOKEN，仅存本机）</span>
                      <input type="password" class="rm2-input" data-worker-field="worker_token" value="${esc(workerDraft.worker_token || '')}" placeholder="${workerCfg.has_token ? '已保存（留空保持不变）' : '填写你设置的 AUTH_TOKEN'}" />
                    </label>
                    <label>
                      <span>12306 火车 Worker 地址</span>
                      <input type="text" class="rm2-input" data-worker-field="train_worker_url" value="${esc(workerDraft.train_worker_url || '')}" placeholder="https://billowing-bar-d74d.wk8326.workers.dev" />
                    </label>
                    <label>
                      <span>12306 密钥（选填，留空保持不变）</span>
                      <input type="password" class="rm2-input" data-worker-field="train_worker_token" value="${esc(workerDraft.train_worker_token || '')}" placeholder="${workerCfg.train_has_token ? '已保存（留空保持不变）' : '若 Worker 配了 AUTH_TOKEN 则填写'}" />
                    </label>
                    <label>
                      <span>本地代理（留空则直连）</span>
                      <input type="text" class="rm2-input tabular" data-worker-field="proxy_url" value="${esc(workerDraft.proxy_url ?? '')}" placeholder="http://127.0.0.1:10808" />
                    </label>
                    <label class="lg-worker-check">
                      <input type="checkbox" data-worker-field="insecure_ssl" ${workerDraft.insecure_ssl ? 'checked' : ''} />
                      <span>兼容本机代理（跳过 SSL 证书校验）</span>
                    </label>
                  </div>
                  <div class="lg-colmap-foot">
                    <span class="meta-caption tabular">本地库已缓存 ${workerCfg.cache_count || 0} 条</span>
                    <div style="display:flex;gap:6px;">
                      <button type="button" class="btn-secondary btn-xs" data-action="test-worker-config" data-kind="flight" data-id="${esc(project.id)}">测航班</button>
                      <button type="button" class="btn-secondary btn-xs" data-action="test-worker-config" data-kind="train" data-id="${esc(project.id)}">测12306</button>
                      <button type="button" class="btn-primary btn-xs" data-action="save-worker-config" data-id="${esc(project.id)}">保存</button>
                    </div>
                  </div>
                `}
              </div>
            ` : ''}
          </div>

          ${tripsBlue > 0 ? `
            <button type="button" class="lg-act-btn is-ok-soft" data-action="approve-logistics-blue" data-id="${esc(project.id)}" data-kinds="trips,transfers" data-tip="确认 ${tripsBlue} 条 AGY 行程更新">
              ${ICON_CHECK_SM}
              <span>确认通过 (${tripsBlue})</span>
            </button>
          ` : ''}

          <button type="button" class="lg-act-btn is-primary" ${isSyncing ? 'disabled' : ''} data-action="sync-trips-all" data-id="${esc(project.id)}" data-tip="一键同步：同步主表名单 → 按列映射预清洗 → 缓存/Worker/12306 自动补齐时刻">
            ${isSyncing ? icon('loader') : icon('refresh')}
            <span>${isSyncing ? '同步中…' : '同步'}</span>
          </button>

          <button type="button" class="lg-act-btn is-secondary" data-action="export-logistics-excel" data-id="${esc(project.id)}" data-kind="trips" data-tip="导出行程与接送汇总表 (.xlsx)">
            ${icon('external')}
            <span>导出</span>
          </button>
          `}
        </div>
      </div>
    `;

    bodyHtml = `
      ${tripsToolbarHtml}
      ${renderLinkageBanner(project, board.cancelled_occupied)}
      <div class="lg-filter-bar">
        <div class="lg-filter-left">
          <div class="lg-filter-pills">
            <button type="button" class="lg-pill ${filterKey === 'all' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="all">有效 ${rows.filter((x) => x.att !== 'cancelled').length}</button>
            <button type="button" class="lg-pill ${filterKey === 'missing_trip' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="missing_trip">缺${dirLabel} ${rows.filter((x) => x.missingTrip).length}</button>
            <button type="button" class="lg-pill ${filterKey === 'missing_transfer' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="missing_transfer">未派${tfLabel} ${rows.filter((x) => x.missingTransfer).length}</button>
            ${rows.some((x) => x.isDirty) ? `<button type="button" class="lg-pill ${filterKey === 'dirty' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="dirty">待清洗 ${rows.filter((x) => x.isDirty).length}</button>` : ''}
            ${rows.some((x) => x.isPendingTicket) ? `<button type="button" class="lg-pill ${filterKey === 'pending_ticket' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="pending_ticket">待出票 ${rows.filter((x) => x.isPendingTicket).length}</button>` : ''}
            ${rows.some((x) => x.hasConflict) ? `<button type="button" class="lg-pill ${filterKey === 'conflict' ? 'is-active' : ''}" data-action="set-logistics-filter" data-id="${esc(project.id)}" data-filter="conflict">有异常 ${rows.filter((x) => x.hasConflict).length}</button>` : ''}
          </div>
        </div>
        <div class="lg-filter-right">
          ${hasColFilter ? `<button type="button" class="lg-ico-step is-accent" data-action="reset-trips-filters" data-id="${esc(project.id)}" data-tip="清空列筛选">${ICON_FILTER_X}</button>` : ''}
          <input type="text" class="lg-search-input" data-lg-search-id="${esc(project.id)}" value="${esc(state.logisticsSearch?.[project.id] || '')}" placeholder="搜姓名 / 航班号 / 备注…" />
        </div>
      </div>

      <div class="md-table-wrap lg-table-scroll">
        <table class="md-table lg-table is-sticky">
          <thead>
            <tr>
              <th>姓名</th>
              <th>
                <select class="lg-th-select ${deptFilter ? 'is-filtered' : ''}" data-lg-dept-id="${esc(project.id)}" title="按部门筛选">
                  <option value="">部门 ▾</option>
                  ${allDepts.map((d) => `<option value="${esc(d)}" ${deptFilter === d ? 'selected' : ''}>${esc(d)}</option>`).join('')}
                </select>
              </th>
              <th>
                <select class="lg-th-select ${dateFilter ? 'is-filtered' : ''}" data-lg-date-id="${esc(project.id)}" title="按${dirLabel}日期筛选">
                  <option value="">${dirLabel}日期 ▾</option>
                  ${allDates.map((d) => `<option value="${esc(d)}" ${dateFilter === d ? 'selected' : ''}>${esc(d)}</option>`).join('')}
                </select>
              </th>
              <th>
                <select class="lg-th-select ${flightFilter ? 'is-filtered' : ''}" data-lg-flight-id="${esc(project.id)}" title="按航班状态筛选">
                  <option value="">航班/车次 ▾</option>
                  <option value="clean" ${flightFilter === 'clean' ? 'selected' : ''}>已识别</option>
                  <option value="pending_ticket" ${flightFilter === 'pending_ticket' ? 'selected' : ''}>待出票</option>
                  <option value="dirty" ${flightFilter === 'dirty' ? 'selected' : ''}>待清洗</option>
                  <option value="empty" ${flightFilter === 'empty' ? 'selected' : ''}>未填</option>
                </select>
              </th>
              <th>时间</th>
              <th>出发-到达</th>
              <th>联系 / 邀请人</th>
              ${canEditTrips ? '<th>状态</th>' : ''}
              <th class="lg-th-center">备注</th>
              ${canEditTrips ? '<th class="lg-th-center">操作</th>' : ''}
            </tr>
          </thead>
          <tbody>
            ${pagedRows.length ? pagedRows.map((r) => {
              const rk = (r.tr?.remark || '').trim();
              const rw = (r.tr?.raw_text || '').trim();
              const noteTip = rk && rw && rk !== rw ? `备注：${rk} ｜ 原文：${rw}` : (rk || rw);
              const routeVal = (r.tr?.route || r.tr?.terminal || '').trim();
              const legs = Array.isArray(r.tr?.legs) ? r.tr.legs : [];
              const hasMultiLegs = legs.length > 1;
              const _addDays = (ymd, delta) => {
                const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(ymd || '').trim());
                if (!m || !delta) return ymd || '';
                const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + Number(delta)));
                return d.toISOString().slice(0, 10);
              };
              const _legOffset = (seg) => {
                const s = String(seg || '').trim();
                if (!s) return 0;
                const ex = /\(\+(\d+)\)|(?<![0-9:])\+(\d+)\b/.exec(s);
                if (ex) { const v = parseInt(ex[1] || ex[2] || '0', 10); if (v >= 0 && v <= 7) return v; }
                const ms = Array.from(s.matchAll(/(\d{1,2})[:：](\d{2})/g));
                if (ms.length >= 2) {
                  const dM = parseInt(ms[0][1], 10) * 60 + parseInt(ms[0][2], 10);
                  const aM = parseInt(ms[ms.length - 1][1], 10) * 60 + parseInt(ms[ms.length - 1][2], 10);
                  if (aM < dM) return 1;
                }
                return 0;
              };
              const _fmtTimeSeg = (seg) => {
                const s = String(seg || '').trim();
                if (!s || /\(\+\d+\)/.test(s)) return s;
                const off = _legOffset(s);
                return off > 0 ? `${s}(+${off})` : s;
              };
              const rawTimeStr = String(r.tr?.trip_time || '').trim();
              const timeSegs = rawTimeStr ? rawTimeStr.split(/[/；;]+/).map((x) => x.trim()).filter(Boolean) : [];
              const displayTimeStr = timeSegs.length ? timeSegs.map(_fmtTimeSeg).join(' / ') : '';
              const dateCellHtml = hasMultiLegs
                ? `<div class="lg-leg-list">${legs.map((lg, idx) => {
                    const segT = timeSegs[idx] || '';
                    const off = _legOffset(segT);
                    const arrD = off > 0 && lg.date ? _addDays(lg.date, off) : '';
                    const badge = off > 0 ? `<span class="lg-day-plus" data-tip="跨天到达：${esc(arrD || `+${off}天`)}">+${off}</span>` : '';
                    return `<div class="lg-leg-line ${lg.is_primary ? 'is-primary' : 'is-transit'}">${esc(lg.date || '—')}${badge}</div>`;
                  }).join('')}</div>`
                : (() => {
                    const dStr = r.tr?.trip_date || '';
                    const off = _legOffset(timeSegs[0] || rawTimeStr);
                    const arrD = off > 0 && dStr ? _addDays(dStr, off) : '';
                    const badge = off > 0 ? `<span class="lg-day-plus" data-tip="跨天到达：${esc(arrD || `+${off}天`)}">+${off}</span>` : '';
                    return `${esc(dStr || '—')}${badge}`;
                  })();
              const isSelfNo = /^(自驾|自行前往|自行安排|包车|大巴|当地|无需接送)$/.test(String(r.tr?.transport_no || '').trim());
              const noCellHtml = hasMultiLegs
                ? `<div class="lg-leg-list">${legs.map((lg) => `<div class="lg-leg-line ${lg.is_primary ? 'is-primary' : 'is-transit'}">${esc(lg.code || '—')}</div>`).join('')}</div>`
                : (r.tr?.transport_no
                  ? (isSelfNo ? `<span class="lg-self-tag">${esc(r.tr.transport_no)}</span>` : esc(r.tr.transport_no))
                  : (r.isDirty ? '<span class="lg-dirty-tag">待清洗</span>' : (r.isPendingTicket ? '<span class="lg-pending-tag">待出票</span>' : '<span class="meta-caption">未填</span>')));
              return `
              <tr class="${r.att === 'cancelled' ? 'is-cancelled-row' : ''} ${r.hasConflict ? 'is-conflict-row' : ''}">
                <td class="lg-nowrap">
                  ${r.hasConflict ? `<span class="lg-dot" style="background:${colors.conflict};margin-right:4px;" data-tip="${esc(r.cfTip)}"></span>` : ''}
                  <strong>${esc(r.g.name)}</strong>
                </td>
                <td class="lg-nowrap">${esc(r.g.dept || '—')}</td>
                <td class="tabular lg-nowrap">${dateCellHtml}</td>
                <td class="tabular lg-nowrap">${noCellHtml}</td>
                <td class="tabular lg-nowrap">${esc(displayTimeStr || '—')}</td>
                <td class="lg-route-cell" ${routeVal ? `data-tip="${esc(routeVal)}"` : ''}>${esc(routeVal || '—')}</td>
                <td class="lg-nowrap tabular">
                  ${r.g.mobile ? `<div class="lg-sub-line">${esc(r.g.mobile)}</div>` : ''}
                  ${r.g.inviter ? `<div class="meta-caption">邀：${esc(r.g.inviter)}${r.g.inviter_phone ? ` ${esc(r.g.inviter_phone)}` : ''}</div>` : (!r.g.mobile ? '<span class="meta-caption">—</span>' : '')}
                </td>
                ${canEditTrips ? `
                  <td class="lg-nowrap">
                    <select class="tf-guest-sel" data-att-guest="${esc(r.g.guest_id)}" data-id="${esc(project.id)}">
                      <option value="confirmed" ${r.att === 'confirmed' ? 'selected' : ''}>正常</option>
                      <option value="delayed" ${r.att === 'delayed' ? 'selected' : ''}>晚到</option>
                      <option value="cancelled" ${r.att === 'cancelled' ? 'selected' : ''}>未成行</option>
                    </select>
                  </td>
                ` : ''}
                <td class="lg-remark-ico-cell">
                  ${noteTip ? `<span class="lg-remark-ico" data-tip="${esc(noteTip)}">${icon('file')}</span>` : '<span class="meta-caption">—</span>'}
                </td>
                ${canEditTrips ? `
                  <td class="lg-nowrap" style="text-align:center;">
                    <button type="button" class="btn-ghost-xs" data-action="open-trip-edit-modal" data-id="${esc(project.id)}" data-gid="${esc(r.g.guest_id)}" data-dir="${esc(dir)}" data-tip="手动修正该人员的${esc(dirLabel)}信息">${icon('edit')}</button>
                  </td>
                ` : ''}
              </tr>
              `;
            }).join('') : `<tr><td colspan="${canEditTrips ? 10 : 8}" class="meta-caption" style="text-align:center;padding:16px;">当前筛选条件下暂无人员</td></tr>`}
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

    `;
  } else if (activeTab === 'transfers') {
    bodyHtml = renderTransfersSubView(project, board);
  } else if (activeTab === 'meals') {
    bodyHtml = `
      <div class="lg-toolbar">
        <span class="meta-caption tabular">用餐排桌（${meals.length} 桌）</span>
        <div class="lg-toolbar-actions">
          ${canEditSubTab('meals') ? `<button type="button" class="btn-secondary btn-xs" data-action="auto-assign-logistics" data-id="${esc(project.id)}" data-kind="meals">自动排桌</button>` : '<span class="lan-ro-pill">只读模式</span>'}
          ${renderExportMenu(project, 'meals')}
        </div>
      </div>
      ${meals.length === 0 ? `<div class="lg-empty"><div class="meta-caption">尚未排桌，点击上方「自动排桌」按同部门 10 人一桌生成草稿。</div></div>` : `
        <div class="lg-card-grid">
          ${meals.map((ml) => {
            const slots = ml.slots || [];
            const diets = slots
              .filter((sl) => sl.type === 'guest' && guestMap[sl.guest_id]?.diet_note)
              .map((sl) => `${guestMap[sl.guest_id].name}:${guestMap[sl.guest_id].diet_note}`);
            return `
              <div class="lg-card">
                <div class="lg-card-head">
                  <div class="lg-card-title"><span>${esc(ml.table_no || ml.meal_id)}</span><span class="meta-caption">${esc(ml.meal_slot || '')}</span></div>
                  <span class="meta-caption tabular">${slots.length}/${ml.capacity}</span>
                </div>
                ${diets.length ? `<div class="lg-card-meta">忌口：${esc(diets.join('；'))}</div>` : ''}
                <div class="lg-slot-chips">
                  ${slots.map((sl) => sl.type === 'placeholder'
                    ? `<span class="lg-slot-chip is-ph">${esc(sl.label)}</span>`
                    : `<span class="lg-slot-chip">${esc(guestMap[sl.guest_id]?.name || sl.guest_id)}</span>`
                  ).join('')}
                </div>
              </div>
            `;
          }).join('')}
        </div>
      `}
    `;
  }

  return `
    <section class="lg-panel">
      ${renderSyncFreshnessBanner(project, board)}
      ${renderFieldReportsStrip(project, board, activeTab)}
      ${bodyHtml}
      ${renderDomainInputBar(project, activeTab)}
      ${renderTripEditModal(project, board)}
    </section>
  `;
}

function renderTripEditModal(project, board) {
  const tm = state.tripEditModal;
  if (!tm || tm.taskId !== project.id) return '';
  const dirLabel = tm.direction === 'departure' ? '返程' : '去程';
  return `
    <div class="modal-backdrop" data-lg-backdrop-close="trip-edit">
      <div class="modal-card lg-report-modal" data-stop-prop="1">
        <div class="modal-head">
          <span>编辑${dirLabel}信息 · ${esc(tm.guestName || '')}</span>
          <button type="button" class="icon-btn-sm" data-action="close-trip-edit-modal">${icon('close')}</button>
        </div>
        <div class="modal-body">
          <div class="lg-worker-fields">
            <label>
              <span>${dirLabel}日期（YYYY-MM-DD）</span>
              <input type="date" class="rm2-input tabular" data-te-field="trip_date" value="${esc(tm.trip_date || '')}" />
            </label>
            <label>
              <span style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
                <span>航班 / 车次号（无票可点右侧快捷切换）</span>
                <span class="lg-te-quick">
                  ${['自行前往', '自驾', '包车', '当地'].map((lbl) => `<button type="button" class="btn-ghost-xs ${tm.transport_no === lbl ? 'is-active' : ''}" data-action="set-trip-self-travel" data-label="${lbl}">${lbl}</button>`).join('')}
                </span>
              </span>
              <input type="text" class="rm2-input tabular" data-te-field="transport_no" value="${esc(tm.transport_no || '')}" placeholder="如 CA1234 / G123，或填 自行前往 / 自驾" />
            </label>
            <label>
              <span>时刻（如 14:35）</span>
              <input type="text" class="rm2-input tabular" data-te-field="trip_time" value="${esc(tm.trip_time || '')}" placeholder="如 14:35" />
            </label>
            <label>
              <span>出发 - 到达</span>
              <input type="text" class="rm2-input" data-te-field="route" value="${esc(tm.route || '')}" placeholder="如 北京首都 - 黑河" />
            </label>
            <label>
              <span>备注</span>
              <input type="text" class="rm2-input" data-te-field="remark" value="${esc(tm.remark || '')}" placeholder="可选" />
            </label>
          </div>
          <div class="meta-caption" style="margin-top:8px;">手动保存后将标记为人工确认，同步总表时不会轻易覆盖，并自动联动接送机与分房日期校验。</div>
        </div>
        <div class="modal-foot" style="display:flex;justify-content:flex-end;gap:8px;padding:10px 16px;border-top:1px solid var(--border);">
          <button type="button" class="btn-secondary btn-xs" data-action="close-trip-edit-modal">取消</button>
          <button type="button" class="btn-primary btn-xs" data-action="save-trip-edit-modal" data-id="${esc(project.id)}">保存修改</button>
        </div>
      </div>
    </div>
  `;
}


export function renderReconcileModal(project, board) {
  const rm = state.reconcileModal;
  if (!rm || rm.taskId !== project.id) return '';
  const rec = board?.master_reconcile || {};
  const orphans = Array.isArray(rec.orphan_guests) ? rec.orphan_guests : [];
  const dupNames = Array.isArray(rec.duplicate_names) ? rec.duplicate_names : [];
  const syncAlerts = Array.isArray(board?.master_sync_alerts) ? board.master_sync_alerts : [];
  const backfillQ = Array.isArray(board?.master_backfill_queue) ? board.master_backfill_queue : [];
  const allowedH = getAllowedHotelIds();
  const isHotelRestricted = Array.isArray(allowedH) && allowedH.length > 0;
  const canEditTrips = canEditSubTab('trips');
  const canClean = canEditTrips && !isHotelRestricted;
  const cleanableIds = orphans.filter((x) => !x.has_sealed_room).map((x) => x.guest_id);
  const activeTab = state.projectSubTab?.[project.id] || 'overview';

  const pendingMass = board?.pending_mass_sync || null;
  const syncWarn = String(board?.last_sync_warning || '').trim();
  const orphanByGid = new Map(orphans.map((o) => [o.guest_id, o]));
  const alertGids = new Set(syncAlerts.map((a) => a.guest_id).filter(Boolean));
  const extraOrphans = orphans.filter((o) => !alertGids.has(o.guest_id));

  return `
    <div class="modal-backdrop" data-lg-backdrop-close="reconcile">
      <div class="modal-card lg-report-modal lg-reconcile-modal" data-stop-prop="1">
        <div class="modal-head">
          <span>同步变动</span>
          <button type="button" class="icon-btn-sm" data-action="close-reconcile-modal">${icon('close')}</button>
        </div>
        <div class="modal-body">
          ${pendingMass ? `
            <div class="lg-mass-sync-card">
              <div class="lg-mass-sync-info">
                <div class="lg-mass-sync-title">总表人数变动超过 20 人，已暂停自动同步</div>
                <div class="meta-caption tabular">当前有效 ${Number(pendingMass.current_count || 0)} 人 → 总表 ${Number(pendingMass.master_count || 0)} 人（预计减少 ${Number(pendingMass.would_remove || 0)} 人，新增 ${Number(pendingMass.would_add || 0)} 人）。确认前不会改动排房与派车。</div>
              </div>
              ${canClean ? `<button type="button" class="btn-primary btn-xs" data-action="confirm-mass-sync" data-id="${esc(project.id)}">确认同步</button>` : ''}
            </div>
          ` : ''}
          ${syncWarn ? `<div class="lg-mass-sync-warn meta-caption">${esc(syncWarn)}</div>` : ''}
          <div class="lg-reconcile-summary tabular">
            <span>总表 <strong>${Number(rec.master_count || 0)}</strong> 人</span>
            <span>行程 <strong>${Number(rec.confirmed_count ?? rec.active_count ?? 0)}</strong> 人</span>
            ${syncAlerts.length ? `<span>待确认 <strong>${syncAlerts.length}</strong></span>` : ''}
            ${backfillQ.length ? `<span>待更新总表 <strong>${backfillQ.length}</strong></span>` : ''}
          </div>

          ${syncAlerts.length ? `
            <div class="lg-sync-sec">
              <div class="lg-sync-sec-head">
                <span>总表变动（${syncAlerts.length}）</span>
                <div style="display:flex;align-items:center;gap:6px;">
                  ${activeTab === 'trips' ? `<button type="button" class="btn-ghost-xs" data-action="filter-trips-conflict" data-id="${esc(project.id)}">筛选异常行</button>` : ''}
                  ${(canEditTrips && syncAlerts.length > 1) ? `<button type="button" class="btn-ghost-xs" data-action="resolve-all-sync-alerts" data-id="${esc(project.id)}">全部确认</button>` : ''}
                </div>
              </div>
              <div class="lg-reconcile-list">
                ${syncAlerts.map((a) => {
                  const isRemoved = a.kind === 'master_removed';
                  const orphan = a.guest_id ? orphanByGid.get(a.guest_id) : null;
                  const renameHits = Array.isArray(orphan?.possible_rename_to) ? orphan.possible_rename_to : [];
                  const subText = isRemoved
                    ? (orphan?.has_sealed_room ? '含已封账房态，无法直接移除' : '已释放未封账房态与派车，请核实退票')
                    : (a.summary || '总表行程已更新并同步');
                  return `
                  <div class="lg-reconcile-row">
                    <div class="lg-reconcile-info">
                      <div class="lg-reconcile-name">
                        <strong>${esc(a.name || '')}</strong>
                        <span class="meta-caption">${esc(a.dept || '')}</span>
                        <span class="lg-rec-tag ${isRemoved ? 'is-danger' : 'is-warn'}">${isRemoved ? '总表已删 · 未成行' : '总表已改'}</span>
                        ${renameHits.length ? `<span class="lg-rec-tag is-warn">疑似调部门 → ${esc(renameHits.map((x) => x.dept || '空').join('/'))}</span>` : ''}
                      </div>
                      <div class="meta-caption">${esc(subText)}</div>
                    </div>
                    <div class="lg-reconcile-acts">
                      ${canEditTrips ? `<button type="button" class="btn-ghost-xs" data-action="resolve-sync-alert" data-id="${esc(project.id)}" data-alert-id="${esc(a.id)}" data-tip="保留未成行记录，仅消除提醒">确认</button>` : ''}
                      ${(orphan && canClean) ? `<button type="button" class="btn-secondary btn-xs" ${orphan.has_sealed_room ? 'disabled data-tip="含已封账房态，无法直接移除"' : 'data-tip="从台账彻底移除并清除提醒"'} data-action="archive-orphan-guest" data-id="${esc(project.id)}" data-gid="${esc(orphan.guest_id)}">彻底移除</button>` : ''}
                    </div>
                  </div>
                `;
                }).join('')}
              </div>
            </div>
          ` : ''}

          ${backfillQ.length ? `
            <div class="lg-sync-sec">
              <div class="lg-sync-sec-head">
                <span>行程改动 · 待更新总表（${backfillQ.length}）</span>
              </div>
              <div class="lg-reconcile-list">
                ${backfillQ.map((b) => `
                  <div class="lg-reconcile-row">
                    <div class="lg-reconcile-info">
                      <div class="meta-caption" style="color:var(--text-primary);">${esc(b.summary || '')}</div>
                    </div>
                    ${canClean ? `<button type="button" class="btn-secondary btn-xs" data-action="resolve-backfill-item" data-id="${esc(project.id)}" data-bf-id="${esc(b.id)}">已更新</button>` : ''}
                  </div>
                `).join('')}
              </div>
            </div>
          ` : ''}

          ${extraOrphans.length ? `
            <div class="lg-sync-sec">
              <div class="lg-sync-sec-head">
                <span>不在总表内（${extraOrphans.length}）</span>
              </div>
              <div class="lg-reconcile-list">
                ${extraOrphans.map((o) => {
                  const renameHits = Array.isArray(o.possible_rename_to) ? o.possible_rename_to : [];
                  return `
                    <div class="lg-reconcile-row">
                      <div class="lg-reconcile-info">
                        <div class="lg-reconcile-name">
                          <strong>${esc(o.name)}</strong>
                          <span class="meta-caption">${esc(o.dept || '未填部门')}</span>
                          ${o.attendance_status === 'cancelled' ? '<span class="lg-rec-tag">未成行</span>' : ''}
                          ${renameHits.length ? `<span class="lg-rec-tag is-warn">疑似调部门 → ${esc(renameHits.map((x) => x.dept || '空').join('/'))}</span>` : ''}
                          ${o.has_sealed_room ? '<span class="lg-rec-tag is-danger">已封账</span>' : (o.has_room ? '<span class="lg-rec-tag">已分房</span>' : '')}
                          ${o.has_transfer ? '<span class="lg-rec-tag">已派车</span>' : ''}
                        </div>
                      </div>
                      ${canClean ? `
                        <div class="lg-reconcile-acts">
                          <button type="button" class="btn-secondary btn-xs" ${o.has_sealed_room ? 'disabled data-tip="含已封账房态，无法直接移除"' : 'data-tip="从台账彻底移除并释放房态与派车"'} data-action="archive-orphan-guest" data-id="${esc(project.id)}" data-gid="${esc(o.guest_id)}">彻底移除</button>
                        </div>
                      ` : ''}
                    </div>
                  `;
                }).join('')}
              </div>
            </div>
          ` : ''}

          ${!pendingMass && !syncAlerts.length && !backfillQ.length && !orphans.length ? `
            <div class="meta-caption" style="padding:18px 0;text-align:center;">总表与行程已一致，无待处理项。</div>
          ` : ''}

          ${dupNames.length ? `
            <div class="lg-reconcile-dups">
              <div class="meta-caption" style="font-weight:600;margin-bottom:4px;">重名提醒（${dupNames.length} 组）</div>
              ${dupNames.map((d) => `<div class="meta-caption">· ${esc(d.name)}（${d.count} 条：${esc((d.depts || []).map((x) => x || '未填部门').join(' / '))}）</div>`).join('')}
            </div>
          ` : ''}
        </div>
        <div class="modal-foot" style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:10px 16px;border-top:1px solid var(--border);">
          <button type="button" class="btn-secondary btn-xs" data-action="close-reconcile-modal">关闭</button>
          ${canClean && cleanableIds.length > 0 ? `
            <button type="button" class="btn-primary btn-xs" data-action="archive-all-orphan-guests" data-id="${esc(project.id)}">全部彻底移除（${cleanableIds.length}）</button>
          ` : ''}
        </div>
      </div>
    </div>
  `;
}

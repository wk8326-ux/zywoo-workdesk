import { renderFieldReportsModal, renderLogisticsSubView, renderReconcileModal } from './logistics.js';

const STAGE_INFO = {
  L1: { label: 'L1 汇总', desc: '前期 · 汇总查重与公共字段补齐' },
  L2: { label: 'L2 核验', desc: '中期 · 基础强校验与公式防覆盖' },
  L3: { label: 'L3 保障', desc: '后期 · 航班接送机住宿用餐联动' },
};
const CAT_LABEL_MAP = {
  data_conflict: '数据冲突',
  missing_info: '信息缺失',
  action_approval: '动作审批',
  exception_alert: '异常预警',
};

import { icon } from '../icons.js';
import { baseName, calcCycleProgress, esc, renderMarkdownLite, formatElapsed, getMasterTables, getPlaybook, getTask, isLanGuest, state } from '../state.js';

export function buildTimelineVersionMap(project) {
  const nodeIdToVersion = new Map();
  const versionNumToNodeIds = new Map();
  const versions = Array.isArray(project?.versions) ? project.versions : [];
  const timeline = Array.isArray(project?.timeline) ? project.timeline : [];
  const mergedTimeline = timeline.filter((n) => n && n.merged);
  const usedNodeIds = new Set();

  const bindNode = (nodeId, ver) => {
    if (!nodeId || !ver) return;
    nodeIdToVersion.set(nodeId, ver);
    usedNodeIds.add(nodeId);
    const vNum = ver.version;
    if (!versionNumToNodeIds.has(vNum)) versionNumToNodeIds.set(vNum, new Set());
    versionNumToNodeIds.get(vNum).add(nodeId);
  };

  const mergedIdSet = new Set(mergedTimeline.map((n) => n.id).filter(Boolean));
  for (const v of versions) {
    for (const nid of Array.isArray(v.timeline_node_ids) ? v.timeline_node_ids : []) {
      if (mergedIdSet.has(nid)) bindNode(nid, v);
    }
  }

  for (const v of versions) {
    if (Array.isArray(v.timeline_node_ids) && v.timeline_node_ids.length > 0) continue;

    for (const inf of v.input_files || []) {
      const infPath = String(inf.path || '').trim();
      const infName = String(inf.name || '').trim();
      const infOrig = String(inf.orig_name || '').trim();
      const matchFile = mergedTimeline.find((n) => {
        if (usedNodeIds.has(n.id) || n.kind !== 'file') return false;
        const nPath = String(n.path || '').trim();
        const nName = String(n.name || '').trim();
        const nOrig = String(n.orig_name || '').trim();
        if (infPath && nPath && infPath === nPath) return true;
        if (infName && nName && infName === nName) return true;
        if (infOrig && nOrig && infOrig === nOrig) return true;
        return false;
      });
      if (matchFile) bindNode(matchFile.id, v);
    }

    const promptNote = String(v.prompt_note || '').trim();
    if (promptNote) {
      const lines = promptNote.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      for (const line of lines) {
        let matchNote = mergedTimeline.find((n) => {
          if (usedNodeIds.has(n.id) || n.kind !== 'note') return false;
          return String(n.text || '').trim() === line;
        });
        if (!matchNote) {
          matchNote = mergedTimeline.find((n) => {
            if (usedNodeIds.has(n.id) || n.kind !== 'note') return false;
            const nTxt = String(n.text || '').trim();
            return nTxt && (nTxt.startsWith(line) || line.startsWith(nTxt));
          });
        }
        if (matchNote) bindNode(matchNote.id, v);
      }
    }
  }
  return { nodeIdToVersion, versionNumToNodeIds };
}
export function resolveActiveProjectSummary(project, mapInfo) {
  const versions = Array.isArray(project?.versions) ? project.versions : [];
  const timeline = Array.isArray(project?.timeline) ? project.timeline : [];
  const mergedTimeline = timeline.filter((n) => n && n.merged);
  const latestVersion = versions.length > 0 ? versions[versions.length - 1] : null;
  const selectedNodeId = state.projSelectedNodeByTask?.[project?.id] || '';

  if (selectedNodeId) {
    const selNode = timeline.find((n) => n && n.id === selectedNodeId);
    if (selNode) {
      const matchedVer = mapInfo.nodeIdToVersion.get(selectedNodeId) || null;
      if (matchedVer) {
        const isLatest = Boolean(latestVersion && matchedVer.version === latestVersion.version);
        const hi = mapInfo.versionNumToNodeIds.get(matchedVer.version);
        return {
          isLatest,
          isMissingArchive: false,
          versionNum: matchedVer.version,
          statsDelta: matchedVer.stats_delta || '',
          text: matchedVer.summary || (isLatest ? project.ai_summary || '' : ''),
          metaLabel: `v${matchedVer.version} · ${selNode.time_label || matchedVer.time_label || ''}`,
          highlightedNodeIds: hi && hi.size > 0 ? hi : new Set([selectedNodeId]),
        };
      }
      return {
        isLatest: false,
        isMissingArchive: true,
        versionNum: 0,
        statsDelta: '',
        text: '该早期批次未留存单轮 AI 回复原文（可点右上角「详情」查看变更与冲突）',
        metaLabel: selNode.time_label || '',
        highlightedNodeIds: new Set([selectedNodeId]),
      };
    }
  }

  const latestText = String(project?.ai_summary || (latestVersion && latestVersion.summary) || '').trim();
  let highlightedNodeIds = new Set();
  if (latestVersion) {
    const hi = mapInfo.versionNumToNodeIds.get(latestVersion.version);
    if (hi && hi.size > 0) highlightedNodeIds = hi;
  }
  if (highlightedNodeIds.size === 0 && mergedTimeline.length > 0 && latestText) {
    const lastMerged = mergedTimeline[mergedTimeline.length - 1];
    if (lastMerged?.id) highlightedNodeIds = new Set([lastMerged.id]);
  }

  return {
    isLatest: true,
    isMissingArchive: false,
    versionNum: latestVersion?.version || 0,
    statsDelta: project?.stats_delta || latestVersion?.stats_delta || '',
    text: latestText,
    metaLabel: '',
    highlightedNodeIds,
  };
}

export function groupTimelineIntoBatches(nodes) {
  const groups = [];
  for (const n of nodes) {
    const key = `${n.merged ? 'm' : 'p'}::${n.time_label || '未标注'}`;
    const last = groups[groups.length - 1];
    if (last && last.key === key) {
      last.items.push(n);
    } else {
      groups.push({ key, merged: Boolean(n.merged), timeLabel: n.time_label || '刚刚', items: [n] });
    }
  }
  return groups;
}

export function renderBatchEntry(task, n) {
  const lanGuest = isLanGuest();
  const isMerged = Boolean(n.merged);
  if (n.kind === 'file') {
    const isEditingDept = state.editingDeptNodeId === n.id;
    const deptDraft = state.deptDrafts[n.id] || '';
    return `
      <div class="batch-entry">
        <button type="button" class="tl-file-link" ${lanGuest ? 'disabled' : `data-action="open-local-path" data-path="${esc(n.path)}" data-tip="单击用本机软件打开"`}>
          ${esc(n.name || baseName(n.path))}
        </button>
        ${n.row_count > 0 ? `<span class="meta-caption">${n.row_count}行</span>` : ''}
        ${n.note ? `<span class="tl-note-badge">${esc(n.note)}</span>` : ''}
        ${(!isMerged && !lanGuest) ? `
          <button type="button" class="tl-del-btn" style="opacity:0.7;" data-action="remove-node" data-task-id="${esc(task.id)}" data-node-id="${esc(n.id)}" data-tip="撤回此条">
            ${icon('close')}
          </button>
        ` : ''}
        ${(n.needs_dept && !lanGuest) ? (
          isEditingDept ? `
            <div class="tl-dept-edit">
              <input type="text" class="tl-dept-input" data-field="node-dept" data-task-id="${esc(task.id)}" data-node-id="${esc(n.id)}" placeholder="输入部门名称回车…" value="${esc(deptDraft)}" />
              <button type="button" class="btn-primary btn-xs" data-action="save-node-dept" data-task-id="${esc(task.id)}" data-node-id="${esc(n.id)}">确定</button>
            </div>
          ` : `
            <button type="button" class="tl-warn-tag" data-action="start-edit-dept" data-node-id="${esc(n.id)}">${icon('alert')} 待补部门</button>
          `
        ) : ''}
      </div>
    `;
  }
  return `
    <div class="batch-entry">
      <span class="body-text">${esc(n.text || '')}</span>
      ${(!isMerged && !lanGuest) ? `
        <button type="button" class="tl-del-btn" style="opacity:0.7;" data-action="remove-node" data-task-id="${esc(task.id)}" data-node-id="${esc(n.id)}" data-tip="删除说明">
          ${icon('close')}
        </button>
      ` : ''}
    </div>
  `;
}
export function renderProjectView() {
  const project = getTask(state.activeProjectId);
  if (!project) {
    return `
      <div class="view-page project-page">
        <div class="empty-state">
          <div class="empty-ico">${icon('briefcase')}</div>
          <div class="empty-title">还没有长期项目</div>
          <button type="button" class="btn-primary" data-action="open-new-project">${icon('plus')} <span>新建</span></button>
        </div>
      </div>
    `;
  }

  const lanGuest = isLanGuest();
  const isRunning = project.status === 'running';
  const pb = getPlaybook(project.playbook_id);
  const prog = calcCycleProgress(project.start_at, project.due_at);
  const masterTables = getMasterTables(project);
  const primaryMaster = masterTables[0] || null;
  const allLinkedCount = (project.linked_tables || []).length;
  const timeline = Array.isArray(project.timeline) ? project.timeline : [];
  const pendingNodes = timeline.filter((n) => !n.merged);
  const mergedNodes = timeline.filter((n) => n.merged);

  const showAllMerged = Boolean(state.projTimelineExpanded?.[project.id]);
  const visibleMerged = showAllMerged ? mergedNodes : mergedNodes.slice(-5);
  const hiddenMergedCount = Math.max(0, mergedNodes.length - visibleMerged.length);
  const visibleBatches = groupTimelineIntoBatches([...visibleMerged, ...pendingNodes]).reverse();

  const noteDraft = state.drafts.projectNoteDrafts[project.id] || '';
  const stagedFiles = state.drafts.projectStagedFiles[project.id] || [];
  const optFiles = state.drafts.projectOptimisticFiles[project.id] || [];
  const hasDraftOrFiles = Boolean(noteDraft.trim()) || stagedFiles.length > 0;
  const conflicts = Array.isArray(project.conflicts) ? project.conflicts : [];
  const passiveGaps = Array.isArray(project.passive_gaps) ? project.passive_gaps : [];
  const pendingRes = Array.isArray(project.pending_resolutions) ? project.pending_resolutions : [];
  const startedMs = project.running_started_at ? Date.parse(project.running_started_at) : 0;
  const waitedSec = startedMs ? Math.max(0, Math.floor((Date.now() - startedMs) / 1000)) : 0;
  const isWaitingAck = isRunning && project.dispatch_ack === 'queued';
  const isWaitingLong = isWaitingAck && waitedSec >= 180;
  const stageCode = STAGE_INFO[project.project_stage] ? project.project_stage : 'L1';
  const stageMeta = STAGE_INFO[stageCode];
  const isStageMenuOpen = state.stageMenuOpenId === project.id;
  const isPassiveExpanded = Boolean(state.passiveGapsExpanded?.[project.id]);
  const activeSubTab = state.projectSubTab?.[project.id] || 'overview';
  const lgCounts = state.logisticsBoards?.[project.id]?.counts || null;
  const isDrawerOpenHere = state.drawerOpen && state.drawerTaskId === project.id;

  const mapInfo = buildTimelineVersionMap(project);
  const activeSummary = resolveActiveProjectSummary(project, mapInfo);
  // Hero summary defaults to expanded when activeSummary.text exists
  const isSummaryExpanded = Object.prototype.hasOwnProperty.call(state.projSummaryExpandedOverride || {}, project.id)
    ? Boolean(state.projSummaryExpandedOverride[project.id])
    : true;
  const isDefaultExpanded = Boolean(state.projSummaryDefaultExpanded);

  const sessionTip = project.doorbell_online
    ? `${project.doorbell_label || project.session_label || '专属会话'}在线待命中`
    : '专属会话离线 · 点击复制接入指令';

  return `
    <div class="view-page project-page">
      ${isRunning ? '<div class="run-progress-bar"></div>' : ''}

      <!-- L1: Compact Header Strip -->
      <header class="view-header">
        <div class="view-title-group">
          <h1 class="view-title">${esc(project.title)}</h1>
          ${!lanGuest ? `          ${project.doorbell_online
            ? `<span class="status-beacon online" data-tip="${esc(sessionTip)}">${icon('radio')}</span>`
            : `<button type="button" class="status-beacon offline" data-action="copy-connect-doorbell" data-id="${esc(project.id)}" data-tip="${esc(sessionTip)}">${icon('radio')}</button>`}` : '<span class="lan-ro-pill">协作者视图</span>'}
          ${prog ? `
            <span class="proj-cycle-pill tabular" ${lanGuest ? "" : `data-action="open-project-drawer" data-id="${esc(project.id)}" data-tab="config"`} data-tip="${esc(prog.rangeText)}">
              <span class="cycle-bar-mini"><span class="cycle-bar-fill ${prog.overdue ? 'overdue' : ''}" style="width:${prog.pct}%"></span></span>
              <span>${esc(prog.label)}</span>
            </span>
          ` : ''}
          <div class="proj-stage-wrap">
            <button type="button" class="proj-stage-pill stage-${stageCode.toLowerCase()}" ${lanGuest ? "disabled" : `data-action="toggle-stage-menu" data-id="${esc(project.id)}"`} data-tip="${esc(stageMeta.desc)}">
              <span>${esc(stageMeta.label)}</span>
            </button>
            ${isStageMenuOpen ? `
              <div class="stage-menu" role="menu">
                ${['L1', 'L2', 'L3'].map((code) => {
                  const m = STAGE_INFO[code];
                  const active = code === stageCode;
                  return `
                    <div class="stage-menu-row ${active ? 'is-active' : ''}">
                      <button type="button" class="stage-menu-item" data-action="switch-project-stage" data-id="${esc(project.id)}" data-stage="${code}" data-spawn="0">
                        <span class="stage-code">${esc(m.label)}</span>
                        <span class="stage-sub">${esc(m.desc)}</span>
                      </button>
                      ${!active ? `<button type="button" class="btn-ghost-xs stage-spawn-btn" data-action="switch-project-stage" data-id="${esc(project.id)}" data-stage="${code}" data-spawn="1" data-tip="切换阶段并自动拉起全新专属会话">换会话</button>` : ''}
                    </div>
                  `;
                }).join('')}
              </div>
            ` : ''}
          </div>
          ${(() => {
            const comp = state.logisticsBoards?.[project.id]?.completeness;
            if (!comp) return '';
            const idPct = Number(comp.l2_id_pct ?? comp.l2_pct ?? 0);
            const l2Tip = `L2 证照信息：身份证 ${idPct}% · 性别/手机综合 ${comp.l2_pct || 0}%${idPct < 99 ? '（建议身份证达 99% 后再全面出 L3 保障表）' : '（已就绪，可展开 L3 保障）'}`;
            const l3Tip = `L3 保障落地：去程航班 ${comp.l3_trips_pct || 0}% · 住宿分房 ${comp.l3_rooms_pct || 0}%`;
            return `
              <div class="proj-comp-strip tabular">
                <span class="proj-comp-pill" data-tip="L1 基础名单（姓名、部门、身份）：${comp.l1_pct || 0}%">L1 <b>${comp.l1_pct || 0}%</b></span>
                <span class="proj-comp-pill ${idPct < 99 ? 'is-warn' : 'is-ok'}" data-tip="${esc(l2Tip)}">L2 <b>${comp.l2_pct || 0}%</b></span>
                <span class="proj-comp-pill" data-tip="${esc(l3Tip)}">L3 <b>${comp.l3_pct || 0}%</b></span>
              </div>
            `;
          })()}
        </div>

        <div class="proj-header-right">
          ${(!lanGuest && isRunning) ? `
            <span class="run-ack-label ${isWaitingLong ? 'is-slow' : ''}">${isWaitingLong ? '等待较久' : (isWaitingAck ? '等待接单' : '处理中')}</span>
            <span class="run-clock tabular" data-run-timer="${esc(project.running_started_at || project.updated_at)}">${formatElapsed(project.running_started_at || project.updated_at)}</span>
            <button type="button" class="btn-ghost-danger btn-xs" data-action="cancel-running" data-id="${esc(project.id)}">${icon('stop')} <span>中止</span></button>
          ` : ''}
          ${(() => {
            const board = state.logisticsBoards?.[project.id];
            const pendingCnt = Array.isArray(board?.field_reports) ? board.field_reports.filter((r) => r && r.status === 'pending').length : 0;
            const syncAlertsCnt = Array.isArray(board?.master_sync_alerts) ? board.master_sync_alerts.length : 0;
            const backfillCnt = Array.isArray(board?.master_backfill_queue) ? board.master_backfill_queue.length : 0;
            const recMismatch = Boolean(board?.master_reconcile?.has_mismatch);
            const hasMassPending = Boolean(board?.pending_mass_sync);
            const syncBadgeCnt = syncAlertsCnt + backfillCnt + (recMismatch ? 1 : 0) + (hasMassPending ? 1 : 0);
            const syncBtn = syncBadgeCnt > 0
              ? `<button type="button" class="btn-secondary btn-xs proj-sync-pill ${hasMassPending ? 'is-warn' : ''}" data-action="open-reconcile-modal" data-id="${esc(project.id)}" data-tip="${hasMassPending ? '总表人数差异超过 20 人，请点击确认后再同步' : '查看总表自动同步变动、人数校核与待回写提醒'}">${icon('bell')}<span>${hasMassPending ? '待确认' : '同步'}</span><span class="proj-pill-badge tabular">${syncBadgeCnt}</span></button>`
              : '';
            return `${syncBtn}<button type="button" class="btn-secondary btn-xs ${pendingCnt > 0 ? 'is-alert' : ''}" data-action="open-field-report" data-id="${esc(project.id)}" data-tab="${esc(activeSubTab)}" data-tip="登记客户未成行、航班变更或住宿调整等现场异动"><span>报异动${pendingCnt > 0 ? ` (${pendingCnt})` : ''}</span></button>`;
          })()}
          ${(lanGuest && primaryMaster) ? `
            <button type="button" class="btn-secondary btn-xs" data-action="download-master-table" data-id="${esc(project.id)}" data-idx="0" data-tip="下载最新总表到本机">
              ${icon('sheet')} <span>下载最新总表</span>
            </button>
          ` : ''}
          ${!lanGuest ? `
            <button type="button" class="btn-secondary btn-xs ${isDrawerOpenHere ? 'active' : ''}" data-action="open-project-drawer" data-id="${esc(project.id)}" data-tab="report" data-tip="打开审计与配置抽屉">
              ${icon('sliders')} <span>详情</span>
              ${allLinkedCount > 1 ? `<span class="btn-badge tabular">${allLinkedCount}</span>` : ''}
            </button>
          ` : ''}
        </div>
      </header>



      ${activeSubTab !== 'overview' ? renderLogisticsSubView(project, activeSubTab) : `
      <!-- L2: Master Assets Bar + Hero Delivery Showcase -->
      <section class="hero-showcase">
        ${masterTables.length === 0 ? `
          <div class="proj-assets-strip">
            <button type="button" class="asset-pill" data-action="open-project-drawer" data-id="${esc(project.id)}" data-tab="config">
              ${icon('plus')} <span>绑定</span>
            </button>
          </div>
        ` : (!activeSummary.text ? `
          <div class="proj-assets-strip">
            ${masterTables.map((tbl, idx) => `
              <button type="button" class="asset-pill" data-action="${lanGuest ? 'download-master-table' : 'open-local-path'}" data-id="${esc(project.id)}" data-idx="${idx}" data-path="${esc(tbl.path)}">
                <span class="chip-ico">${icon('sheet')}</span>
                <span>${lanGuest ? '下载最新总表 · ' : ''}${esc(tbl.name || baseName(tbl.path))}</span>
                ${tbl.stats_delta ? `<span class="asset-pill-delta">${esc(tbl.stats_delta)}</span>` : ''}
                <span class="chip-ext">${icon('external')}</span>
              </button>
            `).join('')}
          </div>
        ` : '')}

        ${(!lanGuest && conflicts.length > 0) ? `
          <div class="conflicts-panel">
            <div class="conflicts-head">${icon('alert')} <span>待拍板收件箱 · ${conflicts.length} 项需要你的决定</span></div>
            <div class="conflicts-list">
              ${conflicts.map((c) => {
                const aVal = c.option_a || '保留手改';
                const bVal = c.option_b || '改用新表';
                const ignVal = '忽略（保持现状）';
                const choice = state.conflictChoices[c.id] || aVal;
                const noteVal = state.conflictNotes?.[c.id] || '';
                const catKey = c.category || 'data_conflict';
                const catLabel = c.category_label || CAT_LABEL_MAP[catKey] || '数据冲突';
                return `
                  <div class="conflict-card">
                    <div class="conflict-desc-row">
                      <span class="cf-cat-tag cat-${esc(catKey)}">${esc(catLabel)}</span>
                      <div class="conflict-desc">${esc(c.desc)}</div>
                    </div>
                    <div class="conflict-actions">
                      <button type="button" class="cf-btn ${choice === aVal ? 'selected-a' : ''}" data-action="pick-conflict" data-cf-id="${esc(c.id)}" data-choice="${esc(aVal)}">${esc(aVal)}</button>
                      <button type="button" class="cf-btn ${choice === bVal ? 'selected-b' : ''}" data-action="pick-conflict" data-cf-id="${esc(c.id)}" data-choice="${esc(bVal)}">${esc(bVal)}</button>
                      <button type="button" class="cf-btn ${choice === ignVal ? 'selected-ign' : ''}" data-action="pick-conflict" data-cf-id="${esc(c.id)}" data-choice="${esc(ignVal)}">忽略</button>
                      <input type="text" class="cf-note-input" data-cf-note-id="${esc(c.id)}" value="${esc(noteVal)}" placeholder="可选：补充说明或微调指令…" />
                    </div>
                  </div>
                `;
              }).join('')}
            </div>
            <div class="conflicts-foot">
              <button type="button" class="btn-primary" data-action="submit-conflicts" data-id="${esc(project.id)}">${icon('check')} <span>确认</span></button>
            </div>
          </div>
        ` : ''}

        ${(!lanGuest && pendingRes.length > 0 && conflicts.length === 0) ? `
          <div class="pending-res-strip">
            <span>有 ${pendingRes.length} 条已拍板决议，将在下次发送时自动带入</span>
          </div>
        ` : ''}

        ${(() => {
          const bfList = Array.isArray(state.logisticsBoards?.[project.id]?.master_backfill_queue)
            ? state.logisticsBoards[project.id].master_backfill_queue
            : [];
          if (!bfList.length) return '';
          const bfOpen = Boolean(state.backfillQueueOpen);
          const canConfirmBf = !lanGuest;
          return `
            <div class="passive-gaps-strip is-backfill-strip">
              <button type="button" class="passive-gaps-toggle" data-action="toggle-backfill-open" data-id="${esc(project.id)}">
                <span>行程表变动待总表确认：<strong>${bfList.length}</strong> 项（更新总表后自动消项）</span>
                <span>${bfOpen ? '收起' : '查看'}</span>
              </button>
              ${bfOpen ? `
                <ul class="passive-gaps-list">
                  ${bfList.map((b) => `
                    <li class="bf-item-row">
                      <span>${esc(b.summary || '')}</span>
                      ${canConfirmBf ? `<button type="button" class="btn-ghost-xs" data-action="resolve-backfill-item" data-id="${esc(project.id)}" data-bf-id="${esc(b.id)}">已更新总表</button>` : ''}
                    </li>
                  `).join('')}
                </ul>
              ` : ''}
            </div>
          `;
        })()}

        ${passiveGaps.length > 0 ? `
          <div class="passive-gaps-strip">
            <button type="button" class="passive-gaps-toggle" data-action="toggle-passive-gaps" data-id="${esc(project.id)}">
              <span>已静默记录 ${passiveGaps.length} 项非当前阶段缺口（不阻断）</span>
              <span>${isPassiveExpanded ? '收起' : '查看'}</span>
            </button>
            ${isPassiveExpanded ? `
              <ul class="passive-gaps-list">
                ${passiveGaps.map((g) => `<li>${esc(g.desc)}</li>`).join('')}
              </ul>
            ` : ''}
          </div>
        ` : ''}

        ${activeSummary.text ? `
          <article class="hero-review-card">
            <div class="hero-card-top">
              <div class="hero-title-group">
                <span class="hero-title-rail ${activeSummary.isLatest ? '' : 'is-history'}"></span>
                <span class="q-status-tag ${activeSummary.isLatest ? 'review' : 'todo'}">${activeSummary.isLatest ? (project.latest_is_query ? '问答查询' : '最新交付') : '历史批次'}</span>
                ${activeSummary.versionNum > 0 ? `<span class="hero-ver-badge">${project.latest_is_query && activeSummary.isLatest ? `基于 v${activeSummary.versionNum}` : `v${activeSummary.versionNum}`}</span>` : ''}
                ${activeSummary.statsDelta ? `<span class="hero-delta-badge">${esc(activeSummary.statsDelta)}</span>` : ''}
                ${!activeSummary.isLatest ? `<span class="meta-caption">${esc(activeSummary.metaLabel)}</span>` : ''}
              </div>
              <div class="hero-actions-right">
                ${!activeSummary.isLatest ? `
                  <button type="button" class="btn-secondary btn-xs" data-action="reset-proj-summary-latest" data-id="${esc(project.id)}">最新</button>
                ` : ''}

              </div>
            </div>

            <div
              class="hero-summary ${isSummaryExpanded ? 'is-expanded' : ''}"
              data-action="toggle-proj-summary"
              data-id="${esc(project.id)}"
            >${renderMarkdownLite(activeSummary.text)}</div>

            ${primaryMaster ? (() => {
              const lb = state.logisticsBoards?.[project.id];
              const rec = lb?.master_reconcile;
              const liveMasterCnt = rec?.has_baseline ? Number(rec.master_count || 0) : Number(primaryMaster.row_count || 0);
              const liveActiveCnt = lb ? Number(lb.counts?.active_guests ?? 0) : null;
              const liveCancelledCnt = lb ? Math.max(0, Number(lb.counts?.total_guests ?? 0) - Number(lb.counts?.active_guests ?? 0)) : 0;
              const chipTip = liveActiveCnt !== null
                ? `总表 ${liveMasterCnt} 人 · 有效 ${liveActiveCnt} 人${liveCancelledCnt > 0 ? `（未成行 ${liveCancelledCnt}）` : ''}`
                : '单击打开本地总表';
              return `
              <div class="hero-cta-row">
                <button type="button" class="hero-output-chip" data-action="${lanGuest ? 'download-master-table' : 'open-local-path'}" data-id="${esc(project.id)}" data-idx="0" data-path="${esc(primaryMaster.path)}" data-tip="${esc(chipTip)}">
                  <span class="chip-ico">${icon('sheet')}</span>
                  <span>${lanGuest ? '下载最新总表 · ' : ''}${esc(primaryMaster.name || baseName(primaryMaster.path))}</span>
                  ${liveMasterCnt > 0 ? `<span class="hero-chip-count tabular">${liveMasterCnt}人</span>` : ''}
                  <span class="chip-ext">${icon('external')}</span>
                </button>
                ${!lanGuest ? (() => {
                  const pendingMass = lb?.pending_mass_sync || null;
                  const syncWarn = String(lb?.last_sync_warning || '').trim();
                  const refreshAction = pendingMass ? 'open-reconcile-modal' : 'sync-master-live';
                  const refreshCls = (pendingMass || syncWarn) ? 'is-sync-warn' : '';
                  const refreshTip = pendingMass
                    ? `总表差异超过 20 人（${pendingMass.current_count} → ${pendingMass.master_count}），点击确认后再同步`
                    : (syncWarn || '刷新同步本地总表');
                  return `
                  <div class="hero-cta-actions">
                    <button type="button" class="hero-corner-ico ${refreshCls}" data-action="${refreshAction}" data-id="${esc(project.id)}" data-tip="${esc(refreshTip)}">
                      ${icon('refresh')}
                    </button>
                    <button type="button" class="hero-corner-ico" data-action="open-project-drawer" data-id="${esc(project.id)}" data-tab="report" data-tip="查看轮次变更总账">
                      ${icon('history')}
                    </button>
                  </div>`;
                })() : ''}
              </div>`;
            })() : ''}
          </article>
        ` : ''}
      </section>

      ${!lanGuest ? `<!-- L3: Unified Seamless Composer -->
      <section class="unified-composer ${Boolean(state.composerExpanded?.[`proj_${project.id}`]) || hasDraftOrFiles || optFiles.length > 0 || Boolean(state.drafts.projectOriginalPrompts?.[project.id]) ? 'is-expanded' : ''}" data-drop-zone="project" data-task-id="${esc(project.id)}" data-composer-key="proj_${esc(project.id)}">
          ${(() => {
            const hasProjOpt = Boolean(state.drafts.projectOriginalPrompts?.[project.id]);
            const isProjOpt = state.drafts.optimizingProjectId === project.id;
            return `
              <button
                type="button"
                class="icon-btn-sm uc-opt-btn ${isProjOpt ? 'loading' : ''} ${hasProjOpt ? 'is-restore' : ''}"
                data-action="${hasProjOpt ? 'restore-project-prompt' : 'optimize-project-prompt'}"
                data-id="${esc(project.id)}"
                ${isProjOpt ? 'disabled' : ''}
                data-tip="${hasProjOpt ? '还原为优化前原话' : '润色指令'}"
              >
                ${isProjOpt ? icon('loader') : (hasProjOpt ? icon('rotateCcw') : icon('sparkles'))}
              </button>
            `;
          })()}
        ${(stagedFiles.length > 0 || optFiles.length > 0) ? `
          <div class="uc-files-row">
            ${stagedFiles.map((sf, idx) => `
              <span class="file-chip">
                <span class="file-chip-ico">${icon('sheet')}</span>
                <span class="file-chip-name">${esc(sf.preview_name || sf.orig_name)}</span>
                ${sf.row_count > 0 ? `<span class="chip-meta tabular">${sf.row_count}行</span>` : ''}
                <button type="button" class="chip-x" data-action="proj-unstage" data-id="${esc(project.id)}" data-idx="${idx}">${icon('close')}</button>
              </span>
            `).join('')}
            ${optFiles.map((opt) => `<span class="file-chip uploading">${icon('loader')} <span>${esc(opt.name)}</span></span>`).join('')}
          </div>
        ` : ''}

        <div class="uc-main-row">
          <button type="button" class="icon-btn uc-inline-attach" data-action="pick-files" data-target="${esc(project.id)}" data-tip="选择分表文件">
            ${icon('paperclip')}
          </button>
          <textarea
            class="uc-textarea"
            rows="1"
            data-field="project-append-text"
            data-id="${esc(project.id)}"
            data-resize-key="project"
            ${state.textareaHeights?.project ? `style="height:${state.textareaHeights.project}px"` : ''}
            placeholder="拖入各部门分表，或输入补充说明发起增量合并…"
          >${esc(noteDraft)}</textarea>

          <button type="button" class="btn-primary uc-inline-send" ${isRunning ? 'disabled' : ''} data-action="dispatch-project" data-id="${esc(project.id)}">
            ${isRunning ? `${icon('loader')} <span>运行</span>` : `${icon('send')} <span>发送</span>`}
          </button>
        </div>

        <div class="uc-bottom-bar"><div class="uc-bottom-inner">
          <div class="uc-bottom-left">
            <button type="button" class="icon-btn-sm" data-action="pick-files" data-target="${esc(project.id)}" data-tip="选择分表文件">
              ${icon('paperclip')}
            </button>
          </div>
          <div class="uc-bottom-right">
            <button type="button" class="btn-stash ${isRunning ? 'is-busy' : ''} ${(hasDraftOrFiles || pendingNodes.length > 0) ? '' : 'is-hidden'}" id="projSaveNoteBtn-${esc(project.id)}" ${isRunning ? 'disabled' : ''} data-action="save-project-append" data-id="${esc(project.id)}">
              ${icon('cornerDownLeft')} <span>${pendingNodes.length > 0 ? `暂存 ${pendingNodes.length}` : '暂存'}</span>
            </button>
            <button type="button" class="btn-primary" ${isRunning ? 'disabled' : ''} data-action="dispatch-project" data-id="${esc(project.id)}">
              ${isRunning ? `${icon('loader')} <span>运行</span>` : `${icon('send')} <span>发送</span>`}
            </button>
          </div>
        </div></div>
      </section>` : ''}

      <!-- L4: Batch-Grouped Flat Ledger (No Solid Vertical Rail) -->
      <section class="batch-ledger">
        <div class="hero-section-label">
          <span>投递批次台账</span>
          ${pendingNodes.length > 0 ? `<span class="pending-pill tabular">${pendingNodes.length}条待发送</span>` : '<span class="meta-caption">已全部入表</span>'}
        </div>

        ${visibleBatches.length > 0 ? `
          <div>
            ${visibleBatches.map((grp) => {
              const firstNode = grp.items[0];
              const isHighlighted = grp.items.some((n) => activeSummary.highlightedNodeIds.has(n.id));
              return `
                <div class="batch-group">
                  <div class="batch-head">
                    <button
                      type="button"
                      class="batch-time-btn ${isHighlighted ? 'is-selected' : ''}"
                      ${grp.merged ? `data-action="select-timeline-node" data-id="${esc(project.id)}" data-node-id="${esc(firstNode.id)}"` : ''}
                    >
                      <span class="batch-status-dot ${grp.merged ? '' : 'is-pending'}"></span>
                      <span>${esc(grp.timeLabel)}</span>
                      <span>· ${grp.merged ? '已并表' : '待合并'} (${grp.items.length})</span>
                    </button>
                  </div>
                  <div class="batch-items">
                    ${grp.items.map((n) => renderBatchEntry(project, n)).join('')}
                  </div>
                </div>
              `;
            }).join('')}
          </div>
          ${hiddenMergedCount > 0 || showAllMerged ? `
            <button type="button" class="tl-more-btn" data-action="toggle-proj-tl-expand" data-id="${esc(project.id)}">
              ${showAllMerged ? '收起早期历史批次' : `展开更早 ${hiddenMergedCount} 条已合并记录`} ${icon(showAllMerged ? 'chevronUp' : 'chevronDown')}
            </button>
          ` : ''}
        ` : `<div class="tl-empty">拖入分表后，系统会按投递批次归类展示。</div>`}
      </section>
      `}
      ${renderFieldReportsModal(project, state.logisticsBoards?.[project.id])}
      ${renderReconcileModal(project, state.logisticsBoards?.[project.id])}
    </div>
  `;
}

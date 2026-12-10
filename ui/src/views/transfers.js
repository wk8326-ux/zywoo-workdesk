import { icon } from '../icons.js';
import { esc, state } from '../state.js';

export const TRANSFER_PALETTES = [
  {
    id: 'violet',
    name: '靛紫阶梯',
    stops: [
      { solid: '#4839ad', dim: '#30247a', text: '#eef2ff' },
      { solid: '#7b5ef2', dim: '#543bb5', text: '#f5f3ff' },
      { solid: '#b39dff', dim: '#856cd9', text: '#1e1b4b' },
      { solid: '#e6dfff', dim: '#beb4e3', text: '#1e1b4b' },
    ],
  },
  {
    id: 'ocean',
    name: '深海蓝青',
    stops: [
      { solid: '#155e75', dim: '#0d3f50', text: '#ecfeff' },
      { solid: '#0284c7', dim: '#035a8a', text: '#f0f9ff' },
      { solid: '#38bdf8', dim: '#1c8bbd', text: '#082f49' },
      { solid: '#cffafe', dim: '#9fd2d9', text: '#083344' },
    ],
  },
  {
    id: 'emerald',
    name: '翡翠松绿',
    stops: [
      { solid: '#0f6249', dim: '#094030', text: '#ecfdf5' },
      { solid: '#10b981', dim: '#0b825b', text: '#f0fdf4' },
      { solid: '#6ee7b7', dim: '#42b588', text: '#064e3b' },
      { solid: '#d1fae5', dim: '#a3d4bc', text: '#064e3b' },
    ],
  },
  {
    id: 'amber',
    name: '琥珀暖金',
    stops: [
      { solid: '#92400e', dim: '#632a08', text: '#fffbeb' },
      { solid: '#d97706', dim: '#9e5404', text: '#fffbeb' },
      { solid: '#fbbf24', dim: '#c9930e', text: '#451a03' },
      { solid: '#fef3c7', dim: '#d9cb98', text: '#451a03' },
    ],
  },
  {
    id: 'rose',
    name: '暮玫珊瑚',
    stops: [
      { solid: '#9f1239', dim: '#6e0b27', text: '#fff1f2' },
      { solid: '#e11d48', dim: '#a61233', text: '#fff1f2' },
      { solid: '#fb7185', dim: '#c9495c', text: '#4c0519' },
      { solid: '#ffe4e6', dim: '#dbb6ba', text: '#4c0519' },
    ],
  },
];

const TIME_SLOTS = [
  { key: '08', label: '08:00', sub: '06-10' },
  { key: '10', label: '10:00', sub: '10-12' },
  { key: '12', label: '12:00', sub: '12-14' },
  { key: '14', label: '14:00', sub: '14-16' },
  { key: '16', label: '16:00', sub: '16-18' },
  { key: '18', label: '18:00', sub: '18-20' },
  { key: '20', label: '20:00+', sub: '20后' },
  { key: 'tbd', label: '待定', sub: '无时刻' },
];

const MODE_META = {
  bus: { label: '大巴批次', short: '大巴' },
  car: { label: '单独派车', short: '专车' },
  self: { label: '自行安排', short: '自行' },
  host: { label: '交由邀请人', short: '邀请人' },
};

export function getActiveTransferPalette() {
  const id = state.transferPalette || 'violet';
  return TRANSFER_PALETTES.find((p) => p.id === id) || TRANSFER_PALETTES[0];
}

function extractStation(tr) {
  const no = String(tr?.transport_no || '').trim().toUpperCase();
  const route = String(tr?.route || '').trim();
  const term = String(tr?.terminal || '').trim();
  const dir = String(tr?.direction || 'arrival').trim();
  if (route) {
    const parts = route.split(/[-—–→>至到]+/).map((s) => s.trim()).filter(Boolean);
    if (parts.length >= 2) {
      const pick = dir !== 'departure' ? parts[parts.length - 1] : parts[0];
      if (pick) return pick.slice(0, 18);
    } else if (parts.length === 1) {
      return parts[0].slice(0, 18);
    }
  }
  if (term) return term.slice(0, 18);
  if (/^[GDCZTK]\d+/.test(no)) return '高铁/火车站';
  if (no) return '机场';
  return '待定站点';
}

function getTimeSlotKey(timeStr) {
  const m = String(timeStr || '').match(/(\d{1,2})[:：](\d{2})/);
  if (!m) return 'tbd';
  const h = parseInt(m[1], 10);
  if (Number.isNaN(h)) return 'tbd';
  if (h < 10) return '08';
  if (h < 12) return '10';
  if (h < 14) return '12';
  if (h < 16) return '14';
  if (h < 18) return '16';
  if (h < 20) return '18';
  return '20';
}

function fmtShortDay(iso) {
  const m = String(iso || '').match(/^\d{4}-(\d{2})-(\d{2})$/);
  if (!m) return iso || '—';
  return `${parseInt(m[1], 10)}/${parseInt(m[2], 10)}`;
}

function fmtWeekday(iso) {
  const m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return '';
  const dt = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const names = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
  return names[dt.getDay()] || '';
}

export function buildTransferModel(board) {
  const guests = Array.isArray(board?.guests) ? board.guests : [];
  const trips = Array.isArray(board?.trips) ? board.trips : [];
  const fleet = Array.isArray(board?.transfer_fleet) ? board.transfer_fleet : [];
  const plans = (board?.transfer_plans && typeof board.transfer_plans === 'object') ? board.transfer_plans : {};
  const overrides = (board?.transfer_guest_overrides && typeof board.transfer_guest_overrides === 'object') ? board.transfer_guest_overrides : {};

  const activeGuests = guests.filter((g) => (g.attendance_status || 'confirmed') !== 'cancelled');
  const guestMap = {};
  for (const g of activeGuests) guestMap[g.guest_id] = g;
  const fleetMap = {};
  for (const v of fleet) fleetMap[v.id] = v;

  const blockMap = new Map();
  const stationCount = new Map();

  for (const tr of trips) {
    const g = guestMap[tr.guest_id];
    if (!g) continue;
    const day = String(tr.trip_date || '').trim();
    if (!day) continue;
    const direction = tr.direction === 'departure' ? 'departure' : 'arrival';
    const station = extractStation(tr);
    const code = String(tr.transport_no || '').trim() || '未填车次';
    const bid = `${day}|${direction}|${station}|${code}`;
    let blk = blockMap.get(bid);
    if (!blk) {
      blk = {
        id: bid,
        day,
        direction,
        station,
        code,
        time: String(tr.trip_time || '').trim(),
        slotKey: getTimeSlotKey(tr.trip_time),
        guests: [],
        guestIds: new Set(),
      };
      blockMap.set(bid, blk);
    }
    if (!blk.time && tr.trip_time) {
      blk.time = String(tr.trip_time).trim();
      blk.slotKey = getTimeSlotKey(blk.time);
    }
    if (!blk.guestIds.has(g.guest_id)) {
      blk.guestIds.add(g.guest_id);
      blk.guests.push(g);
      stationCount.set(station, (stationCount.get(station) || 0) + 1);
    }
  }

  // Rank stations by headcount desc: index 0 = darkest closest to 0-axis, 3 = lightest at tips
  const rankedStations = Array.from(stationCount.entries())
    .sort((a, b) => b[1] - a[1])
    .map(([name]) => name);

  const stationTierMap = {};
  rankedStations.forEach((st, idx) => {
    stationTierMap[st] = Math.min(3, idx);
  });

  const blocks = Array.from(blockMap.values()).map((blk) => {
    const plan = plans[blk.id] || null;
    const mode = plan?.mode || '';
    const busIds = Array.isArray(plan?.bus_ids) ? plan.bus_ids.filter((id) => fleetMap[id]) : [];
    const totalSeats = busIds.reduce((acc, id) => acc + Number(fleetMap[id]?.seats || 0), 0);
    let ridersCount = 0;
    let overrideCount = 0;
    for (const g of blk.guests) {
      const ov = overrides[`${blk.id}::${g.guest_id}`];
      if (ov && ov.mode) overrideCount += 1;
      else ridersCount += 1;
    }
    const isAssigned = Boolean(
      plan && (
        mode === 'self' ||
        mode === 'host' ||
        mode === 'car' ||
        (mode === 'bus' && (busIds.length > 0 || String(plan.custom_vehicle || '').trim()))
      )
    );
    const isOvercap = Boolean(mode === 'bus' && busIds.length > 0 && ridersCount > totalSeats);
    const tier = stationTierMap[blk.station] ?? 3;
    const vehicleLabel = mode === 'bus'
      ? [
          ...busIds.map((id) => fleetMap[id]?.name || id),
          String(plan?.custom_vehicle || '').trim(),
        ].filter(Boolean).join(' + ')
      : (MODE_META[mode]?.short || '');

    return {
      ...blk,
      count: blk.guests.length,
      ridersCount,
      overrideCount,
      plan,
      mode,
      busIds,
      totalSeats,
      isAssigned,
      isOvercap,
      tier,
      vehicleLabel,
    };
  });

  // Sort blocks so darkest (tier 0) is placed first -> closest to 0 axis in both top (column-reverse) and bottom (column)
  blocks.sort((a, b) => {
    if (a.day !== b.day) return a.day.localeCompare(b.day);
    if (a.tier !== b.tier) return a.tier - b.tier;
    if (b.count !== a.count) return b.count - a.count;
    return (a.time || '99:99').localeCompare(b.time || '99:99');
  });

  const daySet = Array.from(new Set(blocks.map((b) => b.day))).sort();
  const days = daySet.map((day) => {
    const arrBlocks = blocks.filter((b) => b.day === day && b.direction === 'arrival');
    const depBlocks = blocks.filter((b) => b.day === day && b.direction === 'departure');
    const arrTotal = arrBlocks.reduce((s, b) => s + b.count, 0);
    const depTotal = depBlocks.reduce((s, b) => s + b.count, 0);
    return {
      day,
      short: fmtShortDay(day),
      weekday: fmtWeekday(day),
      arrBlocks,
      depBlocks,
      arrTotal,
      depTotal,
    };
  });

  // Scatter / exception items (< 6 guests blocks + per-guest overrides + non-bus blocks)
  const scatterItems = [];
  for (const blk of blocks) {
    for (const g of blk.guests) {
      const ovKey = `${blk.id}::${g.guest_id}`;
      const ov = overrides[ovKey];
      if (ov && ov.mode) {
        scatterItems.push({
          key: ovKey,
          blockId: blk.id,
          guestId: g.guest_id,
          day: blk.day,
          direction: blk.direction,
          station: blk.station,
          code: blk.code,
          guest: g,
          reason: '批次内例外',
          mode: ov.mode,
          note: ov.note || '',
          isOverride: true,
        });
      } else if (blk.count < 6 || ['car', 'self', 'host'].includes(blk.mode)) {
        scatterItems.push({
          key: ovKey,
          blockId: blk.id,
          guestId: g.guest_id,
          day: blk.day,
          direction: blk.direction,
          station: blk.station,
          code: blk.code,
          guest: g,
          reason: blk.count < 6 ? '零散小批次' : '非大巴批次',
          mode: blk.mode || '',
          note: blk.plan?.note || '',
          isOverride: false,
        });
      }
    }
  }

  const totalArr = days.reduce((s, d) => s + d.arrTotal, 0);
  const totalDep = days.reduce((s, d) => s + d.depTotal, 0);
  const assignedBlocks = blocks.filter((b) => b.isAssigned).length;
  const pendingScatter = scatterItems.filter((it) => !it.mode).length;

  return {
    days,
    blocks,
    blockById: Object.fromEntries(blocks.map((b) => [b.id, b])),
    rankedStations: rankedStations.slice(0, 4),
    stationTierMap,
    fleet,
    fleetMap,
    plans,
    overrides,
    scatterItems,
    stats: {
      totalArr,
      totalDep,
      totalBlocks: blocks.length,
      assignedBlocks,
      overcapBlocks: blocks.filter((b) => b.isOvercap).length,
      scatterTotal: scatterItems.length,
      pendingScatter,
    },
  };
}

function getBlockDraft(blk) {
  const cached = state.transferDraftByBlock?.[blk.id];
  if (cached) return cached;
  const pl = blk.plan || {};
  return {
    mode: pl.mode || 'bus',
    bus_ids: Array.isArray(pl.bus_ids) ? pl.bus_ids.slice() : [],
    custom_vehicle: pl.custom_vehicle || '',
    depart_time: pl.depart_time || blk.time || '',
    leader: pl.leader || '',
    note: pl.note || '',
  };
}

function segStyleVars(tier, palette, isPending, isOvercap) {
  if (isOvercap) {
    return `background: var(--danger, #ef4444); color: #ffffff;`;
  }
  const stop = palette.stops[Math.min(3, Math.max(0, tier))] || palette.stops[3];
  if (isPending) {
    return `background: repeating-linear-gradient(-45deg, ${stop.solid}, ${stop.solid} 3px, ${stop.dim} 3px, ${stop.dim} 6px); color: ${stop.text};`;
  }
  return `background: ${stop.solid}; color: ${stop.text};`;
}

function renderSegBlock(projectId, blk, heightPx, palette, { isSelected = false, isOverview = false } = {}) {
  const dirLbl = blk.direction === 'arrival' ? '接机' : '送机';
  const statusLbl = blk.isOvercap
    ? `超载（需${blk.ridersCount}人 / 仅${blk.totalSeats}座）`
    : blk.isAssigned
      ? `已安排：${blk.vehicleLabel || MODE_META[blk.mode]?.label || '已排车'}`
      : '待派车';
  const tip = `${fmtShortDay(blk.day)} ${dirLbl} · ${blk.station} · ${blk.code}${blk.time ? ` (${blk.time})` : ''} · ${blk.count}人 · ${statusLbl}`;
  const st = segStyleVars(blk.tier, palette, !blk.isAssigned, blk.isOvercap);
  const action = isOverview ? 'tf-drill-block' : 'tf-select-block';
  return `
    <button
      type="button"
      class="tf-seg ${blk.isAssigned ? 'is-assigned' : 'is-pending'} ${blk.isOvercap ? 'is-overcap' : ''} ${isSelected ? 'is-selected' : ''}"
      style="height:${Math.max(12, Math.round(heightPx))}px;${st}"
      data-action="${action}"
      data-id="${esc(projectId)}"
      data-day="${esc(blk.day)}"
      data-block="${esc(blk.id)}"
      data-tip="${esc(tip)}"
    >
      ${heightPx >= 18 ? `<span class="tf-seg-num tabular">${blk.count}</span>` : ''}
    </button>
  `;
}

function renderOverviewChart(projectId, model, palette) {
  const maxHalf = Math.max(
    1,
    ...model.days.map((d) => Math.max(d.arrTotal, d.depTotal))
  );
  const pxPerPerson = 156 / maxHalf;
  const midTick = Math.max(1, Math.round(maxHalf / 2));

  return `
    <div class="tf-chart-shell">
      <div class="tf-chart-head">
        <div class="tf-chart-title">
          <span>接送机总视图</span>
          <span class="tf-chart-hint">横轴上方为接机、下方为送机 · 点击任意日期柱或批次体块进入分视图派车</span>
        </div>
        <div class="tf-legend">
          ${model.rankedStations.map((st, idx) => {
            const stop = palette.stops[Math.min(3, idx)];
            return `<span class="tf-legend-item"><i class="tf-swatch" style="background:${stop.solid}"></i>${esc(st)}</span>`;
          }).join('')}
          <span class="tf-legend-item"><i class="tf-swatch" style="background:${palette.stops[1].solid}"></i>已安排</span>
          <span class="tf-legend-item"><i class="tf-swatch" style="background:repeating-linear-gradient(-45deg,${palette.stops[1].solid},${palette.stops[1].solid} 2px,${palette.stops[1].dim} 2px,${palette.stops[1].dim} 4px)"></i>待排车</span>
        </div>
      </div>

      <div class="tf-div-chart">
        <div class="tf-y-axis tabular">
          <div class="tf-y-half">
            <span>+${maxHalf}</span>
            <span class="tf-y-tag is-arr">接机</span>
            <span>+${midTick}</span>
          </div>
          <div class="tf-y-mid">0</div>
          <div class="tf-y-half">
            <span>-${midTick}</span>
            <span class="tf-y-tag is-dep">送机</span>
            <span>-${maxHalf}</span>
          </div>
        </div>
        <div class="tf-plot-area">
          <div class="tf-cols-grid">
            ${model.days.map((d) => `
              <div class="tf-col-item">
                <div class="tf-half-zone is-top">
                  <div class="tf-zone-total tabular">${d.arrTotal > 0 ? `+${d.arrTotal}` : ''}</div>
                  <div class="tf-stack-col">
                    ${d.arrBlocks.map((b) => renderSegBlock(projectId, b, b.count * pxPerPerson, palette, { isOverview: true })).join('')}
                  </div>
                </div>
                <button
                  type="button"
                  class="tf-axis-mid-btn tabular"
                  data-action="tf-select-day"
                  data-id="${esc(projectId)}"
                  data-day="${esc(d.day)}"
                  data-tip="进入 ${esc(d.day)} 分视图"
                >
                  <span>${esc(d.short)}</span>
                  <span class="tf-axis-sub">${esc(d.weekday)}</span>
                </button>
                <div class="tf-half-zone is-bottom">
                  <div class="tf-stack-col">
                    ${d.depBlocks.map((b) => renderSegBlock(projectId, b, b.count * pxPerPerson, palette, { isOverview: true })).join('')}
                  </div>
                  <div class="tf-zone-total tabular">${d.depTotal > 0 ? `-${d.depTotal}` : ''}</div>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderDayInspector(projectId, blk, model) {
  if (!blk) {
    return `
      <div class="tf-inspector">
        <div class="tf-insp-empty">
          <strong>点击左侧任意航班/车次体块</strong>
          <span>即可为该批次全体人员统一指定大巴、专车、自行安排或交由邀请人</span>
        </div>
      </div>
    `;
  }
  const draft = getBlockDraft(blk);
  const dirLbl = blk.direction === 'arrival' ? '接机' : '送机';
  const selectedBuses = (draft.bus_ids || []).map((id) => model.fleetMap[id]).filter(Boolean);
  const selectedSeats = selectedBuses.reduce((s, v) => s + Number(v.seats || 0), 0);
  const needSeats = blk.ridersCount;
  const seatDiff = selectedSeats - needSeats;
  const staffGuests = blk.guests.filter((g) => Number(g.is_staff || 0) === 1);

  return `
    <div class="tf-inspector">
      <div class="tf-insp-head">
        <div class="tf-insp-title-row">
          <div class="tf-insp-title">
            <span class="tf-dir-badge ${blk.direction === 'arrival' ? 'is-arr' : 'is-dep'}">${dirLbl}</span>
            <span class="tabular">${esc(blk.code)}</span>
          </div>
          <span class="meta-caption tabular">${esc(fmtShortDay(blk.day))} ${esc(blk.time || '时刻待定')}</span>
        </div>
        <div class="tf-insp-sub">
          <span>${esc(blk.station)}</span>
          <span>·</span>
          <span class="tabular">共 ${blk.count} 人（随车 ${needSeats} 人${blk.overrideCount > 0 ? ` / 例外 ${blk.overrideCount} 人` : ''}）</span>
        </div>
      </div>

      <div class="tf-insp-body">
        <div class="tf-field">
          <label class="tf-label">安排方式</label>
          <div class="tf-mode-row">
            ${['bus', 'car', 'self', 'host'].map((m) => `
              <button
                type="button"
                class="tf-mode-pill ${draft.mode === m ? 'is-active' : ''}"
                data-action="tf-set-mode"
                data-id="${esc(projectId)}"
                data-block="${esc(blk.id)}"
                data-mode="${m}"
              >${MODE_META[m].label}</button>
            `).join('')}
          </div>
        </div>

        ${draft.mode === 'bus' ? `
          <div class="tf-field">
            <div class="tf-label-row">
              <label class="tf-label">选择车队大巴（可多选）</label>
              <button type="button" class="btn-ghost-xs" data-action="tf-toggle-fleet-modal">管理车队</button>
            </div>
            ${model.fleet.length ? `
              <div class="tf-fleet-chips">
                ${model.fleet.map((v) => {
                  const picked = (draft.bus_ids || []).includes(v.id);
                  return `
                    <button
                      type="button"
                      class="tf-fleet-chip ${picked ? 'is-picked' : ''}"
                      data-action="tf-toggle-bus"
                      data-id="${esc(projectId)}"
                      data-block="${esc(blk.id)}"
                      data-bus="${esc(v.id)}"
                      data-tip="${esc([v.plate, v.driver, v.phone].filter(Boolean).join(' · ') || v.name)}"
                    >
                      <span>${esc(v.name)}</span>
                      <span class="tf-fleet-seats tabular">${v.seats}座</span>
                    </button>
                  `;
                }).join('')}
              </div>
              <div class="tf-cap-bar tabular ${selectedBuses.length === 0 ? '' : (seatDiff < 0 ? 'is-over' : 'is-ok')}">
                ${selectedBuses.length === 0
                  ? `未选车队大巴（也可在下方直接手填车牌或 1号车）`
                  : `已选 ${selectedSeats} 座 · 需坐 ${needSeats} 人 · ${seatDiff >= 0 ? `余 ${seatDiff} 座` : `缺 ${Math.abs(seatDiff)} 座`}`}
              </div>
            ` : `
              <div class="tf-cap-bar">尚未维护车队，可直接手填车号，或点右上角「管理车队」预建大巴</div>
            `}
          </div>
        ` : ''}

        <div class="tf-field-grid">
          <div class="tf-field">
            <label class="tf-label">${draft.mode === 'bus' ? '补充车辆 / 车牌' : '车辆 / 联系人'}</label>
            <input type="text" class="tf-input" data-tf-field="custom_vehicle" data-block="${esc(blk.id)}" value="${esc(draft.custom_vehicle || '')}" placeholder="${draft.mode === 'bus' ? '如：1号大巴 / 黑N·12345' : '如：王经理商务车 / 自行打车'}" />
          </div>
          <div class="tf-field">
            <label class="tf-label">发车 / 集合时间</label>
            <input type="text" class="tf-input tabular" data-tf-field="depart_time" data-block="${esc(blk.id)}" value="${esc(draft.depart_time || '')}" placeholder="如：14:30" />
          </div>
        </div>

        <div class="tf-field-grid">
          <div class="tf-field">
            <label class="tf-label">跟车 / 接机负责人</label>
            <input type="text" class="tf-input" data-tf-field="leader" data-block="${esc(blk.id)}" value="${esc(draft.leader || '')}" placeholder="姓名或手机号" />
          </div>
          <div class="tf-field">
            <label class="tf-label">备注</label>
            <input type="text" class="tf-input" data-tf-field="note" data-block="${esc(blk.id)}" value="${esc(draft.note || '')}" placeholder="上车口、举牌要求等" />
          </div>
        </div>

        <div class="tf-insp-actions">
          <button type="button" class="btn-primary btn-xs" data-action="tf-save-plan" data-id="${esc(projectId)}" data-block="${esc(blk.id)}">保存此批次安排</button>
          ${blk.plan ? `<button type="button" class="btn-ghost-xs" data-action="tf-clear-plan" data-id="${esc(projectId)}" data-block="${esc(blk.id)}">清除安排</button>` : ''}
        </div>

        <div class="tf-guest-sec">
          <div class="tf-label-row">
            <span class="tf-label">本批次人员（${blk.guests.length} 人）</span>
            ${staffGuests.length > 0 ? `
              <button type="button" class="btn-ghost-xs" data-action="tf-staff-self-block" data-id="${esc(projectId)}" data-block="${esc(blk.id)}">员工一键自行安排（${staffGuests.length}）</button>
            ` : ''}
          </div>
          <div class="tf-guest-list">
            ${blk.guests.map((g) => {
              const ov = model.overrides[`${blk.id}::${g.guest_id}`];
              const ovMode = ov?.mode || 'follow';
              const isStaff = Number(g.is_staff || 0) === 1;
              return `
                <div class="tf-guest-row ${ovMode !== 'follow' ? 'is-override' : ''}">
                  <div class="tf-guest-info">
                    <span class="tf-guest-name">${esc(g.name)}</span>
                    ${isStaff ? '<span class="tf-role-tag">员工</span>' : ''}
                    <span class="tf-guest-dept">${esc(g.dept || '')}</span>
                  </div>
                  <select class="tf-guest-sel" data-tf-guest-ov="1" data-id="${esc(projectId)}" data-block="${esc(blk.id)}" data-gid="${esc(g.guest_id)}">
                    <option value="follow" ${ovMode === 'follow' ? 'selected' : ''}>随本批次</option>
                    <option value="self" ${ovMode === 'self' ? 'selected' : ''}>自行安排</option>
                    <option value="car" ${ovMode === 'car' ? 'selected' : ''}>单独派车</option>
                    <option value="host" ${ovMode === 'host' ? 'selected' : ''}>交由邀请人</option>
                  </select>
                </div>
              `;
            }).join('')}
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderDaySplitView(projectId, dayObj, model, palette) {
  const selectedBlockId = state.transferSelectedBlockByTask?.[projectId] || '';
  const allDayBlocks = [...dayObj.arrBlocks, ...dayObj.depBlocks];
  const activeBlk = allDayBlocks.find((b) => b.id === selectedBlockId) || allDayBlocks[0] || null;

  const slotCols = TIME_SLOTS.map((sl) => {
    const arr = dayObj.arrBlocks.filter((b) => b.slotKey === sl.key);
    const dep = dayObj.depBlocks.filter((b) => b.slotKey === sl.key);
    return {
      ...sl,
      arr,
      dep,
      arrTotal: arr.reduce((s, b) => s + b.count, 0),
      depTotal: dep.reduce((s, b) => s + b.count, 0),
    };
  }).filter((sl) => sl.key !== 'tbd' || sl.arr.length > 0 || sl.dep.length > 0);

  const maxHalf = Math.max(1, ...slotCols.map((c) => Math.max(c.arrTotal, c.depTotal)));
  const pxPerPerson = 152 / maxHalf;
  const midTick = Math.max(1, Math.round(maxHalf / 2));

  return `
    <div class="tf-day-split">
      <div class="tf-chart-shell">
        <div class="tf-chart-head">
          <div class="tf-chart-title">
            <button type="button" class="btn-ghost-xs" data-action="tf-set-view" data-id="${esc(projectId)}" data-view="overview">← 返回总视图</button>
            <span class="tabular">${esc(dayObj.day)} ${esc(dayObj.weekday)} · 分时段接送视图</span>
          </div>
          <span class="tf-chart-hint tabular">接机 +${dayObj.arrTotal} 人 · 送机 -${dayObj.depTotal} 人</span>
        </div>

        <div class="tf-div-chart">
          <div class="tf-y-axis tabular">
            <div class="tf-y-half">
              <span>+${maxHalf}</span>
              <span class="tf-y-tag is-arr">接机</span>
              <span>+${midTick}</span>
            </div>
            <div class="tf-y-mid">0</div>
            <div class="tf-y-half">
              <span>-${midTick}</span>
              <span class="tf-y-tag is-dep">送机</span>
              <span>-${maxHalf}</span>
            </div>
          </div>
          <div class="tf-plot-area">
            <div class="tf-cols-grid is-day-grid">
              ${slotCols.map((col) => `
                <div class="tf-col-item is-day-col">
                  <div class="tf-half-zone is-top">
                    <div class="tf-zone-total tabular">${col.arrTotal > 0 ? `+${col.arrTotal}` : ''}</div>
                    <div class="tf-stack-col is-day">
                      ${col.arr.map((b) => renderSegBlock(projectId, b, b.count * pxPerPerson, palette, { isSelected: activeBlk?.id === b.id })).join('')}
                    </div>
                  </div>
                  <div class="tf-axis-mid-btn is-static tabular">
                    <span>${esc(col.label)}</span>
                  </div>
                  <div class="tf-half-zone is-bottom">
                    <div class="tf-stack-col is-day">
                      ${col.dep.map((b) => renderSegBlock(projectId, b, b.count * pxPerPerson, palette, { isSelected: activeBlk?.id === b.id })).join('')}
                    </div>
                    <div class="tf-zone-total tabular">${col.depTotal > 0 ? `-${col.depTotal}` : ''}</div>
                  </div>
                </div>
              `).join('')}
            </div>
          </div>
        </div>
      </div>

      ${renderDayInspector(projectId, activeBlk, model)}
    </div>
  `;
}

function renderScatterTable(projectId, model) {
  const scatterStaff = model.scatterItems.filter((it) => Number(it.guest.is_staff || 0) === 1 && it.mode !== 'self');
  return `
    <div class="tf-scatter-shell">
      <div class="tf-scatter-head">
        <div>
          <strong>零散 / 特殊人员单独处理表</strong>
          <span class="meta-caption">自动汇总 6 人以下小批次及批次内例外人员（共 ${model.scatterItems.length} 人）</span>
        </div>
        <div class="tf-scatter-actions">
          ${scatterStaff.length > 0 ? `
            <button type="button" class="btn-secondary btn-xs" data-action="tf-staff-self-scatter" data-id="${esc(projectId)}">零散员工一键设为自行安排（${scatterStaff.length}）</button>
          ` : ''}
          <button type="button" class="btn-ghost-xs" data-action="tf-toggle-scatter" data-id="${esc(projectId)}">收起</button>
        </div>
      </div>
      ${model.scatterItems.length === 0 ? `
        <div class="meta-caption" style="padding:14px 16px;">当前暂无零散或特殊例外人员</div>
      ` : `
        <div class="lg-table-wrap">
          <table class="lg-table">
            <thead>
              <tr>
                <th>日期</th>
                <th>方向</th>
                <th>站点</th>
                <th>航班/车次</th>
                <th>姓名</th>
                <th>部门</th>
                <th>归类</th>
                <th>处理方式</th>
              </tr>
            </thead>
            <tbody>
              ${model.scatterItems.map((it) => `
                <tr>
                  <td class="tabular lg-nowrap">${esc(fmtShortDay(it.day))}</td>
                  <td class="lg-nowrap">${it.direction === 'arrival' ? '接机' : '送机'}</td>
                  <td class="lg-nowrap">${esc(it.station)}</td>
                  <td class="tabular lg-nowrap">${esc(it.code)}</td>
                  <td class="lg-nowrap"><strong>${esc(it.guest.name)}</strong>${Number(it.guest.is_staff || 0) === 1 ? ' <span class="tf-role-tag">员工</span>' : ''}</td>
                  <td class="lg-nowrap">${esc(it.guest.dept || '—')}</td>
                  <td class="lg-nowrap"><span class="meta-caption">${esc(it.reason)}</span></td>
                  <td class="lg-nowrap">
                    <select class="tf-guest-sel" data-tf-guest-ov="1" data-id="${esc(projectId)}" data-block="${esc(it.blockId)}" data-gid="${esc(it.guestId)}">
                      <option value="follow" ${!it.isOverride && !it.mode ? 'selected' : ''}>待安排</option>
                      <option value="self" ${it.mode === 'self' ? 'selected' : ''}>自行安排</option>
                      <option value="car" ${it.mode === 'car' ? 'selected' : ''}>单独派车</option>
                      <option value="host" ${it.mode === 'host' ? 'selected' : ''}>交由邀请人</option>
                    </select>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `}
    </div>
  `;
}

function renderFleetModal(projectId, fleet) {
  const fd = state.transferFleetDraft || { name: '', seats: '45', plate: '', driver: '', phone: '' };
  return `
    <div class="modal-backdrop" data-action="tf-toggle-fleet-modal">
      <div class="modal-card tf-fleet-modal" onclick="event.stopPropagation()">
        <div class="modal-head">
          <h3>车队信息管理</h3>
          <button type="button" class="icon-btn-sm" data-action="tf-toggle-fleet-modal">${icon('close')}</button>
        </div>
        <div class="modal-body">
          <div class="tf-fleet-add-grid">
            <input type="text" class="tf-input" data-tf-fleet-field="name" value="${esc(fd.name || '')}" placeholder="车号名称（如 1号大巴）" />
            <input type="number" class="tf-input tabular" data-tf-fleet-field="seats" value="${esc(fd.seats || '45')}" min="1" max="99" placeholder="座位数" />
            <input type="text" class="tf-input" data-tf-fleet-field="plate" value="${esc(fd.plate || '')}" placeholder="车牌号（可选）" />
            <input type="text" class="tf-input" data-tf-fleet-field="driver" value="${esc(fd.driver || '')}" placeholder="司机姓名（可选）" />
            <button type="button" class="btn-primary btn-xs" data-action="tf-add-vehicle" data-id="${esc(projectId)}">添加车辆</button>
          </div>
          <div class="tf-fleet-list">
            ${fleet.length === 0 ? `<div class="meta-caption" style="padding:12px 0;text-align:center;">暂无预建车辆，添加后即可在批次面板勾选并自动核验座位数</div>` : fleet.map((v) => `
              <div class="tf-fleet-item">
                <div class="tf-fleet-item-main">
                  <strong>${esc(v.name)}</strong>
                  <span class="tf-fleet-seats tabular">${v.seats}座</span>
                  ${v.plate ? `<span class="meta-caption">${esc(v.plate)}</span>` : ''}
                  ${v.driver ? `<span class="meta-caption">${esc(v.driver)}</span>` : ''}
                </div>
                <button type="button" class="btn-ghost-xs" data-action="tf-delete-vehicle" data-id="${esc(projectId)}" data-bus="${esc(v.id)}">删除</button>
              </div>
            `).join('')}
          </div>
        </div>
      </div>
    </div>
  `;
}

export function renderTransfersSubView(project, board) {
  const projectId = project.id;
  const model = buildTransferModel(board);
  const palette = getActiveTransferPalette();
  const viewMode = state.transferViewModeByTask?.[projectId] || 'overview';
  const savedDay = state.transferSelectedDayByTask?.[projectId] || '';
  const activeDayObj = model.days.find((d) => d.day === savedDay) || model.days[0] || null;
  const scatterOpen = Boolean(state.transferScatterOpenByTask?.[projectId]);

  if (model.days.length === 0) {
    return `
      <div class="tf-wrap">
        <div class="tf-subbar">
          <div class="tf-subbar-left">
            <span class="meta-caption">接送机调度台</span>
          </div>
          <div class="tf-subbar-right">
            <button type="button" class="btn-secondary btn-xs" data-action="tf-toggle-fleet-modal">车队管理 (${model.fleet.length})</button>
            <button type="button" class="btn-secondary btn-xs" data-action="set-project-subtab" data-id="${esc(projectId)}" data-subtab="trips">前往航班信息</button>
          </div>
        </div>
        <div class="lg-empty" style="padding:36px 20px;">
          <div class="meta-caption">暂无带日期的航班/车次数据。请先在「航班信息」导入或同步主表行程，系统将自动按日期、时段、站点与航班号分组生成接送机调度视图。</div>
        </div>
        ${state.transferFleetModalOpen ? renderFleetModal(projectId, model.fleet) : ''}
      </div>
    `;
  }

  return `
    <div class="tf-wrap">
      <div class="tf-subbar">
        <div class="tf-subbar-left">
          <div class="tf-seg-group">
            <button type="button" class="tf-seg-btn ${viewMode === 'overview' ? 'is-active' : ''}" data-action="tf-set-view" data-id="${esc(projectId)}" data-view="overview">总视图</button>
            <button type="button" class="tf-seg-btn ${viewMode === 'day' ? 'is-active' : ''}" data-action="tf-set-view" data-id="${esc(projectId)}" data-view="day">分视图</button>
          </div>
          <div class="tf-date-rail">
            ${model.days.map((d) => `
              <button
                type="button"
                class="tf-date-pill ${viewMode === 'day' && activeDayObj?.day === d.day ? 'is-active' : ''}"
                data-action="tf-select-day"
                data-id="${esc(projectId)}"
                data-day="${esc(d.day)}"
              >
                <span class="tabular">${esc(d.short)}</span>
                <span class="tf-date-sub tabular">+${d.arrTotal}/-${d.depTotal}</span>
              </button>
            `).join('')}
          </div>
        </div>
        <div class="tf-subbar-right">
          <button type="button" class="btn-secondary btn-xs" data-action="tf-toggle-fleet-modal">车队 (${model.fleet.length})</button>
          <button type="button" class="btn-secondary btn-xs ${scatterOpen ? 'is-active' : ''}" data-action="tf-toggle-scatter" data-id="${esc(projectId)}">零散表 (${model.stats.scatterTotal})</button>
          <button type="button" class="btn-secondary btn-xs" data-action="export-logistics-excel" data-id="${esc(projectId)}" data-kind="transfers">${icon('external')} <span>导出派车单</span></button>
        </div>
      </div>

      <div class="tf-pal-strip">
        <span class="meta-caption">配色方案</span>
        <div class="tf-pal-bar">
          ${TRANSFER_PALETTES.map((p) => `
            <button
              type="button"
              class="tf-pal-pill ${palette.id === p.id ? 'is-active' : ''}"
              data-action="tf-set-palette"
              data-palette="${p.id}"
            >
              <span class="tf-pal-dots">${p.stops.map((s) => `<i style="background:${s.solid}"></i>`).join('')}</span>
              <span>${p.name}</span>
            </button>
          `).join('')}
        </div>
      </div>

      <div class="tf-kpi-row tabular">
        <div class="tf-kpi-card">
          <span class="tf-kpi-label">接机总人次</span>
          <strong class="tf-kpi-val">+${model.stats.totalArr}</strong>
        </div>
        <div class="tf-kpi-card">
          <span class="tf-kpi-label">送机总人次</span>
          <strong class="tf-kpi-val">-${model.stats.totalDep}</strong>
        </div>
        <div class="tf-kpi-card">
          <span class="tf-kpi-label">批次排车进度</span>
          <strong class="tf-kpi-val">${model.stats.assignedBlocks} / ${model.stats.totalBlocks}${model.stats.overcapBlocks > 0 ? ` <span class="tf-kpi-warn">超载 ${model.stats.overcapBlocks}</span>` : ''}</strong>
        </div>
        <div class="tf-kpi-card">
          <span class="tf-kpi-label">零散 / 例外待处理</span>
          <strong class="tf-kpi-val">${model.stats.pendingScatter} / ${model.stats.scatterTotal}</strong>
        </div>
      </div>

      ${viewMode === 'day' && activeDayObj
        ? renderDaySplitView(projectId, activeDayObj, model, palette)
        : renderOverviewChart(projectId, model, palette)}

      ${scatterOpen ? renderScatterTable(projectId, model) : ''}
      ${state.transferFleetModalOpen ? renderFleetModal(projectId, model.fleet) : ''}
    </div>
  `;
}

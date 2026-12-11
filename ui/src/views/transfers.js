import { icon } from '../icons.js';
import { canEditSubTab, esc, state } from '../state.js';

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

/**
 * Collapse connecting/multi-leg trips to the actual pickup/dropoff leg:
 * - arrival: primary leg (or last code), landing time (last HH:MM), destination airport
 * - departure: primary leg (or first code), takeoff time (first HH:MM), origin airport
 */
function addDaysIso(ymd, delta) {
  if (!ymd || !delta) return ymd;
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(ymd).trim());
  if (!m) return ymd;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + Number(delta)));
  return d.toISOString().slice(0, 10);
}

function extractLegDayOffset(timeSeg) {
  const s = String(timeSeg || '').trim();
  if (!s) return 0;
  const explicit = /\(\+(\d+)\)|(?<![0-9:])\+(\d+)\b/.exec(s);
  if (explicit) {
    const v = parseInt(explicit[1] || explicit[2] || '0', 10);
    if (v >= 0 && v <= 7) return v;
  }
  const matches = Array.from(s.matchAll(/(\d{1,2})[:：](\d{2})/g));
  if (matches.length >= 2) {
    const dM = parseInt(matches[0][1], 10) * 60 + parseInt(matches[0][2], 10);
    const aM = parseInt(matches[matches.length - 1][1], 10) * 60 + parseInt(matches[matches.length - 1][2], 10);
    if (aM < dM) return 1;
  }
  return 0;
}

const SELF_TRAVEL_RE = /^(自驾|自行前往|自行到达|自行返程|自行返回|自行安排|自行打车|包车|拼车|顺风车|大巴|长途车|客车|汽车|班车|当地|本地|同城|市内|不用接|无需接|不用送|无需送|免接送)$/;
function isSelfTravelCode(rawNo) {
  return SELF_TRAVEL_RE.test(String(rawNo || '').trim());
}

function resolvePrimaryTransferLeg(tr) {
  const direction = tr?.direction === 'departure' ? 'departure' : 'arrival';
  let day = String(tr?.trip_date || '').trim();
  const rawNo = String(tr?.transport_no || '').trim().toUpperCase();
  const legs = Array.isArray(tr?.legs) ? tr.legs : [];

  let code = rawNo;
  let isConnecting = false;
  if (legs.length > 0) {
    const prim = legs.find((lg) => lg?.is_primary) || (direction === 'departure' ? legs[0] : legs[legs.length - 1]);
    if (prim?.code) code = String(prim.code).trim().toUpperCase();
    if (prim?.date) day = String(prim.date).trim();
    if (legs.length > 1) isConnecting = true;
  } else if (/[/、,，]/.test(rawNo)) {
    const segs = rawNo.split(/[/、,，]+/).map((s) => s.trim()).filter(Boolean);
    if (segs.length > 1) {
      code = direction === 'departure' ? segs[0] : segs[segs.length - 1];
      isConnecting = true;
    }
  }

  const rawTime = String(tr?.trip_time || '').trim();
  let effTime = '';
  if (rawTime) {
    const tSegs = rawTime.split(/[/；;]+/).map((s) => s.trim()).filter(Boolean);
    const pickSeg = tSegs.length ? (direction === 'departure' ? tSegs[0] : tSegs[tSegs.length - 1]) : rawTime;
    const matches = Array.from(pickSeg.matchAll(/(\d{1,2})[:：](\d{2})/g));
    if (matches.length > 0) {
      const m = direction === 'departure' ? matches[0] : matches[matches.length - 1];
      effTime = `${String(parseInt(m[1], 10)).padStart(2, '0')}:${m[2]}`;
    } else {
      effTime = pickSeg;
    }
    if (direction === 'arrival' && day) {
      const off = extractLegDayOffset(pickSeg);
      if (off > 0) day = addDaysIso(day, off);
    }
  }

  const route = String(tr?.route || '').trim();
  const term = String(tr?.terminal || '').trim();
  let station = '';
  if (route) {
    const rSegs = route.split(/[/；;]+/).map((s) => s.trim()).filter(Boolean);
    const pickR = rSegs.length ? (direction === 'departure' ? rSegs[0] : rSegs[rSegs.length - 1]) : route;
    const parts = pickR.split(/[-—–→>至到]+/).map((s) => s.trim()).filter(Boolean);
    if (parts.length >= 2) {
      station = (direction === 'departure' ? parts[0] : parts[parts.length - 1]).slice(0, 18);
    } else if (parts.length === 1) {
      station = parts[0].slice(0, 18);
    }
  }
  if (!station && term) station = term.slice(0, 18);
  const isSelfTravel = isSelfTravelCode(rawNo);
  if (!station) {
    if (isSelfTravel) station = '自行安排';
    else if (/^(?:[GDCZK]\d+|[TVNYSL]\d{2,})/.test(code)) station = '高铁/火车站';
    else if (code) station = '机场';
    else station = '待定站点';
  }

  return {
    day,
    direction,
    code: code || '未填车次',
    effTime,
    station,
    isSelfTravel,
    isConnecting,
    connectingRaw: isConnecting ? (legs.length > 1 ? legs.map((l) => l.code).filter(Boolean).join(' → ') : rawNo) : '',
  };
}

function parseHhmmToMin(timeStr) {
  const m = String(timeStr || '').match(/(\d{1,2})[:：](\d{2})/);
  if (!m) return null;
  const h = parseInt(m[1], 10);
  const mm = parseInt(m[2], 10);
  if (Number.isNaN(h) || Number.isNaN(mm)) return null;
  return h * 60 + mm;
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

function suggestDepartTime(direction, effTime) {
  const mins = parseHhmmToMin(effTime);
  if (mins === null) return direction === 'arrival' ? '如：落地后+30分' : '如：起飞前2小时';
  const target = direction === 'arrival' ? Math.min(23 * 60 + 55, mins + 30) : Math.max(0, mins - 120);
  const hh = String(Math.floor(target / 60)).padStart(2, '0');
  const mm = String(target % 60).padStart(2, '0');
  return `建议 ${hh}:${mm}`;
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

function fmtInviterText(g) {
  const inv = String(g?.inviter || '').trim();
  const ph = String(g?.inviter_phone || '').trim();
  if (!inv && !ph) return '';
  return ph ? `${inv || '邀请人'} (${ph})` : inv;
}

export function getBlockDraft(blk) {
  const cached = state.transferDraftByBlock?.[blk.id];
  if (cached) return cached;
  const pl = blk.plan || {};
  const defMode = blk.isSelfTravel ? 'self' : 'bus';
  return {
    mode: pl.mode || defMode,
    bus_ids: Array.isArray(pl.bus_ids) ? pl.bus_ids.slice() : [],
    custom_vehicle: pl.custom_vehicle || '',
    depart_time: pl.depart_time || '',
    leader: pl.leader || '',
    note: pl.note || '',
  };
}

function isBlockDraftDirty(blk, draft) {
  if (!state.transferDraftByBlock?.[blk.id]) return false;
  const pl = blk.plan || {};
  const savedMode = pl.mode || 'bus';
  const savedBuses = Array.isArray(pl.bus_ids) ? pl.bus_ids.slice().sort().join(',') : '';
  const draftBuses = Array.isArray(draft.bus_ids) ? draft.bus_ids.slice().sort().join(',') : '';
  return (
    (draft.mode || 'bus') !== savedMode ||
    draftBuses !== savedBuses ||
    String(draft.custom_vehicle || '').trim() !== String(pl.custom_vehicle || '').trim() ||
    String(draft.depart_time || '').trim() !== String(pl.depart_time || '').trim() ||
    String(draft.leader || '').trim() !== String(pl.leader || '').trim() ||
    String(draft.note || '').trim() !== String(pl.note || '').trim()
  );
}

/**
 * Evaluate live bus wave pooling vs hard scheduling conflicts for a single block + draft.
 * - Same day, same bus, within 90min (or same slot):
 *   - Same direction & same station => Co-riding (拼车), sum pooled riders across those blocks.
 *   - Different direction or different station => Hard scheduling conflict (撞车冲突).
 */
function evaluateBusWaveForBlock(blk, draft, allBlocks, fleetMap) {
  const busIds = draft.mode === 'bus' && Array.isArray(draft.bus_ids)
    ? draft.bus_ids.filter((id) => fleetMap[id])
    : [];
  const selectedSeats = busIds.reduce((s, id) => s + Number(fleetMap[id]?.seats || 0), 0);
  const needSeats = blk.ridersCount;
  if (!busIds.length) {
    return {
      busIds,
      selectedSeats: 0,
      needSeats,
      pooledRiders: needSeats,
      seatDiff: -needSeats,
      isOvercap: false,
      coRidePartners: [],
      conflicts: [],
    };
  }

  const aMin = parseHhmmToMin(draft.depart_time || blk.time);
  const coRideBlockMap = new Map();
  const conflictSet = new Set();

  for (const other of allBlocks) {
    if (other.id === blk.id || other.day !== blk.day) continue;
    const oPlan = state.transferDraftByBlock?.[other.id] || other.plan;
    if (!oPlan || (oPlan.mode && oPlan.mode !== 'bus')) continue;
    const oBusIds = Array.isArray(oPlan.bus_ids) ? oPlan.bus_ids.filter((id) => fleetMap[id]) : [];
    const shared = busIds.filter((id) => oBusIds.includes(id));
    if (!shared.length) continue;

    const bMin = parseHhmmToMin(oPlan.depart_time || other.time);
    const close = (aMin !== null && bMin !== null) ? Math.abs(aMin - bMin) <= 90 : (blk.slotKey === other.slotKey);
    if (!close) continue;

    const sharedNames = shared.map((id) => fleetMap[id]?.name || id).join('、');
    if (other.direction === blk.direction && other.station === blk.station) {
      coRideBlockMap.set(other.id, { block: other, sharedNames });
    } else {
      const oDir = other.direction === 'arrival' ? '接机' : '送机';
      conflictSet.add(`${sharedNames} 与同日 ${other.time || other.slotKey} ${oDir} ${other.code}（${other.station}）时段撞车`);
    }
  }

  const coRidePartners = Array.from(coRideBlockMap.values());
  const pooledExtra = coRidePartners.reduce((s, p) => s + p.block.ridersCount, 0);
  const pooledRiders = needSeats + pooledExtra;
  const seatDiff = selectedSeats - pooledRiders;
  const isOvercap = pooledRiders > selectedSeats;

  return {
    busIds,
    selectedSeats,
    needSeats,
    pooledRiders,
    seatDiff,
    isOvercap,
    coRidePartners,
    conflicts: Array.from(conflictSet),
  };
}

function summarizeBlockHotels(blk, model, overrides) {
  const counts = new Map();
  for (const g of blk.guests) {
    if (overrides[`${blk.id}::${g.guest_id}`]?.mode) continue;
    const h = model.getGuestHotel(g.guest_id, blk.direction) || '未分店';
    counts.set(h, (counts.get(h) || 0) + 1);
  }
  return Array.from(counts.entries()).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

export function buildDispatchWechatText(blk, draft, model) {
  const dirLbl = blk.direction === 'arrival' ? '接机' : '送机';
  const mode = draft.mode || 'bus';
  const busLabels = (mode === 'bus' ? (draft.bus_ids || []) : [])
    .map((id) => model.fleetMap[id])
    .filter(Boolean)
    .map((v) => {
      const base = `${v.name}${v.plate ? `(${v.plate})` : ''}`;
      const drv = [v.driver, v.phone].filter(Boolean).join(' ');
      return drv ? `${base} · 司机 ${drv}` : base;
    });
  if (draft.custom_vehicle) busLabels.push(draft.custom_vehicle);

  const riders = blk.guests.filter((g) => !(model.overrides[`${blk.id}::${g.guest_id}`]?.mode));
  const hotelSummary = summarizeBlockHotels(blk, model, model.overrides);
  const hotelLine = hotelSummary.length
    ? `${blk.direction === 'arrival' ? '入住酒店' : '发车酒店'}：${hotelSummary.map(([h, c]) => `${h}(${c}人)`).join('、')}`
    : '';
  const inviterList = mode === 'host'
    ? Array.from(new Set(riders.map((g) => fmtInviterText(g)).filter(Boolean)))
    : [];

  const riderStrings = riders.map((g) => {
    const mob = String(g.mobile || '').trim();
    const h = model.getGuestHotel(g.guest_id, blk.direction);
    const extra = [mob, h].filter(Boolean).join('·');
    return extra ? `${g.name}(${extra})` : g.name;
  });

  const lines = [
    `【${fmtShortDay(blk.day)} ${dirLbl}派车通知】`,
    `航班/车次：${blk.code}（${blk.station}${blk.time ? ` · ${blk.time}` : ''}）`,
    `安排方式：${MODE_META[mode]?.label || '大巴批次'}${busLabels.length ? ` · ${busLabels.join('；')}` : ''}`,
    draft.depart_time ? `集合/发车：${draft.depart_time}` : '',
    draft.leader ? `跟车/负责人：${draft.leader}` : '',
    inviterList.length ? `对接邀请人：${inviterList.join('、')}` : '',
    hotelLine,
    draft.note ? `备注：${draft.note}` : '',
    `随车名单（${riders.length}人）：${riderStrings.join('、') || '无'}`,
  ].filter(Boolean);
  return lines.join('\n');
}

export function buildTransferModel(board) {
  const guests = Array.isArray(board?.guests) ? board.guests : [];
  const trips = Array.isArray(board?.trips) ? board.trips : [];
  const fleet = Array.isArray(board?.transfer_fleet) ? board.transfer_fleet : [];
  const plans = (board?.transfer_plans && typeof board.transfer_plans === 'object') ? board.transfer_plans : {};
  const overrides = (board?.transfer_guest_overrides && typeof board.transfer_guest_overrides === 'object') ? board.transfer_guest_overrides : {};
  const rooms = Array.isArray(board?.rooms) ? board.rooms : [];
  const roomStays = Array.isArray(board?.room_stays) ? board.room_stays : [];

  const activeGuests = guests.filter((g) => (g.attendance_status || 'confirmed') !== 'cancelled');
  const guestMap = {};
  for (const g of activeGuests) guestMap[g.guest_id] = g;
  const fleetMap = {};
  for (const v of fleet) fleetMap[v.id] = v;

  // Build per-guest hotel map from room_stays + room slots
  const roomHotelById = {};
  const slotHotelByGuest = {};
  for (const rm of rooms) {
    const h = String(rm?.hotel_name || '').trim();
    if (!h) continue;
    roomHotelById[rm.room_id] = h;
    for (const sl of (rm.slots || [])) {
      if (sl?.type === 'guest' && sl.guest_id && !slotHotelByGuest[sl.guest_id]) {
        slotHotelByGuest[sl.guest_id] = h;
      }
    }
  }
  const staysByGuest = {};
  for (const st of roomStays) {
    const h = roomHotelById[st?.room_id];
    if (!h || !st?.guest_id) continue;
    (staysByGuest[st.guest_id] ||= []).push({
      checkIn: String(st.check_in || ''),
      checkOut: String(st.check_out || ''),
      hotel: h,
    });
  }
  const getGuestHotel = (gid, direction = 'arrival') => {
    const list = staysByGuest[gid];
    if (list && list.length) {
      const sorted = list.slice().sort((a, b) => (
        direction === 'arrival'
          ? a.checkIn.localeCompare(b.checkIn)
          : a.checkOut.localeCompare(b.checkOut)
      ));
      return direction === 'arrival' ? sorted[0].hotel : sorted[sorted.length - 1].hotel;
    }
    if (slotHotelByGuest[gid]) return slotHotelByGuest[gid];
    const g = guestMap[gid];
    return String(g?.hotel_name || g?.hotel || '').trim();
  };

  const blockMap = new Map();
  const stationCount = new Map();
  const arrCoveredGids = new Set();
  const depCoveredGids = new Set();

  for (const tr of trips) {
    const g = guestMap[tr.guest_id];
    if (!g) continue;
    const leg = resolvePrimaryTransferLeg(tr);
    if (!leg.day) continue;
    if (leg.direction === 'arrival') arrCoveredGids.add(g.guest_id);
    else depCoveredGids.add(g.guest_id);

    const bid = `${leg.day}|${leg.direction}|${leg.station}|${leg.code}`;
    let blk = blockMap.get(bid);
    if (!blk) {
      blk = {
        id: bid,
        day: leg.day,
        direction: leg.direction,
        station: leg.station,
        code: leg.code,
        time: leg.effTime,
        slotKey: getTimeSlotKey(leg.effTime),
        isSelfTravel: Boolean(leg.isSelfTravel),
        guests: [],
        guestIds: new Set(),
        guestConnecting: {},
      };
      blockMap.set(bid, blk);
    }
    if (!blk.time && leg.effTime) {
      blk.time = leg.effTime;
      blk.slotKey = getTimeSlotKey(blk.time);
    }
    if (!blk.guestIds.has(g.guest_id)) {
      blk.guestIds.add(g.guest_id);
      blk.guests.push(g);
      if (leg.isConnecting && leg.connectingRaw) {
        blk.guestConnecting[g.guest_id] = leg.connectingRaw;
      }
      stationCount.set(leg.station, (stationCount.get(leg.station) || 0) + 1);
    }
  }

  const missingGuests = [];
  for (const g of activeGuests) {
    const missArr = !arrCoveredGids.has(g.guest_id);
    const missDep = !depCoveredGids.has(g.guest_id);
    if (missArr || missDep) {
      missingGuests.push({ guest: g, missArr, missDep });
    }
  }
  const missingArrCount = missingGuests.filter((m) => m.missArr).length;
  const missingDepCount = missingGuests.filter((m) => m.missDep).length;

  const rankedStations = Array.from(stationCount.entries())
    .sort((a, b) => b[1] - a[1])
    .map(([name]) => name);

  const stationTierMap = {};
  rankedStations.forEach((st, idx) => {
    stationTierMap[st] = Math.min(3, idx);
  });

  const blocks = Array.from(blockMap.values()).map((blk) => {
    const plan = plans[blk.id] || null;
    const mode = plan?.mode || (blk.isSelfTravel ? 'self' : '');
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
      (blk.isSelfTravel && !plan) ||
      (plan && (
        mode === 'self' ||
        mode === 'host' ||
        mode === 'car' ||
        (mode === 'bus' && (busIds.length > 0 || String(plan.custom_vehicle || '').trim()))
      ))
    );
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
      isOvercap: false,
      pooledRiders: ridersCount,
      hasConflict: false,
      tier,
      vehicleLabel,
    };
  });

  // Evaluate saved-plan pooled overcapacity & true scheduling conflicts
  const busConflictsByBlock = {};
  const busUsageCount = {};
  for (const blk of blocks) {
    for (const vid of blk.busIds) {
      busUsageCount[vid] = (busUsageCount[vid] || 0) + 1;
    }
  }
  for (const blk of blocks) {
    if (blk.mode !== 'bus' || !blk.busIds.length) continue;
    const aMin = parseHhmmToMin(blk.plan?.depart_time || blk.time);
    let pooledExtra = 0;
    const conflicts = [];
    for (const other of blocks) {
      if (other.id === blk.id || other.day !== blk.day || other.mode !== 'bus' || !other.busIds.length) continue;
      const shared = blk.busIds.filter((id) => other.busIds.includes(id));
      if (!shared.length) continue;
      const bMin = parseHhmmToMin(other.plan?.depart_time || other.time);
      const close = (aMin !== null && bMin !== null) ? Math.abs(aMin - bMin) <= 90 : (blk.slotKey === other.slotKey);
      if (!close) continue;
      if (other.direction === blk.direction && other.station === blk.station) {
        pooledExtra += other.ridersCount;
      } else {
        const names = shared.map((id) => fleetMap[id]?.name || id).join('、');
        conflicts.push(`${names} 与同日 ${other.code}（${other.station}）冲突`);
      }
    }
    blk.pooledRiders = blk.ridersCount + pooledExtra;
    blk.isOvercap = blk.pooledRiders > blk.totalSeats;
    blk.hasConflict = conflicts.length > 0;
    if (conflicts.length) busConflictsByBlock[blk.id] = conflicts;
  }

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

  // Scatter items: explicit overrides + non-bus small blocks (<6 and mode !== 'bus') + non-bus blocks (car/self/host)
  const scatterItems = [];
  for (const blk of blocks) {
    for (const g of blk.guests) {
      const ovKey = `${blk.id}::${g.guest_id}`;
      const ov = overrides[ovKey];
      if (ov && ov.mode) {
        scatterItems.push({
          key: ovKey,
          blockId: blk.id,
          blockCount: blk.count,
          guestId: g.guest_id,
          day: blk.day,
          direction: blk.direction,
          station: blk.station,
          code: blk.code,
          guest: g,
          hotel: getGuestHotel(g.guest_id, blk.direction),
          reason: '批次内例外',
          mode: ov.mode,
          note: ov.note || '',
          isOverride: true,
        });
      } else if (['car', 'self', 'host'].includes(blk.mode) || (blk.count < 6 && blk.mode !== 'bus')) {
        scatterItems.push({
          key: ovKey,
          blockId: blk.id,
          blockCount: blk.count,
          guestId: g.guest_id,
          day: blk.day,
          direction: blk.direction,
          station: blk.station,
          code: blk.code,
          guest: g,
          hotel: getGuestHotel(g.guest_id, blk.direction),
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
    busConflictsByBlock,
    busUsageCount,
    rankedStations: rankedStations.slice(0, 4),
    stationTierMap,
    fleet,
    fleetMap,
    plans,
    overrides,
    scatterItems,
    missingGuests,
    getGuestHotel,
    stats: {
      totalArr,
      totalDep,
      totalBlocks: blocks.length,
      assignedBlocks,
      overcapBlocks: blocks.filter((b) => b.isOvercap || b.hasConflict).length,
      scatterTotal: scatterItems.length,
      pendingScatter,
      missingArrCount,
      missingDepCount,
    },
  };
}

function segStyleVars(tier, palette, isPending, isAlert) {
  if (isAlert) {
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
  const isAlert = blk.isOvercap || blk.hasConflict;
  const statusLbl = blk.hasConflict
    ? '时段撞车冲突'
    : blk.isOvercap
      ? `超载（含拼车 ${blk.pooledRiders} 人 / ${blk.totalSeats} 座）`
      : blk.isAssigned
        ? `已安排：${blk.vehicleLabel || MODE_META[blk.mode]?.label || '已排车'}`
        : '待派车';
  const tip = `${fmtShortDay(blk.day)} ${dirLbl} · ${blk.station} · ${blk.code}${blk.time ? ` (${blk.time})` : ''} · ${blk.count}人 · ${statusLbl}`;
  const st = segStyleVars(blk.tier, palette, !blk.isAssigned, isAlert);
  const action = isOverview ? 'tf-drill-block' : 'tf-select-block';
  return `
    <button
      type="button"
      class="tf-seg ${blk.isAssigned ? 'is-assigned' : 'is-pending'} ${isAlert ? 'is-overcap' : ''} ${isSelected ? 'is-selected' : ''}"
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

function renderTransferZoomCtrl(zoom) {
  const pct = Math.round(zoom * 100);
  return `
    <div class="tf-zoom-ctrl" data-tip="支持在图表区滚动鼠标滚轮缩放">
      <button type="button" class="tf-zoom-btn" data-action="tf-zoom" data-delta="-0.15" ${zoom <= 0.61 ? 'disabled' : ''} title="缩小">−</button>
      <button type="button" class="tf-zoom-pct tabular" data-action="tf-zoom-reset" title="重置缩放">${pct}%</button>
      <button type="button" class="tf-zoom-btn" data-action="tf-zoom" data-delta="0.15" ${zoom >= 2.19 ? 'disabled' : ''} title="放大">+</button>
    </div>
  `;
}

function renderOverviewChart(projectId, model, palette) {
  const zoom = Math.max(0.6, Math.min(2.2, Number(state.transferChartZoom || 1)));
  const maxHalf = Math.max(1, ...model.days.map((d) => Math.max(d.arrTotal, d.depTotal)));
  const pxPerPerson = (156 * zoom) / maxHalf;
  const midTick = Math.max(1, Math.round(maxHalf / 2));

  return `
    <div class="tf-chart-shell">
      <div class="tf-chart-head">
        <div class="tf-chart-title">
          <span>接送机总视图</span>
          <span class="tf-chart-hint">横轴上方接机、下方送机 · 点击日期柱或体块进入分视图派车</span>
        </div>
        <div class="tf-chart-head-right">
          <div class="tf-legend">
            ${model.rankedStations.map((st, idx) => {
              const stop = palette.stops[Math.min(3, idx)];
              return `<span class="tf-legend-item"><i class="tf-swatch" style="background:${stop.solid}"></i>${esc(st)}</span>`;
            }).join('')}
            <span class="tf-legend-item"><i class="tf-swatch" style="background:${palette.stops[1].solid}"></i>已安排</span>
            <span class="tf-legend-item"><i class="tf-swatch" style="background:repeating-linear-gradient(-45deg,${palette.stops[1].solid},${palette.stops[1].solid} 2px,${palette.stops[1].dim} 2px,${palette.stops[1].dim} 4px)"></i>待排车</span>
          </div>
          ${renderTransferZoomCtrl(zoom)}
        </div>
      </div>

      <div class="tf-div-chart" data-tf-zoom-canvas="1" style="--tf-zoom:${zoom.toFixed(2)}">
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
  const canEdit = canEditSubTab('transfers');
  const draft = getBlockDraft(blk);
  const dirty = isBlockDraftDirty(blk, draft);
  const dirLbl = blk.direction === 'arrival' ? '接机' : '送机';
  const wave = evaluateBusWaveForBlock(blk, draft, model.blocks, model.fleetMap);
  const staffGuests = blk.guests.filter((g) => Number(g.is_staff || 0) === 1);
  const pendingStaff = staffGuests.filter((g) => model.overrides[`${blk.id}::${g.guest_id}`]?.mode !== 'self');
  const blockInviters = Array.from(new Set(blk.guests.map((g) => fmtInviterText(g)).filter(Boolean)));
  const hotelSummary = summarizeBlockHotels(blk, model, model.overrides);
  const mode = draft.mode || 'bus';

  return `
    <div class="tf-inspector">
      <div class="tf-insp-head">
        <div class="tf-insp-title-row">
          <div class="tf-insp-title">
            <span class="tf-dir-badge ${blk.direction === 'arrival' ? 'is-arr' : 'is-dep'}">${dirLbl}</span>
            <span class="tabular">${esc(blk.code)}</span>
            ${dirty ? '<span class="tf-dirty-badge">未保存</span>' : ''}
          </div>
          <span class="meta-caption tabular">${esc(fmtShortDay(blk.day))} ${esc(blk.time || '时刻待定')}</span>
        </div>
        <div class="tf-insp-sub">
          <span>${esc(blk.station)}</span>
          <span>·</span>
          <span class="tabular">共 ${blk.count} 人（随车 ${wave.needSeats} 人${blk.overrideCount > 0 ? ` / 例外 ${blk.overrideCount} 人` : ''}）</span>
        </div>
        ${hotelSummary.length > 0 ? `
          <div class="tf-hotel-strip">
            <span class="tf-hotel-strip-lbl">${blk.direction === 'arrival' ? '入住' : '发车'}</span>
            ${hotelSummary.map(([h, c]) => `<span class="tf-hotel-chip ${h === '未分店' ? 'is-miss' : ''} tabular">${esc(h)} ${c}</span>`).join('')}
          </div>
        ` : ''}
      </div>

      <div class="tf-insp-body">
        <div class="tf-field">
          <label class="tf-label">安排方式</label>
          <div class="tf-mode-row">
            ${['bus', 'car', 'self', 'host'].map((m) => `
              <button
                type="button"
                class="tf-mode-pill ${mode === m ? 'is-active' : ''}"
                ${!canEdit ? 'disabled' : ''}
                data-action="tf-set-mode"
                data-id="${esc(projectId)}"
                data-block="${esc(blk.id)}"
                data-mode="${m}"
              >${MODE_META[m].label}</button>
            `).join('')}
          </div>
        </div>

        ${mode === 'host' ? `
          <div class="tf-host-box">
            <span class="tf-label">本批次关联邀请人</span>
            ${blockInviters.length > 0
              ? `<div class="tf-host-list">${blockInviters.map((txt) => `<span class="tf-host-chip tabular">${esc(txt)}</span>`).join('')}</div>`
              : `<div class="meta-caption">当前主表未同步到本批次人员的邀请人字段（如主表含「邀请人/对接人」列，请先重新同步主表）</div>`}
          </div>
        ` : ''}

        ${mode === 'bus' ? `
          <div class="tf-field">
            <div class="tf-label-row">
              <label class="tf-label">选择车队大巴（可多选）</label>
              <button type="button" class="btn-ghost-xs" data-action="tf-toggle-fleet-modal">${canEdit ? '管理车队' : '查看车队'}</button>
            </div>
            ${model.fleet.length ? `
              <div class="tf-fleet-chips">
                ${model.fleet.map((v) => {
                  const picked = (draft.bus_ids || []).includes(v.id);
                  return `
                    <button
                      type="button"
                      class="tf-fleet-chip ${picked ? 'is-picked' : ''}"
                      ${!canEdit ? 'disabled' : ''}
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
              <div class="tf-cap-bar tabular ${wave.busIds.length === 0 ? '' : (wave.isOvercap ? 'is-over' : 'is-ok')}">
                ${wave.busIds.length === 0
                  ? `未选车队大巴（也可在下方直接手填车牌或 1号车）`
                  : wave.coRidePartners.length > 0
                    ? `已选 ${wave.selectedSeats} 座 · 合乘 ${wave.pooledRiders} 人（本批 ${wave.needSeats} + 拼车 ${wave.pooledRiders - wave.needSeats}）· ${wave.seatDiff >= 0 ? `余 ${wave.seatDiff} 座` : `超载 ${Math.abs(wave.seatDiff)} 座`}`
                    : `已选 ${wave.selectedSeats} 座 · 需坐 ${wave.needSeats} 人 · ${wave.seatDiff >= 0 ? `余 ${wave.seatDiff} 座` : `缺 ${Math.abs(wave.seatDiff)} 座`}`}
              </div>
              ${wave.coRidePartners.length > 0 ? `
                <div class="tf-cap-bar is-info">
                  同站拼车：与 ${wave.coRidePartners.map((p) => `${esc(p.block.code)}(${p.block.ridersCount}人)`).join('、')} 合乘
                </div>
              ` : ''}
            ` : `
              <div class="tf-cap-bar">尚未维护车队，可直接手填车号，或点右上角「管理车队」预建大巴</div>
            `}
            ${wave.conflicts.length > 0 ? `<div class="tf-cap-bar is-over">调度冲突：${esc(wave.conflicts.join('；'))}</div>` : ''}
          </div>
        ` : ''}

        ${mode === 'self' ? `
          <div class="tf-field">
            <label class="tf-label">自行安排备注（选填）</label>
            <input type="text" class="tf-input" ${!canEdit ? 'disabled' : ''} data-tf-field="note" data-block="${esc(blk.id)}" value="${esc(draft.note || '')}" placeholder="如：客人自行打车前往酒店 / 已报备" />
          </div>
        ` : mode === 'host' ? `
          <div class="tf-field-grid">
            <div class="tf-field">
              <label class="tf-label">对接 / 集合时间</label>
              <input type="text" class="tf-input tabular" ${!canEdit ? 'disabled' : ''} data-tf-field="depart_time" data-block="${esc(blk.id)}" value="${esc(draft.depart_time || '')}" placeholder="${esc(suggestDepartTime(blk.direction, blk.time))}" />
            </div>
            <div class="tf-field">
              <label class="tf-label">对接备注</label>
              <input type="text" class="tf-input" ${!canEdit ? 'disabled' : ''} data-tf-field="note" data-block="${esc(blk.id)}" value="${esc(draft.note || '')}" placeholder="如：已通知邀请人对接" />
            </div>
          </div>
        ` : `
          <div class="tf-field-grid">
            <div class="tf-field">
              <label class="tf-label">${mode === 'bus' ? '补充车辆 / 车牌' : '专车 / 司机联系'}</label>
              <input type="text" class="tf-input" ${!canEdit ? 'disabled' : ''} data-tf-field="custom_vehicle" data-block="${esc(blk.id)}" value="${esc(draft.custom_vehicle || '')}" placeholder="${mode === 'bus' ? '如：1号大巴 / 黑N·12345' : '如：王师傅商务车 138xxxx'}" />
            </div>
            <div class="tf-field">
              <label class="tf-label">发车 / 集合时间</label>
              <input type="text" class="tf-input tabular" ${!canEdit ? 'disabled' : ''} data-tf-field="depart_time" data-block="${esc(blk.id)}" value="${esc(draft.depart_time || '')}" placeholder="${esc(suggestDepartTime(blk.direction, blk.time))}" />
            </div>
          </div>
          <div class="tf-field-grid">
            <div class="tf-field">
              <label class="tf-label">跟车 / 接机负责人</label>
              <input type="text" class="tf-input" ${!canEdit ? 'disabled' : ''} data-tf-field="leader" data-block="${esc(blk.id)}" value="${esc(draft.leader || '')}" placeholder="姓名或手机号" />
            </div>
            <div class="tf-field">
              <label class="tf-label">备注</label>
              <input type="text" class="tf-input" ${!canEdit ? 'disabled' : ''} data-tf-field="note" data-block="${esc(blk.id)}" value="${esc(draft.note || '')}" placeholder="上车口、举牌要求等" />
            </div>
          </div>
        `}

        <div class="tf-insp-actions">
          ${canEdit
            ? `<button type="button" class="btn-primary btn-xs" data-action="tf-save-plan" data-id="${esc(projectId)}" data-block="${esc(blk.id)}">${dirty ? '保存改动' : '保存'}</button>`
            : '<span class="lan-ro-pill">只读模式</span>'}
          <button type="button" class="btn-secondary btn-xs" data-action="tf-copy-dispatch" data-id="${esc(projectId)}" data-block="${esc(blk.id)}">${icon('copy')} <span>复制通知</span></button>
          ${canEdit && dirty ? `<button type="button" class="btn-ghost-xs" data-action="tf-reset-draft" data-block="${esc(blk.id)}">重置</button>` : ''}
          ${canEdit && blk.plan ? `<button type="button" class="btn-ghost-xs" data-action="tf-clear-plan" data-id="${esc(projectId)}" data-block="${esc(blk.id)}">清除</button>` : ''}
        </div>

        <div class="tf-guest-sec">
          <div class="tf-label-row">
            <span class="tf-label">本批次人员（${blk.guests.length} 人）</span>
            ${staffGuests.length > 0 ? (
              pendingStaff.length > 0 && canEdit
                ? `<button type="button" class="btn-ghost-xs" data-action="tf-staff-self-block" data-id="${esc(projectId)}" data-block="${esc(blk.id)}">员工一键自行（${pendingStaff.length}）</button>`
                : (pendingStaff.length === 0 ? `<span class="meta-caption">员工已全设自行</span>` : '')
            ) : ''}
          </div>
          <div class="tf-guest-list">
            ${blk.guests.map((g) => {
              const ov = model.overrides[`${blk.id}::${g.guest_id}`];
              const ovMode = ov?.mode || 'follow';
              const ovNote = ov?.note || '';
              const isStaff = Number(g.is_staff || 0) === 1;
              const invTxt = fmtInviterText(g);
              const mob = String(g.mobile || '').trim();
              const hotel = model.getGuestHotel(g.guest_id, blk.direction);
              const connTxt = blk.guestConnecting?.[g.guest_id] || '';
              const showHostWarn = (ovMode === 'host' || (ovMode === 'follow' && mode === 'host')) && !invTxt;
              return `
                <div class="tf-guest-row ${ovMode !== 'follow' ? 'is-override' : ''}">
                  <div class="tf-guest-row-top">
                    <div class="tf-guest-col">
                      <div class="tf-guest-info">
                        <span class="tf-guest-name">${esc(g.name)}</span>
                        ${isStaff ? '<span class="tf-role-tag">员工</span>' : ''}
                        ${hotel ? `<span class="tf-hotel-mini">${esc(hotel)}</span>` : ''}
                        ${connTxt ? `<span class="tf-conn-tag" data-tip="联程/接续：${esc(connTxt)}">接续</span>` : ''}
                      </div>
                      <div class="tf-guest-meta tabular">
                        ${[g.dept, mob].filter(Boolean).map((x) => `<span>${esc(x)}</span>`).join('<span class="tf-dot">·</span>')}
                      </div>
                      ${invTxt ? `<div class="tf-guest-inv tabular">邀请人：${esc(invTxt)}</div>` : (showHostWarn ? `<div class="tf-guest-inv is-miss">未填邀请人</div>` : '')}
                    </div>
                    <select class="tf-guest-sel" ${!canEdit ? 'disabled' : ''} data-tf-guest-ov="1" data-id="${esc(projectId)}" data-block="${esc(blk.id)}" data-gid="${esc(g.guest_id)}">
                      <option value="follow" ${ovMode === 'follow' ? 'selected' : ''}>随本批次</option>
                      <option value="self" ${ovMode === 'self' ? 'selected' : ''}>自行安排</option>
                      <option value="car" ${ovMode === 'car' ? 'selected' : ''}>单独派车</option>
                      <option value="host" ${ovMode === 'host' ? 'selected' : ''}>交由邀请人</option>
                    </select>
                  </div>
                  ${ovMode !== 'follow' ? `
                    <div class="tf-guest-ov-note-row">
                      <input
                        type="text"
                        class="tf-input tf-ov-note-input"
                        ${!canEdit ? 'disabled' : ''}
                        data-tf-guest-note="1"
                        data-id="${esc(projectId)}"
                        data-block="${esc(blk.id)}"
                        data-gid="${esc(g.guest_id)}"
                        data-mode="${esc(ovMode)}"
                        value="${esc(ovNote)}"
                        placeholder="${ovMode === 'car' ? '填专车车牌/司机及电话，回车保存' : '备注（选填），回车保存'}"
                      />
                    </div>
                  ` : ''}
                </div>
              `;
            }).join('')}
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderDaySplitView(projectId, dayObj, dayIdx, model, palette) {
  const selectedBlockId = state.transferSelectedBlockByTask?.[projectId] || '';
  const allDayBlocks = [...dayObj.arrBlocks, ...dayObj.depBlocks];
  const activeBlk = allDayBlocks.find((b) => b.id === selectedBlockId) || allDayBlocks[0] || null;
  const hasPrev = dayIdx > 0;
  const hasNext = dayIdx < model.days.length - 1;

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

  const zoom = Math.max(0.6, Math.min(2.2, Number(state.transferChartZoom || 1)));
  const maxHalf = Math.max(1, ...slotCols.map((c) => Math.max(c.arrTotal, c.depTotal)));
  const pxPerPerson = (152 * zoom) / maxHalf;
  const midTick = Math.max(1, Math.round(maxHalf / 2));

  return `
    <div class="tf-day-split">
      <div class="tf-chart-shell">
        <div class="tf-chart-head">
          <div class="tf-chart-title">
            <button type="button" class="btn-ghost-xs" data-action="tf-set-view" data-id="${esc(projectId)}" data-view="overview">← 总视图</button>
            <div class="tf-day-stepper">
              <button type="button" class="tf-step-btn" ${!hasPrev ? 'disabled' : ''} data-action="tf-step-day" data-id="${esc(projectId)}" data-dir="-1" title="前一天">‹</button>
              <span class="tf-step-label tabular">${esc(dayObj.day)} ${esc(dayObj.weekday)} <small>${dayIdx + 1}/${model.days.length}</small></span>
              <button type="button" class="tf-step-btn" ${!hasNext ? 'disabled' : ''} data-action="tf-step-day" data-id="${esc(projectId)}" data-dir="1" title="后一天">›</button>
            </div>
          </div>
          <div class="tf-chart-head-right">
            <span class="tf-chart-hint tabular">接机 +${dayObj.arrTotal} · 送机 -${dayObj.depTotal}</span>
            ${renderTransferZoomCtrl(zoom)}
          </div>
        </div>

        <div class="tf-div-chart" data-tf-zoom-canvas="1" style="--tf-zoom:${zoom.toFixed(2)}">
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
  const canEdit = canEditSubTab('transfers');
  const scatterStaff = model.scatterItems.filter((it) => Number(it.guest.is_staff || 0) === 1 && it.mode !== 'self');
  return `
    <div class="tf-scatter-shell">
      <div class="tf-scatter-head">
        <div>
          <strong>零散 / 特殊人员单独处理表</strong>
          <span class="meta-caption">未上大巴的小批次及批次内例外人员（共 ${model.scatterItems.length} 人）</span>
        </div>
        <div class="tf-scatter-actions">
          ${canEdit && scatterStaff.length > 0 ? `
            <button type="button" class="btn-secondary btn-xs" data-action="tf-staff-self-scatter" data-id="${esc(projectId)}">零散员工一键自行（${scatterStaff.length}）</button>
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
                <th>航班/站点</th>
                <th>姓名 / 手机</th>
                <th>酒店</th>
                <th>邀请人</th>
                <th>处理方式</th>
                <th>派车/备注</th>
              </tr>
            </thead>
            <tbody>
              ${model.scatterItems.map((it) => {
                const invTxt = fmtInviterText(it.guest);
                const mob = String(it.guest.mobile || '').trim();
                const isBlockLevel = !it.isOverride && Boolean(it.mode);
                return `
                <tr>
                  <td class="tabular lg-nowrap">${esc(fmtShortDay(it.day))}</td>
                  <td class="lg-nowrap">${it.direction === 'arrival' ? '接机' : '送机'}</td>
                  <td class="lg-nowrap">
                    <button type="button" class="tf-link-btn tabular" data-action="tf-drill-block" data-id="${esc(projectId)}" data-day="${esc(it.day)}" data-block="${esc(it.blockId)}" data-tip="定位到该批次">${esc(it.code)}</button>
                    <div class="meta-caption">${esc(it.station)}</div>
                  </td>
                  <td class="lg-nowrap">
                    <div><strong>${esc(it.guest.name)}</strong>${Number(it.guest.is_staff || 0) === 1 ? ' <span class="tf-role-tag">员工</span>' : ''}</div>
                    ${mob ? `<div class="meta-caption tabular">${esc(mob)}</div>` : (it.guest.dept ? `<div class="meta-caption">${esc(it.guest.dept)}</div>` : '')}
                  </td>
                  <td class="lg-nowrap">${it.hotel ? `<span class="tf-hotel-mini">${esc(it.hotel)}</span>` : '<span class="meta-caption">未分店</span>'}</td>
                  <td class="lg-nowrap">${invTxt ? `<span class="tf-host-inline tabular">${esc(invTxt)}</span>` : '<span class="meta-caption">—</span>'}</td>
                  <td class="lg-nowrap">
                    <select class="tf-guest-sel" ${!canEdit ? 'disabled' : ''} data-tf-guest-ov="1" data-id="${esc(projectId)}" data-block="${esc(it.blockId)}" data-gid="${esc(it.guestId)}">
                      ${isBlockLevel
                        ? (it.blockCount === 1
                          ? `<option value="clear_block">待安排（清除）</option>`
                          : `<option value="follow" selected>跟随批次(${MODE_META[it.mode]?.short || it.mode})</option>`)
                        : `<option value="follow" ${!it.mode ? 'selected' : ''}>待安排</option>`}
                      <option value="self" ${it.mode === 'self' && (!isBlockLevel || it.blockCount === 1) ? 'selected' : ''}>自行安排</option>
                      <option value="car" ${it.mode === 'car' && (!isBlockLevel || it.blockCount === 1) ? 'selected' : ''}>单独派车</option>
                      <option value="host" ${it.mode === 'host' && (!isBlockLevel || it.blockCount === 1) ? 'selected' : ''}>交由邀请人</option>
                    </select>
                  </td>
                  <td class="tf-scatter-note-cell">
                    ${it.mode && canEdit ? `
                      <input
                        type="text"
                        class="tf-input tf-ov-note-input"
                        data-tf-guest-note="1"
                        data-id="${esc(projectId)}"
                        data-block="${esc(it.blockId)}"
                        data-gid="${esc(it.guestId)}"
                        data-mode="${esc(it.mode)}"
                        value="${esc(it.note || '')}"
                        placeholder="${it.mode === 'car' ? '车牌/司机电话' : '备注'}"
                      />
                    ` : `<span class="meta-caption">${esc(it.note || it.reason)}</span>`}
                  </td>
                </tr>
              `;
              }).join('')}
            </tbody>
          </table>
        </div>
      `}
    </div>
  `;
}

function renderFleetModal(projectId, model) {
  const canEdit = canEditSubTab('transfers');
  const fd = state.transferFleetDraft || { name: '', seats: '45', plate: '', driver: '', phone: '' };
  const editId = state.transferFleetEditId || null;
  const confirmDelId = state.transferFleetDeleteConfirmId || null;
  return `
    <div class="modal-backdrop" data-tf-backdrop-close="fleet">
      <div class="modal-card tf-fleet-modal" data-stop-prop="1">
        <div class="modal-head">
          <h3>车队信息管理</h3>
          <button type="button" class="icon-btn-sm" data-action="tf-toggle-fleet-modal">${icon('close')}</button>
        </div>
        <div class="modal-body">
          ${canEdit ? `
            <div class="tf-fleet-form">
              <div class="tf-fleet-add-grid">
                <input type="text" class="tf-input" data-tf-fleet-field="name" value="${esc(fd.name || '')}" placeholder="车号名称（如 1号大巴）" />
                <input type="number" class="tf-input tabular" data-tf-fleet-field="seats" value="${esc(fd.seats || '45')}" min="1" max="99" placeholder="座位数" />
                <input type="text" class="tf-input" data-tf-fleet-field="plate" value="${esc(fd.plate || '')}" placeholder="车牌号（可选）" />
                <input type="text" class="tf-input" data-tf-fleet-field="driver" value="${esc(fd.driver || '')}" placeholder="司机姓名（可选）" />
                <input type="text" class="tf-input tabular" data-tf-fleet-field="phone" value="${esc(fd.phone || '')}" placeholder="司机电话（可选）" />
                <div class="tf-fleet-form-btns">
                  <button type="button" class="btn-primary btn-xs" data-action="${editId ? 'tf-save-edit-vehicle' : 'tf-add-vehicle'}" data-id="${esc(projectId)}">${editId ? '保存' : '添加'}</button>
                  ${editId ? `<button type="button" class="btn-ghost-xs" data-action="tf-cancel-edit-vehicle">取消</button>` : ''}
                </div>
              </div>
            </div>
          ` : `<div class="meta-caption" style="margin-bottom:10px;">当前为只读模式，仅可查看车队信息</div>`}
          <div class="tf-fleet-list">
            ${model.fleet.length === 0 ? `<div class="meta-caption" style="padding:12px 0;text-align:center;">暂无预建车辆，添加后即可在批次面板勾选并自动核验座位数</div>` : model.fleet.map((v) => {
              const usedCnt = model.busUsageCount?.[v.id] || 0;
              const isConfirming = confirmDelId === v.id;
              return `
                <div class="tf-fleet-item ${editId === v.id ? 'is-editing' : ''}">
                  <div class="tf-fleet-item-main">
                    <strong>${esc(v.name)}</strong>
                    <span class="tf-fleet-seats tabular">${v.seats}座</span>
                    ${v.plate ? `<span class="meta-caption tabular">${esc(v.plate)}</span>` : ''}
                    ${v.driver ? `<span class="meta-caption">${esc(v.driver)}</span>` : ''}
                    ${v.phone ? `<span class="meta-caption tabular">${esc(v.phone)}</span>` : ''}
                    ${usedCnt > 0 ? `<span class="tf-usage-pill tabular">已排 ${usedCnt} 批</span>` : ''}
                  </div>
                  ${canEdit ? `
                    <div class="tf-fleet-item-actions">
                      ${isConfirming ? `
                        <span class="tf-del-warn">${usedCnt > 0 ? `将从 ${usedCnt} 批移除` : '确认删除？'}</span>
                        <button type="button" class="btn-danger-xs" data-action="tf-confirm-delete-vehicle" data-id="${esc(projectId)}" data-bus="${esc(v.id)}">确认</button>
                        <button type="button" class="btn-ghost-xs" data-action="tf-cancel-delete-vehicle">取消</button>
                      ` : `
                        <button type="button" class="btn-ghost-xs" data-action="tf-edit-vehicle" data-id="${esc(projectId)}" data-bus="${esc(v.id)}">编辑</button>
                        <button type="button" class="btn-ghost-xs" data-action="tf-delete-vehicle" data-bus="${esc(v.id)}">删除</button>
                      `}
                    </div>
                  ` : ''}
                </div>
              `;
            }).join('')}
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderMissingTripsModal(projectId, model) {
  return `
    <div class="modal-backdrop" data-tf-backdrop-close="missing">
      <div class="modal-card tf-missing-modal" data-stop-prop="1">
        <div class="modal-head">
          <h3>缺行程人员明细（${model.missingGuests.length} 人）</h3>
          <button type="button" class="icon-btn-sm" data-action="tf-toggle-missing-modal">${icon('close')}</button>
        </div>
        <div class="modal-body">
          <div class="tf-missing-head-row">
            <span class="meta-caption tabular">缺去程 ${model.stats.missingArrCount} 人 · 缺返程 ${model.stats.missingDepCount} 人（未填日期或未识别航班的在会人员）</span>
            <button type="button" class="btn-secondary btn-xs" data-action="tf-goto-trips" data-id="${esc(projectId)}">前往航班信息</button>
          </div>
          ${model.missingGuests.length === 0 ? `
            <div class="meta-caption" style="padding:16px 0;text-align:center;">所有在会人员去返程均已齐备</div>
          ` : `
            <div class="lg-table-wrap tf-missing-table-wrap">
              <table class="lg-table">
                <thead>
                  <tr>
                    <th>姓名</th>
                    <th>部门</th>
                    <th>手机</th>
                    <th>邀请人</th>
                    <th>缺失项</th>
                  </tr>
                </thead>
                <tbody>
                  ${model.missingGuests.map(({ guest: g, missArr, missDep }) => `
                    <tr>
                      <td class="lg-nowrap"><strong>${esc(g.name)}</strong>${Number(g.is_staff || 0) === 1 ? ' <span class="tf-role-tag">员工</span>' : ''}</td>
                      <td class="lg-nowrap">${esc(g.dept || '—')}</td>
                      <td class="lg-nowrap tabular">${esc(g.mobile || '—')}</td>
                      <td class="lg-nowrap tabular">${esc(fmtInviterText(g) || '—')}</td>
                      <td class="lg-nowrap">
                        ${missArr ? '<span class="tf-miss-tag">缺去程</span>' : ''}
                        ${missDep ? '<span class="tf-miss-tag">缺返程</span>' : ''}
                      </td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          `}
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
  const foundIdx = model.days.findIndex((d) => d.day === savedDay);
  const activeDayIdx = foundIdx >= 0 ? foundIdx : 0;
  const activeDayObj = model.days[activeDayIdx] || null;
  const scatterOpen = Boolean(state.transferScatterOpenByTask?.[projectId]);
  const palMenuOpen = Boolean(state.transferPaletteMenuOpen);

  if (model.days.length === 0) {
    return `
      <div class="tf-wrap">
        <div class="tf-subbar">
          <div class="tf-subbar-left">
            <span class="meta-caption">接送机调度台</span>
          </div>
          <div class="tf-subbar-right">
            <button type="button" class="btn-secondary btn-xs" data-action="tf-toggle-fleet-modal">车队 (${model.fleet.length})</button>
            <button type="button" class="btn-secondary btn-xs" data-action="set-project-subtab" data-id="${esc(projectId)}" data-subtab="trips">前往航班信息</button>
          </div>
        </div>
        <div class="lg-empty" style="padding:36px 20px;">
          <div class="meta-caption">暂无带日期的航班/车次数据。请先在「航班信息」导入或同步主表行程，系统将自动按日期、时段、站点与航班号分组生成接送机调度视图。</div>
        </div>
        ${state.transferFleetModalOpen ? renderFleetModal(projectId, model) : ''}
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
          ${(model.stats.missingArrCount > 0 || model.stats.missingDepCount > 0) ? `
            <button type="button" class="tf-gap-pill tabular" data-action="tf-toggle-missing-modal" data-tip="点击查看具体缺行程人员名单">
              缺行程：去程 ${model.stats.missingArrCount} / 返程 ${model.stats.missingDepCount}
            </button>
          ` : ''}
        </div>
        <div class="tf-subbar-right">
          <div class="tf-pal-wrap">
            <button type="button" class="btn-secondary btn-xs tf-pal-ico-btn ${palMenuOpen ? 'is-active' : ''}" data-action="tf-toggle-palette-menu" data-tip="切换图表配色（当前：${palette.name}）">
              <span class="tf-pal-dots">${palette.stops.map((s) => `<i style="background:${s.solid}"></i>`).join('')}</span>
            </button>
            ${palMenuOpen ? `
              <div class="tf-pal-popover" data-stop-prop="1">
                ${TRANSFER_PALETTES.map((p) => `
                  <button type="button" class="tf-pal-opt ${palette.id === p.id ? 'is-active' : ''}" data-action="tf-set-palette" data-palette="${p.id}">
                    <span class="tf-pal-dots">${p.stops.map((s) => `<i style="background:${s.solid}"></i>`).join('')}</span>
                    <span>${p.name}</span>
                  </button>
                `).join('')}
              </div>
            ` : ''}
          </div>
          <button type="button" class="btn-secondary btn-xs" data-action="tf-toggle-fleet-modal">车队 (${model.fleet.length})</button>
          <button type="button" class="btn-secondary btn-xs ${scatterOpen ? 'is-active' : ''}" data-action="tf-toggle-scatter" data-id="${esc(projectId)}">零散表 (${model.stats.scatterTotal})</button>
          <button type="button" class="btn-secondary btn-xs" data-action="export-logistics-excel" data-id="${esc(projectId)}" data-kind="transfers">${icon('external')} <span>导出</span></button>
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
          <strong class="tf-kpi-val">${model.stats.assignedBlocks} / ${model.stats.totalBlocks}${model.stats.overcapBlocks > 0 ? ` <span class="tf-kpi-warn">告警 ${model.stats.overcapBlocks}</span>` : ''}</strong>
        </div>
        <div class="tf-kpi-card">
          <span class="tf-kpi-label">零散 / 例外待处理</span>
          <strong class="tf-kpi-val">${model.stats.pendingScatter} / ${model.stats.scatterTotal}</strong>
        </div>
      </div>

      ${viewMode === 'day' && activeDayObj
        ? renderDaySplitView(projectId, activeDayObj, activeDayIdx, model, palette)
        : renderOverviewChart(projectId, model, palette)}

      ${scatterOpen ? renderScatterTable(projectId, model) : ''}
      ${state.transferFleetModalOpen ? renderFleetModal(projectId, model) : ''}
      ${state.transferMissingModalOpen ? renderMissingTripsModal(projectId, model) : ''}
    </div>
  `;
}

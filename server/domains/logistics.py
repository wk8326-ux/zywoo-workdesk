"""Deterministic SQLite logistics & reception engine (flights, transfers, rooms, meals).

Three-layer collaboration model:
  - AGY (LLM): structures messy chat messages / screenshots into clean items (`agent_pending`, blue).
  - Rule Engine (this module): deterministic persistence, batch Excel import, placeholder capacity,
    rough allocation, 5-rule conflict scanning, and Excel export.
  - Human: 1-click approve blue (`approve_agent_changes`), resolve red conflicts, and drag/tweak
    records (`human_edited`, yellow — protected from automatic overwrites).
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterator
import uuid
from xml.sax.saxutils import escape as xml_escape
import zipfile

from domains.table_audit import _find_col, _parse_date_loose, read_sheet_table

DEFAULT_REVIEW_COLORS: dict[str, str] = {
    "agent_pending": "#38bdf8",  # 蓝：AGY 刚整理待过目
    "human_edited": "#f59e0b",   # 黄：人工微调/锁定
    "conflict": "#ef4444",       # 红：规则检出冲突/异常
}

VALID_REVIEW_STATES = {"confirmed", "agent_pending", "human_edited", "conflict"}
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")



def _normalize_trip_fields(item: dict[str, Any]) -> tuple[str, str, str, str, str]:
    """Return (trip_date, trip_time, eta, route, remark) from either split or combined inputs."""
    t_date = str(item.get("trip_date") or "").strip()
    t_time = str(item.get("trip_time") or "").strip()
    eta = str(item.get("eta") or "").strip()
    if eta and (not t_date or not t_time):
        parts = eta.split()
        if len(parts) >= 2:
            if not t_date:
                t_date = parts[0]
            if not t_time:
                t_time = parts[1]
        elif "-" in eta or "/" in eta:
            if not t_date:
                t_date = eta
        elif ":" in eta:
            if not t_time:
                t_time = eta
    if not eta and (t_date or t_time):
        eta = f"{t_date} {t_time}".strip()
    route = str(item.get("route") or "").strip()
    term = str(item.get("terminal") or "").strip()
    if not route and term:
        route = term
    remark = str(item.get("remark") or "").strip()
    return t_date, t_time, eta, route, remark


def _make_guest_id(name: str, dept: str = "") -> str:
    nm = str(name or "").strip()
    dp = str(dept or "").strip()
    return f"{dp}::{nm}" if dp else nm


def _normalize_slots(raw_slots: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if isinstance(raw_slots, str):
        try:
            raw_slots = json.loads(raw_slots)
        except Exception:
            raw_slots = []
    if not isinstance(raw_slots, list):
        return out
    seen_guests: set[str] = set()
    for item in raw_slots:
        if isinstance(item, str):
            gid = item.strip()
            if gid and gid not in seen_guests:
                seen_guests.add(gid)
                out.append({"type": "guest", "guest_id": gid})
        elif isinstance(item, dict):
            stype = str(item.get("type") or "guest").strip().lower()
            if stype == "placeholder":
                lbl = str(item.get("label") or "预留占位").strip() or "预留占位"
                out.append({"type": "placeholder", "label": lbl})
            else:
                gid = str(item.get("guest_id") or item.get("id") or "").strip()
                if gid and gid not in seen_guests:
                    seen_guests.add(gid)
                    out.append({"type": "guest", "guest_id": gid})
    return out


def _write_xlsx_table(path: Path, sheet_name: str, rows: list[list[str]]) -> None:
    """Write a clean .xlsx file using openpyxl if available, else pure-stdlib minimal xlsx."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import openpyxl  # type: ignore
        from openpyxl.styles import Font, PatternFill  # type: ignore

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = sheet_name[:31] or "Sheet1"
        header_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        header_font = Font(bold=True)
        for r_idx, row in enumerate(rows, 1):
            for c_idx, val in enumerate(row, 1):
                cell = ws.cell(row=r_idx, column=c_idx, value=str(val))
                if r_idx == 1:
                    cell.fill = header_fill
                    cell.font = header_font
        wb.save(path)
        return
    except Exception:
        pass

    # Pure-stdlib fallback
    def _col(idx: int) -> str:
        res = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(65 + rem) + res
        return res

    row_xmls: list[str] = []
    for r_idx, row in enumerate(rows, 1):
        cells = []
        for c_idx, val in enumerate(row):
            if val == "":
                continue
            ref = f"{_col(c_idx)}{r_idx}"
            cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{xml_escape(str(val))}</t></is></c>')
        row_xmls.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xmls)}</sheetData></worksheet>'
    )
    safe_name = xml_escape(sheet_name[:31] or "Sheet1")
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{safe_name}" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    ct_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct_xml)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


class LogisticsStore:
    """Single-file SQLite logistics store per project (`data/logistics/<task_id>.db`)."""

    def __init__(self, data_dir: Path) -> None:
        self.base_dir = Path(data_dir) / "logistics"

    def db_path(self, task_id: str) -> Path:
        return self.base_dir / f"{task_id}.db"

    @contextmanager
    def _connect(self, task_id: str) -> Iterator[sqlite3.Connection]:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path(task_id)), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            self._init_schema(conn)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _init_schema(conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS guests (
                guest_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                dept TEXT DEFAULT '',
                gender TEXT DEFAULT '',
                mobile TEXT DEFAULT '',
                id_card TEXT DEFAULT '',
                is_staff INTEGER DEFAULT 0,
                vip_level TEXT DEFAULT '',
                diet_note TEXT DEFAULT '',
                status TEXT DEFAULT 'active',
                review_state TEXT DEFAULT 'confirmed',
                source_note TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS trips (
                trip_id TEXT PRIMARY KEY,
                guest_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                transport_no TEXT DEFAULT '',
                terminal TEXT DEFAULT '',
                eta TEXT DEFAULT '',
                status TEXT DEFAULT 'ontime',
                review_state TEXT DEFAULT 'confirmed',
                source_note TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS transfers (
                transfer_id TEXT PRIMARY KEY,
                direction TEXT NOT NULL,
                label TEXT DEFAULT '',
                vehicle_no TEXT DEFAULT '',
                driver_name TEXT DEFAULT '',
                driver_phone TEXT DEFAULT '',
                depart_time TEXT DEFAULT '',
                pickup_point TEXT DEFAULT '',
                capacity INTEGER DEFAULT 4,
                slots_json TEXT DEFAULT '[]',
                review_state TEXT DEFAULT 'confirmed',
                source_note TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rooms (
                room_id TEXT PRIMARY KEY,
                hotel_name TEXT DEFAULT '',
                room_type TEXT DEFAULT '标间',
                room_no TEXT DEFAULT '',
                capacity INTEGER DEFAULT 2,
                check_in TEXT DEFAULT '',
                check_out TEXT DEFAULT '',
                slots_json TEXT DEFAULT '[]',
                late_arrival_note TEXT DEFAULT '',
                review_state TEXT DEFAULT 'confirmed',
                source_note TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS meals (
                meal_id TEXT PRIMARY KEY,
                meal_date TEXT DEFAULT '',
                meal_slot TEXT DEFAULT '晚餐',
                venue TEXT DEFAULT '',
                table_no TEXT DEFAULT '',
                capacity INTEGER DEFAULT 10,
                slots_json TEXT DEFAULT '[]',
                review_state TEXT DEFAULT 'confirmed',
                source_note TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );
            """
        )
        # Idempotent schema migration for symmetric 5-field trips (date, no, time, route, remark)
        existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(trips)").fetchall()}
        for col_name in ("trip_date", "trip_time", "route", "remark"):
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE trips ADD COLUMN {col_name} TEXT DEFAULT ''")

    # ------------------------------------------------------------------
    # Customizable 3-color review palette
    # ------------------------------------------------------------------
    def get_colors(self, task_id: str) -> dict[str, str]:
        with self._connect(task_id) as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'review_colors'").fetchone()
            colors = dict(DEFAULT_REVIEW_COLORS)
            if row:
                try:
                    saved = json.loads(row["value"])
                    if isinstance(saved, dict):
                        for k in DEFAULT_REVIEW_COLORS:
                            v = str(saved.get(k) or "").strip()
                            if _HEX_COLOR_RE.fullmatch(v):
                                colors[k] = v
                except Exception:
                    pass
            return colors

    def set_colors(self, task_id: str, colors: dict[str, str]) -> dict[str, str]:
        merged = self.get_colors(task_id)
        for k in DEFAULT_REVIEW_COLORS:
            if k in (colors or {}):
                v = str(colors[k] or "").strip()
                if _HEX_COLOR_RE.fullmatch(v):
                    merged[k] = v
        with self._connect(task_id) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('review_colors', ?)",
                (json.dumps(merged, ensure_ascii=False),),
            )
        return merged

    # ------------------------------------------------------------------
    # Direct Guest Sync & Batch Excel Trip Import (No L1/L3 Stage Gate)
    # ------------------------------------------------------------------
    def sync_guests_from_master(self, task_id: str, master_path: str | Path) -> dict[str, Any]:
        headers, rows = read_sheet_table(master_path)
        if not headers:
            raise ValueError(f"未能从主表读取有效数据：{master_path}")

        name_col = _find_col(headers, ("姓名", "名字"))
        if not name_col:
            raise ValueError("主表中未找到「姓名」列，无法同步嘉宾主档。")
        dept_col = _find_col(headers, ("部门", "部局"))
        sex_col = _find_col(headers, ("性别",))
        mob_col = _find_col(headers, ("手机", "电话", "联系方式"))
        id_col = _find_col(headers, ("身份证", "证件号"))
        staff_col = _find_col(headers, ("工作人员", "是否工作"))
        diet_col = _find_col(headers, ("忌口", "饮食", "用餐备注"))

        now = _now_iso()
        added = 0
        updated = 0
        skipped_locked = 0

        with self._connect(task_id) as conn:
            for r in rows:
                nm = str(r.get(name_col, "")).strip()
                if not nm:
                    continue
                dp = str(r.get(dept_col, "")).strip() if dept_col else ""
                gid = _make_guest_id(nm, dp)
                sex = str(r.get(sex_col, "")).strip() if sex_col else ""
                mob = str(r.get(mob_col, "")).strip() if mob_col else ""
                idv = str(r.get(id_col, "")).strip() if id_col else ""
                staff_raw = str(r.get(staff_col, "")).strip() if staff_col else ""
                is_staff = 1 if staff_raw in ("是", "1", "true", "True", "工作人员") else 0
                diet = str(r.get(diet_col, "")).strip() if diet_col else ""

                cur = conn.execute("SELECT review_state FROM guests WHERE guest_id = ?", (gid,)).fetchone()
                if cur is None:
                    conn.execute(
                        """
                        INSERT INTO guests(
                            guest_id, name, dept, gender, mobile, id_card,
                            is_staff, diet_note, status, review_state, source_note, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', 'confirmed', '主表同步', ?)
                        """,
                        (gid, nm, dp, sex, mob, idv, is_staff, diet, now),
                    )
                    added += 1
                elif cur["review_state"] == "human_edited":
                    skipped_locked += 1
                else:
                    conn.execute(
                        """
                        UPDATE guests
                        SET gender = CASE WHEN ? != '' THEN ? ELSE gender END,
                            mobile = CASE WHEN ? != '' THEN ? ELSE mobile END,
                            id_card = CASE WHEN ? != '' THEN ? ELSE id_card END,
                            is_staff = ?,
                            diet_note = CASE WHEN ? != '' THEN ? ELSE diet_note END,
                            updated_at = ?
                        WHERE guest_id = ?
                        """,
                        (sex, sex, mob, mob, idv, idv, is_staff, diet, diet, now, gid),
                    )
                    updated += 1
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('last_synced_at', ?)", (now,))
            total = conn.execute("SELECT COUNT(*) FROM guests WHERE status = 'active'").fetchone()[0]

        return {"added": added, "updated": updated, "skipped_locked": skipped_locked, "total_guests": total}

    def import_trips_from_excel(self, task_id: str, excel_path: str | Path) -> dict[str, Any]:
        headers, rows = read_sheet_table(excel_path)
        if not headers:
            raise ValueError(f"未能读取行程表：{excel_path}")

        name_col = _find_col(headers, ("姓名", "名字"))
        if not name_col:
            raise ValueError("行程表缺少「姓名」列")
        dept_col = _find_col(headers, ("部门", "部局"))
        arr_no_col = _find_col(headers, ("去程航班", "来程航班", "去程车次", "航班号", "航班", "车次"))
        arr_eta_col = _find_col(headers, ("到达时间", "落地时间", "去程时间", "抵京时间", "抵达时间"))
        dep_no_col = _find_col(headers, ("返程航班", "回程航班", "返程车次"))
        dep_eta_col = _find_col(headers, ("返程时间", "出发时间", "离开时间", "回程时间"))
        term_col = _find_col(headers, ("航站楼", "车站", "机场"))

        items: list[dict[str, Any]] = []
        with self._connect(task_id) as conn:
            guest_rows = conn.execute("SELECT guest_id, name, dept FROM guests").fetchall()
        by_key = {r["guest_id"]: r["guest_id"] for r in guest_rows}
        by_name: dict[str, list[str]] = defaultdict(list)
        for r in guest_rows:
            by_name[r["name"]].append(r["guest_id"])

        for r in rows:
            nm = str(r.get(name_col, "")).strip()
            if not nm:
                continue
            dp = str(r.get(dept_col, "")).strip() if dept_col else ""
            gid = _make_guest_id(nm, dp)
            if gid not in by_key and len(by_name.get(nm, [])) == 1:
                gid = by_name[nm][0]
            term = str(r.get(term_col, "")).strip() if term_col else ""

            arr_no = str(r.get(arr_no_col, "")).strip() if arr_no_col else ""
            arr_eta = str(r.get(arr_eta_col, "")).strip() if arr_eta_col else ""
            if arr_no or arr_eta:
                items.append({
                    "trip_id": f"trp_arr_{gid}",
                    "guest_id": gid,
                    "direction": "arrival",
                    "transport_no": arr_no,
                    "terminal": term,
                    "eta": arr_eta,
                    "source_note": f"批量导入：{Path(excel_path).name}",
                })
            dep_no = str(r.get(dep_no_col, "")).strip() if dep_no_col else ""
            dep_eta = str(r.get(dep_eta_col, "")).strip() if dep_eta_col else ""
            if dep_no or dep_eta:
                items.append({
                    "trip_id": f"trp_dep_{gid}",
                    "guest_id": gid,
                    "direction": "departure",
                    "transport_no": dep_no,
                    "terminal": term,
                    "eta": dep_eta,
                    "source_note": f"批量导入：{Path(excel_path).name}",
                })

        return self.upsert_items(task_id, "trips", items, actor="rule")

    # ------------------------------------------------------------------
    # Unified Upsert (Respects Human Yellow Lock & Marks AGY Blue)
    # ------------------------------------------------------------------
    def upsert_items(
        self,
        task_id: str,
        kind: str,
        items: list[dict[str, Any]],
        *,
        actor: str = "agent",
    ) -> dict[str, Any]:
        """Upsert records into guests/trips/transfers/rooms/meals.

        actor='agent' -> marks `agent_pending` (blue) & skips existing `human_edited` (yellow).
        actor='rule'  -> marks `confirmed` & skips existing `human_edited` (yellow).
        actor='human' -> marks `human_edited` (yellow) & always overrides.
        """
        k = str(kind or "").strip().lower()
        if k not in {"guests", "trips", "transfers", "rooms", "meals"}:
            raise ValueError(f"不支持的台账类型：{kind}")
        state_val = "human_edited" if actor == "human" else ("agent_pending" if actor == "agent" else "confirmed")
        now = _now_iso()
        saved = 0
        skipped_locked: list[str] = []

        with self._connect(task_id) as conn:
            for item in items or []:
                if not isinstance(item, dict):
                    continue
                if k == "guests":
                    nm = str(item.get("name") or "").strip()
                    dp = str(item.get("dept") or "").strip()
                    gid = str(item.get("guest_id") or _make_guest_id(nm, dp)).strip()
                    if not gid:
                        continue
                    cur = conn.execute("SELECT review_state FROM guests WHERE guest_id = ?", (gid,)).fetchone()
                    if cur and cur["review_state"] == "human_edited" and actor != "human":
                        skipped_locked.append(gid)
                        continue
                    conn.execute(
                        """
                        INSERT INTO guests(guest_id, name, dept, gender, mobile, id_card, is_staff, vip_level, diet_note, status, review_state, source_note, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(guest_id) DO UPDATE SET
                            name=COALESCE(NULLIF(excluded.name,''), guests.name),
                            dept=COALESCE(NULLIF(excluded.dept,''), guests.dept),
                            gender=COALESCE(NULLIF(excluded.gender,''), guests.gender),
                            mobile=COALESCE(NULLIF(excluded.mobile,''), guests.mobile),
                            id_card=COALESCE(NULLIF(excluded.id_card,''), guests.id_card),
                            vip_level=COALESCE(NULLIF(excluded.vip_level,''), guests.vip_level),
                            diet_note=COALESCE(NULLIF(excluded.diet_note,''), guests.diet_note),
                            status=excluded.status,
                            review_state=excluded.review_state,
                            source_note=excluded.source_note,
                            updated_at=excluded.updated_at
                        """,
                        (
                            gid,
                            nm or gid.split("::")[-1],
                            dp,
                            str(item.get("gender") or "").strip(),
                            str(item.get("mobile") or "").strip(),
                            str(item.get("id_card") or "").strip(),
                            1 if item.get("is_staff") else 0,
                            str(item.get("vip_level") or "").strip(),
                            str(item.get("diet_note") or "").strip(),
                            str(item.get("status") or "active").strip(),
                            state_val,
                            str(item.get("source_note") or "").strip(),
                            now,
                        ),
                    )
                    saved += 1

                elif k == "trips":
                    gid = str(item.get("guest_id") or "").strip()
                    direction = str(item.get("direction") or "arrival").strip().lower()
                    if direction not in ("arrival", "departure"):
                        direction = "departure" if "返" in direction or "离" in direction else "arrival"
                    tid = str(item.get("trip_id") or f"trp_{direction[:3]}_{gid}").strip()
                    if not gid:
                        continue
                    cur = conn.execute("SELECT review_state FROM trips WHERE trip_id = ?", (tid,)).fetchone()
                    if cur and cur["review_state"] == "human_edited" and actor != "human":
                        skipped_locked.append(tid)
                        continue
                    t_date, t_time, eta_val, route_val, remark_val = _normalize_trip_fields(item)
                    conn.execute(
                        """
                        INSERT INTO trips(
                            trip_id, guest_id, direction, transport_no, terminal, eta,
                            trip_date, trip_time, route, remark,
                            status, review_state, source_note, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(trip_id) DO UPDATE SET
                            transport_no=COALESCE(NULLIF(excluded.transport_no,''), trips.transport_no),
                            terminal=COALESCE(NULLIF(excluded.terminal,''), trips.terminal),
                            eta=COALESCE(NULLIF(excluded.eta,''), trips.eta),
                            trip_date=COALESCE(NULLIF(excluded.trip_date,''), trips.trip_date),
                            trip_time=COALESCE(NULLIF(excluded.trip_time,''), trips.trip_time),
                            route=COALESCE(NULLIF(excluded.route,''), trips.route),
                            remark=COALESCE(NULLIF(excluded.remark,''), trips.remark),
                            status=excluded.status,
                            review_state=excluded.review_state,
                            source_note=excluded.source_note,
                            updated_at=excluded.updated_at
                        """,
                        (
                            tid,
                            gid,
                            direction,
                            str(item.get("transport_no") or "").strip(),
                            str(item.get("terminal") or "").strip(),
                            eta_val,
                            t_date,
                            t_time,
                            route_val,
                            remark_val,
                            str(item.get("status") or "ontime").strip(),
                            state_val,
                            str(item.get("source_note") or "").strip(),
                            now,
                        ),
                    )
                    saved += 1

                elif k == "transfers":
                    trid = str(item.get("transfer_id") or f"trf_{uuid.uuid4().hex[:8]}").strip()
                    cur = conn.execute("SELECT review_state FROM transfers WHERE transfer_id = ?", (trid,)).fetchone()
                    if cur and cur["review_state"] == "human_edited" and actor != "human":
                        skipped_locked.append(trid)
                        continue
                    slots = _normalize_slots(item.get("slots") if "slots" in item else item.get("guest_ids"))
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO transfers(
                            transfer_id, direction, label, vehicle_no, driver_name, driver_phone,
                            depart_time, pickup_point, capacity, slots_json, review_state, source_note, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            trid,
                            str(item.get("direction") or "pickup").strip(),
                            str(item.get("label") or "").strip(),
                            str(item.get("vehicle_no") or "").strip(),
                            str(item.get("driver_name") or "").strip(),
                            str(item.get("driver_phone") or "").strip(),
                            str(item.get("depart_time") or "").strip(),
                            str(item.get("pickup_point") or "").strip(),
                            max(1, int(item.get("capacity") or 4)),
                            json.dumps(slots, ensure_ascii=False),
                            state_val,
                            str(item.get("source_note") or "").strip(),
                            now,
                        ),
                    )
                    saved += 1

                elif k == "rooms":
                    rmid = str(item.get("room_id") or f"rm_{uuid.uuid4().hex[:8]}").strip()
                    cur = conn.execute("SELECT review_state FROM rooms WHERE room_id = ?", (rmid,)).fetchone()
                    if cur and cur["review_state"] == "human_edited" and actor != "human":
                        skipped_locked.append(rmid)
                        continue
                    rtype = str(item.get("room_type") or "标间").strip()
                    default_cap = 1 if any(x in rtype for x in ("大床", "单人", "套房")) else 2
                    slots = _normalize_slots(item.get("slots") if "slots" in item else item.get("guest_ids"))
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO rooms(
                            room_id, hotel_name, room_type, room_no, capacity, check_in, check_out,
                            slots_json, late_arrival_note, review_state, source_note, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            rmid,
                            str(item.get("hotel_name") or "主酒店").strip(),
                            rtype,
                            str(item.get("room_no") or "").strip(),
                            max(1, int(item.get("capacity") or default_cap)),
                            str(item.get("check_in") or "").strip(),
                            str(item.get("check_out") or "").strip(),
                            json.dumps(slots, ensure_ascii=False),
                            str(item.get("late_arrival_note") or "").strip(),
                            state_val,
                            str(item.get("source_note") or "").strip(),
                            now,
                        ),
                    )
                    saved += 1

                elif k == "meals":
                    mlid = str(item.get("meal_id") or f"ml_{uuid.uuid4().hex[:8]}").strip()
                    cur = conn.execute("SELECT review_state FROM meals WHERE meal_id = ?", (mlid,)).fetchone()
                    if cur and cur["review_state"] == "human_edited" and actor != "human":
                        skipped_locked.append(mlid)
                        continue
                    slots = _normalize_slots(item.get("slots") if "slots" in item else item.get("guest_ids"))
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO meals(
                            meal_id, meal_date, meal_slot, venue, table_no, capacity,
                            slots_json, review_state, source_note, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            mlid,
                            str(item.get("meal_date") or "").strip(),
                            str(item.get("meal_slot") or "晚餐").strip(),
                            str(item.get("venue") or "").strip(),
                            str(item.get("table_no") or "").strip(),
                            max(1, int(item.get("capacity") or 10)),
                            json.dumps(slots, ensure_ascii=False),
                            state_val,
                            str(item.get("source_note") or "").strip(),
                            now,
                        ),
                    )
                    saved += 1

        conflicts = self.scan_conflicts(task_id)
        return {"kind": k, "saved": saved, "skipped_locked": skipped_locked, "conflicts_count": len(conflicts), "conflicts": conflicts}

    # ------------------------------------------------------------------
    # One-Click Approve Blue (agent_pending -> confirmed)
    # ------------------------------------------------------------------
    def approve_agent_changes(self, task_id: str, kinds: list[str] | None = None) -> dict[str, Any]:
        targets = [k for k in (kinds or ["guests", "trips", "transfers", "rooms", "meals"]) if k in {"guests", "trips", "transfers", "rooms", "meals"}]
        approved = 0
        now = _now_iso()
        with self._connect(task_id) as conn:
            for tbl in targets:
                cur = conn.execute(
                    f"UPDATE {tbl} SET review_state = 'confirmed', updated_at = ? WHERE review_state = 'agent_pending'",
                    (now,),
                )
                approved += cur.rowcount
        return {"approved": approved, "tables": targets}

    # ------------------------------------------------------------------
    # Deterministic Rough Allocation (Never Touches Human Yellow Locks!)
    # ------------------------------------------------------------------
    def auto_assign_rooms(
        self,
        task_id: str,
        *,
        hotel_name: str = "主酒店",
        room_type: str = "标间",
        capacity: int = 2,
    ) -> dict[str, Any]:
        now = _now_iso()
        cap = max(1, int(capacity or 2))
        created = 0
        assigned = 0

        with self._connect(task_id) as conn:
            guests = [dict(r) for r in conn.execute("SELECT * FROM guests WHERE status = 'active'").fetchall()]
            rooms = [dict(r) for r in conn.execute("SELECT * FROM rooms").fetchall()]
            already_placed: set[str] = set()
            for rm in rooms:
                for sl in _normalize_slots(rm["slots_json"]):
                    if sl["type"] == "guest":
                        already_placed.add(sl["guest_id"])

            unassigned = [g for g in guests if g["guest_id"] not in already_placed]
            # Group by (gender, dept) to keep same gender & same department together
            buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
            for g in unassigned:
                buckets[(str(g.get("gender") or "未知"), str(g.get("dept") or ""))].append(g)

            for (gender, dept), grp in sorted(buckets.items()):
                for i in range(0, len(grp), cap):
                    chunk = grp[i : i + cap]
                    slots = [{"type": "guest", "guest_id": g["guest_id"]} for g in chunk]
                    rmid = f"rm_auto_{uuid.uuid4().hex[:8]}"
                    conn.execute(
                        """
                        INSERT INTO rooms(room_id, hotel_name, room_type, room_no, capacity, slots_json, review_state, source_note, updated_at)
                        VALUES (?, ?, ?, '', ?, ?, 'agent_pending', ?, ?)
                        """,
                        (rmid, hotel_name, room_type, cap, json.dumps(slots, ensure_ascii=False), f"规则粗排（{dept or '通用'}·{gender}）", now),
                    )
                    created += 1
                    assigned += len(chunk)

        return {"created_rooms": created, "assigned_guests": assigned}

    def auto_assign_meals(
        self,
        task_id: str,
        *,
        meal_date: str = "",
        meal_slot: str = "晚餐",
        table_capacity: int = 10,
    ) -> dict[str, Any]:
        now = _now_iso()
        cap = max(1, int(table_capacity or 10))
        created = 0
        assigned = 0

        with self._connect(task_id) as conn:
            guests = [dict(r) for r in conn.execute("SELECT * FROM guests WHERE status = 'active'").fetchall()]
            meals = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM meals WHERE meal_date = ? AND meal_slot = ?",
                    (meal_date, meal_slot),
                ).fetchall()
            ]
            already_seated: set[str] = set()
            for ml in meals:
                for sl in _normalize_slots(ml["slots_json"]):
                    if sl["type"] == "guest":
                        already_seated.add(sl["guest_id"])

            unseated = [g for g in guests if g["guest_id"] not in already_seated]
            by_dept: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for g in unseated:
                by_dept[str(g.get("dept") or "未分部门")].append(g)

            # Pack same-department guests together into tables of size `cap`
            table_idx = len(meals) + 1
            cur_slots: list[dict[str, str]] = []
            cur_depts: list[str] = []

            def _flush_table() -> None:
                nonlocal table_idx, created, assigned, cur_slots, cur_depts
                if not cur_slots:
                    return
                mlid = f"ml_auto_{uuid.uuid4().hex[:8]}"
                conn.execute(
                    """
                    INSERT INTO meals(meal_id, meal_date, meal_slot, table_no, capacity, slots_json, review_state, source_note, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'agent_pending', ?, ?)
                    """,
                    (
                        mlid,
                        meal_date,
                        meal_slot,
                        f"{table_idx}号桌",
                        cap,
                        json.dumps(cur_slots, ensure_ascii=False),
                        f"规则粗排（{'/'.join(dict.fromkeys(cur_depts))}）",
                        now,
                    ),
                )
                created += 1
                assigned += len(cur_slots)
                table_idx += 1
                cur_slots = []
                cur_depts = []

            for dept, grp in sorted(by_dept.items(), key=lambda kv: (-len(kv[1]), kv[0])):
                if cur_slots and len(cur_slots) + len(grp) > cap and len(grp) <= cap:
                    _flush_table()
                for g in grp:
                    if len(cur_slots) >= cap:
                        _flush_table()
                    cur_slots.append({"type": "guest", "guest_id": g["guest_id"]})
                    cur_depts.append(dept)
            _flush_table()

        return {"created_tables": created, "assigned_guests": assigned}

    # ------------------------------------------------------------------
    # Deterministic 5-Rule Conflict Scanner (Red Alerts)
    # ------------------------------------------------------------------
    def scan_conflicts(self, task_id: str) -> list[dict[str, Any]]:
        alerts: list[dict[str, Any]] = []
        with self._connect(task_id) as conn:
            guests = {r["guest_id"]: dict(r) for r in conn.execute("SELECT * FROM guests WHERE status = 'active'").fetchall()}
            trips = [dict(r) for r in conn.execute("SELECT * FROM trips").fetchall()]
            transfers = [dict(r) for r in conn.execute("SELECT * FROM transfers").fetchall()]
            rooms = [dict(r) for r in conn.execute("SELECT * FROM rooms").fetchall()]
            meals = [dict(r) for r in conn.execute("SELECT * FROM meals").fetchall()]

        trips_by_guest: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for tr in trips:
            trips_by_guest[tr["guest_id"]].append(tr)

        # 1. Missing arrival trip & late arrival (>20:00)
        for gid, g in guests.items():
            g_trips = trips_by_guest.get(gid, [])
            arr_trips = [t for t in g_trips if t["direction"] == "arrival" and t.get("transport_no")]
            if not arr_trips:
                alerts.append({
                    "id": f"miss_trip_{gid}",
                    "module": "trips",
                    "target_id": gid,
                    "severity": "conflict",
                    "desc": f"「{g['name']}」尚未登记去程航班/车次",
                })
            for at in arr_trips:
                dt = _parse_date_loose(at.get("eta", ""))
                if dt and dt.hour >= 20:
                    alerts.append({
                        "id": f"late_arr_{at['trip_id']}",
                        "module": "rooms",
                        "target_id": gid,
                        "severity": "conflict",
                        "desc": f"「{g['name']}」预计晚到（{at.get('eta')}），请确认酒店晚到留房与晚餐安排",
                    })

        # 2. Transfer capacity, time spread > 90min, or flight arriving after depart_time
        picked_guests: set[str] = set()
        for trf in transfers:
            slots = _normalize_slots(trf["slots_json"])
            if len(slots) > int(trf["capacity"]):
                alerts.append({
                    "id": f"trf_cap_{trf['transfer_id']}",
                    "module": "transfers",
                    "target_id": trf["transfer_id"],
                    "severity": "conflict",
                    "desc": f"车次「{trf['label'] or trf['transfer_id']}」超员（{len(slots)}/{trf['capacity']}）",
                })
            eta_dts: list[datetime] = []
            dep_dt = _parse_date_loose(trf.get("depart_time", ""))
            for sl in slots:
                if sl["type"] != "guest":
                    continue
                gid = sl["guest_id"]
                picked_guests.add(gid)
                for gt in trips_by_guest.get(gid, []):
                    if trf["direction"] == "pickup" and gt["direction"] == "arrival":
                        edt = _parse_date_loose(gt.get("eta", ""))
                        if edt:
                            eta_dts.append(edt)
                            if dep_dt and edt > dep_dt:
                                gname = guests.get(gid, {}).get("name", gid)
                                alerts.append({
                                    "id": f"trf_late_{trf['transfer_id']}_{gid}",
                                    "module": "transfers",
                                    "target_id": trf["transfer_id"],
                                    "severity": "conflict",
                                    "desc": f"「{gname}」落地时间（{gt.get('eta')}）晚于接机发车时间（{trf.get('depart_time')}）",
                                })
            if len(eta_dts) >= 2:
                span_min = int((max(eta_dts) - min(eta_dts)).total_seconds() // 60)
                if span_min > 90:
                    alerts.append({
                        "id": f"trf_span_{trf['transfer_id']}",
                        "module": "transfers",
                        "target_id": trf["transfer_id"],
                        "severity": "conflict",
                        "desc": f"车次「{trf['label'] or trf['transfer_id']}」同车嘉宾落地跨度达 {span_min} 分钟（超过 90 分钟）",
                    })

        # 3. Room over-capacity & mixed gender in non-human-locked twin rooms
        roomed_guests: set[str] = set()
        for rm in rooms:
            slots = _normalize_slots(rm["slots_json"])
            rm_label = f"{rm['hotel_name']} {rm['room_no'] or rm['room_type']}".strip()
            if len(slots) > int(rm["capacity"]):
                alerts.append({
                    "id": f"rm_cap_{rm['room_id']}",
                    "module": "rooms",
                    "target_id": rm["room_id"],
                    "severity": "conflict",
                    "desc": f"房间「{rm_label}」超员（{len(slots)}/{rm['capacity']}，含占位）",
                })
            genders: set[str] = set()
            for sl in slots:
                if sl["type"] == "guest":
                    gid = sl["guest_id"]
                    roomed_guests.add(gid)
                    gd = str(guests.get(gid, {}).get("gender") or "").strip()
                    if gd in ("男", "女"):
                        genders.add(gd)
            if len(genders) > 1 and rm.get("review_state") != "human_edited":
                alerts.append({
                    "id": f"rm_sex_{rm['room_id']}",
                    "module": "rooms",
                    "target_id": rm["room_id"],
                    "severity": "conflict",
                    "desc": f"房间「{rm_label}」存在异性合住，请人工核对调整",
                })

        # 4. Meal over-capacity
        for ml in meals:
            slots = _normalize_slots(ml["slots_json"])
            if len(slots) > int(ml["capacity"]):
                alerts.append({
                    "id": f"ml_cap_{ml['meal_id']}",
                    "module": "meals",
                    "target_id": ml["meal_id"],
                    "severity": "conflict",
                    "desc": f"餐桌「{ml['meal_slot']} {ml['table_no']}」超员（{len(slots)}/{ml['capacity']}，含占位）",
                })

        return alerts

    # ------------------------------------------------------------------
    # Board Snapshot & Excel Exports
    # ------------------------------------------------------------------
    def get_board(self, task_id: str, view: str = "overview") -> dict[str, Any]:
        colors = self.get_colors(task_id)
        with self._connect(task_id) as conn:
            guests = [dict(r) for r in conn.execute("SELECT * FROM guests WHERE status = 'active' ORDER BY dept, name").fetchall()]
            trips = [dict(r) for r in conn.execute("SELECT * FROM trips ORDER BY trip_date, trip_time, eta, guest_id").fetchall()]
            for tr in trips:
                td, tt, ev, rt, rk = _normalize_trip_fields(tr)
                tr["trip_date"] = td
                tr["trip_time"] = tt
                tr["eta"] = ev
                tr["route"] = rt
                tr["remark"] = rk
            transfers = [dict(r) for r in conn.execute("SELECT * FROM transfers ORDER BY depart_time, label").fetchall()]
            rooms = [dict(r) for r in conn.execute("SELECT * FROM rooms ORDER BY hotel_name, room_no, room_id").fetchall()]
            meals = [dict(r) for r in conn.execute("SELECT * FROM meals ORDER BY meal_date, meal_slot, table_no").fetchall()]

        for col_list in (transfers, rooms, meals):
            for item in col_list:
                item["slots"] = _normalize_slots(item.pop("slots_json", "[]"))

        conflicts = self.scan_conflicts(task_id)
        blue_count = sum(
            1
            for lst in (guests, trips, transfers, rooms, meals)
            for x in lst
            if x.get("review_state") == "agent_pending"
        )
        yellow_count = sum(
            1
            for lst in (guests, trips, transfers, rooms, meals)
            for x in lst
            if x.get("review_state") == "human_edited"
        )
        arr_set = {t["guest_id"] for t in trips if t["direction"] == "arrival" and t.get("transport_no")}
        roomed_set = {sl["guest_id"] for rm in rooms for sl in rm["slots"] if sl["type"] == "guest"}
        picked_set = {sl["guest_id"] for tf in transfers for sl in tf["slots"] if sl["type"] == "guest"}

        return {
            "view": view,
            "colors": colors,
            "counts": {
                "total_guests": len(guests),
                "with_arrival_trip": len(arr_set),
                "missing_trip": max(0, len(guests) - len(arr_set)),
                "unassigned_pickup": max(0, len(arr_set - picked_set)),
                "unassigned_room": max(0, len(guests) - len(roomed_set)),
                "rooms_count": len(rooms),
                "meals_count": len(meals),
                "blue_pending": blue_count,
                "yellow_locked": yellow_count,
                "red_conflicts": len(conflicts),
            },
            "guests": guests,
            "trips": trips,
            "transfers": transfers,
            "rooms": rooms,
            "meals": meals,
            "conflicts": conflicts,
        }

    def export_excel(self, task_id: str, out_dir: Path, kind: str = "all") -> list[str]:
        board = self.get_board(task_id)
        guest_map = {g["guest_id"]: g for g in board["guests"]}
        out_dir.mkdir(parents=True, exist_ok=True)
        exported: list[str] = []

        if kind in ("all", "transfers"):
            rows = [["方向", "车次", "发车时间", "上车点", "司机", "电话", "座位", "乘车人（含占位）"]]
            for tf in board["transfers"]:
                names = [
                    guest_map.get(sl["guest_id"], {}).get("name", sl["guest_id"])
                    if sl["type"] == "guest"
                    else f"[{sl['label']}]"
                    for sl in tf["slots"]
                ]
                rows.append([
                    "接机" if tf["direction"] == "pickup" else "送机",
                    tf["label"] or tf["transfer_id"],
                    tf["depart_time"],
                    tf["pickup_point"],
                    tf["driver_name"],
                    tf["driver_phone"],
                    f"{len(tf['slots'])}/{tf['capacity']}",
                    "、".join(names),
                ])
            p = out_dir / "接送机派车单.xlsx"
            _write_xlsx_table(p, "接送机派车单", rows)
            exported.append(str(p))

        if kind in ("all", "rooms"):
            rows = [["酒店", "房型", "房号", "入住", "退房", "占用", "入住人（含单住占位）", "备注"]]
            for rm in board["rooms"]:
                names = [
                    f"{guest_map.get(sl['guest_id'], {}).get('name', sl['guest_id'])}({guest_map.get(sl['guest_id'], {}).get('gender', '')})"
                    if sl["type"] == "guest"
                    else f"[{sl['label']}]"
                    for sl in rm["slots"]
                ]
                rows.append([
                    rm["hotel_name"],
                    rm["room_type"],
                    rm["room_no"],
                    rm["check_in"],
                    rm["check_out"],
                    f"{len(rm['slots'])}/{rm['capacity']}",
                    "、".join(names),
                    rm["late_arrival_note"] or rm["source_note"],
                ])
            p = out_dir / "住宿分房表.xlsx"
            _write_xlsx_table(p, "住宿分房表", rows)
            exported.append(str(p))

        if kind in ("all", "meals"):
            rows = [["日期", "餐次", "地点", "桌号", "占用", "就餐人（含预留空位）", "忌口汇总"]]
            for ml in board["meals"]:
                names = []
                diets = []
                for sl in ml["slots"]:
                    if sl["type"] == "guest":
                        g = guest_map.get(sl["guest_id"], {})
                        names.append(g.get("name", sl["guest_id"]))
                        if g.get("diet_note"):
                            diets.append(f"{g.get('name', '')}:{g['diet_note']}")
                    else:
                        names.append(f"[{sl['label']}]")
                rows.append([
                    ml["meal_date"],
                    ml["meal_slot"],
                    ml["venue"],
                    ml["table_no"],
                    f"{len(ml['slots'])}/{ml['capacity']}",
                    "、".join(names),
                    "；".join(diets),
                ])
            p = out_dir / "用餐排桌表.xlsx"
            _write_xlsx_table(p, "用餐排桌表", rows)
            exported.append(str(p))

        return exported

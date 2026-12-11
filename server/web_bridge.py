"""Local & optional LAN HTTP bridge serving dist/app.html with granular RBAC.

- Localhost (127.0.0.1) is local admin by default (no login needed).
- When LAN sharing is enabled in Settings, binds 0.0.0.0 and requires a signed
  collaborator session cookie for non-loopback clients.
- Enforces hard backend RBAC on /api/tool and /api/download/*: blocks all AI
  entry points, local OS/file tools, unauthorized projects, read-only subtabs,
  and unauthorized hotels while preserving unassigned-pool & cross-hotel
  conflict coordination.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import inspect
import json
import mimetypes
import secrets
import socket
import threading
import time
import webbrowser
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, quote, urlencode, urlparse

DEFAULT_WEB_PORT = 28765
SESSION_COOKIE_NAME = "zywoo_lan_session"
SESSION_TTL_SEC = 7 * 24 * 3600


def get_lan_ipv4_addresses() -> list[str]:
    """Return non-loopback local IPv4 addresses for LAN sharing display."""
    ips: list[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                ips.append(ip)
        finally:
            s.close()
    except Exception:
        pass
    try:
        host = socket.gethostname()
        for info in socket.getaddrinfo(host, None, socket.AF_INET):
            ip = str(info[4][0])
            if ip and not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


def serialize_tool_result(res: Any) -> dict[str, Any]:
    """Convert an MCP CallToolResult (or plain dict) into JSON-serializable tool payload."""
    if isinstance(res, dict):
        return {
            "isError": bool(res.get("isError", False)),
            "content": res.get("content") or [],
            "structuredContent": res.get("structuredContent"),
        }
    is_err = bool(getattr(res, "isError", False))
    raw_content = getattr(res, "content", None) or []
    content_out: list[dict[str, Any]] = []
    for item in raw_content:
        if isinstance(item, dict):
            content_out.append(item)
        else:
            content_out.append({
                "type": str(getattr(item, "type", "text") or "text"),
                "text": str(getattr(item, "text", "") or ""),
            })
    structured = getattr(res, "structuredContent", None)
    return {
        "isError": is_err,
        "content": content_out,
        "structuredContent": structured,
    }


def invoke_registered_tool(
    tool_registry: dict[str, Callable[..., Any]],
    name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke a registered tool function safely by name and return serialized CallToolResult."""
    fn = tool_registry.get(name)
    if fn is None:
        return {
            "isError": True,
            "content": [{"type": "text", "text": f"未知工具：{name}"}],
            "structuredContent": None,
        }
    args = arguments if isinstance(arguments, dict) else {}
    try:
        sig = inspect.signature(fn)
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        call_kwargs = dict(args) if has_varkw else {k: v for k, v in args.items() if k in sig.parameters}
        res = fn(**call_kwargs)
        if inspect.isawaitable(res):
            res = asyncio.run(res)
        return serialize_tool_result(res)
    except Exception as exc:
        return {
            "isError": True,
            "content": [{"type": "text", "text": str(exc)}],
            "structuredContent": None,
        }


def _err_payload(msg: str) -> dict[str, Any]:
    return {
        "isError": True,
        "content": [{"type": "text", "text": msg}],
        "structuredContent": None,
    }


def _check_project_access(account: dict[str, Any], task_id: str) -> str | None:
    allowed = account.get("allowed_projects") or []
    if not task_id or task_id not in allowed:
        return "权限不足：当前账号无权访问此项目"
    return None


def _perm_level(account: dict[str, Any], subtab: str) -> str:
    perms = account.get("permissions") or {}
    return str(perms.get(subtab) or "none").lower()


def _parse_json_arg(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return {}


def authorize_lan_tool_call(
    name: str,
    arguments: dict[str, Any],
    account: dict[str, Any],
    storage: Any = None,
) -> str | None:
    """Return error message if tool call is forbidden for this LAN account, else None."""
    if name == "app_get_state":
        return None

    task_id = str(arguments.get("task_id") or "").strip()

    if name == "app_get_logistics_board":
        err = _check_project_access(account, task_id)
        if err:
            return err
        perms = account.get("permissions") or {}
        if not any(str(perms.get(k) or "none") != "none" for k in ("trips", "rooms", "transfers", "meals")):
            return "权限不足：当前账号未开放任何保障板块"
        return None

    if name == "app_export_logistics_excel":
        err = _check_project_access(account, task_id)
        if err:
            return err
        kind = str(arguments.get("kind") or "all").strip().lower()
        sub = "rooms" if kind == "rooms" else ("transfers" if kind == "transfers" else "trips")
        if _perm_level(account, sub) == "none":
            return "权限不足：当前账号无权导出该板块数据"
        return None

    if name == "app_logistics_transfer_action":
        err = _check_project_access(account, task_id)
        if err:
            return err
        if _perm_level(account, "transfers") != "edit":
            return "权限不足：接送机板块当前为只读状态"
        return None

    if name == "app_logistics_report_action":
        err = _check_project_access(account, task_id)
        if err:
            return err
        act = str(arguments.get("action") or "").strip()
        if act != "submit":
            return "权限不足：仅管理员可处理或忽略现场异动"
        # Tag reporter identity cleanly
        pl = arguments.get("payload")
        if isinstance(pl, dict):
            pl["reporter"] = str(account.get("display_name") or account.get("username") or "协作者")
        return None

    if name == "app_logistics_room_action":
        err = _check_project_access(account, task_id)
        if err:
            return err
        if _perm_level(account, "rooms") != "edit":
            return "权限不足：住宿分房板块当前为只读状态"
        allowed_hotels = [str(x).strip() for x in (account.get("allowed_hotels") or []) if str(x).strip()]
        if allowed_hotels:
            action = str(arguments.get("action") or "").strip().lower()
            payload = _parse_json_arg(arguments.get("payload_json") or arguments.get("payload"))
            if action in ("delete_hotel", "reorder_hotels", "undo", "remove_guest_from_all"):
                return "权限不足：单酒店账号不可执行全局酒店变更或整库撤回"
            if action in ("clear_unlocked", "clear_rooms") and str(payload.get("scope") or "") in ("day_all", "all_all"):
                return "权限不足：单酒店账号仅可清空本酒店未锁定房间"
            target_hid = str(payload.get("hotel_id") or "").strip()
            if action in ("save_hotel", "rough_assign", "lock_hotel_all", "clear_unlocked", "clear_rooms", "day_close", "close_day", "reopen_day", "update_hotel_fee", "transfer_guest_hotel", "add_one_room", "repack_room_type"):
                if target_hid and target_hid not in allowed_hotels:
                    return "权限不足：无权操作该酒店的房态数据"
                if action in ("save_hotel", "transfer_guest_hotel", "close_day", "reopen_day", "clear_unlocked", "rough_assign", "add_one_room", "repack_room_type") and not target_hid:
                    return "权限不足：必须指定已授权酒店"
            if action in ("assign_guests_hotel", "assign_hotel_batch"):
                if target_hid and target_hid not in allowed_hotels:
                    return "权限不足：仅可将人员划拨至已授权酒店或退回未分店"
            if storage is not None:
                try:
                    board = storage.get_logistics_board(task_id)
                    rooms_by_id = {r.get("room_id"): r for r in (board.get("rooms") or []) if isinstance(r, dict)}
                    stays_by_id = {s.get("stay_id"): s for s in (board.get("room_stays") or []) if isinstance(s, dict)}
                    hotels_by_id = {h.get("id"): h.get("name") for h in (board.get("hotels_config") or board.get("hotels") or []) if isinstance(h, dict)}
                    if action == "transfer_guest_hotel":
                        gid = str(payload.get("guest_id") or "").strip()
                        if gid:
                            for st in (board.get("room_stays") or []):
                                if not isinstance(st, dict) or st.get("guest_id") != gid:
                                    continue
                                rm = rooms_by_id.get(st.get("room_id") or "")
                                if not rm:
                                    continue
                                rm_hid = str(rm.get("hotel_id") or "")
                                if rm_hid and rm_hid not in allowed_hotels and (st.get("locked") or rm.get("locked")):
                                    hname = hotels_by_id.get(rm_hid) or rm.get("hotel_name") or "其他酒店"
                                    return f"调配受阻：该人员在「{hname}」已被锁房，请联系该酒店负责人解锁后再调入"
                    check_rids: list[str] = []
                    for rkey in ("room_id", "target_room_id", "room_a", "room_b"):
                        rv = str(payload.get(rkey) or "").strip()
                        if rv:
                            check_rids.append(rv)
                    if isinstance(payload.get("room_ids"), list):
                        check_rids.extend(str(x).strip() for x in payload["room_ids"] if str(x).strip())
                    sid_val = str(payload.get("stay_id") or "").strip()
                    if sid_val and sid_val in stays_by_id:
                        check_rids.append(str(stays_by_id[sid_val].get("room_id") or ""))
                    for crid in check_rids:
                        rm = rooms_by_id.get(crid)
                        if rm and str(rm.get("hotel_id") or "") not in allowed_hotels:
                            return "权限不足：无权操作其他酒店的房间"
                except Exception:
                    pass
        return None

    if name == "app_sync_master_live":
        err = _check_project_access(account, task_id)
        if err:
            return err
        if (args.get("force") or args.get("allow_mass_change")) and _perm_level(account, "trips") != "edit":
            return "权限不足：当前为只读状态，无法强制同步总表"
        if args.get("allow_mass_change") and account.get("allowed_hotels"):
            return "权限不足：仅全局管理员可确认大批量同步变动"
        return None

    if name == "app_resolve_backfill":
        err = _check_project_access(account, task_id)
        if err:
            return err
        if _perm_level(account, "trips") != "edit" or account.get("allowed_hotels"):
            return "权限不足：仅总表/全局管理员可确认回写记录"
        return None

    if name == "app_resolve_sync_alert":
        err = _check_project_access(account, task_id)
        if err:
            return err
        if _perm_level(account, "trips") != "edit":
            return "权限不足：航班信息板块当前为只读状态"
        return None

    if name == "app_archive_logistics_guests":
        err = _check_project_access(account, task_id)
        if err:
            return err
        if _perm_level(account, "trips") != "edit":
            return "权限不足：航班与名单管理当前为只读状态"
        if account.get("allowed_hotels"):
            return "权限不足：仅全局管理员可归档清理总表外人员"
        return None

    if name == "app_save_hotels_config":
        err = _check_project_access(account, task_id)
        if err:
            return err
        if _perm_level(account, "rooms") != "edit":
            return "权限不足：住宿分房板块当前为只读状态"
        if account.get("allowed_hotels"):
            return "权限不足：仅全局分房管理员可修改全部酒店结构"
        return None

    if name in (
        "app_human_update_logistics",
        "app_update_guest_attendance",
        "app_sync_trips_from_master",
        "app_select_flight_segment",
        "app_refresh_cached_flight",
        "app_apply_flight_templates",
        "app_approve_logistics_blue",
    ):
        err = _check_project_access(account, task_id)
        if err:
            return err
        if _perm_level(account, "trips") != "edit":
            return "权限不足：航班信息板块当前为只读状态"
        return None

    # Everything else (ALL AI tools, settings, local path, file picker, quick tasks, todos, playbooks, etc.)
    return f"权限不足：该操作（{name}）仅限本机管理员使用"


def _filter_logistics_board_for_account(board: dict[str, Any], account: dict[str, Any]) -> dict[str, Any]:
    allowed_hotels = [str(x).strip() for x in (account.get("allowed_hotels") or []) if str(x).strip()]
    if not allowed_hotels or not isinstance(board, dict):
        return board

    out = dict(board)
    all_hotels = [h for h in (board.get("hotels_config") or board.get("hotels") or []) if isinstance(h, dict)]
    all_rooms = [r for r in (board.get("rooms") or []) if isinstance(r, dict)]
    all_stays = [s for s in (board.get("room_stays") or []) if isinstance(s, dict)]

    hotel_name_map = {str(h.get("id") or ""): str(h.get("name") or "") for h in all_hotels if h.get("id")}
    rooms_by_id = {str(r.get("room_id") or ""): r for r in all_rooms if r.get("room_id")}

    # Track which guests have locked stays in OTHER hotels so UI can show clear conflict status
    other_locked: dict[str, str] = {}
    for st in all_stays:
        gid = str(st.get("guest_id") or "")
        rm = rooms_by_id.get(str(st.get("room_id") or ""))
        if not gid or not rm:
            continue
        rm_hid = str(rm.get("hotel_id") or "")
        if rm_hid and rm_hid not in allowed_hotels and (st.get("locked") or rm.get("locked")):
            other_locked[gid] = hotel_name_map.get(rm_hid) or str(rm.get("hotel_name") or "其他酒店")

    visible_hotels = [h for h in all_hotels if str(h.get("id") or "") in allowed_hotels]
    visible_rooms = [r for r in all_rooms if str(r.get("hotel_id") or "") in allowed_hotels]
    visible_room_ids = {str(r.get("room_id") or "") for r in visible_rooms}
    visible_stays = [s for s in all_stays if str(s.get("room_id") or "") in visible_room_ids]

    if "hotels_config" in board:
        out["hotels_config"] = visible_hotels
    if "hotels" in board:
        out["hotels"] = visible_hotels
    out["rooms"] = visible_rooms
    out["room_stays"] = visible_stays
    out["all_hotel_names"] = hotel_name_map
    out["other_hotel_locked_guests"] = other_locked
    out["restricted_hotel_ids"] = allowed_hotels
    if isinstance(board.get("master_reconcile"), dict):
        out["master_reconcile"] = {**board["master_reconcile"], "orphan_guests": [], "has_mismatch": False}

    for cf_key in ("hotel_cap_conflicts", "hotel_capacity_conflicts"):
        if isinstance(board.get(cf_key), list):
            out[cf_key] = [
                c for c in board[cf_key]
                if isinstance(c, dict) and str(c.get("hotel_id") or "") in allowed_hotels
            ]
    if isinstance(board.get("stay_conflicts"), list):
        out["stay_conflicts"] = [
            c for c in board["stay_conflicts"]
            if isinstance(c, dict) and (
                str(c.get("hotel_id") or "") in allowed_hotels
                or str(c.get("room_id") or "") in visible_room_ids
            )
        ]
    if isinstance(board.get("cancelled_occupied"), list):
        vis_hnames = {str(h.get("name") or "").strip() for h in visible_hotels if h.get("name")}
        filtered_co = []
        for item in board["cancelled_occupied"]:
            if not isinstance(item, dict):
                continue
            r_list = [
                r for r in (item.get("rooms") or [])
                if any(hn and str(r).startswith(hn) for hn in vis_hnames)
            ]
            t_list = list(item.get("transfers") or [])
            if r_list or t_list:
                filtered_co.append({**item, "rooms": r_list, "transfers": t_list})
        out["cancelled_occupied"] = filtered_co
    return out


def filter_lan_tool_result(
    name: str,
    result: dict[str, Any],
    account: dict[str, Any],
) -> dict[str, Any]:
    """Strip unauthorized projects, admin configs, and unauthorized hotel details."""
    sc = result.get("structuredContent")
    if not isinstance(sc, dict):
        return result

    if name == "app_get_state":
        allowed_projects = set(account.get("allowed_projects") or [])
        tasks_out = []
        for t in (sc.get("tasks") or []):
            if not isinstance(t, dict):
                continue
            if t.get("task_mode") == "dedicated" and not t.get("archived") and t.get("id") in allowed_projects:
                san = dict(t)
                san.pop("doorbell_cmd", None)
                san.pop("workspace_dir", None)
                tasks_out.append(san)
        filtered_sc = {
            "tasks": tasks_out,
            "playbooks": [],
            "templates": [],
            "prompt_optimizer": {},
            "distill_instruction": "",
            "quick_runner_online": False,
            "quick_runner_batch": {"count": 0, "max": 0, "rotated_count": 0},
            "due_reminders": [],
            "engine_mode": "agy",
            "data_dir": "",
        }
        return {**result, "structuredContent": filtered_sc}

    if "logistics_board" in sc and isinstance(sc.get("logistics_board"), dict):
        new_sc = dict(sc)
        new_sc["logistics_board"] = _filter_logistics_board_for_account(sc["logistics_board"], account)
        return {**result, "structuredContent": new_sc}

    return result


class _ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
    """Prevent Windows SO_REUSEADDR silent port-collision with already-bound processes."""

    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        super().server_bind()


class LocalWebBridge:
    """Thread-safe local & optional LAN HTTP server with RBAC enforcement."""

    def __init__(
        self,
        html_path: Path,
        tool_registry: dict[str, Callable[..., Any]],
        *,
        storage: Any = None,
        data_dir: Path | None = None,
        preferred_port: int = DEFAULT_WEB_PORT,
    ) -> None:
        self.html_path = Path(html_path)
        self.tool_registry = tool_registry
        self.storage = storage
        self.data_dir = Path(data_dir) if data_dir else None
        self.preferred_port = int(preferred_port)
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0
        self._bind_host: str = "127.0.0.1"
        self._secret_key: bytes = self._load_or_create_secret()

    def _load_or_create_secret(self) -> bytes:
        if self.data_dir is not None:
            secret_path = self.data_dir / ".lan_secret"
            try:
                if secret_path.exists():
                    raw = secret_path.read_text(encoding="utf-8").strip()
                    if len(raw) >= 32:
                        return raw.encode("utf-8")
                self.data_dir.mkdir(parents=True, exist_ok=True)
                new_sec = secrets.token_hex(32)
                secret_path.write_text(new_sec, encoding="utf-8")
                return new_sec.encode("utf-8")
            except Exception:
                pass
        return secrets.token_hex(32).encode("utf-8")

    def _sign_session(self, account_id: str) -> str:
        exp = int(time.time()) + SESSION_TTL_SEC
        payload = f"{account_id}.{exp}"
        sig = hmac.new(self._secret_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{payload}.{sig}"

    def _verify_session_token(self, token: str) -> str | None:
        try:
            parts = str(token or "").split(".")
            if len(parts) != 3:
                return None
            account_id, exp_s, sig = parts
            if int(exp_s) < int(time.time()):
                return None
            payload = f"{account_id}.{exp_s}"
            expected = hmac.new(self._secret_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expected):
                return None
            return account_id
        except Exception:
            return None

    def is_lan_enabled(self) -> bool:
        if self.storage is not None and hasattr(self.storage, "get_lan_access_config"):
            try:
                return bool(self.storage.get_lan_access_config().get("enabled", False))
            except Exception:
                pass
        return False

    @property
    def port(self) -> int:
        return self._port

    @property
    def bind_host(self) -> str:
        return self._bind_host

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}" if self._port else ""

    def get_lan_urls(self) -> list[str]:
        if not self._port:
            return []
        return [f"http://{ip}:{self._port}/" for ip in get_lan_ipv4_addresses()]

    def build_url(self, *, project_id: str = "", subtab: str = "") -> str:
        if not self._port:
            self.start()
        params: dict[str, str] = {}
        if project_id:
            params["project"] = project_id
        if subtab:
            params["tab"] = subtab
        qs = f"?{urlencode(params)}" if params else ""
        return f"http://127.0.0.1:{self._port}/{qs}"

    def reconfigure_bind(self, lan_enabled: bool) -> str:
        desired_host = "0.0.0.0" if lan_enabled else "127.0.0.1"
        if self._httpd is not None and self._bind_host == desired_host and self._port > 0:
            return self.base_url
        self.stop()
        return self.start(bind_host=desired_host)

    def start(self, *, bind_host: str | None = None) -> str:
        with self._lock:
            if self._httpd is not None and self._port > 0:
                return self.base_url

            target_host = bind_host or ("0.0.0.0" if self.is_lan_enabled() else "127.0.0.1")
            bridge = self

            class _Handler(BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"

                def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                    return

                def _is_loopback_client(self) -> bool:
                    ip = str(self.client_address[0] if self.client_address else "")
                    return ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

                def _resolve_session(self) -> dict[str, Any]:
                    is_local = self._is_loopback_client()
                    raw_cookie = self.headers.get("Cookie", "")
                    if raw_cookie and bridge.storage is not None:
                        c = SimpleCookie()
                        try:
                            c.load(raw_cookie)
                        except Exception:
                            pass
                        morsel = c.get(SESSION_COOKIE_NAME)
                        if morsel and morsel.value:
                            aid = bridge._verify_session_token(morsel.value)
                            if aid:
                                acc = bridge.storage.get_lan_account_by_id(aid)
                                if acc is not None:
                                    return {
                                        "authenticated": True,
                                        "is_local": is_local,
                                        "is_admin": False,
                                        "account": acc,
                                    }
                    if is_local:
                        return {
                            "authenticated": True,
                            "is_local": True,
                            "is_admin": True,
                            "account": None,
                        }
                    return {
                        "authenticated": False,
                        "is_local": False,
                        "is_admin": False,
                        "account": None,
                    }

                def _send_bytes(
                    self,
                    body: bytes,
                    content_type: str,
                    status: int = 200,
                    extra_headers: dict[str, str] | None = None,
                ) -> None:
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    if extra_headers:
                        for k, v in extra_headers.items():
                            self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(body)

                def _send_json(
                    self,
                    payload: dict[str, Any],
                    status: int = 200,
                    extra_headers: dict[str, str] | None = None,
                ) -> None:
                    raw = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
                    self._send_bytes(raw, "application/json; charset=utf-8", status=status, extra_headers=extra_headers)

                def _read_json_body(self) -> dict[str, Any] | None:
                    try:
                        length = int(self.headers.get("Content-Length", "0") or "0")
                    except Exception:
                        length = 0
                    raw = self.rfile.read(max(0, length)) if length > 0 else b"{}"
                    try:
                        obj = json.loads(raw.decode("utf-8"))
                        return obj if isinstance(obj, dict) else None
                    except Exception:
                        return None

                def _send_file_download(self, file_path: Path) -> None:
                    if not file_path.exists() or not file_path.is_file():
                        self._send_json({"error": "文件不存在"}, status=HTTPStatus.NOT_FOUND)
                        return
                    data = file_path.read_bytes()
                    ctype = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
                    encoded_name = quote(file_path.name)
                    self._send_bytes(
                        data,
                        ctype,
                        status=200,
                        extra_headers={
                            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
                        },
                    )

                def do_GET(self) -> None:
                    parsed = urlparse(self.path)
                    qs = parse_qs(parsed.query)

                    if parsed.path == "/api/health":
                        self._send_json({
                            "ok": True,
                            "mode": "standalone_web",
                            "port": bridge.port,
                            "bind_host": bridge.bind_host,
                            "lan_enabled": bridge.is_lan_enabled(),
                            "lan_urls": bridge.get_lan_urls(),
                            "data_dir": str(bridge.data_dir or "") if self._is_loopback_client() else "",
                            "tools": len(bridge.tool_registry),
                        })
                        return

                    if parsed.path == "/api/auth/me":
                        sess = self._resolve_session()
                        self._send_json({
                            "ok": True,
                            "authenticated": sess["authenticated"],
                            "is_local": sess["is_local"],
                            "is_admin": sess["is_admin"],
                            "lan_enabled": bridge.is_lan_enabled(),
                            "lan_urls": bridge.get_lan_urls() if sess["is_local"] else [],
                            "port": bridge.port,
                            "account": sess["account"],
                        })
                        return

                    if parsed.path == "/api/download/master":
                        sess = self._resolve_session()
                        if not sess["authenticated"]:
                            self._send_json({"error": "请先登录"}, status=HTTPStatus.UNAUTHORIZED)
                            return
                        task_id = str((qs.get("task_id") or [""])[0]).strip()
                        idx = 0
                        try:
                            idx = int((qs.get("index") or ["0"])[0])
                        except Exception:
                            idx = 0
                        if not sess["is_admin"]:
                            err = _check_project_access(sess["account"], task_id)
                            if err or _perm_level(sess["account"], "overview") == "none":
                                self._send_json({"error": err or "无权下载总表"}, status=HTTPStatus.FORBIDDEN)
                                return
                        if bridge.storage is None:
                            self._send_json({"error": "存储服务未就绪"}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                            return
                        task = bridge.storage.get_task(task_id)
                        if not task:
                            self._send_json({"error": "项目不存在"}, status=HTTPStatus.NOT_FOUND)
                            return
                        masters = [
                            t for t in (task.get("linked_tables") or [])
                            if isinstance(t, dict) and t.get("role") == "master" and t.get("path")
                        ]
                        if not masters and task.get("master_table_path"):
                            masters = [{"path": task["master_table_path"]}]
                        if not masters or idx < 0 or idx >= len(masters):
                            self._send_json({"error": "尚未绑定最新总表"}, status=HTTPStatus.NOT_FOUND)
                            return
                        self._send_file_download(Path(str(masters[idx]["path"])))
                        return

                    if parsed.path == "/api/download/export":
                        sess = self._resolve_session()
                        if not sess["authenticated"]:
                            self._send_json({"error": "请先登录"}, status=HTTPStatus.UNAUTHORIZED)
                            return
                        task_id = str((qs.get("task_id") or [""])[0]).strip()
                        kind = str((qs.get("kind") or "all")[0]).strip().lower()
                        if not sess["is_admin"]:
                            err = _check_project_access(sess["account"], task_id)
                            sub = "rooms" if kind == "rooms" else ("transfers" if kind == "transfers" else "trips")
                            if err or _perm_level(sess["account"], sub) == "none":
                                self._send_json({"error": err or "无权导出该板块数据"}, status=HTTPStatus.FORBIDDEN)
                                return
                        if bridge.storage is None:
                            self._send_json({"error": "存储服务未就绪"}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                            return
                        try:
                            exp_allowed = None
                            if not sess["is_admin"] and kind == "rooms":
                                ah = [str(x).strip() for x in ((sess["account"] or {}).get("allowed_hotels") or []) if str(x).strip()]
                                if ah:
                                    exp_allowed = ah
                            exp_res = bridge.storage.export_logistics_excel(task_id, kind=kind, allowed_hotel_ids=exp_allowed)
                            out_path = str(exp_res.get("path") or (exp_res.get("exported_paths") or [""])[0] or "")
                            if not out_path:
                                self._send_json({"error": "导出文件路径为空"}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                                return
                            self._send_file_download(Path(out_path))
                        except Exception as exc:
                            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                        return

                    if parsed.path in ("/", "/index.html", "/app.html"):
                        if not bridge.html_path.exists():
                            self._send_bytes(
                                "工作台前端未构建，请先在 ui 目录执行 node build.mjs".encode("utf-8"),
                                "text/plain; charset=utf-8",
                                status=HTTPStatus.NOT_FOUND,
                            )
                            return
                        html = bridge.html_path.read_text(encoding="utf-8")
                        inject = "<script>window.__ZYWOO_STANDALONE_WEB__=true;</script>"
                        if "</head>" in html:
                            html = html.replace("</head>", f"{inject}\n</head>", 1)
                        else:
                            html = inject + html
                        self._send_bytes(html.encode("utf-8"), "text/html; charset=utf-8", status=200)
                        return

                    self._send_json({"error": "not_found"}, status=HTTPStatus.NOT_FOUND)

                def do_POST(self) -> None:
                    parsed = urlparse(self.path)

                    if parsed.path == "/api/auth/login":
                        req = self._read_json_body()
                        if req is None or bridge.storage is None:
                            self._send_json({"ok": False, "error": "登录请求无效"}, status=HTTPStatus.BAD_REQUEST)
                            return
                        if not self._is_loopback_client() and not bridge.is_lan_enabled():
                            self._send_json({"ok": False, "error": "局域网共享已关闭"}, status=HTTPStatus.FORBIDDEN)
                            return
                        uname = str(req.get("username") or "").strip()
                        pw = str(req.get("password") or "")
                        acc = bridge.storage.verify_lan_account(uname, pw)
                        if not acc:
                            self._send_json({"ok": False, "error": "账号或口令错误，或账号已停用"}, status=HTTPStatus.UNAUTHORIZED)
                            return
                        tok = bridge._sign_session(acc["id"])
                        cookie_hdr = f"{SESSION_COOKIE_NAME}={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL_SEC}"
                        self._send_json({"ok": True, "account": acc}, status=200, extra_headers={"Set-Cookie": cookie_hdr})
                        return

                    if parsed.path == "/api/auth/preview":
                        if not self._is_loopback_client() or bridge.storage is None:
                            self._send_json({"ok": False, "error": "仅本机管理员可预览协作者视图"}, status=HTTPStatus.FORBIDDEN)
                            return
                        req = self._read_json_body() or {}
                        aid = str(req.get("account_id") or "").strip()
                        acc = bridge.storage.get_lan_account_by_id(aid)
                        if not acc:
                            self._send_json({"ok": False, "error": "账号不存在或已停用"}, status=HTTPStatus.NOT_FOUND)
                            return
                        tok = bridge._sign_session(acc["id"])
                        cookie_hdr = f"{SESSION_COOKIE_NAME}={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL_SEC}"
                        self._send_json({"ok": True, "account": acc}, status=200, extra_headers={"Set-Cookie": cookie_hdr})
                        return

                    if parsed.path == "/api/auth/logout":
                        cookie_hdr = f"{SESSION_COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
                        self._send_json({"ok": True}, status=200, extra_headers={"Set-Cookie": cookie_hdr})
                        return

                    if parsed.path != "/api/tool":
                        self._send_json({"error": "not_found"}, status=HTTPStatus.NOT_FOUND)
                        return

                    sess = self._resolve_session()
                    if not sess["authenticated"]:
                        self._send_json(_err_payload("请先登录协作者账号"), status=HTTPStatus.UNAUTHORIZED)
                        return

                    req = self._read_json_body()
                    if req is None:
                        self._send_json(_err_payload("请求 JSON 格式无效"), status=HTTPStatus.BAD_REQUEST)
                        return

                    name = str(req.get("name") or "").strip()
                    arguments = req.get("arguments") if isinstance(req.get("arguments"), dict) else {}

                    if not sess["is_admin"]:
                        deny_msg = authorize_lan_tool_call(name, arguments, sess["account"], storage=bridge.storage)
                        if deny_msg:
                            self._send_json(_err_payload(deny_msg), status=200)
                            return

                    result = invoke_registered_tool(bridge.tool_registry, name, arguments)
                    if not sess["is_admin"]:
                        result = filter_lan_tool_result(name, result, sess["account"])
                    self._send_json(result, status=200)

            httpd: ThreadingHTTPServer | None = None
            candidates: list[int] = []
            if self.preferred_port > 0:
                candidates.extend(range(self.preferred_port, min(self.preferred_port + 11, 65535)))
            candidates.append(0)
            for cand_port in candidates:
                try:
                    httpd = _ExclusiveThreadingHTTPServer((target_host, cand_port), _Handler)
                    break
                except OSError:
                    if cand_port == 0:
                        raise
            assert httpd is not None
            self._httpd = httpd
            self._port = int(httpd.server_address[1])
            self._bind_host = target_host
            self._thread = threading.Thread(
                target=httpd.serve_forever,
                kwargs={"poll_interval": 0.25},
                name="zywoo-local-web-bridge",
                daemon=True,
            )
            self._thread.start()
            return self.base_url

    def open_in_browser(self, *, project_id: str = "", subtab: str = "") -> str:
        url = self.build_url(project_id=project_id, subtab=subtab)
        try:
            webbrowser.open(url)
        except Exception:
            pass
        return url

    def stop(self) -> None:
        with self._lock:
            if self._httpd is not None:
                try:
                    self._httpd.shutdown()
                    self._httpd.server_close()
                except Exception:
                    pass
                self._httpd = None
                self._port = 0
                self._thread = None

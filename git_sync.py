"""Auto-sync local scan outputs and paper trading bot ledgers to Git/GitHub."""

from __future__ import annotations

from pathlib import Path
import os
import subprocess
import threading
from typing import Any, Dict, List

from data_provider import now_ict

_GIT_LOCK = threading.Lock()

BOT_DATA_FILES = [
    "paper_trading/live_ledger.json",
    "paper_trading/live_trades.csv",
    "paper_trading/live_actions.csv",
    "paper_trading/w1c_ledger.json",
    "paper_trading/w1c_trades.csv",
    "paper_trading/w1c_actions.csv",
]


def _run_git(args: List[str], cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    """Run a git command in cwd without opening a console window on Windows."""
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def sync_scan_and_bot_to_git(
    base_dir: Path,
    scan_date: str,
    scan_mode: str = "auto",
) -> Dict[str, Any]:
    """Stage outputs/ & paper_trading/, commit if changed, merge origin (-X ours), and push."""
    ts_ict = now_ict().strftime("%Y-%m-%d %H:%M:%S ICT")
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return {
            "ok": True,
            "pushed": False,
            "committed": False,
            "timestamp_ict": ts_ict,
            "message": "Skipped git push during pytest",
        }
    with _GIT_LOCK:
        try:
            rev = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], base_dir, timeout=15)
            if rev.returncode != 0:
                return {
                    "ok": False,
                    "pushed": False,
                    "committed": False,
                    "timestamp_ict": ts_ict,
                    "message": f"Không phải git repository: {rev.stderr.strip()}",
                }
            branch = (rev.stdout or "main").strip() or "main"

            paths_to_add: List[str] = []
            for rel in BOT_DATA_FILES:
                if (base_dir / rel).exists():
                    paths_to_add.append(rel)
            if (base_dir / "outputs").exists():
                paths_to_add.append("outputs")

            if not paths_to_add:
                return {
                    "ok": True,
                    "pushed": False,
                    "committed": False,
                    "branch": branch,
                    "timestamp_ict": ts_ict,
                    "message": "Không có file dữ liệu nào để đồng bộ git.",
                }

            add_res = _run_git(["add", "--", *paths_to_add], base_dir, timeout=30)
            if add_res.returncode != 0:
                return {
                    "ok": False,
                    "pushed": False,
                    "committed": False,
                    "branch": branch,
                    "timestamp_ict": ts_ict,
                    "message": f"Lỗi git add: {add_res.stderr.strip()}",
                }

            diff_res = _run_git(["diff", "--cached", "--quiet"], base_dir, timeout=15)
            committed = False
            if diff_res.returncode == 1:
                msg = f"chore(local-sync): cap nhat du lieu quet & bot giao dich ({scan_date} {scan_mode})"
                c_res = _run_git(["commit", "-m", msg], base_dir, timeout=30)
                if c_res.returncode != 0:
                    return {
                        "ok": False,
                        "pushed": False,
                        "committed": False,
                        "branch": branch,
                        "timestamp_ict": ts_ict,
                        "message": f"Lỗi git commit: {(c_res.stderr or c_res.stdout).strip()}",
                    }
                committed = True

            # Sync with origin without overwriting local scan/bot data (-X ours)
            _run_git(["fetch", "origin", branch], base_dir, timeout=45)
            ahead_behind = _run_git(["rev-list", "--left-right", "--count", f"HEAD...origin/{branch}"], base_dir, timeout=15)
            behind_cnt = 0
            ahead_cnt = 0
            if ahead_behind.returncode == 0:
                parts = ahead_behind.stdout.strip().split()
                if len(parts) == 2:
                    ahead_cnt, behind_cnt = int(parts[0]), int(parts[1])

            if behind_cnt > 0:
                m_res = _run_git(["merge", "--no-edit", "-X", "ours", f"origin/{branch}"], base_dir, timeout=45)
                if m_res.returncode != 0:
                    _run_git(["merge", "--abort"], base_dir, timeout=15)
                    return {
                        "ok": False,
                        "pushed": False,
                        "committed": committed,
                        "branch": branch,
                        "timestamp_ict": ts_ict,
                        "message": f"Lỗi merge origin/{branch}: {(m_res.stderr or m_res.stdout).strip()}",
                    }
                ahead_cnt += 1

            pushed = False
            if committed or ahead_cnt > 0:
                p_res = _run_git(["push", "origin", f"HEAD:{branch}"], base_dir, timeout=60)
                if p_res.returncode != 0:
                    return {
                        "ok": False,
                        "pushed": False,
                        "committed": committed,
                        "branch": branch,
                        "timestamp_ict": ts_ict,
                        "message": f"Lỗi git push: {(p_res.stderr or p_res.stdout).strip()}",
                    }
                pushed = True

            head_res = _run_git(["rev-parse", "--short", "HEAD"], base_dir, timeout=15)
            commit_hash = head_res.stdout.strip() if head_res.returncode == 0 else ""

            if pushed:
                note = f"Đã push dữ liệu quét & bot giao dịch lên origin/{branch} ({commit_hash})"
            else:
                note = f"Dữ liệu git đã mới nhất trên origin/{branch} ({commit_hash})"

            return {
                "ok": True,
                "pushed": pushed,
                "committed": committed,
                "branch": branch,
                "commit": commit_hash,
                "timestamp_ict": ts_ict,
                "message": note,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "pushed": False,
                "committed": False,
                "timestamp_ict": ts_ict,
                "message": f"Lỗi đồng bộ git: {exc}",
            }

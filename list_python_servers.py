"""현재 실행 중인 Python 서버 목록을 보여주고, 각 서버가 어떤 프로젝트인지 주석으로 표시합니다.

사용법:
    python list_python_servers.py          # Python 프로세스 중 포트를 열고 있는 서버만
    python list_python_servers.py --all    # 포트를 열지 않은 Python 프로세스도 포함

psutil이 설치되어 있으면 사용하고, 없으면 Windows PowerShell(CIM)로 정보를 수집합니다.
    pip install psutil   (선택)
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

PY_NAME_RE = re.compile(r"^(python|pythonw|py)(\d+(\.\d+)?)?(\.exe)?$", re.IGNORECASE)
# 실행 파일 이름은 python이 아니지만 Python 서버인 경우 (예: uvicorn.exe, gunicorn)
PY_LAUNCHER_RE = re.compile(
    r"^(uvicorn|gunicorn|hypercorn|daphne|flask|streamlit|jupyter.*|celery|waitress-serve)(\.exe)?$",
    re.IGNORECASE,
)


@dataclass
class ProcInfo:
    pid: int
    name: str
    cmdline: list[str]
    cwd: str | None = None
    ports: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# 프로세스 수집
# ---------------------------------------------------------------------------
def collect_with_psutil() -> list[ProcInfo]:
    import psutil  # type: ignore

    listen: dict[int, list[str]] = {}
    try:
        for c in psutil.net_connections(kind="inet"):
            if c.status == psutil.CONN_LISTEN and c.pid:
                listen.setdefault(c.pid, []).append(f"{c.laddr.ip}:{c.laddr.port}")
    except (psutil.AccessDenied, PermissionError):
        pass

    result = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        name = p.info["name"] or ""
        if not (PY_NAME_RE.match(name) or PY_LAUNCHER_RE.match(name)):
            continue
        try:
            cwd = p.cwd()
        except Exception:
            cwd = None
        result.append(
            ProcInfo(
                pid=p.info["pid"],
                name=name,
                cmdline=p.info["cmdline"] or [],
                cwd=cwd,
                ports=sorted(set(listen.get(p.info["pid"], []))),
            )
        )
    return result


def collect_with_powershell() -> list[ProcInfo]:
    if os.name != "nt":
        raise RuntimeError("psutil이 없으면 Windows에서만 동작합니다. `pip install psutil` 후 다시 실행하세요.")

    script = r"""
$procs = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^(python|pythonw|py)(\d+(\.\d+)?)?\.exe$' -or
    $_.Name -match '^(uvicorn|gunicorn|hypercorn|daphne|flask|streamlit|jupyter.*|celery|waitress-serve)\.exe$'
}
$out = foreach ($p in $procs) {
    $ports = @(Get-NetTCPConnection -OwningProcess $p.ProcessId -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { "$($_.LocalAddress):$($_.LocalPort)" })
    [pscustomobject]@{ pid = $p.ProcessId; name = $p.Name; cmd = $p.CommandLine; ports = $ports }
}
ConvertTo-Json -InputObject @($out) -Depth 3 -Compress
"""
    raw = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout.strip()
    if not raw:
        return []
    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]

    result = []
    for d in data:
        cmd = d.get("cmd") or ""
        result.append(
            ProcInfo(
                pid=int(d["pid"]),
                name=d.get("name") or "",
                cmdline=split_cmdline(cmd),
                cwd=None,  # PowerShell로는 작업 폴더를 얻을 수 없음
                ports=sorted(set(d.get("ports") or [])),
            )
        )
    return result


def split_cmdline(cmd: str) -> list[str]:
    """Windows 명령줄 문자열을 대략적으로 인자 리스트로 분리."""
    return [a.strip('"') for a in re.findall(r'"[^"]*"|\S+', cmd)]


def collect() -> list[ProcInfo]:
    try:
        procs = collect_with_psutil()
    except ImportError:
        procs = collect_with_powershell()
    me = os.getpid()
    return [p for p in procs if p.pid != me]


# ---------------------------------------------------------------------------
# 프로젝트 / 서버 종류 추정
# ---------------------------------------------------------------------------
def find_script(args: list[str]) -> str | None:
    """명령줄에서 실행 대상 .py 파일 경로를 찾는다."""
    for a in args[1:]:
        if a.lower().endswith(".py"):
            return a
    return None


def find_module(args: list[str]) -> str | None:
    """`python -m 모듈` 형태라면 모듈 이름을 돌려준다."""
    for i, a in enumerate(args):
        if a == "-m" and i + 1 < len(args):
            return args[i + 1]
    return None


def guess_kind(p: ProcInfo) -> str:
    text = " ".join(p.cmdline).lower()
    exe = Path(p.name).stem.lower()
    module = (find_module(p.cmdline) or "").lower()
    checks = [
        ("uvicorn", "FastAPI/ASGI (uvicorn)"),
        ("gunicorn", "WSGI (gunicorn)"),
        ("hypercorn", "ASGI (hypercorn)"),
        ("daphne", "ASGI (daphne)"),
        ("streamlit", "Streamlit 앱"),
        ("jupyter", "Jupyter"),
        ("ipykernel", "Jupyter 커널"),
        ("celery", "Celery 워커"),
        ("waitress", "WSGI (waitress)"),
        ("http.server", "정적 파일 서버 (http.server)"),
        ("flask", "Flask 앱"),
        ("manage.py", "Django 앱"),
        ("gradio", "Gradio 앱"),
    ]
    for key, label in checks:
        if key in exe or key == module or key in text:
            return label
    return "Python 프로세스"


def guess_project(p: ProcInfo) -> str:
    script = find_script(p.cmdline)
    base: Path | None = None
    if script:
        sp = Path(script)
        if not sp.is_absolute() and p.cwd:
            sp = Path(p.cwd) / sp
        base = sp.parent
    elif p.cwd:
        base = Path(p.cwd)

    if base is None:
        return "프로젝트 폴더를 알 수 없음 (psutil 설치 시 작업 폴더 확인 가능)"

    # 상위로 올라가며 프로젝트 루트 표식을 찾는다
    markers = (".git", "pyproject.toml", "requirements.txt", "setup.py", "manage.py", ".venv", "venv")
    root = base
    for cand in [base, *base.parents]:
        if any((cand / m).exists() for m in markers):
            root = cand
            break
    return f"{root.name}  ({root})"


# ---------------------------------------------------------------------------
# 출력
# ---------------------------------------------------------------------------
def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    show_all = "--all" in sys.argv[1:]
    procs = collect()
    servers = procs if show_all else [p for p in procs if p.ports]

    if not servers:
        print("실행 중인 Python 서버가 없습니다.")
        others = [p for p in procs if not p.ports]
        if others and not show_all:
            print(f"(포트를 열지 않은 Python 프로세스 {len(others)}개 있음 — --all 옵션으로 확인)")
        return

    print(f"실행 중인 Python {'프로세스' if show_all else '서버'}: {len(servers)}개\n")
    for p in sorted(servers, key=lambda x: x.pid):
        ports = ", ".join(p.ports) if p.ports else "-"
        cmd = " ".join(p.cmdline)
        if len(cmd) > 120:
            cmd = cmd[:117] + "..."
        print(f"PID {p.pid:<7} 포트 {ports:<22} # {guess_kind(p)} — 프로젝트: {guess_project(p)}")
        print(f"    명령: {cmd}")
        print()


if __name__ == "__main__":
    main()

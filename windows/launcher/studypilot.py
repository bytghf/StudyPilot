"""StudyPilot 本机启停。每个源码目录拥有独立的 Windows 事件和作业对象。"""
from __future__ import annotations

import argparse
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import os
import runpy
from pathlib import Path
import shutil
import socket
import subprocess as sp
import sys
import threading
import time
import uuid

try:
    import win32api
    import win32con
    import win32event
    import win32job
    import winerror
except ImportError:
    sys.exit("项目虚拟环境缺少 pywin32，请在 VS Code 中修复项目依赖。")

ROOT = Path(__file__).resolve().parents[1]
child_environment = runpy.run_path(str(ROOT / ".vscode/study_environment.py"))["child_environment"]
WEB = ROOT / "web"
TEST_ID = os.environ.get("STUDYPILOT_TEST_ID", "")
REPORT = ROOT.parent / "data" / "launcher01" / ("测试状态.txt" if TEST_ID else "运行状态.txt")
NAME = "Local\\StudyPilot-" + sha256((str(ROOT).casefold() + TEST_ID).encode()).hexdigest()[:24]
HOST = "127.0.0.1"
API, UI = 8002, 3783
URL = f"http://{HOST}:{UI}/chat"
LIMIT = 210
HIDDEN = sp.CREATE_NO_WINDOW
STOP, READY = NAME + "-stop", NAME + "-ready"


def opened(name: str, access: int = win32con.SYNCHRONIZE):
    try:
        return win32event.OpenEvent(access, False, name)
    except win32api.error as exc:
        if exc.winerror == winerror.ERROR_FILE_NOT_FOUND:
            return None
        raise


def running() -> bool:
    return opened(STOP) is not None


def stopping(event, ms=0) -> bool:
    return win32event.WaitForSingleObject(event, ms) == win32event.WAIT_OBJECT_0


def ready() -> bool:
    event = opened(READY)
    return event is not None and stopping(event)


def message(text):
    # 只记录本地启停结果，不保存服务输出、用户内容、密钥或命令行。
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n", encoding="utf-8-sig")


def last_message():
    try:
        return REPORT.read_text(encoding="utf-8-sig").strip()
    except OSError:
        return "未取得启动记录，请检查项目目录和虚拟环境。"


def busy(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, port))
        except OSError:
            return True
    return False


def healthy(port, path, timeout=2):
    # 直接访问回环地址，不使用系统代理，也不跟随重定向。
    conn = HTTPConnection(HOST, port, timeout=timeout)
    try:
        conn.request("GET", path)
        with conn.getresponse() as response:
            return response.status == 200 and bool(response.read(1))
    except (OSError, HTTPException):
        return False
    finally:
        conn.close()


def current_backend(port=API):
    """只检查本机接口声明，不打开正式学习库，也不发送用户资料。"""
    conn = HTTPConnection(HOST, port, timeout=6)
    try:
        conn.request("GET", "/openapi.json")
        with conn.getresponse() as response:
            if response.status != 200:
                return None
            spec = json.loads(response.read(12 * 1024**2))
        path = "/api/question-notebook/practice/papers/compose"
        post = spec["paths"].get(path, {}).get("post")
        if not post:
            return False
        body = post["requestBody"]["content"]["application/json"]["schema"]
        if "$ref" in body:
            body = spec["components"]["schemas"][body["$ref"].rsplit("/", 1)[-1]]
        fields = body["properties"]
        return ({"edition", "difficulty", "prefer_questions", "include_sections"} <= fields.keys()
                and spec["paths"].get("/api/question-notebook/practice/question-memory", {})
                .get("get", {}).get("x-study-rounds") is True
                and spec["paths"].get("/api/question-notebook/practice/question-memory", {})
                .get("get", {}).get("x-chat-deepseek") is True
                and {"adaptive", "fullmath", "full408"} <= set(fields["focus"]["enum"]))
    except (OSError, HTTPException, KeyError, AttributeError, ValueError, TypeError):
        return None
    finally:
        conn.close()


def own_children():
    # 在派生子进程前将本进程加入私有作业。父进程退出时，Windows 同步回收整棵进程树。
    job = win32job.CreateJobObject(None, NAME + "-" + uuid.uuid4().hex)
    kind = win32job.JobObjectExtendedLimitInformation
    info = win32job.QueryInformationJobObject(job, kind)
    info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, kind, info)
    win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
    # 唯一句柄由操作系统在进程退出时关闭，避免提前析构连带终止管理器自身。
    job.Detach()


# Keep the serving build intact until the alternative slot completes successfully.
WEB_SLOTS = (".next-sp-a", ".next-sp-b")
WEB_FILES = ("BUILD_ID", "routes-manifest.json", "prerender-manifest.json",
             "required-server-files.json", "server/app-paths-manifest.json")


def web_release(root=WEB):
    valid = []
    for slot in WEB_SLOTS:
        folder = root / slot
        marker = folder / "studypilot.ready"
        try:
            if (not (folder / "lock").exists()
                    and all((folder / name).is_file() for name in WEB_FILES)
                    and (folder / "static/chunks").is_dir()
                    and marker.read_bytes() == (folder / "BUILD_ID").read_bytes()
                    and marker.stat().st_size):
                valid.append((marker.stat().st_mtime_ns, slot))
        except OSError:
            continue
    return max(valid)[1] if valid else None


def current_web(port=UI):
    """Compare the running Next asset to the selected build without reading study data."""
    slot = web_release()
    if not slot:
        return False
    folder = WEB / slot
    connection = HTTPConnection(HOST, port, timeout=6)
    try:
        build_id = (folder / "BUILD_ID").read_text("ascii").strip()
        if not build_id.replace("-", "").replace("_", "").isalnum():
            return False
        expected = (folder / "static" / build_id / "_buildManifest.js").read_bytes()
        connection.request("GET", f"/_next/static/{build_id}/_buildManifest.js")
        with connection.getresponse() as response:
            return response.status == 200 and response.read(len(expected) + 1) == expected
    except (OSError, ValueError, HTTPException):
        return False
    finally:
        connection.close()


def web_env(env, slot):
    api_url = f"http://{HOST}:{API}"
    return dict(child_environment(ROOT.parent, env), NODE_ENV="production", STUDYPILOT_LOCAL_BUILD="1",
                DEEPTUTOR_HOME=str(ROOT), BACKEND_PORT=str(API), FRONTEND_PORT=str(UI),
                DEEPTUTOR_NEXT_DIST_DIR=slot, DEEPTUTOR_API_BASE_URL=api_url,
                NEXT_PUBLIC_API_BASE=api_url, NEXT_PUBLIC_API_BASE_EXTERNAL=api_url,
                NEXT_TELEMETRY_DISABLED="1", NEXT_TRACE_UPLOAD_DISABLED="1")


def build_web():
    # The asset copy step also updates shared public/ files. Build only when idle.
    if busy(UI):
        print("请先关闭 StudyPilot 再更新网页。")
        return 1
    slot = WEB_SLOTS[1] if web_release() == WEB_SLOTS[0] else WEB_SLOTS[0]
    folder = WEB / slot
    marker = folder / "studypilot.ready"
    marker.unlink(missing_ok=True)
    node = shutil.which("node.exe")
    if not node or sp.call([node, "scripts/build.mjs"], cwd=WEB,
                           env=web_env(os.environ, slot), creationflags=HIDDEN):
        print("网页更新失败，原先可用的版本已保留。")
        return 1
    marker.write_bytes((folder / "BUILD_ID").read_bytes())
    if web_release() != slot:
        marker.unlink(missing_ok=True)
        print("网页构建不完整，原先可用的版本已保留。")
        return 1
    print("网页更新完成，正常启动 StudyPilot 即可。")
    return 0


def start_web(node, env, stop, slot):
    assets = ("public/pdfjs/cmaps", "public/pdfjs/wasm", "public/katex/katex.min.js",
              "public/katex/katex.min.css", "public/katex/fonts", "public/katex/contrib/auto-render.min.js")
    if any(not (WEB / path).exists() for path in assets):
        sp.run([node, "scripts/copy-pdfjs-assets.mjs"], cwd=WEB, env=env, check=True,
               stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=45,
               creationflags=HIDDEN)
    if stopping(stop):
        return None
    return sp.Popen([node, "node_modules/next/dist/bin/next", "start",
                     "--hostname", HOST, "--port", str(UI)],
                    cwd=WEB, env=web_env(env, slot), stdin=sp.PIPE, stdout=sp.DEVNULL, stderr=sp.DEVNULL,
                    creationflags=HIDDEN)


def supervise():
    stop = win32event.CreateEvent(None, True, False, STOP)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        return 0
    started = win32event.CreateEvent(None, True, False, READY)
    backend = frontend = None
    stage = "检查本机环境"
    try:
        message("正在检查本机环境。")
        own_children()
        node = shutil.which("node.exe")
        if not node or not (WEB / "node_modules/next/dist/bin/next").is_file():
            raise RuntimeError("未找到 Node.js 或前端依赖，请在 VS Code 中检查安装。")
        slot = web_release()
        if not slot:
            raise RuntimeError("未找到完整的本机网页，请先双击更新StudyPilot网页.cmd。")
        for port in (API, UI):
            if busy(port):
                raise RuntimeError(f"端口 {port} 已占用或不可用。请检查已有服务，未关闭其他程序。")
        api_url = f"http://{HOST}:{API}"
        env = dict(child_environment(ROOT.parent), DEEPTUTOR_HOME=str(ROOT), PYTHONUTF8="1",
                   BACKEND_PORT=str(API), FRONTEND_PORT=str(UI),
                   DEEPTUTOR_API_BASE_URL=api_url, NEXT_PUBLIC_API_BASE=api_url,
                   NEXT_PUBLIC_API_BASE_EXTERNAL=api_url, NEXT_TELEMETRY_DISABLED="1",
                   NEXT_TRACE_UPLOAD_DISABLED="1", DEEPTUTOR_VERSION_CHECK_ENABLED="0")
        stage = "启动后端"
        backend = sp.Popen([sys.executable, "-B", "-X", "utf8", "-m", "deeptutor_cli.main",
                            "serve", "--host", HOST, "--port", str(API)],
                           cwd=ROOT, env=dict(env, DEEPTUTOR_DESKTOP_STOP_ON_STDIN_CLOSE="1",
                                               CHAT_PRIOR_IMAGE_REINJECT_MAX="0"),
                           stdin=sp.PIPE, stdout=sp.DEVNULL, stderr=sp.DEVNULL, creationflags=HIDDEN)
        stage = "启动前端"
        frontend = start_web(node, env, stop, slot)
        if frontend is None:
            message("已取消启动。")
            return 0
        stage = "等待网页和后端就绪"
        message("正在加载预编译网页和后端。")
        deadline = time.monotonic() + LIMIT
        web_ok = threading.Event()

        def load_chat():
            # 单独预热首次编译，避免阻塞关闭指令。
            while not stopping(stop, 500):
                if healthy(UI, "/chat", LIMIT):
                    web_ok.set()
                    return

        threading.Thread(target=load_chat, daemon=True).start()
        while not stopping(stop, 350):
            for label, child in (("后端", backend), ("前端", frontend)):
                if child.poll() is not None:
                    raise RuntimeError(f"{label}异常退出，代码 {child.returncode}。可用 VS Code 单独启动该服务查看详情。")
            if stopping(started):
                continue
            if web_ok.is_set() and healthy(API, "/health/ready"):
                win32event.SetEvent(started)
                message(f"已就绪。预编译网页 {URL} ，后端 {api_url} 。")
            elif time.monotonic() >= deadline:
                target = "后端" if web_ok.is_set() else "网页"
                raise RuntimeError(f"{target}在 {LIMIT} 秒内未就绪，已取消本次启动。")
        message("正在关闭本次启动的服务。")
    except RuntimeError as exc:
        message(str(exc))
        return 1
    except Exception as exc:
        message(f"{stage}失败。错误类型 {type(exc).__name__}，系统代码 {getattr(exc, 'winerror', None)}。")
        return 1
    finally:
        win32event.ResetEvent(started)
        for proc in (frontend, backend):
            if proc is not None:
                proc.stdin.close()
        if backend is not None:
            try:
                backend.wait(timeout=10)
            except sp.TimeoutExpired:
                pass  # 作业对象负责回收仍未退出的子进程。
    message("已关闭本次启动的服务。")
    return 0


def stop_services():
    event = opened(STOP, win32con.EVENT_MODIFY_STATE)
    if event is None:
        print("当前没有通过一键启动管理的服务。")
        return 0
    win32event.SetEvent(event)
    event.Close()
    deadline = time.monotonic() + 65
    while running() and time.monotonic() < deadline:
        time.sleep(.2)
    if running():
        print("关闭仍在进行，请稍后再检查。")
        return 1
    for _ in range(30):
        if not busy(API) and not busy(UI):
            print("StudyPilot 已关闭。")
            return 0
        time.sleep(.15)
    print("管理器已退出，但端口仍不可用。未尝试结束其他进程。")
    return 1


def change_state(action):
    if action in ("stop", "restart"):
        result = stop_services()
        if result or action == "stop":
            return result
    if not running():
        print("正在启动 StudyPilot，首次加载请稍候。", flush=True)
        worker = sp.Popen([sys.executable, "-I", "-B", "-X", "utf8", __file__, "_run"],
                          env=child_environment(ROOT.parent),
                          cwd=ROOT, stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL,
                          creationflags=HIDDEN)
        for _ in range(100):
            if running() or worker.poll() is not None:
                break
            time.sleep(.1)
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "stop", "status", "restart", "check", "build-web", "_run"))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if args.action == "_run":
        return supervise()
    if args.action == "check":
        current = current_backend()
        if current:
            if not current_web():
                print("后台已更新，网页尚未切到对应的预编译版。请等任务结束后重启 StudyPilot。")
                return 1
            print("已加载预编译网页，支持 DeepSeek 答疑、学情整理和模拟组卷。")
        elif current is False:
            print("后端运行的是旧版。请保存任务，待空闲后双击项目里的「重启StudyPilot.cmd」，再刷新网页。")
        else:
            print("暂时无法核对本机接口。请确认启动完成后重试。")
        return 0 if current else 1
    if args.action == "status":
        try:
            managed = running()
            started = ready() if managed else False
        except win32api.error as exc:
            if exc.winerror != winerror.ERROR_ACCESS_DENIED:
                raise
            # 不同安全上下文仅查询回环服务，不尝试控制其他会话的进程。
            if healthy(API, "/health/ready") and healthy(UI, "/chat", timeout=20):
                print(f"网页与后端可访问。当前进程无权读取启动器状态，无法确认进程归属。{URL}")
                return 0
            print("当前进程无权读取启动器状态，网页或后端尚未响应。")
            return 1
        print(last_message() if managed else "未启动。")
        return 0 if started and healthy(API, "/health/ready") and healthy(UI, "/chat", timeout=20) else 1
    # 只串行管理进程的创建与关闭。等待服务就绪时允许用户随时取消。
    lock = win32event.CreateMutex(None, False, NAME + "-command")
    if win32event.WaitForSingleObject(lock, 80000) == win32event.WAIT_TIMEOUT:
        print("另一个启停操作仍在进行，请稍后再试。")
        return 1
    try:
        if args.action == "build-web":
            return build_web()
        result = change_state(args.action)
        if result is not None:
            return result
    finally:
        win32event.ReleaseMutex(lock)
    deadline = time.monotonic() + LIMIT + 55
    while running() and time.monotonic() < deadline:
        if ready() and healthy(API, "/health/ready") and healthy(UI, "/chat", 8) and ready():
            print(f"StudyPilot 已就绪。访问地址 {URL}")
            if not args.no_browser and os.environ.get("STUDYPILOT_NO_BROWSER") != "1":
                try:
                    os.startfile(URL)
                except OSError:
                    print("浏览器未自动打开，请将上面的地址粘贴到浏览器。")
                    time.sleep(6)
            return 0
        time.sleep(.4)
    print(last_message() if not running() else "当前服务未响应，请先关闭后重新启动。")
    return 1


if __name__ == "__main__":
    sys.exit(main())

"""Desktop shell for the local AI Workspace dashboard."""

from __future__ import annotations

import ctypes
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import threading
import traceback

from http.server import ThreadingHTTPServer

from DASHBOARD.backend.server import make_handler


APP_NAME = "AI Workspace"
APP_VERSION = "0.1.0"


def _bundle_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[1]


def _user_data_root() -> Path:
    configured_root = os.environ.get("AI_WORKSPACE_DATA_DIR")
    if configured_root:
        return Path(configured_root).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent.parent / "Workspace Data"
    return Path(__file__).resolve().parents[1] / ".workspace-runtime"


def _copy_database_snapshot(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".migrating")
    source_uri = source.resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(source_uri, uri=True, timeout=30)) as source_db:
            with closing(sqlite3.connect(temporary, timeout=30)) as destination_db:
                source_db.backup(destination_db)
        temporary.replace(destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _workspace_candidates() -> list[Path]:
    if os.environ.get("AI_WORKSPACE_DATA_DIR"):
        return []
    if not getattr(sys, "frozen", False):
        return [Path(__file__).resolve().parents[1]]
    executable_dir = Path(sys.executable).resolve().parent
    return list(executable_dir.parents[:4]) + [executable_dir]


def _seed_user_data() -> Path:
    bundled_root = _bundle_root()
    data_root = _user_data_root()
    config_path = data_root / "config" / "system.toml"
    frontend_path = data_root / "DASHBOARD" / "frontend"
    version_path = data_root / ".desktop-version"
    data_root.mkdir(parents=True, exist_ok=True)

    if not config_path.exists():
        config_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(bundled_root / "config" / "system.toml", config_path)

    bundled_frontend = bundled_root / "DASHBOARD" / "frontend"
    if not version_path.exists() or version_path.read_text(encoding="utf-8").strip() != APP_VERSION:
        shutil.copytree(bundled_frontend, frontend_path, dirs_exist_ok=True)
        version_path.write_text(APP_VERSION, encoding="utf-8")

    for directory in ("PROJECTS", "LOGS", "TASKS", "DASHBOARD/data"):
        (data_root / directory).mkdir(parents=True, exist_ok=True)

    index_db = data_root / "DASHBOARD" / "data" / "index.sqlite3"
    experiment_db = data_root / "DASHBOARD" / "data" / "experiments.sqlite3"
    if not index_db.exists() or not experiment_db.exists():
        for candidate in _workspace_candidates():
            source_index = candidate / "DASHBOARD" / "data" / "index.sqlite3"
            source_experiments = candidate / "DASHBOARD" / "data" / "experiments.sqlite3"
            if not index_db.exists() and source_index.is_file() and source_index.resolve() != index_db.resolve():
                _copy_database_snapshot(source_index, index_db)
            if not experiment_db.exists() and source_experiments.is_file() and source_experiments.resolve() != experiment_db.resolve():
                _copy_database_snapshot(source_experiments, experiment_db)
            if index_db.exists() and experiment_db.exists():
                break

    (data_root / "startup-error.log").unlink(missing_ok=True)
    return data_root


def _show_error(message: str) -> None:
    log_path = _user_data_root() / "startup-error.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(message, encoding="utf-8")
    except OSError:
        pass
    if sys.stderr:
        sys.stderr.write(message + "\n")
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)


def main() -> int:
    server = None
    server_thread = None
    try:
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        os.environ.setdefault("QT_OPENGL", "software")
        if getattr(sys, "frozen", False):
            qt_root = _bundle_root() / "PySide6"
            os.environ.setdefault("QTWEBENGINEPROCESS_PATH", str(qt_root / "QtWebEngineProcess.exe"))
            os.environ.setdefault("QTWEBENGINE_RESOURCES_PATH", str(qt_root / "resources"))
            os.environ.setdefault(
                "QTWEBENGINE_LOCALES_PATH", str(qt_root / "translations" / "qtwebengine_locales")
            )
        from PySide6.QtCore import QUrl, Qt
        from PySide6.QtWidgets import QApplication, QMainWindow
        from PySide6.QtWebEngineCore import QWebEngineLoadingInfo
        from PySide6.QtWebEngineWidgets import QWebEngineView

        data_root = _seed_user_data()
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(data_root))
        server.daemon_threads = True
        server_thread = threading.Thread(target=server.serve_forever, name="workspace-http", daemon=True)
        server_thread.start()
        address, port = server.server_address
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseSoftwareOpenGL)
        application = QApplication(sys.argv[:1])
        window = QMainWindow()
        window.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        window.resize(1440, 960)
        view = QWebEngineView(window)

        def append_diagnostic(message: str) -> None:
            with (data_root / "startup-error.log").open("a", encoding="utf-8") as log_file:
                log_file.write(message.rstrip() + "\n")

        def record_page_failure(info) -> None:
            if info.status() == QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus:
                details = (
                    f"url={info.url().toString()}\n"
                    f"domain={info.errorDomain()} code={info.errorCode()}\n"
                    f"error={info.errorString()}\n"
                    f"process={os.environ.get('QTWEBENGINEPROCESS_PATH', 'default')}\n"
                )
                append_diagnostic(details)

        view.page().loadingChanged.connect(record_page_failure)
        view.page().renderProcessTerminated.connect(
            lambda status, code: append_diagnostic(
                f"render process terminated: {status}, exit code {code}; url={view.url().toString()}"
            )
        )
        view.loadFinished.connect(
            lambda success: append_diagnostic(
                f"load finished: success={success}; url={view.url().toString()}"
            )
        )
        view.setUrl(QUrl(f"http://{address}:{port}/#/projects"))
        window.setCentralWidget(view)
        window.show()
        return application.exec()
    except Exception as error:  # noqa: BLE001 - desktop entrypoint reports startup failures
        _show_error(f"{error}\n\n{traceback.format_exc()}")
        return 1
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        if server_thread is not None and server_thread.is_alive():
            server_thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())

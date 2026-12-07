"""Start the AI Workspace desktop application."""

try:
    from DASHBOARD.desktop import main
except Exception as error:
    import os
    from pathlib import Path
    import sys
    import traceback

    error_text = f"{error}\n\n{traceback.format_exc()}"
    configured_data = os.environ.get("AI_WORKSPACE_DATA_DIR")
    app_data = Path(configured_data).expanduser().resolve() if configured_data else (
        Path(sys.executable).resolve().parent.parent / "Workspace Data"
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent / ".workspace-runtime"
    )
    try:
        app_data.mkdir(parents=True, exist_ok=True)
        (app_data / "startup-error.log").write_text(error_text, encoding="utf-8")
    except OSError:
        pass
    raise


if __name__ == "__main__":
    raise SystemExit(main())

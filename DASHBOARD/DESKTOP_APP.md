# Windows Desktop App

The desktop build bundles the Workspace backend, dashboard frontend, and Qt WebEngine runtime into one Windows app folder. It runs the server on an ephemeral loopback port and displays the UI in its own window. Closing the window stops the server. No browser installation is required.

## Download Package

Extract the ZIP to a folder where the current Windows user can write files, then run AI Workspace/AI Workspace.exe. The ZIP contains the application folder and this guide; it never includes Workspace Data.

## Build

Use Python 3.11 or newer on Windows:

```powershell
./scripts/build_desktop.ps1 -InstallDependencies
```

The application is written to `dist/AI Workspace/`; launch `AI Workspace.exe` inside that folder. PyInstaller uses an onedir bundle so the app does not depend on a writable temporary extraction directory. Later builds can omit `-InstallDependencies` after the `desktop` extra is installed. Add `-Clean` to remove only the app's intermediate `build/desktop` directory before building.

## Data and migration

Configuration, logs, project records, and databases live in `dist/Workspace Data`, beside the `AI Workspace` app folder. Keep the containing folder in a user-writable location; it can be moved as one unit. On first launch, the app copies the bundled frontend and default configuration there. If it finds an existing Workspace database beside the executable's workspace checkout, it uses SQLite's online backup API to take a consistent snapshot into the app data directory. The desktop app includes its WebEngine runtime and does not require a separate browser installation.

Registered project paths remain absolute paths on this computer. Moving the app to another computer does not move those project folders or their contents.

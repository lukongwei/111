# Screen capture / window / mouse helpers for OCR-driven GUI work.
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class UiWin2 {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr l);
  public delegate bool EnumWindowsProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint dx, uint dy, uint data, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("shcore.dll")] public static extern int SetProcessDpiAwareness(int value);
  [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X; public int Y; }
  [DllImport("user32.dll")] public static extern bool GetCursorPos(out POINT p);
}
"@

# make this process per-monitor DPI aware so cursor coords == screenshot pixels
try { [void][UiWin2]::SetProcessDpiAwareness(2) } catch { try { [void][UiWin2]::SetProcessDPIAware() } catch {} }

function Find-Window([string]$Pattern) {
  $script:foundHwnd = [IntPtr]::Zero
  $cb = [UiWin2+EnumWindowsProc]{ param($h,$l)
    $sb = New-Object System.Text.StringBuilder 512
    [void][UiWin2]::GetWindowText($h, $sb, 512)
    if ($sb.ToString() -match $Pattern) { $script:foundHwnd = $h; return $false }
    $true
  }
  [void][UiWin2]::EnumWindows($cb, [IntPtr]::Zero)
  return $script:foundHwnd
}

function Set-WindowForeground([IntPtr]$Hwnd) {
  [void][UiWin2]::SetForegroundWindow($Hwnd)
  Start-Sleep -Milliseconds 250
  return ([UiWin2]::GetForegroundWindow() -eq $Hwnd)
}

function Save-Screen([string]$OutPath) {
  $vs = [System.Windows.Forms.SystemInformation]::VirtualScreen
  $bmp = New-Object System.Drawing.Bitmap $vs.Width, $vs.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($vs.X, $vs.Y, 0, 0, $bmp.Size)
  $g.Dispose()
  $bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
  return (Get-Item $OutPath).Length
}

function Get-CursorXY() {
  $pt = New-Object UiWin2+POINT
  [void][UiWin2]::GetCursorPos([ref]$pt)
  return "$($pt.X),$($pt.Y)"
}

function Invoke-Click([int]$X, [int]$Y, [int]$DelayMs = 350) {
  [void][UiWin2]::SetCursorPos($X, $Y)
  Start-Sleep -Milliseconds 150
  [UiWin2]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
  Start-Sleep -Milliseconds 60
  [UiWin2]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
  Start-Sleep -Milliseconds $DelayMs
}

function Invoke-Wheel([int]$Notches) {
  # positive = scroll up, negative = scroll down
  $v = [int64]$Notches * 120
  if ($v -lt 0) { $v += 4294967296 }
  $d = [uint32]$v
  [UiWin2]::mouse_event(0x0800, 0, 0, $d, [UIntPtr]::Zero)
  Start-Sleep -Milliseconds 300
}

function Crop-Zoom([string]$SourcePng, [string]$OutPng, [int]$Left, [int]$Top, [int]$Width, [int]$Height, [double]$Scale = 2.0) {
  Add-Type -AssemblyName System.Drawing
  $bmpSrc = [System.Drawing.Bitmap]::FromFile($SourcePng)
  # clamp to image bounds (GDI+ throws misleading OutOfMemory when rect exceeds bitmap)
  if ($Left -lt 0) { $Left = 0 }
  if ($Top -lt 0) { $Top = 0 }
  if (($Left + $Width) -gt $bmpSrc.Width) { $Width = $bmpSrc.Width - $Left }
  if (($Top + $Height) -gt $bmpSrc.Height) { $Height = $bmpSrc.Height - $Top }
  $r = New-Object System.Drawing.Rectangle $Left, $Top, $Width, $Height
  $bmpCrop = $bmpSrc.Clone($r, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
  $bmpBig = New-Object System.Drawing.Bitmap ([int]($Width * $Scale)), ([int]($Height * $Scale))
  $gfx = [System.Drawing.Graphics]::FromImage($bmpBig)
  $gfx.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::NearestNeighbor
  $gfx.DrawImage($bmpCrop, 0, 0, $bmpBig.Width, $bmpBig.Height)
  $gfx.Dispose()
  $bmpBig.Save($OutPng, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmpCrop.Dispose(); $bmpBig.Dispose(); $bmpSrc.Dispose()
  return (Get-Item $OutPng).Length
}

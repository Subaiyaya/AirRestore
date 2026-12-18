"""Small Windows desktop status card. Embedded CPython has no Tcl/Tk."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

# Constant command only. The status file is data, never executable PowerShell.
FORM = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$form=New-Object Windows.Forms.Form
$form.Text='AirRestore'
$form.ClientSize=New-Object Drawing.Size(500,242)
$form.FormBorderStyle='FixedSingle'
$form.StartPosition='CenterScreen'
$form.MaximizeBox=$false
$art=Join-Path (Get-Location) 'airrestore\web\art'
function Get-PaperImage($name){[Drawing.Image]::FromFile((Join-Path $art ($name+'.png')))}
$paper=Get-PaperImage 'paper_white'
$sky=Get-PaperImage 'cloud_sky_0'
$ink=Get-PaperImage 'cloud_cobalt_0'
$star=Get-PaperImage 'kraft_star'
$form.BackgroundImage=$paper
$dark=[Drawing.ColorTranslator]::FromHtml('#1E2433')
$blue=[Drawing.ColorTranslator]::FromHtml('#3A6CB0')
$brush=New-Object Drawing.SolidBrush($dark)
$face=New-Object Drawing.Font('Microsoft JhengHei UI',11)
$bold=New-Object Drawing.Font('Segoe UI',19,[Drawing.FontStyle]::Bold)
$script:state=$null
$script:elapsed=[Diagnostics.Stopwatch]::StartNew()
$script:stage=[Diagnostics.Stopwatch]::StartNew()
$form.Add_Paint({
 $g=$_.Graphics
 $g.TextRenderingHint='ClearTypeGridFit'
 $g.DrawImage($sky,285,-38,238,130)
 $g.DrawImage($ink,243,18,134,75)
 $g.DrawImage($star,195,21,48,48)
 $g.DrawString('AirRestore',$bold,$brush,28,26)
})
function New-PaperLabel($y){
 $l=New-Object Windows.Forms.Label
 $l.Location=New-Object Drawing.Point(30,$y)
 $l.Size=New-Object Drawing.Size(444,33)
 $l.Font=$face
 $l.BackColor=[Drawing.Color]::Transparent
 $l.ForeColor=$dark
 $form.Controls.Add($l)
 return $l
}
$title=New-PaperLabel 102
$caption=New-PaperLabel 178
$track=New-Object Windows.Forms.Panel
$track.Location=New-Object Drawing.Point(32,146)
$track.Size=New-Object Drawing.Size(436,12)
$track.BackColor=[Drawing.ColorTranslator]::FromHtml('#DED6C7')
$bar=New-Object Windows.Forms.Panel
$bar.BackColor=$blue
$bar.Height=12
$track.Controls.Add($bar)
$form.Controls.Add($track)
$timer=New-Object Windows.Forms.Timer
$timer.Interval=250
$timer.Add_Tick({
 if(-not (Get-Process -Id $env:AIR_OWNER -ErrorAction SilentlyContinue)){$form.Close();return}
 try{
  $raw=[IO.File]::ReadAllText($env:AIR_STATUS)
  if($raw -ne $script:state){
   $data=ConvertFrom-Json -InputObject $raw
   if($data.progress -lt 0 -and $title.Text -ne $data.title){$script:stage.Restart()}
   $script:state=$raw
   $script:progress=$data.progress
   $title.Text=$data.title
   $script:detail=$data.detail
  }
 }catch{}
 if($script:progress -lt 0){
  $bar.Width=90
  $bar.Left=[int](173+173*[Math]::Sin($script:elapsed.Elapsed.TotalSeconds*2))
 }else{$bar.Left=0;$bar.Width=[int](436*$script:progress)}
 $caption.Text=$script:detail
 if($script:progress -lt 0){$caption.Text+='   已過 '+[int]$script:stage.Elapsed.TotalSeconds+' 秒'}
 elseif($script:progress -lt 1){$caption.Text+='   '+$script:elapsed.Elapsed.ToString('hh\:mm\:ss')}
})
$timer.Start()
[void]$form.ShowDialog()
"""


class Card:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)/"status.json"
        self.report("準備啟動  ·  Starting")
        exe = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        self.process = subprocess.Popen([exe, "-NoProfile", "-STA", "-NonInteractive", "-Command", FORM],
            env=dict(os.environ, AIR_STATUS=str(self.path), AIR_OWNER=str(os.getpid())),
            creationflags=subprocess.CREATE_NO_WINDOW)
        self.closing = False
        self.server = None
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        status = self.process.wait()
        if status and not self.closing:
            ctypes.windll.user32.MessageBoxW(None, "無法顯示進度，請執行 python.exe -B start.py。",
                                            "AirRestore", 16)
        if self.server:
            self.server.shutdown()

    def report(self, title, progress=-1, eta=None, detail=""):
        if hasattr(self, "process") and self.process.poll() is not None:
            raise SystemExit
        if eta:
            minutes, seconds = divmod(max(1, round(eta)), 60)
            duration = f"{minutes} min {seconds:02d} s" if minutes else f"{seconds} s"
            detail = f"預估剩餘  ·  About {duration}"
        if not detail:
            detail = "請保持連線  ·  Keep this window open"
        try:
            self.path.write_text(json.dumps(dict(title=title, progress=progress, detail=detail)), encoding="utf8")
        except PermissionError:
            pass  # WinForms may be reading the previous refresh.

    def ready(self, server, url):
        self.server = server
        self.report(url, 1, detail="關閉此視窗即停止  ·  Close to quit")

    def close(self):
        self.closing = True
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait()
        self.temp.cleanup()

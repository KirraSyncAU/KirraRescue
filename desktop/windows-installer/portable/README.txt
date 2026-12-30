KirraRescue Portable 0.6.11 - NO EXE NEEDED
======================================
Concept, founder and project management: Rasel Mahmud (KirraSyncAU).
Developers: Ashi and Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com
GitHub: https://github.com/KirraSyncAU/KirraRescue

HOW TO OPEN - KirraRescue-Portable.exe (easiest) OR this zip
-----------------------------------------------
1. Unzip this folder anywhere (Downloads, Desktop, USB stick).
2. Double-click  Start-KirraRescue.cmd
3. Your browser opens http://127.0.0.1:8772/ - straight in,
   NO login, no admin account to create. Local only (127.0.0.1),
   nobody else on the network can open it.
   Optional lock later: Settings > Portable lock.
   Installed/NAS version keeps login + KirraNAS SSO.

KirraRescue-Portable.exe (from Build-All downloads) is the single-file
version: double-click, Windows asks UAC once (manifest
requireAdministrator - raw-disk/deployment/firewall work needs it),
tray icon appears and the browser opens straight in, NO login.
Python is embedded in that EXE. This zip has no .exe on purpose:
the Start file launches the app directly (Python note below). Nothing is installed, no registry, nothing copied to
Program Files/ProgramData. Data/config live in data\ beside the
folder - carry the folder and settings travel. Delete the folder to
remove everything. Tray icon near the clock (click ^ if hidden):
Open / Status / Stop / Help-About / Exit.

PYTHON - HONEST NOTE
--------------------
Python is NOT embedded in this zip. KirraRescue is Python (app.py in this
folder) and needs Python 3.11+ 64-bit on the PC. Start-KirraRescue.cmd
checks in order: python\python.exe beside it, py launcher, python
on PATH, per-user Python install. If none is found it tries a
winget user-scope install (no admin):
  winget install -e --id Python.Python.3.12 --scope user
If that fails it tells you plainly: install Python 3.12 64-bit from
https://www.python.org/downloads/ (tick "Add python.exe to PATH"),
then double-click Start again. Want fully self-contained? Unzip the
Windows embeddable Python from python.org into a python\ folder
inside this folder and Start will use it first.

ADMIN ONLY WHEN NEEDED
----------------------
Normal use needs no admin. Admin is asked only for: raw-disk work only: Start-KirraRescue.cmd admin.

A Windows ISO is never bundled with Kirra.

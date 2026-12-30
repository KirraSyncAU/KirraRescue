# KirraRescue — Build SOP Checklist

Rasel standard (30 Dec 2026): follow the SOP by default on every
build, without him pointing it out each time. Audit every tab
before reporting ready. Screenshot each main tab into
`docs/screenshots/` (headless Chromium, local service).

- [x] Top first row = main menu, sticky, active tab highlighted
- [x] Left column = submenu of selected page only (starred main
      first, relevant sections, click scrolls), sticky with
      independent scroll — page scroll never moves it
- [x] Floating dock: Menu / Action (error count) / Top
- [x] Bottom task bar with live job progress bar %/stage
- [x] Visual everywhere like KirraNAS Storage: cards, gauges,
      donut + partition bars, badges/chips — no plain lists
- [x] Favicon + title + small header icon/version → Help→About
      (version, repo/org, releases, changelog, issues, credit
      Rasel Mahmud founder, Ashi + Arizrah developers, MIT,
      KirraSyncAU@gmail.com, copy system info no secrets)
- [x] Log Viewer graphics: gauges, recent-event chart, action
      chips, healthy bar, plain-English journal, filter
- [x] Beginner guide box on every tab; Advanced mode toggle
- [x] Drag-drop where it helps (disks, files, ISOs, images)
- [x] Mobile: top menu + submenu swipeable chips, no drag layout
- [x] Loading skeleton/progress instant, API timeout 12s, Retry
      card — never infinite Loading
- [x] Agent token panel standard: Agent URL filled, use-existing
      warning, Generate NEW warning, copy/hide auto-hide 60s,
      each app mints its own token
- [x] Progress %/speed/ETA/log on every long job
- [x] Destructive actions: typed ERASE + serial, refusals for
      system/pool/mounted/source=destination
- [x] Screenshots in docs/screenshots/, small icon/header in
      docs (no big logo hero), standard install pattern
      (native/Docker/LXC/ISO/Windows EXE-MSI, wizard, token,
      update/uninstall keep/remove data)
- [x] Tests: SOP markers + page JS syntax in test suite
- [x] Pre-Install/Windows customisation submenus (left submenu, each
      visual cards/toggles/recommended/live summary): ⭐ Debloat,
      Privacy/AI, Optimize, Customize Theme/Taskbar/Start/Explorer/
      Wallpaper-Lock-Logon, Region/Locale, Accounts/OOBE, Apps/WinGet,
      Drivers, Branding — applied autounattend/first-boot + custom ISO
- [x] Windows ISO Browse & select (server/NAS safe roots, this
      computer picker/drag-drop, network/cloud rclone), export
      destination browse (server folder / this-computer save picker /
      rclone-cloud), Create bootable custom ISO job progress/checksum
      with honest tool requirements, never bundle Windows
- [x] Windows downloads: Setup EXE + MSI + Portable ZIP (no install,
      no registry, data beside folder, elevate only when needed);
      Build-All auto-installs all build tools

## Screenshots
- [x] 33 screenshots: every tab + every Pre-Install section + mobile in `docs/screenshots/` (headless Chromium, local temp-data instance, no secrets), each embedded in [HELP.md](HELP.md)
![Dashboard](screenshots/01-dashboard.png)

- [x] Login/setup SOP: password eye show/hide every field, confirm + strength, Essential Eight card, favicon, theme + fixed status colours, guide, Help→About, recovery/2FA (31 Dec 2026 audit)
- [x] Card/list view toggle in header — ▦ Cards default
      (Deploy Customize style), ☰ List compact, persisted
      per browser; every card section follows it

- **Portable = no login:** portable ZIP opens straight in (no username/password/setup), local-only 127.0.0.1, data beside folder. Optional **Settings → Portable lock** requires login. Installed/NAS keeps own login + KirraNAS SSO.

- [x] OEM Builder tab + portable EXE admin/no-login; Deploy installed-only note (0.6.11)

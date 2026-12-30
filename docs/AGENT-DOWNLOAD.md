# KirraRescue — agent download


**Planning stage: no KirraRescue ISO or agent exists yet — there
is nothing to download, and no placeholder binary/ISO is
offered.**

When KirraRescue ships, downloads will follow the Kirra agent
download standard (see KirraNAS `docs/agent-download-standard.md`):
the Rescue boot ISO (and any deployment agent in it, which
auto-discovers deployment servers and connects by login or token)
listed with version, SHA-256 computed from the real built file,
size, and boot/install steps, in the portal's **Integrations →
Agent download** section and on GitHub releases. No ISO/binary is
committed to GitHub; a file is downloadable from a portal only
when the real built file is placed in `agent-downloads/`,
otherwise the build/source route is linked. Nothing is published
until it boots and works on real hardware.

Concept, idea and project management — Rasel Mahmud (founder). Developers: Ashi and Arizrah. MIT. Copyright contact: KirraSyncAU@gmail.com

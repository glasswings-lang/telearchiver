# NVDA Controller Client

Unmodified copies of NV Access's `nvdaControllerClient64.dll` and
`nvdaControllerClient32.dll`, carried over from Hearthkin, which vendors them
for the same reason: it is how a program asks a *running* NVDA to say
something, and there is no other way to do it.

- **Licence:** LGPL 2.1. Full text in `license.txt`.
- **Copyright:** NV Access.
- **Upstream:** <https://github.com/nvaccess/nvda>
- **Modifications:** none. Byte-for-byte as shipped.

The DLLs sit here as separate files, never packed inside an executable, so
they stay user-replaceable per LGPL 2.1 section 6(b) — drop in your own build
of the same-named file and it is used instead. `TELEARCHIVER_NVDA_DLL` overrides the
path entirely, which is the section 6(b) mechanism made explicit.

**Written offer (LGPL 2.1 section 6(c)):** the corresponding source is the
canonical upstream above.

## Why vendored rather than found on the system

The obvious approach is to look for NVDA's install directory. On the machine
this program was written for, NVDA is running and none of the usual paths
exist — not `C:\Program Files\NVDA`, not the x86 one, not `%APPDATA%\NVDA`.
Looking for the install and giving up when it isn't there means silence on
exactly the machine that needs speech. Carrying the client removes the
question.

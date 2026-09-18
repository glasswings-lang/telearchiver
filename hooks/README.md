# Hooks

Tracked, rather than hidden in `.git/hooks`, so they travel with the repo and
can be read. Turned on with:

    git config core.hooksPath hooks

`pre-commit` refuses a commit whose **staged** content carries a string from
the private list. Staged rather than on-disk, because what is about to be
committed is not always what is in the working tree.

`commit-msg` refuses a commit **message** that carries one. Nothing watched
that before: the test-suite guard reads tracked files only, so it could pass
green while a name went into the log — and a commit message is the part of a
repo that gets quoted, pasted into issues, and read aloud.

Neither prints what it found. A guard that shouts the thing it caught
republishes it into the terminal of whoever was about to commit it.

Without a private list both do nothing and say nothing, so a copy of this
repo that has no list is never blocked.

`git commit --no-verify` skips both, which is the right escape hatch to have
and the wrong one to reach for.

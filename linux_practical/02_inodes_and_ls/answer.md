# Inodes, and what `ls` actually does

## What are inodes?

An inode is the filesystem's record of a **file**. It holds the metadata plus the pointers to the data blocks. The one thing it does *not* hold is the filename.

Say that sentence first. Everything else follows from it.

### What's actually in it

- `mode` — file type (regular/dir/symlink/socket/fifo/device) plus the permission bits
- `uid` / `gid`
- size in bytes
- link count (how many directory entries point here)
- timestamps: `atime` (last read), `mtime` (last content modification), `ctime` (last **inode change** — permissions, ownership, link count, *and* content changes)
- block pointers to the data

`ctime` is not creation time. That trips people up constantly. `chmod` a file and `mtime` stays put while `ctime` moves. Birth time exists on modern filesystems (`statx`, `btime`), and `stat` will show it if the FS supports it, but it's not part of the classic POSIX inode.

```bash
stat file.txt          # shows all of it, including Birth if available
ls -i file.txt         # just the inode number
```

Block pointers: ext2/ext3 use 12 direct pointers, then single, double, and triple indirect blocks — that's why old ext2 had a hard max file size and why large-file access had an extra level of indirection. ext4 and XFS use **extents** instead: (start block, length) pairs, which is far more compact for big contiguous files.

### The load-bearing fact: a directory is just a file

A directory's contents are a list of `(name → inode number)` pairs. The name lives in the directory, not in the inode. Once you internalize that, the rest of the interview writes itself.

### Hard links

Multiple names pointing at the same inode. Link count goes up.

```bash
echo hi > a
ln a b
ls -i a b        # same inode number
stat -c '%h' a   # link count: 2
rm a             # count drops to 1; data untouched
```

`rm` is really `unlink()` — it removes the *name*. Data blocks are freed only when the link count hits zero **and** no process holds the file open.

Two constraints worth naming:
- Hard links cannot cross filesystems, because inode numbers are only unique *within* a filesystem. Inode 5000 on `/` and inode 5000 on `/home` are unrelated files.
- You can't hard-link directories (root aside, for `.` and `..`). It would let you build cycles in the directory graph, which breaks every tree-walking tool and makes reference-count-based cleanup unsound.

### Symlinks

A symlink is its own inode whose *data* is a path string. Different beast entirely:
- can point across filesystems
- can dangle (target deleted or never existed)
- `lstat()` sees the link, `stat()` follows it

Short symlinks are usually stored inline in the inode itself ("fast symlinks") rather than in a data block.

### The classic payoff: deleted-but-open files

This is the question behind the question.

```bash
df -h /var       # 100% full
du -sh /var/*    # adds up to way less. where did it go?
```

Someone deleted a log file that a running process still has open. The name is gone, the link count is zero, but the fd keeps the inode alive — so the blocks stay allocated until that fd closes.

```bash
lsof +L1                   # files with link count < 1 (i.e. unlinked but open)
lsof -nP | grep deleted
ls -l /proc/<pid>/fd/      # shows "-> /var/log/app.log (deleted)"
```

Two ways out. Recover the content if you need it:

```bash
cp /proc/<pid>/fd/3 /tmp/recovered.log
```

Or reclaim the space without killing the process — truncate through the proc fd:

```bash
: > /proc/<pid>/fd/3
```

Otherwise restart the process, or `kill -HUP` it if it reopens logs on SIGHUP. This is also exactly why `logrotate` uses `copytruncate` or a post-rotate signal instead of plain `rm`.

### "Disk full but there's space free" — the other flavor

Same symptom, different cause: you ran out of **inodes**, not blocks.

```bash
df -h .    # 40% used
df -i .    # 100% IUse  <- there it is
touch x    # No space left on device
```

Millions of tiny files will do it — a mail spool, a session-file directory, a cache with no eviction. On ext2/3/4 the inode table is allocated at `mkfs` time and is **fixed forever**. You cannot grow it on a live filesystem. Your options are: delete files, or back up, recreate with a higher inode count, and restore.

```bash
mkfs.ext4 -N 10000000 /dev/sdb1   # explicit inode count
mkfs.ext4 -i 8192 /dev/sdb1       # one inode per 8KB of space
```

Find the offender:

```bash
# count FILES per parent directory -- not `-type d`, which counts subdirectories
# and reports 1 for the mail spool with a million files in it
find /var -xdev -type f -printf '%h\n' | sort | uniq -c | sort -rn | head
```

Modern caveat, and it's a good one to volunteer: XFS and btrfs allocate inodes **dynamically**, so inode exhaustion is largely an ext-family problem. On XFS you can still hit `imaxpct` limits, but the classic failure mode is much rarer.

### Why `mv` across filesystems is slow

`rename()` is a single syscall that just rewrites directory entries — it changes which directory holds the `(name → inode)` pair. It's atomic and O(1) *within* one filesystem.

Across filesystems it can't work: the inode simply doesn't exist on the destination FS. The kernel returns `EXDEV`, and `mv` silently degrades to copy-then-unlink. That's why `mv` within `/home` is instant and `mv /home/x /mnt/y` takes minutes, is not atomic, and can leave a half-copy if it's interrupted.

### Tools to name

```bash
ls -i                        # inode numbers
stat file                    # full inode dump
df -i                        # inode usage per filesystem
find / -xdev -inum 1234567   # every name for a given inode
find . -samefile a           # same, friendlier
find . -links +1 -type f     # files with multiple hard links
```

## What happens when you type `ls` in the shell?

Walk it in order. Concreteness is the whole grade here.

### 1. Getting the line

The terminal emulator writes to a pty. The tty **line discipline** is in canonical mode: it buffers your keystrokes, handles backspace and `^W`/`^U`, echoes characters back, and doesn't hand anything to the reader until you hit Enter. Bash is blocked in `read()` on fd 0 (readline actually puts the tty in raw mode and does its own editing, but the plumbing is the same — `read()` on fd 0).

### 2. Parsing and resolution

Bash tokenizes, expands, and then resolves `ls` in a fixed order: alias → function → builtin → hashed path → `$PATH` search.

```bash
type ls        # "ls is aliased to `ls --color=auto'"  on most distros
type -a ls
```

That alias matters — it's why `ls` colorizes for you interactively but not inside a script.

`$PATH` is searched left to right and the result goes into bash's **hash table**, so subsequent runs skip the directory scan. This is the source of the "I installed a new binary but the old one still runs" bug:

```bash
hash -r        # clear the cache
```

### 3. fork + exec

Bash calls `fork()` (glibc routes it to `clone()`), and the child calls `execve("/bin/ls", argv, envp)`. Not a builtin, so a real process is created. The parent goes into `wait4()`.

### 4. Kernel side of execve

- resolve `/bin/ls` component by component, using the **dentry cache** to avoid touching disk
- permission checks at each component (`x` on every directory, `x` on the file)
- read the ELF header, pick the binary format handler
- find the `PT_INTERP` segment → `/lib64/ld-linux-x86-64.so.2`
- tear down the old address space, map the new one, apply setuid/caps if any
- jump to the dynamic linker's entry point

```bash
file /bin/ls
readelf -l /bin/ls | grep -A1 INTERP
```

### 5. Dynamic linker

`ld.so` runs *before* `main`. It loads the shared libraries — for coreutils `ls` that's libc plus `libselinux`, `libcap`, `libpcre2` on many distros — resolves relocations (lazily via the PLT unless `BIND_NOW`), runs initializers, then jumps to `_start` → `__libc_start_main` → `main`.

```bash
ldd /bin/ls
LD_DEBUG=libs ls >/dev/null
```

### 6. ls does its job

```bash
openat(AT_FDCWD, ".", O_RDONLY|O_NONBLOCK|O_CLOEXEC|O_DIRECTORY)
getdents64(3, ...)   # in a loop until it returns 0
```

`getdents64` returns names and inode numbers in filesystem order — **not sorted**.

For plain `ls`, that's nearly all of it. For `ls -l`, ls then calls `lstat()` on **every single entry**. One syscall per file. That's why `ls -l` on a directory with 500k files crawls while `ls -U` returns fast, and why the cost explodes on network filesystems where each stat is a round trip.

`-l` also maps uid/gid to names via `getpwuid`/`getgrgid`. Those go through **NSS** — and if `/etc/nsswitch.conf` points at LDAP or SSSD, a name lookup becomes a network call. A hung directory listing on a box whose LDAP server is unreachable is a genuine production incident, and it's a great detail to drop.

Sorting happens **in userspace, in memory**, after all entries are collected — alphabetical by default. `-U` skips the sort; `-f` skips sort *and* the stat calls.

### 7. Output formatting

```bash
ioctl(1, TIOCGWINSZ, ...)   # how wide is the terminal?
```

`ls` calls `isatty(1)` (really the `TIOCGWINSZ` ioctl failing with `ENOTTY`) to decide whether to columnize and colorize. Piped output isn't a tty, so it falls back to one entry per line with no color:

```bash
ls        # columns, colored
ls | cat  # one per line, plain  -- same binary, different fd 1
```

Then `write()` to fd 1 → tty driver → pty master → terminal emulator, which parses the ANSI escape sequences and paints glyphs.

### 8. Teardown

`ls` calls `exit_group()`. The kernel frees its address space, leaves a zombie, and sends `SIGCHLD` to bash. Bash's `wait4()` returns, it reaps the zombie, stores the exit status in `$?`, and prints `$PS1`.

### The closer

```bash
strace -f -c ls -l /usr/bin      # syscall histogram: watch lstat dominate
strace -f ls 2>&1 | head -50     # the whole story, in order
ltrace ls                        # library-call view
```

"And you can verify every step of that with `strace -f ls`" is the right sentence to end on. It shows you'd debug this rather than recite it.

## What the interviewer is actually testing

- **Do you know the name/inode split?** Hard links, `EXDEV` on cross-FS `mv`, and deleted-but-open files are all one idea wearing three hats. Getting the idea beats memorizing the three cases.
- **Can you go from symptom to root cause?** "Disk full but `du` disagrees" has two distinct answers (open fd vs. inode exhaustion) and a strong candidate names both and gives the command that distinguishes them.
- **Do you have a layered mental model?** shell → libc → syscall → VFS → filesystem → block device. The `ls` walk is a probe for whether those layers are real to you or just words.
- **Do you reach for evidence?** `strace`, `lsof`, `df -i`, `/proc/<pid>/fd` — mentioning the tool you'd use to check a claim is worth more than the claim.

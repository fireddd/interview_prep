# Shell and globbing

Four questions that all hang off one idea: the shell is a program that manipulates
file descriptors and expands words, and the commands you type are just binaries it
happens to exec.

## 1. How would you list files if `ls` doesn't work?

`ls` is not a kernel feature. It is a binary at `/bin/ls` that opens a directory fd,
calls `getdents64(2)` in a loop, sorts the results, and writes them to stdout. Anything
else that can read a directory works just as well.

### The answer that scores: `echo *`

```bash
echo *
printf '%s\n' *          # one per line, safe with weird filenames
```

`*` is expanded by the **shell**, not by `echo`. `echo` is a shell builtin, so this
forks nothing and execs nothing — it works with `PATH` empty, with `/bin` deleted, with
the filesystem mounted noexec. That is the insight the question is probing. Say it out
loud: "the glob is done by the shell, so I don't need any binary at all."

Same idea with a loop, which also proves you know globs are word-lists:

```bash
for f in *; do echo "$f"; done
for f in * .*; do echo "$f"; done   # include dotfiles
```

### Fallbacks in rough order

```bash
find . -maxdepth 1 -print          # different binary, does the same syscalls
find . -maxdepth 1 -printf '%f\n'  # GNU find
stat -c '%n %s' *                  # names + sizes
busybox ls                         # one static binary, many applets
dir; vdir                          # coreutils aliases of ls with different defaults
python3 -c 'import os; print("\n".join(sorted(os.listdir("."))))'
perl -e 'opendir(D,"."); print "$_\n" for readdir D'
compgen -f                         # bash builtin, no fork
ls -- .                            # if the problem was a filename starting with -
```

Under the hood every one of these bottoms out at `openat` + `getdents64`. You can show
that:

```bash
strace -e trace=getdents64 ls >/dev/null
```

### Failure modes the question implies

- **`PATH` is broken** — `ls` exists but isn't found. Test with `type ls`, fix with the
  absolute path `/bin/ls` or `PATH=/usr/bin:/bin`.
- **`/bin/ls` deleted or the binary is corrupt** — `echo *`, `busybox`, or a language
  runtime.
- **No exec permission / noexec mount / out of PIDs (`fork: Cannot allocate memory`)** —
  only builtins work. `echo *` still works.
- **Too many files** — this one is subtle. `ls` itself never hits `E2BIG` because it
  reads the directory; but `ls *` does, and so does `echo *` if `echo` were external.
  Since `echo` is a builtin, `echo *` survives a directory that makes `ls *`,
  `rm *`, or `mv *` fail with "Argument list too long". Check the limit:
  ```bash
  getconf ARG_MAX
  ```
  For huge directories use `find . -maxdepth 1 -print0 | xargs -0 ...`.
- **Corrupted terminal** (a `cat` of a binary left you in a graphics charset) —
  `reset` or `stty sane`; the output was fine, your terminal wasn't.

Two caveats to state before they ask: `echo *` **omits dotfiles** (bash excludes
leading-dot names from globs unless `shopt -s dotglob`), and `*` is expanded **by the
shell before the command runs** — which is exactly what makes `mv *` dangerous.

## 2. Pipe vs redirect

Both end in `dup2(2)`. The difference is what's on the other end of the fd.

- `cmd1 | cmd2` — the shell calls `pipe(2)`, forks **two** processes, wires the write
  end onto fd 1 of the left and the read end onto fd 0 of the right, and runs them
  **concurrently**. The data lives in a kernel ring buffer. Nothing touches disk.
- `cmd > file` — the shell `open(2)`s the file (`O_WRONLY|O_CREAT|O_TRUNC`), `dup2`s it
  onto fd 1, then execs. One process, one file.

### Backpressure

The pipe buffer is 64 KiB by default on Linux (16 pages). When it fills, the writer
blocks in `write()`; when it empties, the reader blocks in `read()`. That is flow
control for free — `yes | head -1` doesn't spin forever, the writer gets `SIGPIPE`
when the reader exits.

```bash
ulimit -p                      # 512-byte units, i.e. 8 -> 4 KiB atomic-write guarantee
cat /proc/sys/fs/pipe-max-size # max a process may set with F_SETPIPE_SZ
```

### Order matters with `2>&1`

`>&` is `dup2` of the **current** target, evaluated left to right.

```bash
cmd > f 2>&1    # stdout -> f, then stderr -> wherever stdout now points = f. Both in f.
cmd 2>&1 > f    # stderr -> the terminal (stdout's current target), then stdout -> f.
```

The second is the classic bug: stderr still goes to the tty. Bash shorthand for the
first is `cmd &> f`. To drop stderr only: `cmd 2>/dev/null`.

### Truncate vs append

`>` truncates at open time — before the command runs. That is why

```bash
sort file > file      # destroys file: the shell truncates it, then sort reads nothing
sort file -o file     # correct, sort handles it
sort file > tmp && mv tmp file
```

`>>` opens `O_APPEND`, so each write is positioned at EOF atomically. Two processes
appending to a log with `>>` interleave safely because `O_APPEND` makes the seek-to-EOF and the write one atomic step per `write()` call on a local filesystem — this is an `O_APPEND` guarantee, not a `PIPE_BUF` one (`PIPE_BUF`'s 4 KiB atomicity applies to pipes and FIFOs, never to regular files), and it does not hold over NFS; with `>`
they race and clobber each other because each holds its own offset. `set -o noclobber`
makes `>` refuse to overwrite an existing file (`>|` to force).

### Bridging the two

```bash
diff <(sort a) <(sort b)      # process substitution: gives each cmd a /dev/fd/NN path
cmd < <(gen)                  # feed a process's output where a file is expected
grep -c foo <<< "$var"        # here-string
cat <<'EOF' > conf            # heredoc, quoted delimiter = no expansion
literal $stuff
EOF
make 2>&1 | tee build.log     # tee = write to file AND pass down the pipe
mkfifo /tmp/p; cmd1 > /tmp/p & cmd2 < /tmp/p   # named pipe: a pipe with a filesystem name
```

A named FIFO is the persistent form of `|` — same kernel buffer semantics, but it has a
path, so unrelated processes can rendezvous. `open()` on a FIFO blocks until both ends
are present.

### Why `cmd | while read` loses your variables

Every stage of a pipeline runs in a **subshell**, so assignments inside the loop die
when the subshell exits:

```bash
count=0
find . -name '*.log' | while read -r f; do count=$((count+1)); done
echo "$count"    # 0 in bash
```

Fixes: `shopt -s lastpipe` (plus non-interactive / job control off), or restructure to
avoid the pipe:

```bash
while read -r f; do count=$((count+1)); done < <(find . -name '*.log')
```

zsh and ksh run the last stage in the current shell, so the same script "works" there —
worth mentioning, it shows you know it's a bash implementation choice, not POSIX law.

## 3. What does `mv *` do?

It moves everything in the directory into the **last** entry — because the shell
expands `*` before `mv` is executed. `mv` never sees a `*`.

```bash
# dir contains: a  b  c  sub/
mv *          # the shell rewrites this to:
mv a b c sub/ # -> a, b, c all end up inside sub/
```

Trace it without risk:

```bash
set -x; mv *; set +x     # bash prints the expanded command line
echo mv *                # dry run: shows exactly what mv would receive
```

### The data-loss case

If the directory contains **exactly two entries**, `mv *` becomes `mv a b` — that is a
**rename**. `b` is silently overwritten and gone. No prompt, no backup, and if `b` was
the only copy of something, it is destroyed. This is the answer the interviewer wants
you to reach: `mv *` is not "move the files somewhere", it is "treat the last glob
match as the destination", and with two files that destination is a regular file.

If there are three or more entries and the last one is not a directory:

```
mv: target 'c' is not a directory
```

so mv fails loudly — the two-file case is the dangerous one precisely because it
succeeds.

### Everything else the glob decides for you

- **Sort order is locale-dependent.** The shell sorts matches by `LC_COLLATE`, so which
  file lands last — i.e. which one becomes the destination — changes between `C` and
  `en_US.UTF-8`. Check: `LC_ALL=C sh -c 'echo *'` vs `LC_ALL=en_US.UTF-8 sh -c 'echo *'`.
- **Dotfiles are excluded** by default. `mv *` will not move `.env` or `.git`.
  `shopt -s dotglob` includes them (and then `.` and `..` are still excluded in bash).
- **An empty directory leaves the literal `*`.** Bash passes the unmatched pattern
  through unchanged, so you get `mv: cannot stat '*'`. `shopt -s nullglob` makes it
  expand to nothing; `failglob` makes the command fail before running.
- **Filenames that look like options.** A file named `-rf` or `--help` is passed as a
  flag. That is the classic trick — `rm *` in a directory where an attacker created
  `-rf` becomes `rm -rf ...`. The defense is `--`:

```bash
mv -- * dest/          # everything after -- is an operand, never an option
mv -t dest/ -- *       # GNU: destination first, so a bad last match can't become the target
mv -i -- * dest/       # prompt before overwrite
mv -n -- * dest/       # never overwrite
mv -b -- * dest/       # GNU: keep file~ backups
```

`mv -t` is the genuinely safe form: it pins the destination explicitly instead of
letting glob order pick it. Same reasoning applies to `cp -t` and to `rm -- *`.

## 4. SIGTERM vs SIGKILL

- **SIGTERM (15)** — the default of `kill`. A polite request to exit. The process can
  install a handler, so it gets to flush buffers, finish the in-flight request, close
  sockets, release locks, remove its pidfile, then `exit()`. It can also ignore it.
- **SIGKILL (9)** — handled entirely by the kernel. It cannot be caught, blocked, or
  ignored (`SIG_IGN`/`sigaction` on it returns `EINVAL`). The task is removed from the
  scheduler and its memory reclaimed. Anything buffered in userspace is lost, temp
  files stay, advisory locks held in a database are left to be recovered on restart.

```bash
kill 1234          # SIGTERM
kill -TERM 1234    # same thing, explicit
kill -9 1234       # SIGKILL
kill -l            # list signal names
trap 'echo cleaning; exit 0' TERM INT   # what a well-behaved process does
```

You can see which signals a process catches, ignores or blocks:

```bash
grep -E 'SigCgt|SigIgn|SigBlk' /proc/1234/status
```

### The shutdown ladder

Everything in production does TERM → grace period → KILL:

- **systemd**: `KillSignal=` (default SIGTERM), wait `TimeoutStopSec=` (90 s default),
  then `SIGKILL` unless `SendSIGKILL=no`.
- **Docker**: `docker stop` sends TERM, waits 10 s (`-t`), then KILL. `docker kill`
  goes straight to KILL.
- **Kubernetes**: pod deletion runs the `preStop` hook, sends TERM, waits
  `terminationGracePeriodSeconds` (default 30), then KILL. Endpoint removal is
  concurrent, not before — that's why you add a preStop sleep to drain connections.

Your app's job is to make TERM meaningful: stop accepting new work, finish current
work, exit before the timer expires. If you routinely exceed the grace period you get
KILLed mid-write, and that is where corruption comes from.

### When `kill -9` "doesn't work"

- **Uninterruptible sleep, state `D`.** The task is blocked in the kernel inside a
  driver or a hung NFS/disk I/O. The signal is recorded as pending but is only acted on
  when the task returns to userspace, which it can't until the I/O completes. Nothing in
  userspace fixes this; you fix the storage or reboot.
  ```bash
  ps -eo pid,stat,wchan:20,comm | awk '$2 ~ /^D/'
  ```
- **Zombies, state `Z`.** The process is already dead; the entry only exists because the
  parent hasn't called `wait()`. Signalling it does nothing — there is nothing to
  signal. Kill or fix the **parent**; if the parent dies, init reaps the child.
- **PID 1 in a container / namespace init.** The kernel does not deliver signals without
  handlers to PID 1 from inside its own namespace, so an app running as PID 1 with no
  TERM handler ignores `docker stop` and eats the full timeout. Run with `--init` or
  handle the signal.

### Neighbours worth naming

- **SIGSTOP (19)** is the other uncatchable signal — it suspends; `SIGCONT` resumes.
  `SIGTSTP` (Ctrl-Z) is the catchable variant.
- **SIGINT (2)** is Ctrl-C, sent to the whole foreground process group by the tty
  driver. TERM is sent to one process by another process. Semantically similar, different
  origin — interactive interrupt vs programmatic shutdown.
- **SIGHUP (1)** originally meant the terminal went away; by convention daemons reuse it
  for "reload config without dropping connections" (nginx, sshd, rsyslog).
- **SIGQUIT (3)** dumps core; in Go and the JVM it prints all goroutine/thread stacks —
  a great first move on a hung process before you kill it.

**Practical rule:** always TERM first, watch, and only escalate to `-9` if it's still
alive after the grace period. Reaching for `kill -9` on a database is how you end up
doing crash recovery on Monday.

## What the interviewer is actually testing

- **`ls` alternatives** — do you know that commands are just binaries over syscalls, and
  that the shell can list a directory by itself? The `echo *` answer separates people who
  memorised commands from people who understand the shell.
- **Pipe vs redirect** — do you have a mental model of file descriptors and `dup2`, or
  only of syntax? The `2>&1` ordering question is the fast discriminator.
- **`mv *`** — do you understand that expansion happens in the shell before exec, and can
  you reason about the blast radius of a command before running it in production?
- **SIGTERM vs SIGKILL** — do you write software that shuts down cleanly, and do you
  understand the graceful-termination contract that systemd, Docker and Kubernetes are
  all implementing?

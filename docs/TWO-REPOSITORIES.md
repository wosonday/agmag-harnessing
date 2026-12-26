# Two Repositories in One Folder: Public Code, Internal Notes

Use this layout when a repository is public or may become public.

**Why:** Git pushes history, not the folder. Internal files that were ever committed next to the code go out with the next push, even if a later commit deleted them. One project tried three ways of publishing in four days before it settled on this one ([HI-60](HARNESS-ISSUES.md#hi-60-phần-nội-bộ-nằm-chung-kho-với-mã-rồi-kho-được-công-khai)).

**The rule:** `.git` is the public repository. It holds code, tests and user documentation. `.git/internal` holds `.agents/` and every other internal folder, and it has no remote. Internal files are kept in the main folder; no branch ever carries them.

## 1. Set Up Once

Run this in Git Bash, in the project root, before the first commit. Add every other internal folder, for example `/reports/`, to **both** lists.

```bash
printf '/.agents/\n/BRANCHES.md\n' >> .git/info/exclude                  # the public repository never sees these
git init --quiet --bare --initial-branch=main .git/internal              # the second repository: give it no remote
git --git-dir=.git/internal config core.bare false
git --git-dir=.git/internal config core.worktree ../..
mkdir -p .git/internal/info
printf '/*\n!/.agents/\n!/BRANCHES.md\n' > .git/internal/info/exclude    # it sees only these
git config alias.internal '!git --git-dir="$(git rev-parse --git-common-dir)/internal"'
```

Plain `git` now handles the public part. `git internal add -A` and `git internal commit` handle the rest.

**Look through every push.** Git runs the `pre-push` hook before anything leaves:

```bash
harness=/d/.harnessing/agent-tutorial
mkdir -p .agents/tools
cp "$harness"/templates/check_push.{py,toml} .agents/tools/
install -m 755 "$harness"/templates/pre-push .git/hooks/pre-push   # Linux skips a hook that is not executable, and pushes
```

Then fill in `.agents/tools/check_push.toml`: the files and folders that may be public, internal folders below them, and private words such as the names of customers or places, or an e-mail address that Git does not use here. The hook stops a push that holds another path, a private word, a key, the e-mail address of an author unless it is on the list, a home folder, or a file that is not text. For each it prints the file and the reason, not the line it found. A clone does not bring the hook along, so copy it again there. If everything it names may be public, the way out is `git push --no-verify`: a decision for the user, not for an agent.

**Internal files are already in the history:** deleting them does not take them out. Start the public repository from a new first commit, and keep the old one, without its remote, as the second repository.

## 2. What Changes in the Task Loop

Everything else in the [task loop](../README.md#4-standard-task-loop) stays the same.

| Step | With two repositories |
|---|---|
| Commit the brief | `git internal add -A` and `git internal commit`, in the main folder |
| Start the worker | The worktree has no `.agents/`. Make the log folder with `mkdir -p <worktree>/.agents/log`, and name the brief and the memory by their full path in the main folder |
| Commit the work | Code, tests and user documentation only. Never `git add -f` an internal file |
| Give the gate the approved brief | The same command, also in a worktree: `--brief .agents/tasks/<ID>.md` finds the brief in `.git/internal` |
| Build the folder for the reviewer | Run `build_review.py` in the worktree: it takes the log from there and the brief from `.git/internal`, and `VERSION.txt` says so |
| Write reviews, reports and memory | In the main folder; commit them with `git internal` |
| Merge the branch | Then copy `<worktree>/.agents/log/<ID>.md` to the main folder and commit it with `git internal`: `check_notes.py` and `release_gate.py` read it there, and `git worktree remove` deletes ignored files without asking |
| Run `release_gate.py` | In the main folder. It also runs the hook, without a push |

## 3. Traps

- The second repository exists only on this computer. Back it up.
- `git clean -fdx` deletes the internal folders. `git internal checkout -- .` in the main folder brings back what was committed.
- Run `git internal add` and `git internal commit` in the main folder only. Reading (`show`, `log`) works in every worktree.
- When a push is refused, find out why before you follow Git's hint to run `git pull`: it can join the internal history to the public one.

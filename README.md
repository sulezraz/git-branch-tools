# Git Branch Tools

Two Python utilities for working with Git branches from Bash. Use the merge checker to see what would happen before combining branches. Use the restore utility when you intentionally want to move a remote branch to an earlier commit and save its current version first.

| Tool | When to use it | What it does |
| --- | --- | --- |
| [`git_merge.py`](git_merge.py) | You want to keep work from both branches and see whether it conflicts. | Shows what each side changed, where edits overlap, and what Git predicts will happen. |
| [`git_restore.py`](git_restore.py) | You want `main` to point to a specific earlier commit. | Publishes and verifies a backup, then performs a guarded update of remote and local `main` after you confirm. |

## Set up your terminal

Use **Bash** with `git` and `python3`, for example in WSL Ubuntu or the VS Code integrated terminal. The merge checker also requires a Git version that supports `git merge-tree --write-tree`.

Open the folder containing these tools first, then switch to the repository you actually want to work on. The scripts use the repository at your terminal’s current location.

```bash
tools_dir="$PWD"                         # Record the folder containing the two scripts
cd -- "/path/to/your/target-repository" &&    # Replace with the repo you want to work on
git rev-parse --show-toplevel &&             # Print the repo you’re about to use
git status -sb                               # Check its branch and working tree
```

Check that the printed path is the intended repository before running either tool. Keep the restore script outside the target working tree. An untracked copy inside that tree will make the restore’s clean-tree check stop.

## 1. Preview a merge with `git_merge.py`

The checker compares your current branch with the last-fetched `origin/main`. Change `INCOMING` near the top of `git_merge.py` to preview a different branch. During a merge in progress, it uses the incoming commit recorded in `MERGE_HEAD` and lists the paths still unresolved.

```bash
git fetch origin                         # Optional. Refresh origin/main before a new preview
python3 -u "$tools_dir/git_merge.py"      # Preview the merge and print both sides’ diffs
```

### Read the report

- **Local changes** and **Incoming changes** compare each side with the same common commit. The file names and diff hunks show what each side changed and where.
- **Paths changed on both sides** lists shared paths and overlapping line ranges where available. Two sides can change the same file and still merge cleanly.
- **Git merge prediction and conflict type** shows the result. A clean preview ends with the patch that the merge would apply to your local branch. If Git predicts a conflict, it prints the paths and conflict types, such as content, modify/delete, or add/add.

For example, if your local commit changed Python files and the incoming commit only changed `README.md`, the clean preview shows only the README patch as the change your local branch would receive. Your Python edits are already in your local commit.

### Apply a clean merge when you want both commits

For an example where **local `main`** is receiving **`origin/main`**, run the actual merge after reviewing the preview:

```bash
git merge --no-edit origin/main    # Merge the fetched branch into the current branch
git status -sb                     # Verify the local result
```

If the merge pauses, use `git status` to see which files need attention. Resolve each file, stage it with `git add -- path/to/file`, and run `git merge --continue` once the staged result looks right. Use `git merge --abort` to cancel an in-progress merge. Run `git push origin main` when you’re ready to publish the completed local merge.

## 2. Restore `main` with `git_restore.py`

Use this to move remote `main` to a chosen commit while preserving the previous version on a backup branch. This changes remote history and then updates your local `main` and its tracked files. GitHub branch protection must permit the force push.

The defaults are remote `origin`, branch `main`, and backup name `old-main`. Check the fetch and push URLs shown before confirming. You need permission to create a remote branch and force-push the branch you are restoring. Commit or stash any local work first. The script checks tracked changes and untracked files, and it stops if local commits are missing from the remote.

```bash
python3 -u "$tools_dir/git_restore.py"    # Run the guided restore from the target repository
```

### Answer the prompts

1. At **History to list**, press Enter to list the fetched `origin/main`, or enter a saved branch such as `origin/old-main`. The log shows commit IDs, author names and emails, and messages.
2. At **Target commit ID**, enter the short or full ID of the commit you want to restore. The script resolves it to a full ID and shows its message and changed files.
3. At **Unused backup branch name**, press Enter to use `old-main`, or enter a name that is free both locally and on the remote, such as `main-before-restore`.
4. Review the current commit, target commit, and remote URLs. Type `RESTORE` only when they are correct. Press Enter at that prompt to cancel.

### Verify the result

The script checks that the remote backup points to the reviewed pre-restore commit. It uses `--force-with-lease` so the restore can proceed only while remote `main` still points to that commit. After the push, it checks that the remote tip matches the target, updates local `main`, and prints the final status and commit ID.

To open the saved version later, run `git switch old-main` or use the backup name you chose. Switching branches updates the tracked files in the same repository folder. Run `git switch main` to return to the restored version.

### If the restore stops

| Message or situation | What to check |
| --- | --- |
| Local commits are missing from the remote | Review the displayed comparison and preserve your local commits before retrying. `<` is local `main` and `>` is fetched `origin/main`. |
| Backup branch name is already in use | Run the restore again and enter a fresh backup name. |
| Force push reports `stale info` | The remote changed after you reviewed it. Review the new comparison, then run the restore again with a fresh backup name if you still want to proceed. `<` is the previously reviewed tip and `>` is the newly fetched history. |
| GitHub rejects the force push | Read the rejection and check whether branch protection permits force-pushing the branch. |

<details>
<summary>Optional standalone copy-and-paste restore</summary>

Open Bash in the repository you want to restore. Copy the whole block, from the `python3` line through the final `PY`, and paste it into the terminal. If the terminal waits after pasting, press Enter to run it. The same confirmation and backup checks apply.

```bash
python3 -u - <<'PY'
import shlex
import subprocess

REMOTE = "origin"
BRANCH = "main"
DEFAULT_BACKUP = "old-main"


def git(*args, read=False):
    result = subprocess.run(
        ["git", "--no-pager", *args],
        check=True,
        text=True,
        stdout=subprocess.PIPE if read else None,
    )
    return result.stdout.strip() if read else None


def ask(prompt):
    # Python reads the script from stdin, so read answers from the terminal.
    with open("/dev/tty", encoding="utf-8") as terminal:
        print(prompt, end="", flush=True)
        return terminal.readline().strip()


def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}", read=True)


def remote_tip(destination, ref):
    rows = git("ls-remote", "--refs", "--", destination, ref, read=True)
    for row in rows.splitlines():
        commit_id, advertised_ref = row.split("\t", 1)
        if advertised_ref == ref:
            return commit_id
    return None


def require_clean():
    git("status", "-sb")
    if git("status", "--porcelain", "--untracked-files=all", read=True):
        raise SystemExit("Stop: save your local changes before running the restore.")


def restore():
    main_ref = f"refs/heads/{BRANCH}"
    tracking_ref = f"refs/remotes/{REMOTE}/{BRANCH}"

    print("\n1. Check the repository and review the remote tip")
    print("Repository:", git("rev-parse", "--show-toplevel", read=True))
    git("remote", "-v")
    require_clean()

    destinations = git("remote", "get-url", "--push", "--all", REMOTE, read=True).splitlines()
    if len(destinations) != 1:
        raise SystemExit("Stop: this restore needs one push destination.")
    destination = destinations[0]

    git("fetch", REMOTE, "--prune")
    local_id = commit(main_ref)
    current_main_id = commit(tracking_ref)
    print(f"Local {BRANCH}: {local_id}\nFetched {REMOTE}/{BRANCH}: {current_main_id}")
    git("log", "-5", "--oneline", current_main_id)

    if (
        remote_tip(REMOTE, main_ref) != current_main_id
        or remote_tip(destination, main_ref) != current_main_id
    ):
        raise SystemExit("Stop: the live branch tip differs from the fetched tip. Recheck the URLs and fetch again.")

    if git("rev-list", "--count", f"{current_main_id}..{local_id}", read=True) != "0":
        git("log", "--left-right", "--oneline", f"{local_id}...{current_main_id}")
        raise SystemExit("Stop: local commits are missing from the remote. Preserve and review them first.")

    print("\n2. Choose and inspect the target commit")
    history = ask(f"History to list [{REMOTE}/{BRANCH}]: ") or tracking_ref
    git("log", "--reverse", "--format=%h  %an <%ae>  %s", "--end-of-options", commit(history), "--")

    target = ask("Target commit ID from your repository: ")
    if not target:
        raise SystemExit("Cancelled.")
    target_commit_id = commit(target)
    if target_commit_id == current_main_id:
        raise SystemExit("The remote branch already points to that commit.")

    backup = ask(f"Unused backup branch name [{DEFAULT_BACKUP}]: ") or DEFAULT_BACKUP
    backup_ref = f"refs/heads/{backup}"
    git("check-ref-format", backup_ref)
    if (
        git("branch", "--list", "--format=%(refname)", "--", backup, read=True)
        or remote_tip(destination, backup_ref)
    ):
        raise SystemExit("Stop: that backup branch name is already in use.")

    print(f"Current commit to back up: {current_main_id}\nTarget commit:             {target_commit_id}")
    git("show", "--stat", target_commit_id)
    if ask(f"Type RESTORE to back up and rewrite {REMOTE}/{BRANCH}: ") != "RESTORE":
        raise SystemExit("Cancelled.")

    require_clean()
    git("switch", BRANCH)
    if commit(main_ref) != local_id:
        raise SystemExit("Stop: your local branch changed during review.")
    if local_id != current_main_id:
        git("merge", "--ff-only", current_main_id)

    print("\n3. Create and verify the backup branch")
    git("branch", "--", backup, current_main_id)
    git(
        "push", "-u", "--no-follow-tags",
        f"--force-with-lease={backup_ref}:", REMOTE, f"{backup_ref}:{backup_ref}",
    )
    if remote_tip(destination, backup_ref) != current_main_id:
        raise SystemExit("Stop: the remote backup does not match the reviewed commit.")

    print("\n4. Restore the remote branch with an explicit lease")
    try:
        git(
            "push", "--no-follow-tags",
            f"--force-with-lease={main_ref}:{current_main_id}", REMOTE,
            f"{target_commit_id}:{main_ref}",
        )
    except subprocess.CalledProcessError:
        git("fetch", REMOTE)
        git("log", "--left-right", "--oneline", f"{current_main_id}...{tracking_ref}")
        raise SystemExit(
            "Push failed. Review < previously reviewed and > newly fetched commits. "
            "If retrying after a remote change, use a fresh backup name."
        ) from None

    print("\n5. Verify the remote result and update the local branch")
    git("fetch", REMOTE)
    if commit(tracking_ref) != target_commit_id or remote_tip(destination, main_ref) != target_commit_id:
        raise SystemExit("Stop: the remote result differs from the target. Check the push result before retrying.")

    require_clean()
    if git("symbolic-ref", "HEAD", read=True) != main_ref or commit(main_ref) != current_main_id:
        raise SystemExit("Stop: the remote was updated, but the local branch changed during the restore.")

    git("reset", "--keep", target_commit_id)
    git("branch", "-u", f"{REMOTE}/{BRANCH}", BRANCH)
    if commit("HEAD") != target_commit_id:
        raise SystemExit("Stop: local verification did not find the target commit.")

    git("log", "-1", "--oneline")
    git("status", "-sb")
    print(f"Verified target: {target_commit_id}")
    print(f"Open the saved version later with: git switch -- {shlex.quote(backup)}")


try:
    restore()
except (subprocess.CalledProcessError, OSError) as exc:
    raise SystemExit(f"Stopped: {exc}") from None
PY
```

</details>

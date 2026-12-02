import shlex
import subprocess

REMOTE = "origin"
BRANCH = "main"
DEFAULT_BACKUP = "old-main"


def git(*args: str, read: bool = False) -> str:
    result = subprocess.run(
        ["git", "--no-pager", *args], check=True, text=True,
        stdout=subprocess.PIPE if read else None,
    )
    return (result.stdout or "").strip()


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        raise SystemExit("Cancelled.") from None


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
    if remote_tip(REMOTE, main_ref) != current_main_id or remote_tip(destination, main_ref) != current_main_id:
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
    if git("branch", "--list", "--format=%(refname)", "--", backup, read=True) or remote_tip(destination, backup_ref):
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
    git("push", "-u", "--no-follow-tags", f"--force-with-lease={backup_ref}:", REMOTE, f"{backup_ref}:{backup_ref}")
    if remote_tip(destination, backup_ref) != current_main_id:
        raise SystemExit("Stop: the remote backup does not match the reviewed commit.")

    print("\n4. Restore the remote branch with an explicit lease")
    try:
        git("push", "--no-follow-tags", f"--force-with-lease={main_ref}:{current_main_id}", REMOTE,
            f"{target_commit_id}:{main_ref}")
    except subprocess.CalledProcessError:
        git("fetch", REMOTE)
        git("log", "--left-right", "--oneline", f"{current_main_id}...{tracking_ref}")
        raise SystemExit("Push failed. Review < previously reviewed and > newly fetched commits. "
                        "If retrying after a remote change, use a fresh backup name.") from None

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


if __name__ == "__main__":
    try:
        restore()
    except (subprocess.CalledProcessError, OSError) as exc:
        raise SystemExit(f"Stopped: {exc}") from None

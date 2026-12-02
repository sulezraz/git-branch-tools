import re
import subprocess

INCOMING = "origin/main"
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@", re.MULTILINE)


def git(*args, check=True):
    return subprocess.run(
        ["git", "--no-pager", "--no-optional-locks", *args],
        text=True,
        encoding="utf-8",
        errors="surrogateescape",
        stdout=subprocess.PIPE,
        check=check,
    )


def output(*args):
    return git(*args).stdout


def patch(before, after, *paths):
    return output(
        "diff", "--no-color", "--no-ext-diff", "--no-textconv", "-M",
        "--unified=0", "--inter-hunk-context=0", before, after, "--", *paths,
    )


def changed_paths(base, tip):
    # Include both names when a file is renamed.
    fields = iter(
        output("diff", "--name-status", "-M", "-z", base, tip, "--")
        .split("\0")[:-1]
    )
    changes = {}
    for status in fields:
        changes[next(fields)] = status[0]
        if status[0] in "RC":
            changes[next(fields)] = status[0]
    return changes


def old_ranges(text):
    # Even positions represent base lines. Odd positions represent gaps
    # between those lines, where new lines can be inserted.
    for start, count in HUNK.findall(text):
        line, length = int(start), int(count or 1)
        if length:
            end = line + length - 1
            label = f"base lines {line}-{end}" if length > 1 else f"base line {line}"
            yield 2 * line, 2 * end, label
        else:
            label = f"insertion after base line {line}" if line else "insertion before line 1"
            yield 2 * line + 1, 2 * line + 1, label


def report():
    print(output("status", "-sb").rstrip())
    pending = git("rev-parse", "--verify", "--quiet", "MERGE_HEAD", check=False)
    incoming_ref = "MERGE_HEAD" if pending.returncode == 0 else INCOMING
    unresolved = output("diff", "--name-only", "--diff-filter=U").rstrip("\n")

    if unresolved and incoming_ref != "MERGE_HEAD":
        raise SystemExit(
            "Unmerged paths exist outside a normal merge. Check git status for the current operation."
        )

    ours = output("rev-parse", "--verify", "HEAD^{commit}").strip()
    theirs = output("rev-parse", "--verify", f"{incoming_ref}^{{commit}}").strip()
    print(f"\nLocal HEAD {ours[:12]} | Incoming {incoming_ref} {theirs[:12]}")

    if incoming_ref == "MERGE_HEAD":
        print("\nCurrently unresolved paths\n" + (unresolved or "  None"))
        print("The preview below recomputes the original merge before any manual resolutions.")

    base_result = git("merge-base", ours, theirs, check=False)
    if base_result.returncode == 1:
        raise SystemExit("No common ancestor. Git treats these as unrelated histories.")
    base_result.check_returncode()
    base = base_result.stdout.strip()

    for label, tip in (("Local changes", ours), ("Incoming changes", theirs)):
        print(f"\n{label} from common commit {base[:12]}")
        print(output("diff", "--name-status", "-M", base, tip, "--").rstrip() or "  None")
        print(patch(base, tip).rstrip())

    local_paths = changed_paths(base, ours)
    incoming_paths = changed_paths(base, theirs)
    shared = local_paths.keys() & incoming_paths.keys()

    print("\nPaths changed on both sides")
    if not shared:
        print("  None")

    for path in sorted(shared):
        print(f"  {path} (local {local_paths[path]}, incoming {incoming_paths[path]})")
        if local_paths[path] != "M" or incoming_paths[path] != "M":
            print("    See Git's merge result for this add, delete, rename, or type change.")
            continue

        literal_path = f":(top,literal){path}"
        local_ranges = list(old_ranges(patch(base, ours, literal_path)))
        incoming_ranges = list(old_ranges(patch(base, theirs, literal_path)))
        overlaps = [
            f"local {local_label} / incoming {incoming_label}"
            for lo, hi, local_label in local_ranges
            for start, end, incoming_label in incoming_ranges
            if max(lo, start) <= min(hi, end)
        ]

        if not local_ranges or not incoming_ranges:
            print("    No text ranges on at least one side. Check Git's result below.")
        elif overlaps:
            for overlap in overlaps:
                print(f"    Overlap on {overlap}")
        else:
            print("    No overlapping text ranges in these diffs.")

    print("\nGit merge prediction and conflict type")
    result = git("merge-tree", "--write-tree", "--name-only", ours, theirs, check=False)

    if result.returncode == 0:
        tree = result.stdout.strip()
        print("  Clean merge. Changes the merge would apply to local HEAD")
        print(output("diff", "--name-status", "-M", ours, tree, "--").rstrip() or "  None")
        print(patch(ours, tree).rstrip())
    elif result.returncode == 1:
        print(result.stdout.partition("\n")[2].strip())
        raise SystemExit(1)
    else:
        result.check_returncode()


try:
    report()
except subprocess.CalledProcessError as error:
    raise SystemExit(error.returncode) from None

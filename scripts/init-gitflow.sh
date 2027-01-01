#!/bin/sh
# Configure one clone and its linked worktrees without switching branches.
set -eu
git rev-parse --show-toplevel >/dev/null
for branch in main develop; do
    git show-ref --verify --quiet "refs/remotes/origin/$branch" || {
        echo "Missing origin/$branch. Fetch both shared branches first." >&2
        exit 1
    }
done
if git config --get core.hooksPath >/dev/null; then
    echo "Existing core.hooksPath found. Keep its hooks and integrate these guards manually." >&2
    exit 1
fi
hooks=$(git rev-parse --git-common-dir)/hooks
mkdir -p "$hooks"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/pre-commit" <<'HOOK'
#!/bin/sh
case "$(git symbolic-ref -q HEAD)" in
    refs/heads/main|refs/heads/develop)
        echo "Create a topic branch and open a pull request. See CONTRIBUTING.md." >&2
        exit 1 ;;
esac
HOOK
cp "$tmp/pre-commit" "$tmp/pre-merge-commit"
cat > "$tmp/pre-push" <<'HOOK'
#!/bin/sh
while read -r local_ref local_sha remote_ref remote_sha; do
    case "$remote_ref" in
        refs/heads/main|refs/heads/develop)
            echo "Direct push to $remote_ref blocked. Use a pull request." >&2
            exit 1 ;;
    esac
done
HOOK
for hook in pre-commit pre-merge-commit pre-push; do
    if [ -L "$hooks/$hook" ] || { [ -e "$hooks/$hook" ] && ! cmp -s "$tmp/$hook" "$hooks/$hook"; }; then
        echo "Refusing to replace $hooks/$hook. Integrate the guards manually." >&2
        exit 1
    fi
done
for hook in pre-commit pre-merge-commit pre-push; do
    install -m 755 "$tmp/$hook" "$hooks/$hook"
done
git config --local gitflow.branch.master main
git config --local gitflow.branch.develop develop
for kind in feature bugfix release hotfix support; do
    git config --local "gitflow.prefix.$kind" "$kind/"
done
git config --local gitflow.prefix.versiontag v
echo "GitFlow configured for main and develop, including linked worktrees."

#!/usr/bin/env python3
"""pre_tool hook guard for the homelab repo.

Two modes, selected from the payload:

- Subagent sessions (parent_session_id set): strict ALLOWLIST, fail-closed.
  Every command segment must be an allowed read-only operation; anything
  else is denied. This covers the dependency-audit agent, whose bash calls
  must stay read-only. Note: applies to all subagents, not just one agent.
- Main sessions: BLOCKLIST matched at command position (executable +
  subcommand). Known mutating/deploy commands are denied; everything else
  passes through to the normal permission prompt. Structural matching means
  text that merely mentions a blocked word (e.g. a grep pattern containing
  "pip install") does not trigger a denial.

Exit 0 with empty stdout allows the call; exit 0 with a JSON deny decision
on stdout blocks it. Unparseable payloads and non-shell tools fail open.
"""

import json
import os
import re
import shlex
import sys

# ---------------------------------------------------------------------------
# Main-session mode: blocklist, matched at command position.
#
# A rule fires only when a command segment's executable and subcommand
# match, so text that merely mentions a blocked word (a grep pattern
# containing "pip install", an echoed command name) does not false-positive.
# Main mode is permissive by design: anything unmatched falls through to the
# normal permission prompt.
# ---------------------------------------------------------------------------

# (executables, subcommands, reason). subcommands=None matches any invocation.
BLOCKLIST_RULES = [
    ({"ansible-playbook", "ansible-pull"}, None,
     "ansible-playbook/pull is a deploy command"),
    ({"kubectl"}, {"apply", "create", "delete", "replace", "patch",
                   "rollout", "scale", "drain", "cordon"},
     "kubectl apply/create/delete/patch/rollout modifies cluster state"),
    ({"helm"}, {"upgrade", "install", "uninstall", "rollback"},
     "helm upgrade/install/uninstall/rollback modifies cluster state"),
    ({"podman", "docker"}, {"run", "stop", "restart", "rm", "pull", "push",
                            "build"},
     "podman/docker run/stop/rm/pull/push/build changes container state"),
    ({"systemctl"}, {"start", "stop", "restart", "enable", "disable",
                     "daemon-reload"},
     "systemctl start/stop/restart/enable/disable changes service state"),
    ({"apt", "apt-get"}, {"install", "upgrade", "remove"},
     "apt install/upgrade/remove modifies the system"),
    ({"dnf", "yum"}, {"install", "upgrade"},
     "dnf/yum install/upgrade modifies the system"),
    ({"pip", "pip3"}, {"install"},
     "pip install modifies the environment"),
    ({"git"}, {"push", "commit", "merge", "rebase", "clean", "restore"},
     "git push/commit/merge/rebase/clean/restore mutates the repository"),
    ({"nft"}, {"add", "delete"}, "nft add/delete modifies firewall"),
    ({"ufw"}, {"enable", "disable", "allow", "deny"},
     "ufw enable/disable/allow/deny modifies firewall"),
]

# Global flags that take a value and can precede the subcommand.
VALUE_FLAGS = {
    "git": {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
            "--exec-path"},
    "kubectl": {"--context", "--cluster", "--user", "-n", "--namespace",
                "-s", "--server", "--kubeconfig", "--token", "--as",
                "--as-group", "--certificate-authority",
                "--client-certificate", "--client-key", "--request-timeout"},
    "helm": {"-n", "--namespace", "--kube-context", "--kubeconfig"},
    "podman": {"--url", "-H", "--host", "--connection"},
    "docker": {"-H", "--host", "--context", "--config"},
    "systemctl": {"-H", "--host", "-M", "--machine", "--root"},
}

SUDO_VALUE_FLAGS = {"-u", "--user", "-g", "--group", "-h", "--host"}

SAFE_DEV_TARGETS = {"/dev/null", "/dev/stdout", "/dev/stderr"}

# ---------------------------------------------------------------------------
# Subagent mode: allowlist (fail-closed)
# ---------------------------------------------------------------------------

# Read-only executables allowed with any arguments.
READ_ONLY = {
    "grep", "egrep", "fgrep", "rg", "ag", "find", "cat", "head", "tail", "less",
    "more", "wc", "sort", "uniq", "cut", "tr", "ls", "file", "stat", "du",
    "df", "free", "uptime", "uname", "whoami", "id", "groups", "hostname",
    "pwd", "date", "which", "whereis", "echo", "printf", "true", "false",
    "ps", "last", "w", "basename", "dirname", "readlink", "realpath",
    "md5sum", "sha256sum", "shasum", "jq", "test", "[", "column", "getent",
    "ss", "netstat", "lsof", "vmstat", "iostat",
}

# Tools whose subcommands must be read-only.
SUBCOMMAND_READ = {
    "kubectl": {"get", "describe", "logs", "api-resources", "api-versions",
                "version", "top"},
    "podman": {"ps", "inspect", "images", "logs", "version", "info", "port", "top"},
    "docker": {"ps", "inspect", "images", "logs", "version", "info", "port", "top"},
    "systemctl": {"status", "is-active", "is-enabled", "list-units",
                  "list-unit-files", "show", "cat"},
    "helm": {"list", "status", "get", "version", "search"},
}

GIT_READ = {"status", "log", "show", "diff", "ls-files", "rev-parse",
            "describe", "blame", "shortlog", "reflog", "grep", "whatchanged"}
GIT_BRANCH_EXACT = {("branch",), ("branch", "-a"), ("branch", "-r"),
                    ("branch", "-av"), ("branch", "-vv"), ("branch", "--list")}
GIT_TAG_EXACT = {("tag",), ("tag", "-l"), ("tag", "--list")}

REPORTS_DIR = ".agents/skills/dependency-audit/reports"

ENV_PREFIX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
OPERATOR_CHARS = set("&|;<>")


def deny(reason, command):
    print(json.dumps({
        "decision": "deny",
        "reason": ("Blocked by dependency-audit guard: " + reason
                   + ". Command was: " + command[:200]),
    }))


def split_segments(command):
    """Split into simple-command token lists. Returns None to deny."""
    if "`" in command or "$(" in command:
        return None  # command substitution runs unchecked commands
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return None  # unbalanced quotes
    segments, current, i = [], [], 0
    while i < len(tokens):
        tok = tokens[i]
        if tok and all(c in OPERATOR_CHARS for c in tok):
            if "<<" in tok:
                return None  # heredoc
            if ">" in tok:
                target = tokens[i + 1] if i + 1 < len(tokens) else ""
                if target not in ("/dev/null", "/dev/stdout", "/dev/stderr", "1", "2"):
                    return None  # redirection writes to a file
                i += 2
                continue
            if "<" in tok:
                i += 2  # input redirection is read-only; skip operator+target
                continue
            if current:  # ; && || | & — segment separator
                segments.append(current)
                current = []
            i += 1
            continue
        current.append(tok)
        i += 1
    if current:
        segments.append(current)
    return segments


def check_git(args):
    if not args:
        return True, ""  # prints help
    sub, rest = subcommand_arg("git", args)
    if not sub:
        return True, ""  # flags only: --version, --help, --exec-path
    if sub in GIT_READ:
        return True, ""
    if sub == "config":
        if any(a in ("--list", "-l", "--get", "--get-all", "--get-regexp") for a in rest):
            return True, ""
        return False, "git config without a read flag can write configuration"
    if sub == "remote":
        if not rest or rest[0] in ("-v", "--verbose", "show", "get-url"):
            return True, ""
        return False, "git remote %s can mutate remotes" % rest[0]
    if sub == "branch":
        if tuple([sub] + rest) in GIT_BRANCH_EXACT:
            return True, ""
        return False, "git branch is only allowed in list form"
    if sub == "tag":
        if tuple([sub] + rest) in GIT_TAG_EXACT:
            return True, ""
        return False, "git tag is only allowed in list form"
    if sub == "stash":
        if rest == ["list"]:
            return True, ""
        return False, "git stash is only allowed as 'stash list'"
    return False, "git %s is not read-only" % sub


def check_curl(args):
    deny_flags = {"-d", "--data", "--data-raw", "--data-binary", "--data-urlencode",
                  "-F", "--form", "-T", "--upload-file", "-o", "--output",
                  "-O", "--remote-name", "--remote-name-all"}
    i = 0
    while i < len(args):
        a = args[i]
        if a in deny_flags:
            return False, "curl %s can send data or write files" % a
        if a in ("-X", "--request"):
            method = args[i + 1].upper() if i + 1 < len(args) else ""
            if method not in ("GET", "HEAD"):
                return False, "curl -X %s is not read-only" % (method or "?")
            i += 2
            continue
        if a.startswith("--request="):
            method = a.split("=", 1)[1].upper()
            if method not in ("GET", "HEAD"):
                return False, "curl --request=%s is not read-only" % method
        if a.startswith(("--data", "--form", "--upload-file", "--output")):
            return False, "curl %s can send data or write files" % a.split("=")[0]
        i += 1
    return True, ""


def check_ansible(args):
    module, inner, i = "command", None, 0  # ad-hoc default module is command
    while i < len(args):
        a = args[i]
        if a in ("-m", "--module-name"):
            if i + 1 < len(args):
                module = args[i + 1]
            i += 2
            continue
        if a.startswith("--module-name="):
            module = a.split("=", 1)[1]
        elif a in ("-a", "--args"):
            if i + 1 < len(args):
                inner = args[i + 1]
            i += 2
            continue
        elif a.startswith("--args="):
            inner = a.split("=", 1)[1]
        i += 1
    if module in ("ping", "setup", "stat"):
        return True, ""
    if module in ("shell", "command", "raw"):
        if inner is None:
            return False, "ansible -m %s requires -a with a read-only command" % module
        return check_command(inner)  # the remote command must pass too
    return False, "ansible module '%s' is not read-only" % module


def check_ip(args):
    mutating = {"add", "del", "delete", "set", "replace", "change", "flush", "up", "down"}
    if any(a in mutating for a in args):
        return False, "ip with mutating arguments is not read-only"
    return True, ""


def check_sysctl(args):
    if any(a in ("-w", "--write") or "=" in a for a in args):
        return False, "sysctl -w or key=value writes kernel settings"
    return True, ""


def check_journalctl(args):
    if any(a.startswith(("--rotate", "--vacuum-size", "--vacuum-time",
                         "--vacuum-files", "--flush")) for a in args):
        return False, "journalctl rotation/vacuum mutates logs"
    return True, ""


def check_iptables(args):
    mutating = {"-A", "--append", "-D", "--delete", "-F", "--flush", "-I",
                "--insert", "-R", "--replace", "-X", "--delete-chain", "-N",
                "--new-chain", "-P", "--policy", "-Z", "--zero", "-E", "--rename-chain"}
    listed = any(a in ("-L", "--list", "-S", "--list-rules") for a in args)
    if not listed or any(a in mutating for a in args):
        return False, "iptables is only allowed in list form (-L/-S)"
    return True, ""


def check_nft(args):
    if args and args[0] == "list":
        return True, ""
    return False, "nft is only allowed as 'nft list ...'"


def check_dpkg(args):
    if args and args[0] in ("-l", "--list", "-L", "--listfiles", "-s",
                            "--status", "-S", "--search"):
        return True, ""
    return False, "dpkg is only allowed for query flags (-l, -L, -s, -S)"


def check_rpm(args):
    if args and (args[0].startswith("-q") or args[0] == "--query"):
        return True, ""
    return False, "rpm is only allowed for query flags (-q...)"


def check_mkdir(args):
    paths = [a for a in args if not a.startswith("-")]
    if paths and all(p.rstrip("/") == REPORTS_DIR
                     or p.rstrip("/").startswith(REPORTS_DIR + "/") for p in paths):
        return True, ""
    return False, "mkdir is only allowed for the reports directory"


def check_segment(tokens):
    while tokens and ENV_PREFIX.match(tokens[0]):
        tokens = tokens[1:]  # strip leading VAR=value assignments
    if not tokens:
        return True, ""
    exe = os.path.basename(tokens[0])
    args = tokens[1:]
    if exe in READ_ONLY:
        if exe == "find" and any(a.startswith("-exec") or a in ("-ok", "-okdir")
                                 for a in args):
            return False, "find -exec/-ok runs arbitrary commands"
        return True, ""
    if exe == "git":
        return check_git(args)
    if exe in SUBCOMMAND_READ:
        sub, _ = subcommand_arg(exe, args)
        if not sub:
            return True, ""  # prints help
        if sub in SUBCOMMAND_READ[exe]:
            return True, ""
        return False, "%s %s is not read-only" % (exe, sub)
    if exe == "curl":
        return check_curl(args)
    if exe == "ansible":
        return check_ansible(args)
    if exe == "ip":
        return check_ip(args)
    if exe == "sysctl":
        return check_sysctl(args)
    if exe == "journalctl":
        return check_journalctl(args)
    if exe == "iptables":
        return check_iptables(args)
    if exe == "nft":
        return check_nft(args)
    if exe == "dpkg":
        return check_dpkg(args)
    if exe == "rpm":
        return check_rpm(args)
    if exe == "mkdir":
        return check_mkdir(args)
    return False, "'%s' is not on the read-only allowlist" % exe


def check_command(command):
    """Allowlist check: every segment of the command must pass."""
    segments = split_segments(command)
    if segments is None:
        return False, "command uses substitution, heredoc, or file redirection"
    if not segments:
        return False, "empty command"
    for seg in segments:
        ok, reason = check_segment(seg)
        if not ok:
            return False, reason
    return True, ""


def subcommand_arg(exe, args):
    """Return (subcommand, rest): first positional arg, skipping global flags."""
    value_flags = VALUE_FLAGS.get(exe, set())
    i = 0
    while i < len(args):
        a = args[i]
        if a in value_flags:
            i += 2
            continue
        if any(a.startswith(f + "=") for f in value_flags):
            i += 1
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a, args[i + 1:]
    return "", []


def check_main_segment(tokens):
    """Return a deny reason if the segment matches the blocklist, else None."""
    while tokens and ENV_PREFIX.match(tokens[0]):
        tokens = tokens[1:]
    if not tokens:
        return None
    exe = os.path.basename(tokens[0]).lower()
    args = tokens[1:]
    if exe in ("sudo", "doas"):
        while args and args[0].startswith("-"):
            args = args[2 if args[0] in SUDO_VALUE_FLAGS else 1:]
        return check_main_segment(args)
    if exe == "env":
        rest = [a for a in args
                if not ENV_PREFIX.match(a) and not a.startswith("-")]
        return check_main_segment(rest)
    if exe in ("sh", "bash", "zsh", "dash"):
        for i, a in enumerate(args):
            if a == "-c" and i + 1 < len(args):
                return check_main(args[i + 1])
    if exe.startswith("python"):
        for i, a in enumerate(args[:-2]):
            if a == "-m" and args[i + 1] in ("pip", "pip3") \
                    and args[i + 2] == "install":
                return "pip install modifies the environment"
    if exe.startswith("mkfs"):
        return "mkfs formats filesystems"
    if exe == "iptables":
        if any(a.lower() in ("-a", "-d", "-f", "--append", "--delete",
                             "--flush") for a in args):
            return "iptables -A/-D/-F modifies firewall"
        return None
    sub, rest = subcommand_arg(exe, args)
    sub_l = sub.lower()
    for exes, subs, reason in BLOCKLIST_RULES:
        if exe in exes and (subs is None or sub_l in subs):
            return reason
    if exe == "git":
        if sub_l == "reset" and "--hard" in rest:
            return "git reset --hard destroys changes"
        if sub_l == "checkout" and "--" in rest:
            return "git checkout -- discards changes"
        if sub_l == "stash" and rest and rest[0].lower() == "drop":
            return "git stash drop destroys stashes"
    if exe == "rm":
        short = [a for a in args
                 if a.startswith("-") and not a.startswith("--")]
        longf = [a for a in args if a.startswith("--")]
        recursive = any("r" in f for f in short) or "--recursive" in longf
        force = any("f" in f for f in short) or "--force" in longf
        if recursive and force:
            return "rm -rf is destructive"
    if exe == "dd":
        if any(a.startswith(("if=", "of=")) for a in args):
            return "dd can destroy data"
    if exe == "chmod":
        if any("777" in a for a in args):
            return "chmod 777 is a security risk"
    if exe == "chown":
        if any(a.lower() in ("-r", "--recursive") for a in args):
            return "recursive chown can break systems"
    return None


def check_main(command):
    """Main-session blocklist check; returns a deny reason or None.

    Fail-open on unparseable input: main mode is permissive by design and
    unmatched commands fall through to the normal permission prompt.
    """
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return None
    segments, current, i = [], [], 0
    while i < len(tokens):
        tok = tokens[i]
        if tok and all(c in OPERATOR_CHARS for c in tok):
            if ">" in tok:
                target = tokens[i + 1] if i + 1 < len(tokens) else ""
                if target.startswith("/dev/") \
                        and target not in SAFE_DEV_TARGETS:
                    return "writing to /dev is dangerous"
            if current:
                segments.append(current)
                current = []
            i += 1
            continue
        current.append(tok)
        i += 1
    if current:
        segments.append(current)
    for seg in segments:
        reason = check_main_segment(seg)
        if reason:
            return reason
    return None


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return 0  # fail open on unparseable payloads
    if not isinstance(payload, dict):
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0  # non-shell tool or non-object arguments; nothing to guard
    command = tool_input.get("command")
    if not isinstance(command, str) or not command:
        return 0

    if payload.get("parent_session_id"):
        ok, reason = check_command(command)
        if not ok:
            deny(reason, command)
        return 0

    reason = check_main(command)
    if reason:
        deny(reason, command)
    return 0


if __name__ == "__main__":
    sys.exit(main())

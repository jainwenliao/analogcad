# -*- coding: utf-8 -*-
"""通过 Git Credential Manager 的网页登录创建 GitHub 仓库并推送当前项目。"""
import json
import subprocess
import sys
import urllib.error
import urllib.request

REPO_NAME = "analogcad"
DESCRIPTION = "A PyQt5 based analog CAD assistant GUI."
REPO_DIR = r"D:\python_workspace\AnalogCAD"


def run(cmd, input_text=None, check=True):
    result = subprocess.run(
        cmd,
        input=input_text,
        capture_output=True,
        text=True,
        cwd=REPO_DIR,
    )
    if check and result.returncode != 0:
        raise RuntimeError(
            "Command failed: %s\n%s" % (" ".join(cmd), result.stderr[-2000:])
        )
    return result.stdout.strip()


def get_credentials():
    out = run(
        ["git", "credential", "fill"],
        input_text="protocol=https\nhost=github.com\n\n",
    )
    values = {}
    for line in out.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    if not values.get("username") or not values.get("password"):
        raise RuntimeError("No cached GitHub credentials available")
    return values["username"], values["password"]


def api(method, path, token, payload=None):
    headers = {
        "Authorization": "Bearer %s" % token,
        "Accept": "application/vnd.github+json",
        "User-Agent": "analogcad-upload",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        "https://api.github.com%s" % path,
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"message": body[:500]}
        return exc.code, parsed


def main():
    username, token = get_credentials()
    status, user = api("GET", "/user", token)
    if status != 200:
        raise RuntimeError("GitHub authentication failed: %s" % user)
    login = user.get("login") or username
    display_name = user.get("name") or login
    email = "%s@users.noreply.github.com" % login

    status, repo = api(
        "POST",
        "/user/repos",
        token,
        {
            "name": REPO_NAME,
            "description": DESCRIPTION,
            "private": False,
        },
    )
    if status == 201:
        print("Created repository: %s" % repo["html_url"])
    elif status in (409, 422) and (
        "exists" in str(repo.get("message", "")).lower()
        or "already" in str(repo.get("errors", "")).lower()
    ):
        status, repo = api("GET", "/repos/%s/%s" % (login, REPO_NAME), token)
        if status != 200:
            raise RuntimeError("Could not access existing repository: %s" % repo)
        print("Using existing repository: %s" % repo["html_url"])
    else:
        raise RuntimeError("Could not create repository: %s" % repo)

    run(["git", "config", "user.name", display_name])
    run(["git", "config", "user.email", email])
    run(["git", "add", "-A"])

    # git diff --quiet exits 1 when there are staged changes.
    status_result = subprocess.run(
        ["git", "diff", "--cached", "--quiet"], cwd=REPO_DIR
    )
    if status_result.returncode != 0:
        run(["git", "commit", "-m", "Initial commit: AnalogCAD project"])
    else:
        print("No staged changes to commit")

    clean_url = "https://github.com/%s/%s.git" % (login, REPO_NAME)
    push_url = "https://x-access-token:%s@github.com/%s/%s.git" % (
        token,
        login,
        REPO_NAME,
    )
    run(["git", "remote", "remove", "origin"], check=False)
    run(["git", "remote", "add", "origin", clean_url])
    run(["git", "push", push_url, "main"])
    print("Pushed to: %s" % clean_url)
    print("Commit: %s" % run(["git", "rev-parse", "--short", "HEAD"]))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        sys.exit(1)

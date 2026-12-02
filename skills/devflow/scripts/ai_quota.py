#!/usr/bin/env python3
"""查询 Codex (ChatGPT 订阅) 与 Antigravity (agy) 的额度。

- Codex : `codex -s read-only -a never app-server` JSON-RPC
          initialize -> initialized -> account/rateLimits/read
          按 windowDurationMins 分类 (300=5小时, 10080=每周)。
- agy   : `AGY_CLI_DISABLE_AUTO_UPDATE=true agy -p /usage --output-format json`
          先检查版本 >= 1.1.11 (更旧版本会把 /usage 当 prompt 消耗额度)。

两个服务互相独立；任一失败不影响另一个。
用法: ai_quota.py [--json] [--only codex|agy] [--timeout 60]
退出码: 0 全部成功；1 至少一个服务失败/未登录。
不会打印或保存任何 token。
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SCHEMA_VERSION = 1
TZ = ZoneInfo("Asia/Shanghai")
HOME = os.path.expanduser("~")


def _version_key(path):
    m = re.search(r"v(\d+)\.(\d+)\.(\d+)", path)
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def _init_path():
    extra = [f"{HOME}/.local/bin", f"{HOME}/.agentflow/bin", "/usr/local/bin"]
    nvm_bins = sorted(glob.glob(f"{HOME}/.nvm/versions/node/*/bin"), key=_version_key)
    if nvm_bins:
        extra.insert(1, nvm_bins[-1])
    cur = os.environ.get("PATH", "").split(":")
    merged = [p for p in extra if os.path.isdir(p) and p not in cur] + [p for p in cur if p]
    os.environ["PATH"] = ":".join(merged)


_init_path()
# 可选: 用 AGY_DBUS_ADDRESS 指定 agy 钥匙串所在的 D-Bus 总线 (无头 Linux 才需要)
if os.environ.get("AGY_DBUS_ADDRESS"):
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = os.environ["AGY_DBUS_ADDRESS"]
MIN_AGY = (1, 1, 11)


class NotLoggedIn(Exception):
    pass


def fmt_ts(ts):
    if ts is None:
        return "未知"
    if isinstance(ts, str):
        try:
            d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            return ts
    else:
        d = datetime.fromtimestamp(float(ts), tz=timezone.utc)
    d = d.astimezone(TZ)
    delta = d - datetime.now(TZ)
    secs = int(delta.total_seconds())
    if secs > 0:
        h, m = divmod(secs // 60, 60)
        d_, h = divmod(h, 24)
        rel = (f"{d_}天" if d_ else "") + (f"{h}小时" if h or d_ else "") + f"{m}分钟后"
    else:
        rel = "已重置"
    return f"{d.strftime('%m-%d %H:%M')} (北京时间, {rel})"


# ---------------------------------------------------------------- Codex
def label_window(mins):
    if mins is None:
        return "未知窗口"
    return {300: "5小时", 10080: "每周", 43200: "每月"}.get(int(mins), f"{int(mins)}分钟")


def query_codex(timeout):
    if not shutil.which("codex"):
        raise RuntimeError("未安装 codex 命令行")
    p = subprocess.Popen(
        ["codex", "-s", "read-only", "-a", "never", "app-server"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, bufsize=1,
    )
    deadline = time.time() + timeout

    def send(m):
        p.stdin.write(json.dumps(m) + "\n")
        p.stdin.flush()

    def wait(i):
        import select
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise RuntimeError("codex app-server 响应超时")
            r, _, _ = select.select([p.stdout], [], [], left)
            if not r:
                continue
            line = p.stdout.readline()
            if not line:
                raise RuntimeError("codex app-server 意外退出")
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("id") == i:
                return m

    try:
        send({"id": 1, "method": "initialize",
              "params": {"clientInfo": {"name": "ai-quota", "version": "0.1"}}})
        wait(1)
        send({"method": "initialized"})
        send({"id": 2, "method": "account/rateLimits/read"})
        resp = wait(2)
    finally:
        try:
            p.stdin.close()
            p.wait(timeout=10)
        except Exception:
            p.kill()
    if "error" in resp:
        msg = str(resp["error"].get("message", resp["error"]))
        if "authentication required" in msg or "not logged" in msg.lower():
            raise NotLoggedIn(msg)
        raise RuntimeError(msg)
    res = resp["result"]
    buckets = res.get("rateLimitsByLimitId") or {}
    main = res.get("rateLimits") or {}
    if not buckets and main:
        buckets = {main.get("limitId") or "codex": main}
    out = {"plan": main.get("planType"), "credits": main.get("credits"), "limits": []}
    for lid, snap in buckets.items():
        for slot in ("primary", "secondary"):
            w = (snap or {}).get(slot)
            if not w:
                continue
            out["limits"].append({
                "limit_id": lid, "name": snap.get("limitName"),
                "window": label_window(w.get("windowDurationMins")),
                "window_minutes": w.get("windowDurationMins"),
                "used_percent": w.get("usedPercent"),
                "remaining_percent": None if w.get("usedPercent") is None else 100 - w["usedPercent"],
                "resets_at": w.get("resetsAt"),
                "resets_at_cn": fmt_ts(w.get("resetsAt")),
            })
    out["reached"] = main.get("rateLimitReachedType")
    return out


def render_codex(d):
    lines = [f"【Codex】套餐: {d.get('plan') or '未知'}"]
    if not d["limits"]:
        lines.append("  未返回任何额度窗口")
    for l in d["limits"]:
        tag = "" if l["limit_id"] in (None, "codex") else f"[{l['name'] or l['limit_id']}] "
        lines.append(f"  {tag}{l['window']}: 已用 {l['used_percent']}% / 剩余 {l['remaining_percent']}%, "
                     f"重置 {l['resets_at_cn']}")
    c = d.get("credits") or {}
    if c.get("hasCredits") or c.get("balance") not in (None, "", "0"):
        lines.append(f"  额外 credits: {'无限' if c.get('unlimited') else c.get('balance')}")
    if d.get("reached"):
        lines.append(f"  ⚠ 已触达限额: {d['reached']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- agy
def agy_version():
    out = subprocess.run(["agy", "--version"], capture_output=True, text=True, timeout=30,
                         env={**os.environ, "AGY_CLI_DISABLE_AUTO_UPDATE": "true"}, stdin=subprocess.DEVNULL)
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", out.stdout + out.stderr)
    if not m:
        raise RuntimeError(f"无法解析 agy 版本: {(out.stdout + out.stderr).strip()[:100]}")
    return tuple(int(x) for x in m.groups())


def walk(o, path=()):
    """遍历 JSON, 找出带 remaining_fraction / reset_time 的配额对象。"""
    if isinstance(o, dict):
        if any(k in o for k in ("remaining_fraction", "remainingFraction")):
            yield path, o
        for k, v in o.items():
            yield from walk(v, path + (k,))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, path + (i,))


def query_agy(timeout):
    if not shutil.which("agy"):
        raise RuntimeError("未安装 agy 命令行")
    ver = agy_version()
    if ver < MIN_AGY:
        raise RuntimeError(f"agy 版本 {'.'.join(map(str, ver))} 低于 1.1.11, 为避免消耗额度已跳过, 请升级")
    stub = tempfile.mkdtemp(prefix="agy-stub-")
    try:
        for n in ("xdg-open", "open", "sensible-browser"):  # 未登录时禁止拉起浏览器
            fp = os.path.join(stub, n)
            open(fp, "w").write("#!/bin/sh\nexit 1\n")
            os.chmod(fp, 0o755)
        env = {**os.environ, "AGY_CLI_DISABLE_AUTO_UPDATE": "true", "PATH": stub + ":" + os.environ["PATH"]}
        try:
            r = subprocess.run(["agy", "-p", "/usage", "--output-format", "json"],
                               capture_output=True, text=True, timeout=max(timeout, 90), env=env,
                               stdin=subprocess.DEVNULL, cwd=tempfile.gettempdir())
        except subprocess.TimeoutExpired as e:
            out = (e.stdout.decode() if isinstance(e.stdout, bytes) else e.stdout) or ""
            if "authentication required" in out.lower():
                raise NotLoggedIn("agy 未登录 (等待授权码超时)")
            raise RuntimeError("agy /usage 超时")
    finally:
        shutil.rmtree(stub, ignore_errors=True)
    text = r.stdout
    low = (text + r.stderr).lower()
    j = None
    for cand in (text, text[text.find("{"):] if "{" in text else ""):
        try:
            j = json.loads(cand)
            break
        except ValueError:
            for line in reversed(text.strip().splitlines()):
                try:
                    j = json.loads(line)
                    break
                except ValueError:
                    continue
            if j is not None:
                break
    if "authentication required" in low or "authentication failed" in low or ("sign in" in low and j is None):
        raise NotLoggedIn("agy 未登录")
    if j is None:
        raise RuntimeError(f"无法解析 agy 输出: {text[:200]!r} {r.stderr[:200]!r}")
    if isinstance(j, dict) and j.get("status") == "ERROR":
        err = str(j.get("error", ""))
        if "auth" in err.lower():
            raise NotLoggedIn(err)
        raise RuntimeError(err or "agy 返回 ERROR")
    WIN = {"weekly": "每周", "5h": "5小时"}
    items = []
    groups = ((j.get("command") or {}).get("data") or {}).get("groups") if isinstance(j, dict) else None
    for g in groups or []:
        for bk in g.get("buckets") or []:
            frac = bk.get("remaining_fraction")
            w = bk.get("window") or bk.get("id")
            items.append({
                "group": g.get("name"),
                "bucket_id": bk.get("id"),
                "window": WIN.get(w, str(w)),
                "remaining_fraction": frac,
                "remaining_percent": None if frac is None else round(float(frac) * 100),
                "reset_time": bk.get("reset_time"),
                "reset_time_cn": fmt_ts(bk.get("reset_time")),
            })
    if not items:  # 结构变化时的兜底: 通配解析
        for path, o in walk(j):
            frac = o.get("remaining_fraction", o.get("remainingFraction"))
            rt = o.get("reset_time", o.get("resetTime", o.get("resetAt")))
            items.append({"group": ".".join(str(p) for p in path), "bucket_id": None,
                          "window": o.get("window") or o.get("name") or "?",
                          "remaining_fraction": frac,
                          "remaining_percent": None if frac is None else round(float(frac) * 100),
                          "reset_time": rt, "reset_time_cn": fmt_ts(rt)})
    return {"version": ".".join(map(str, ver)), "quotas": items, "raw": j}


def render_agy(d):
    lines = [f"【Antigravity agy {d['version']}】"]
    if not d["quotas"]:
        lines.append("  未解析到配额条目 (用 --json 查看 raw 原始输出)")
    cur = object()
    for q in d["quotas"]:
        if q["group"] != cur:
            cur = q["group"]
            lines.append(f"  {cur}")
        lines.append(f"    {q['window']}: 剩余 {q['remaining_percent']}%, 重置 {q['reset_time_cn']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--only", choices=["codex", "agy"])
    ap.add_argument("--timeout", type=int, default=60)
    a = ap.parse_args()
    services = [("codex", query_codex, render_codex), ("agy", query_agy, render_agy)]
    result, texts, bad = {}, [], False
    for name, fn, rnd in services:
        if a.only and a.only != name:
            continue
        label = "Codex" if name == "codex" else "Antigravity(agy)"
        try:
            d = fn(a.timeout)
            result[name] = {"ok": True, **d}
            texts.append(rnd(d))
        except NotLoggedIn as e:
            bad = True
            result[name] = {"ok": False, "error": "not_logged_in", "detail": str(e)}
            texts.append(f"【{label}】未登录: 请先在本机运行 codex login / agy 完成登录")
        except Exception as e:
            bad = True
            result[name] = {"ok": False, "error": "failed", "detail": str(e)}
            texts.append(f"【{label}】查询失败: {e}")
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    if a.json:
        print(json.dumps({"schema_version": SCHEMA_VERSION, "checked_at": now + " Asia/Shanghai", "services": result},
                         ensure_ascii=False, indent=2, default=str))
    else:
        print(f"额度汇总 ({now} 北京时间)\n" + "\n".join(texts))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

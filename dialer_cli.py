#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
联想 Magic Bay LTE 拨号器 —— 终端版

用于没有 python3-tk（图形库）的环境，例如离线安装的银河麒麟。
只依赖 Python 标准库，不导入 tkinter。

用法：
    lte-dialer --cli          以终端交互模式运行
    sudo lte-dialer --cli     直接用管理员权限运行，避免中途提权
"""

import os
import re
import shutil
import subprocess
import sys

NMCLI = shutil.which("nmcli") or "/usr/bin/nmcli"
MMCLI = shutil.which("mmcli") or "/usr/bin/mmcli"
PKEXEC = shutil.which("pkexec") or "/usr/bin/pkexec"

PROFILE_NAME = "物联网卡-LTE"

APN_PRESETS = [
    ("unim2m.njm2mapn", "联通物联网"),
    ("scuiot", "联通物联网"),
    ("3gnet", "联通 4G 上网卡"),
    ("wonet", "联通 4G"),
    ("uninet", "联通 3G"),
    ("cmiot", "移动物联网"),
    ("cmiot.gd", "移动物联网(广东)"),
    ("cmnet", "移动上网卡"),
    ("ctiot", "电信物联网"),
    ("ctnet", "电信上网卡"),
    ("ctlte", "电信 4G"),
    ("internet", "通用/测试"),
]

PRIV_HINTS = re.compile(
    r"Insufficient privileges|not authorized|Not authorized|Access denied"
    r"|权限不足|需要认证|authentication required|无权限",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- 工具函数

def parse_keyvalue(text):
    d = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        if key.startswith("modem."):
            d[key] = val.strip()
    return d


def clean_mm(value):
    value = (value or "").strip()
    return "" if value in ("--", "-", "") else value


def run_cmd(cmd, timeout=120):
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            env=dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8"),
        )
        return p.returncode == 0, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return False, "命令执行超时（%d 秒）" % timeout
    except FileNotFoundError:
        return False, "找不到命令：%s" % cmd[0]
    except Exception as exc:  # noqa: BLE001
        return False, "执行异常：%s" % exc


def is_root():
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


def run_privileged(cmd, timeout=180, quiet=False):
    """先按当前身份执行，权限不足时用 pkexec 提权。"""
    ok, out = run_cmd(cmd, timeout=timeout)
    if ok or not PRIV_HINTS.search(out):
        return ok, out

    if is_root():
        return ok, out

    if not quiet:
        print("  当前用户权限不足，需要管理员授权…")
    if not os.path.exists(PKEXEC):
        return False, out + "\n系统缺少 pkexec，请用 sudo 重新运行本程序。"

    ok2, out2 = run_cmd([PKEXEC] + cmd, timeout=timeout)
    if ok2:
        return True, out2
    if "dismissed" in out2.lower() or "not authorized" in out2.lower():
        return False, "授权被取消，操作未执行。"
    return False, out2 or out


# ---------------------------------------------------------------- 状态读取

def read_modem():
    ok, out = run_cmd([MMCLI, "-L"], timeout=15)
    if not ok:
        return {"error": "ModemManager 无响应。%s" % out.strip()}

    m = re.search(r"/Modem/(\d+)", out)
    if not m:
        return None
    idx = m.group(1)

    ok, kv_text = run_cmd([MMCLI, "-m", idx, "--output-keyvalue"], timeout=20)
    if not ok:
        return {"error": "读取模组信息失败。%s" % kv_text.strip()}

    kv = parse_keyvalue(kv_text)
    info = {
        "model": clean_mm(kv.get("modem.generic.model", "")) or "未知",
        "state": clean_mm(kv.get("modem.generic.state", "")) or "unknown",
        "operator": clean_mm(kv.get("modem.3gpp.operator-name", "")),
        "tech": clean_mm(kv.get("modem.generic.access-technologies.value[1]", "")),
        "signal": clean_mm(kv.get("modem.generic.signal-quality.value", "")),
        "reg_state": clean_mm(kv.get("modem.3gpp.registration-state", "")),
        "fail_reason": clean_mm(kv.get("modem.generic.state-failed-reason", "")),
        "ip": "",
        "nm_state": "",
    }

    ok_ip, ip_out = run_cmd(["ip", "-4", "-o", "addr", "show", "wwan0"], timeout=10)
    if ok_ip:
        mm = re.search(r"inet (\d+\.\d+\.\d+\.\d+/\d+)", ip_out)
        if mm:
            info["ip"] = mm.group(1)

    ok_nm, nm_out = run_cmd(
        [NMCLI, "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"],
        timeout=15,
    )
    if ok_nm:
        for line in nm_out.splitlines():
            parts = line.split(":")
            if len(parts) >= 3 and parts[1] == "gsm":
                held = parts[3] if len(parts) > 3 else ""
                info["nm_state"] = parts[2] + ((" / " + held) if held else "")
    return info


def profile_exists():
    ok, out = run_cmd([NMCLI, "-t", "-f", "NAME", "connection", "show"], timeout=15)
    return ok and PROFILE_NAME in [x.strip() for x in out.splitlines()]


def gsm_port():
    ok, out = run_cmd([NMCLI, "-t", "-f", "DEVICE,TYPE", "device", "status"], timeout=15)
    if not ok:
        return ""
    for line in out.splitlines():
        dev, _, dtype = line.partition(":")
        if dtype.strip() == "gsm" and dev.strip():
            return dev.strip()
    return ""


# ---------------------------------------------------------------- 界面

STATE_MAP = {
    "registered": "已注册", "enabled": "已启用", "searching": "正在搜网",
    "registering": "注册中", "connecting": "连接中", "connected": "已连接",
    "disconnecting": "断开中", "disabled": "已关闭", "locked": "被锁定",
    "failed": "失败",
}
NM_MAP = {
    "disconnected": "未连接", "connected": "已连接", "activated": "已连接",
    "unavailable": "不可用", "unmanaged": "未托管", "connecting": "连接中",
    "activating": "激活中", "deactivating": "断开中", "failed": "失败",
}


def signal_bar(value):
    if not value.isdigit():
        return "----------"
    n = int(value)
    filled = int(round(n / 10.0))
    return "#" * filled + "-" * (10 - filled) + "  %d%%" % n


def show_status(info):
    print()
    print("=" * 56)
    print(" 联想 Magic Bay LTE 拨号器")
    print("=" * 56)
    if info is None:
        print(" 设备状态 : 未检测到模组")
        print("-" * 56)
        print(" 请确认网卡已插好，然后选 4 刷新。")
        return
    if info.get("error"):
        print(" 错误     : %s" % info["error"])
        return

    state = info["state"]
    text = STATE_MAP.get(state, state)
    if info["fail_reason"]:
        text += "（%s）" % info["fail_reason"]
    print(" 模组型号 : %s" % info["model"])
    print(" 模组状态 : %s" % text)
    print(" 运营商   : %s" % (info["operator"] or "未搜索"))
    print(" 接入技术 : %s" % ((info["tech"] or "--").upper()))
    print(" 信号强度 : %s" % signal_bar(info["signal"]))
    print(" 数据 IP  : %s" % (info["ip"] or "未分配"))

    nm = info["nm_state"]
    if nm:
        st, _, held = nm.partition(" / ")
        nm_text = NM_MAP.get(st.strip(), st.strip())
        if held.strip():
            nm_text += " · " + held.strip()
    else:
        nm_text = "无配置"
    print(" 系统连接 : %s" % nm_text)
    print("-" * 56)


def ask_apn():
    print()
    print(" 常用接入点：")
    for i, (apn, desc) in enumerate(APN_PRESETS, 1):
        print("   %2d) %-18s %s" % (i, apn, desc))
    print("    0) 手动输入自定义 APN")
    print()
    cur = input(" 请选择接入点 [直接回车=unim2m.njm2mapn]: ").strip()
    if not cur:
        return "unim2m.njm2mapn"
    if cur.isdigit():
        idx = int(cur)
        if 1 <= idx <= len(APN_PRESETS):
            return APN_PRESETS[idx - 1][0]
        if idx == 0:
            return input(" 请输入 APN: ").strip()
    return cur


# ---------------------------------------------------------------- 动作

def do_connect():
    if not is_root():
        print("  提示：非 root 运行时，拨号会请求管理员授权（弹出认证框）。")
    apn = ask_apn()
    if not apn:
        print("  未填写 APN，已取消。")
        return

    port = gsm_port()
    if port:
        print("  设备端口：%s" % port)
    else:
        print("  警告：NetworkManager 未报告 gsm 设备，将尝试自动匹配。")

    if profile_exists():
        print("  更新已有配置…")
        cmd = [NMCLI, "connection", "modify", PROFILE_NAME,
               "gsm.apn", apn, "ipv4.method", "auto"]
        if port:
            cmd += ["connection.interface-name", port]
    else:
        print("  创建新配置…")
        cmd = [NMCLI, "connection", "add", "type", "gsm", "con-name", PROFILE_NAME]
        if port:
            cmd += ["ifname", port]
        cmd += ["apn", apn, "ipv4.method", "auto"]

    ok, out = run_privileged(cmd)
    if not ok:
        print("  配置写入失败：")
        print("  " + (out or "").strip()[:600])
        return

    print("  正在激活连接（通常 10~30 秒）…")
    run_privileged([NMCLI, "connection", "down", PROFILE_NAME], timeout=60, quiet=True)
    ok, out = run_privileged([NMCLI, "connection", "up", PROFILE_NAME], timeout=180)
    print("  " + (out or "").strip()[:600])
    if ok:
        print("  拨号成功。")
    else:
        print("  拨号失败。若为超时，多半是 APN 不对，请向卡商确认定向 APN。")


def do_disconnect():
    if not profile_exists():
        print("  当前没有本工具创建的连接配置。")
        return
    ok, out = run_privileged([NMCLI, "connection", "down", PROFILE_NAME])
    print("  " + (out or "").strip()[:400])
    print("  已断开。" if ok else "  断开未成功，请查看上面的输出。")


def do_reset():
    print()
    ans = input("  将删除连接配置「%s」，断开数据连接并恢复原状。确认？[y/N]: "
                % PROFILE_NAME).strip().lower()
    if ans not in ("y", "yes"):
        print("  已取消。")
        return
    if profile_exists():
        ok, out = run_privileged([NMCLI, "connection", "delete", PROFILE_NAME])
        print("  " + (out or "").strip()[:400])
        print("  配置已删除。" if ok else "  删除失败。")
    else:
        print("  配置不存在，无需删除。")
    run_privileged([NMCLI, "device", "disconnect", "wwan0"], quiet=True)
    print("  已恢复原状。")


def main():
    print()
    print(" 联想 Magic Bay LTE 拨号器（终端模式）")
    print(" 提示：以 root 运行可避免每次操作都请求授权，例如 sudo lte-dialer --cli")

    while True:
        info = read_modem()
        show_status(info)

        print("  1) 拨号连接    2) 断开连接")
        print("  3) 重置配置    4) 刷新状态    5) 退出")
        print("-" * 56)
        try:
            choice = input(" 请选择 [1-5]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if choice == "1":
            do_connect()
        elif choice == "2":
            do_disconnect()
        elif choice == "3":
            do_reset()
        elif choice == "4":
            continue
        elif choice == "5":
            return 0
        else:
            print("  无效选择，请输入 1-5。")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        sys.exit(0)

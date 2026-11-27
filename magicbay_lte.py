#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
联想 Magic Bay LTE（高通 MDM9207 / MBIM）物联网卡拨号工具

适用：UOS / deepin / 通用 Linux
依赖：python3-tk、ModemManager、NetworkManager（系统自带，无需额外安装）

功能：
  · 实时显示模组状态（注册状态、运营商、接入技术、信号、IP）
  · 选择/自定义 APN（接入点），支持用户名密码与 IP 类型
  · 一键拨号、断开、重置配置（彻底回退到插入前状态）

作者：大悠  2026-11-27
"""

import os
import re
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import tkinter.font as tkfont

# ---------------------------------------------------------------- 常量

PROFILE_NAME = "物联网卡-LTE"

NMCLI = shutil.which("nmcli") or "/usr/bin/nmcli"
MMCLI = shutil.which("mmcli") or "/usr/bin/mmcli"
PKEXEC = shutil.which("pkexec") or "/usr/bin/pkexec"

# 常见接入点。物联网卡几乎都是卡商指定的定向 APN，务必以卡商说法为准。
APN_PRESETS = [
    "unim2m.njm2mapn    联通物联网",
    "scuiot             联通物联网",
    "3gnet              联通 4G 上网上卡",
    "wonet              联通 4G",
    "uninet             联通 3G",
    "cmiot              移动物联网",
    "cmiot.gd           移动物联网(广东)",
    "cmnet              移动上网卡",
    "ctiot              电信物联网",
    "ctnet              电信上网卡",
    "ctlte              电信 4G",
    "internet           通用/测试",
]

PRIV_HINTS = re.compile(
    r"Insufficient privileges|not authorized|Not authorized|Access denied"
    r"|权限不足|需要认证|authentication required|无权限",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- 纯函数（可单测）

def parse_keyvalue(text):
    """把 mmcli --output-keyvalue 的输出解析成 dict。"""
    d = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        if not key.startswith("modem."):
            continue
        d[key] = val.strip()
    return d


def extract_apn(text):
    """从 'unim2m.njm2mapn    联通物联网' 这种展示串里取出真正的 APN 值。"""
    text = (text or "").strip()
    if not text:
        return ""
    token = text.split()[0]
    return token


def clean_mm(value):
    """mmcli 用 '--' 表示空值。"""
    value = (value or "").strip()
    return "" if value in ("--", "-", "") else value


# ---------------------------------------------------------------- 命令执行

def run_cmd(cmd, timeout=120):
    """普通权限执行，返回 (ok, output)。"""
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


def run_privileged(cmd, timeout=180, log=None):
    """
    先以当前用户执行；若因权限被拒，则用 pkexec 提权重试
    （会弹出系统认证框，输入登录密码即可）。
    """
    ok, out = run_cmd(cmd, timeout=timeout)
    if ok or not PRIV_HINTS.search(out):
        return ok, out

    if log:
        log("当前用户权限不足，请求管理员授权…")
    if not os.path.exists(PKEXEC):
        return False, out + "\n系统缺少 pkexec，请改用 sudo 手动执行。"

    ok2, out2 = run_cmd([PKEXEC] + cmd, timeout=timeout)
    if ok2:
        return True, out2
    if "dismissed" in out2.lower() or "not authorized" in out2.lower():
        return False, "授权被取消或未通过，操作未执行。\n" + out2
    return False, out2 or out


# ---------------------------------------------------------------- 状态读取

def read_modem():
    """读取模组状态，返回 dict；未插设备返回 None。"""
    ok, out = run_cmd([MMCLI, "-L"], timeout=15)
    if not ok:
        return {"error": "ModemManager 无响应：" + out.strip()}

    m = re.search(r"/Modem/(\d+)", out)
    if not m:
        return None
    idx = m.group(1)

    ok, kv_text = run_cmd([MMCLI, "-m", idx, "--output-keyvalue"], timeout=20)
    if not ok:
        return {"error": "读取模组信息失败：" + kv_text.strip()}

    kv = parse_keyvalue(kv_text)

    state = clean_mm(kv.get("modem.generic.state", ""))
    info = {
        "index": idx,
        "model": clean_mm(kv.get("modem.generic.model", "")) or "未知",
        "vendor": clean_mm(kv.get("modem.generic.manufacturer", "")),
        "imei": clean_mm(kv.get("modem.3gpp.imei", ""))
                or clean_mm(kv.get("modem.generic.equipment-identifier", "")),
        "state": state or "unknown",
        "fail_reason": clean_mm(kv.get("modem.generic.state-failed-reason", "")),
        "operator": clean_mm(kv.get("modem.3gpp.operator-name", "")),
        "reg_state": clean_mm(kv.get("modem.3gpp.registration-state", "")),
        "tech": clean_mm(kv.get("modem.generic.access-technologies.value[1]", "")),
        "signal": clean_mm(kv.get("modem.generic.signal-quality.value", "")),
        "primary_port": clean_mm(kv.get("modem.generic.primary-port", "")),
        "power": clean_mm(kv.get("modem.generic.power-state", "")),
    }

    # 数据接口 IP
    info["ip"] = ""
    for port in ("wwan0",):
        ok_ip, ip_out = run_cmd(["ip", "-4", "-o", "addr", "show", port], timeout=10)
        if ok_ip:
            mm = re.search(r"inet (\d+\.\d+\.\d+\.\d+/\d+)", ip_out)
            if mm:
                info["ip"] = mm.group(1)
                break

    # NetworkManager 侧
    info["nm_state"] = ""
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


# ---------------------------------------------------------------- 主界面

class DialerApp:
    def __init__(self, root):
        self.root = root
        self.busy = False
        self.auto_refresh = tk.BooleanVar(value=True)
        self._job = None

        root.title("联想 Magic Bay LTE 拨号器")
        root.minsize(520, 560)

        self._setup_style()
        self._build_ui()
        self._fit_window()
        self.refresh_async()
        self._schedule_refresh()

    # ---------------- 外观

    def _setup_style(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        # 不强行改字体族：UOS 系统默认已是「思源黑体」，比任何替换都好。
        # 只有在默认字体明显不含中文字形时才兜底替换。
        base = tkfont.nametofont("TkDefaultFont")
        no_cjk = {"helvetica", "arial", "dejavu sans", "nimbus sans",
                  "liberation sans", "freesans"}
        if base.actual("family").lower() in no_cjk:
            families = set(tkfont.families())
            for name in ("Noto Sans CJK SC", "思源黑体", "文泉驿微米黑",
                         "WenQuanYi Micro Hei"):
                if name in families:
                    base.configure(family=name)
                    break
        base.configure(size=10)

        style.configure("TLabel", padding=0)
        style.configure("Title.TLabel", font=(base.actual("family"), 13, "bold"))
        style.configure("Hint.TLabel", foreground="#7a7a7a")
        style.configure("Ok.TLabel", foreground="#1a7f37")
        style.configure("Warn.TLabel", foreground="#b35900")
        style.configure("Err.TLabel", foreground="#c0392b")
        style.configure("Big.TButton", padding=(14, 8))
        style.configure("Signal.Horizontal.TProgressbar",
                        troughcolor="#e8e8e8", background="#2e8b57",
                        bordercolor="#d0d0d0", lightcolor="#2e8b57",
                        darkcolor="#2e8b57", thickness=16)

    # ---------------- 布局

    def _build_ui(self):
        pad = {"padx": 14}
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)

        # 标题
        head = ttk.Frame(outer)
        head.pack(fill="x", pady=(0, 10))
        ttk.Label(head, text="联想 Magic Bay LTE", style="Title.TLabel").pack(side="left")
        self.lbl_dev = ttk.Label(head, text="检测中…", style="Hint.TLabel")
        self.lbl_dev.pack(side="right")

        # 状态卡片
        card = ttk.LabelFrame(outer, text=" 设备状态 ", padding=12)
        card.pack(fill="x", **pad)

        grid = ttk.Frame(card)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        self.f_state = self._stat_row(grid, 0, 0, "模组状态")
        self.f_oper = self._stat_row(grid, 0, 2, "运营商")
        self.f_reg = self._stat_row(grid, 1, 0, "网络注册")
        self.f_tech = self._stat_row(grid, 1, 2, "接入技术")

        ttk.Label(grid, text="信号强度").grid(row=2, column=0, sticky="w", pady=4)
        sigbox = ttk.Frame(grid)
        sigbox.grid(row=2, column=1, sticky="ew", pady=4)
        self.pb_signal = ttk.Progressbar(sigbox, style="Signal.Horizontal.TProgressbar",
                                         maximum=100, length=150)
        self.pb_signal.pack(side="left")
        self.lbl_signal = ttk.Label(sigbox, text="--", width=6)
        self.lbl_signal.pack(side="left", padx=(6, 0))

        self.f_ip = self._stat_row(grid, 2, 2, "数据 IP")
        self.f_nm = self._stat_row(grid, 3, 0, "系统连接")

        self.lbl_msg = ttk.Label(card, text="", style="Hint.TLabel", wraplength=540)
        self.lbl_msg.pack(fill="x", pady=(8, 0))

        # APN 配置
        cfg = ttk.LabelFrame(outer, text=" 接入点设置 ", padding=12)
        cfg.pack(fill="x", pady=(12, 0), **pad)
        cfg.columnconfigure(1, weight=1)

        ttk.Label(cfg, text="接入点 APN").grid(row=0, column=0, sticky="w", pady=4)
        self.cb_apn = ttk.Combobox(cfg, values=APN_PRESETS, height=12)
        self.cb_apn.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=4)
        self.cb_apn.set("unim2m.njm2mapn")
        self.cb_apn.bind("<<ComboboxSelected>>", self._on_apn_pick)

        hint = ttk.Label(cfg, text="物联网卡请填卡商提供的定向 APN，也可直接输入。",
                         style="Hint.TLabel", anchor="w", justify="left", wraplength=480)
        hint.grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))

        ttk.Label(cfg, text="用户名").grid(row=2, column=0, sticky="w", pady=(8, 4))
        self.en_user = ttk.Entry(cfg)
        self.en_user.grid(row=2, column=1, sticky="ew", padx=(10, 0), pady=(8, 4))
        ttk.Label(cfg, text="密码").grid(row=3, column=0, sticky="w", pady=4)
        self.en_pass = ttk.Entry(cfg, show="*")
        self.en_pass.grid(row=3, column=1, sticky="ew", padx=(10, 0), pady=4)

        ttk.Label(cfg, text="IP 类型").grid(row=4, column=0, sticky="w", pady=(4, 0))
        self.cb_ip = ttk.Combobox(cfg, values=["IPv4", "IPv4 和 IPv6", "IPv6"],
                                  state="readonly", width=16)
        self.cb_ip.current(0)
        self.cb_ip.grid(row=4, column=1, sticky="w", padx=(10, 0), pady=(4, 0))

        # 按钮
        btns = ttk.Frame(outer)
        btns.pack(fill="x", pady=(14, 0), **pad)
        self.btn_up = ttk.Button(btns, text="拨号连接", style="Big.TButton",
                                 command=self.do_connect)
        self.btn_up.pack(side="left")
        self.btn_down = ttk.Button(btns, text="断开", style="Big.TButton",
                                   command=self.do_disconnect)
        self.btn_down.pack(side="left", padx=8)
        self.btn_reset = ttk.Button(btns, text="重置配置", style="Big.TButton",
                                    command=self.do_reset)
        self.btn_reset.pack(side="left")
        self.btn_refresh = ttk.Button(btns, text="刷新状态", command=lambda: self.refresh_async())
        self.btn_refresh.pack(side="right")

        # 日志
        logf = ttk.LabelFrame(outer, text=" 运行日志 ", padding=8)
        logf.pack(fill="both", expand=True, pady=(12, 0), **pad)
        self.txt = tk.Text(logf, height=7, width=66, wrap="word", relief="flat",
                           font=tkfont.nametofont("TkDefaultFont"),
                           bg="#f7f7f7", fg="#333333", insertbackground="#333333")
        self.txt.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(logf, orient="vertical", command=self.txt.yview)
        sb.pack(side="right", fill="y")
        self.txt.configure(yscrollcommand=sb.set)
        self.log("就绪。点『刷新状态』读取设备，选好 APN 后点『拨号连接』。")

    def _stat_row(self, parent, row, col, label):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="w", pady=4)
        val = ttk.Label(parent, text="--")
        val.grid(row=row, column=col + 1, sticky="w", padx=(10, 20), pady=4)
        return val

    def _fit_window(self):
        """按内容实际尺寸确定窗口，兼容 Tk 8.6 / 9.0 不同的字体度量。"""
        self.root.update_idletasks()
        w = max(self.root.winfo_reqwidth(), 600)
        h = max(self.root.winfo_reqheight(), 640)
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w = min(w, sw - 80)
        h = min(h, sh - 100)
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)
        self.root.geometry("%dx%d+%d+%d" % (w, h, x, y))

    # ---------------- 日志

    def log(self, text):
        def _append():
            self.txt.insert("end", text.rstrip() + "\n")
            self.txt.see("end")
        try:
            self.root.after(0, _append)
        except Exception:  # noqa: BLE001
            pass

    def set_busy(self, busy):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for b in (self.btn_up, self.btn_down, self.btn_reset, self.btn_refresh):
            b.configure(state=state)
        self.root.configure(cursor="watch" if busy else "")

    # ---------------- 状态刷新

    def _schedule_refresh(self):
        if self._job:
            self.root.after_cancel(self._job)
        self._job = self.root.after(10000, self._tick)

    def _tick(self):
        if self.auto_refresh.get() and not self.busy:
            self.refresh_async()
        self._schedule_refresh()

    def refresh_async(self):
        if self.busy:
            return
        threading.Thread(target=self._refresh_worker, daemon=True).start()

    def _refresh_worker(self):
        info = read_modem()
        try:
            self.root.after(0, self._apply_state, info)
        except Exception:  # noqa: BLE001
            pass

    def _apply_state(self, info):
        if info is None:
            self.lbl_dev.configure(text="未检测到设备", style="Err.TLabel")
            for f in (self.f_state, self.f_oper, self.f_reg,
                      self.f_tech, self.f_ip, self.f_nm):
                f.configure(text="--", style="TLabel")
            self.pb_signal["value"] = 0
            self.lbl_signal.configure(text="--")
            self.lbl_msg.configure(
                text="没找到模组。请确认网卡已插好，然后点『刷新状态』。", style="Warn.TLabel")
            self.btn_up.configure(state="disabled")
            return

        if info.get("error"):
            self.lbl_dev.configure(text="异常", style="Err.TLabel")
            self.lbl_msg.configure(text=info["error"], style="Err.TLabel")
            return

        self.lbl_dev.configure(text=info["model"].split(" _SN")[0], style="Hint.TLabel")

        state = info["state"]
        state_map = {
            "registered": ("已注册", "Ok.TLabel"),
            "enabled": ("已启用", "Ok.TLabel"),
            "searching": ("正在搜网", "Warn.TLabel"),
            "registering": ("注册中", "Warn.TLabel"),
            "connecting": ("连接中", "Warn.TLabel"),
            "connected": ("已连接", "Ok.TLabel"),
            "disconnecting": ("断开中", "Warn.TLabel"),
            "disabled": ("已关闭", "Err.TLabel"),
            "locked": ("被锁定", "Err.TLabel"),
            "failed": ("失败", "Err.TLabel"),
        }
        st_text, st_style = state_map.get(state, (state, "TLabel"))
        if info.get("fail_reason"):
            st_text += "（%s）" % info["fail_reason"]
        self.f_state.configure(text=st_text, style=st_style)

        self.f_oper.configure(text=info["operator"] or "未搜索")
        reg_map = {"home": "本地网络", "roaming": "漫游", "searching": "搜索中",
                   "denied": "被拒绝", "idle": "空闲", "unknown": "未知"}
        self.f_reg.configure(text=reg_map.get(info["reg_state"], info["reg_state"] or "--"))
        self.f_tech.configure(text=(info["tech"] or "--").upper())

        sig = info["signal"]
        if sig.isdigit():
            self.pb_signal["value"] = int(sig)
            self.lbl_signal.configure(text="%s%%" % sig)
        else:
            self.pb_signal["value"] = 0
            self.lbl_signal.configure(text="--")

        self.f_ip.configure(text=info["ip"] or "未分配")
        self.f_nm.configure(text=self._nm_text(info["nm_state"]))

        if info["ip"]:
            self.btn_up.configure(state="disabled")
            self.btn_down.configure(state="normal")
            self.lbl_msg.configure(
                text="已建立数据连接，设备可以上网了。", style="Ok.TLabel")
        elif state in ("registered", "enabled"):
            self.btn_up.configure(state="normal")
            self.lbl_msg.configure(
                text="模组已注册网络但未拨号——选好 APN 后点『拨号连接』。", style="Warn.TLabel")
        else:
            self.btn_up.configure(state="normal")
            self.lbl_msg.configure(
                text="模组状态为 %s，拨号可能失败。" % st_text, style="Warn.TLabel")

    # ---------------- 动作

    def _on_apn_pick(self, _event=None):
        apn = extract_apn(self.cb_apn.get())
        self.cb_apn.set(apn)

    @staticmethod
    def _nm_text(raw):
        """把 NetworkManager 的英文状态译成中文。"""
        if not raw:
            return "无配置"
        nm_map = {
            "disconnected": "未连接", "connected": "已连接", "activated": "已连接",
            "unavailable": "不可用", "unmanaged": "未托管", "connecting": "连接中",
            "activating": "激活中", "deactivating": "断开中", "failed": "失败",
            "deactivated": "已断开",
        }
        state, _, held = raw.partition(" / ")
        text = nm_map.get(state.strip(), state.strip())
        if held.strip():
            text += " · " + held.strip()
        return text

    def _profile_exists(self):
        ok, out = run_cmd([NMCLI, "-t", "-f", "NAME", "connection", "show"], timeout=15)
        if not ok:
            return False
        return PROFILE_NAME in [x.strip() for x in out.splitlines()]

    def _ip_mode(self):
        return {"IPv4": "ipv4", "IPv4 和 IPv6": "ipv4-ipv6", "IPv6": "ipv6"}.get(
            self.cb_ip.get(), "ipv4")

    def _gsm_port(self):
        """取 NetworkManager 侧该模组的控制端口名（通常是 cdc-wdm0）。"""
        ok, out = run_cmd([NMCLI, "-t", "-f", "DEVICE,TYPE", "device", "status"], timeout=15)
        if not ok:
            return ""
        for line in out.splitlines():
            dev, _, dtype = line.partition(":")
            if dtype.strip() == "gsm" and dev.strip():
                return dev.strip()
        return ""

    def do_connect(self):
        apn = extract_apn(self.cb_apn.get())
        if not apn:
            messagebox.showwarning("接入点为空", "请先选择或输入 APN。")
            return
        if self.busy:
            return

        self.set_busy(True)
        self.log("─" * 46)
        self.log("开始拨号，APN = %s" % apn)
        threading.Thread(target=self._connect_worker, args=(apn,), daemon=True).start()

    def _connect_worker(self, apn):
        try:
            user = self.en_user.get().strip()
            passwd = self.en_pass.get().strip()
            ip_mode = self._ip_mode()
            port = self._gsm_port()
            if port:
                self.log("识别到设备端口：%s" % port)
            else:
                self.log("警告：NetworkManager 未报告 gsm 设备，将尝试自动匹配。")

            if self._profile_exists():
                self.log("更新已有配置…")
                cmd = [NMCLI, "connection", "modify", PROFILE_NAME,
                       "gsm.apn", apn, "ipv4.method", "auto"]
                if port:
                    cmd += ["connection.interface-name", port]
                ok, out = run_privileged(cmd, log=self.log)
                if not ok:
                    self._fail("更新配置失败", out)
                    return

                if user:
                    run_privileged([NMCLI, "connection", "modify", PROFILE_NAME,
                                    "gsm.username", user], log=self.log)
                if passwd:
                    run_privileged([NMCLI, "connection", "modify", PROFILE_NAME,
                                    "gsm.password", passwd], log=self.log)

                if ip_mode == "ipv4-ipv6":
                    run_privileged([NMCLI, "connection", "modify", PROFILE_NAME,
                                    "ipv4.method", "auto", "ipv6.method", "auto"],
                                   log=self.log)
                elif ip_mode == "ipv6":
                    run_privileged([NMCLI, "connection", "modify", PROFILE_NAME,
                                    "ipv6.method", "auto"], log=self.log)
            else:
                self.log("创建新配置…")
                cmd = [NMCLI, "connection", "add", "type", "gsm",
                       "con-name", PROFILE_NAME]
                if port:
                    cmd += ["ifname", port]
                cmd += ["apn", apn, "ipv4.method", "auto"]
                if user:
                    cmd += ["gsm.username", user]
                if passwd:
                    cmd += ["gsm.password", passwd]
                if ip_mode == "ipv4-ipv6":
                    cmd += ["ipv6.method", "auto"]
                ok, out = run_privileged(cmd, log=self.log)
                if not ok:
                    self._fail("创建配置失败", out)
                    return

            self.log("正在激活连接（通常 10~30 秒）…")
            # 先拆掉可能残留的旧连接，确保换 APN 后真正重拨
            run_privileged([NMCLI, "connection", "down", PROFILE_NAME], timeout=60)
            cmd = [NMCLI, "connection", "up", PROFILE_NAME]
            ok, out = run_privileged(cmd, timeout=180, log=self.log)
            self.log(out.strip() or "(无输出)")

            if not ok:
                if "No suitable device" in out or "no suitable device" in out.lower():
                    self._fail(
                        "没有可用设备",
                        out + "\n提示：可能模组被 NetworkManager 判为未托管，"
                              "请重启 NetworkManager 后重试。")
                elif "timeout" in out.lower() or "超时" in out:
                    self._fail(
                        "激活超时",
                        out + "\n提示：APN 可能不对。物联网卡大多是定向 APN，"
                              "请向卡商确认后重试。")
                else:
                    self._fail("拨号失败", out)
                return

            self.log("拨号成功。")
            self.refresh_async()
        finally:
            self._set_idle()

    def do_disconnect(self):
        if self.busy:
            return
        self.set_busy(True)
        self.log("─" * 46)
        self.log("断开数据连接…")
        threading.Thread(target=self._disconnect_worker, daemon=True).start()

    def _disconnect_worker(self):
        try:
            if self._profile_exists():
                ok, out = run_privileged(
                    [NMCLI, "connection", "down", PROFILE_NAME], log=self.log)
                self.log(out.strip() or "(无输出)")
                self.log("已断开。" if ok else "断开返回非零，请查看上方输出。")
            else:
                self.log("当前没有配置的网络连接。")
            self.refresh_async()
        finally:
            self._set_idle()

    def do_reset(self):
        if self.busy:
            return
        if not messagebox.askyesno(
                "重置配置",
                "将删除本工具创建的网络配置「%s」。\n\n"
                "这会断开当前数据连接，并清理系统里新增的连接项，"
                "恢复到插入网卡前的状态。设备本身不受影响。\n\n继续？" % PROFILE_NAME):
            return
        self.set_busy(True)
        self.log("─" * 46)
        self.log("重置：删除网络配置…")
        threading.Thread(target=self._reset_worker, daemon=True).start()

    def _reset_worker(self):
        try:
            if self._profile_exists():
                ok, out = run_privileged(
                    [NMCLI, "connection", "delete", PROFILE_NAME], log=self.log)
                self.log(out.strip() or "(无输出)")
                self.log("配置已删除。" if ok else "删除失败，请查看上方输出。")
            else:
                self.log("配置不存在，无需删除。")

            run_privileged([NMCLI, "device", "disconnect", "wwan0"], log=self.log)
            self.log("已恢复原状。")
            self.refresh_async()
        finally:
            self._set_idle()

    # ---------------- 收尾

    def _fail(self, title, detail):
        self.log("× %s" % title)
        if detail:
            self.log(detail.strip())
        try:
            self.root.after(0, lambda: messagebox.showerror(title, detail.strip()[:800]))
        except Exception:  # noqa: BLE001
            pass

    def _set_idle(self):
        try:
            self.root.after(0, lambda: self.set_busy(False))
        except Exception:  # noqa: BLE001
            pass


def main():
    root = tk.Tk()
    DialerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

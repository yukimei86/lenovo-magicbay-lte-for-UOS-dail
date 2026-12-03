#!/bin/bash
# 构建 lte-dialer 的 deb 安装包
# 用法：bash build-deb.sh
set -e

PKG="lte-dialer"
VER="1.2.0"
ARCH="all"
SRC="$(cd "$(dirname "$0")" && pwd)"
BUILD="$SRC/build"
ROOT="$BUILD/${PKG}_${VER}_${ARCH}"
OUT="$SRC/${PKG}_${VER}_${ARCH}.deb"

echo "==> 清理旧构建"
rm -rf "$BUILD"
mkdir -p "$ROOT/DEBIAN"
mkdir -p "$ROOT/usr/bin"
mkdir -p "$ROOT/usr/share/$PKG"
mkdir -p "$ROOT/usr/share/applications"
mkdir -p "$ROOT/usr/share/icons/hicolor/scalable/apps"
mkdir -p "$ROOT/usr/share/doc/$PKG"

echo "==> 安装文件"
install -m 644 "$SRC/magicbay_lte.py" "$ROOT/usr/share/$PKG/dialer.py"
install -m 644 "$SRC/dialer_cli.py"  "$ROOT/usr/share/$PKG/dialer_cli.py"

cat > "$ROOT/usr/bin/$PKG" <<'LAUNCH'
#!/bin/sh
# lte-dialer 启动入口
#   有 tkinter  -> 图形界面
#   没有 tkinter -> 自动改用终端界面（并在图形会话下自动开一个终端窗口）
#   显式 --cli  -> 强制终端界面
PY=/usr/bin/python3
CLI=/usr/share/lte-dialer/dialer_cli.py
GUI=/usr/share/lte-dialer/dialer.py

for a in "$@"; do
    [ "$a" = "--cli" ] && exec "$PY" "$CLI"
done

if "$PY" -c "import tkinter" >/dev/null 2>&1; then
    exec "$PY" "$GUI" "$@"
fi

if [ -t 0 ]; then
    exec "$PY" "$CLI"
fi

for term in x-terminal-emulator ukui-terminal deepin-terminal mate-terminal \
            konsole gnome-terminal xfce4-terminal xterm; do
    if command -v "$term" >/dev/null 2>&1; then
        case "$term" in
            gnome-terminal) exec "$term" -- "$PY" "$CLI" ;;
            *)              exec "$term" -e "$PY" "$CLI" ;;
        esac
    fi
done

echo "缺少 python3-tk（图形库），且未找到可用的终端程序。" >&2
echo "请安装图形库后重试： sudo apt install -y python3-tk" >&2
echo "或直接在终端运行： $PY $CLI" >&2
exit 1
LAUNCH
chmod 755 "$ROOT/usr/bin/$PKG"

cat > "$ROOT/usr/share/applications/$PKG.desktop" <<'DESKTOP'
[Desktop Entry]
Version=1.0
Type=Application
Name=联想 Magic Bay LTE 拨号器
Name[en]=Lenovo Magic Bay LTE Dialer
GenericName=移动宽带拨号
Comment=物联网卡拨号、断开与接入点切换
Comment[en]=Dial / disconnect / switch APN for Lenovo Magic Bay LTE modem
Exec=/usr/bin/lte-dialer
Icon=lte-dialer
Terminal=false
Categories=Network;
Keywords=LTE;WWAN;MBIM;APN;物联网;拨号;4G;
StartupNotify=true
StartupWMClass=lte-dialer
DESKTOP
chmod 644 "$ROOT/usr/share/applications/$PKG.desktop"

cat > "$ROOT/usr/share/icons/hicolor/scalable/apps/$PKG.svg" <<'ICON'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <title>LTE 拨号器</title>
  <rect x="3" y="3" width="58" height="58" rx="13" fill="#2e8b57"/>
  <rect x="12" y="42" width="7" height="10" rx="2.5" fill="#ffffff"/>
  <rect x="23" y="35" width="7" height="17" rx="2.5" fill="#ffffff"/>
  <rect x="34" y="28" width="7" height="24" rx="2.5" fill="#ffffff"/>
  <rect x="45" y="21" width="7" height="31" rx="2.5" fill="#ffffff"/>
</svg>
ICON
chmod 644 "$ROOT/usr/share/icons/hicolor/scalable/apps/$PKG.svg"

cat > "$ROOT/usr/share/doc/$PKG/copyright" <<'COPY'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: lte-dialer

Files: *
Copyright: 2026 mistwalker
License: MIT
 本程序为内部自用工具，可自由修改与分发。
 .
 功能：为联想 Magic Bay LTE（高通 MDM9207 / MBIM）等 USB LTE 模组
 提供图形化拨号界面，含状态查看、APN 选择、拨号 / 断开 / 重置。
COPY
chmod 644 "$ROOT/usr/share/doc/$PKG/copyright"

echo "==> 生成 control"
SIZE=$(du -sk --exclude=DEBIAN "$ROOT" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: $PKG
Version: $VER
Section: net
Priority: optional
Architecture: $ARCH
Maintainer: mistwalker <yukimei86@users.noreply.github.com>
Installed-Size: $SIZE
Depends: python3 (>= 3.6), modemmanager, network-manager, policykit-1
Recommends: python3-tk, usb-modeswitch
Description: 联想 Magic Bay LTE 物联网卡拨号工具
 为联想 Magic Bay LTE（高通 MDM9207 / MBIM）等 USB LTE 模组提供拨号界面。
 支持查看模组注册状态、运营商与信号强度，选择或自定义 APN 接入点，
 并一键完成拨号、断开与恢复原状。
 .
 同时提供图形界面与终端界面：装有 python3-tk 时使用图形界面，未安装时
 自动降级为终端交互界面，因此可在完全离线的环境下安装并使用。
 .
 纯 Python 实现，架构无关（all），可在 UOS / 银河麒麟 V10 SP1 / deepin 等
 Debian 系国产桌面环境通用，适用于控制面板未提供移动宽带入口的场景。
CONTROL
chmod 644 "$ROOT/DEBIAN/control"

cat > "$ROOT/DEBIAN/postinst" <<'POSTINST'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q /usr/share/applications >/dev/null 2>&1 || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
    fi

    # 拨号必需的组件：缺失则功能不可用
    MISSING=""
    command -v nmcli  >/dev/null 2>&1 || MISSING="$MISSING network-manager"
    command -v mmcli  >/dev/null 2>&1 || MISSING="$MISSING modemmanager"
    command -v pkexec >/dev/null 2>&1 || MISSING="$MISSING policykit-1"

    # python3-tk 仅影响图形界面，缺失时自动用终端界面
    NOGUI=""
    python3 -c "import tkinter" >/dev/null 2>&1 || NOGUI="yes"

    if [ -n "$MISSING" ] || [ -n "$NOGUI" ]; then
        echo ""
        echo "----------------------------------------------------------------"
        if [ -n "$MISSING" ]; then
            echo " 拨号所必需的组件缺失：$MISSING"
            echo " 安装命令： sudo apt install -y $MISSING"
            echo ""
        fi
        if [ -n "$NOGUI" ]; then
            echo " 未检测到 python3-tk，程序将以「终端界面」运行："
            echo "   lte-dialer --cli"
            echo " 如需图形界面： sudo apt install -y python3-tk"
            echo ""
        fi
        echo "----------------------------------------------------------------"
        echo ""
    fi
fi
exit 0
POSTINST
chmod 755 "$ROOT/DEBIAN/postinst"

cat > "$ROOT/DEBIAN/postrm" <<'POSTRM'
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q /usr/share/applications >/dev/null 2>&1 || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
    fi
fi
exit 0
POSTRM
chmod 755 "$ROOT/DEBIAN/postrm"

chmod 755 "$ROOT/DEBIAN"

echo "==> 打包"
rm -f "$OUT"
dpkg-deb --build --root-owner-group "$ROOT" "$OUT"

echo
echo "==> 完成: $OUT"
ls -lh "$OUT" | awk '{print "    大小:", $5}'

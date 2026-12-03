#!/bin/bash
# 构建 lte-dialer 的 deb 安装包
# 用法：bash build-deb.sh
set -e

PKG="lte-dialer"
VER="1.1.0"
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

cat > "$ROOT/usr/bin/$PKG" <<'LAUNCH'
#!/bin/sh
# lte-dialer 启动入口
exec /usr/bin/python3 /usr/share/lte-dialer/dialer.py "$@"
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
Depends: python3 (>= 3.6), python3-tk, modemmanager, network-manager, policykit-1
Recommends: usb-modeswitch
Description: 联想 Magic Bay LTE 物联网卡拨号工具
 为联想 Magic Bay LTE（高通 MDM9207 / MBIM）等 USB LTE 模组提供图形化拨号界面。
 支持查看模组注册状态、运营商与信号强度，选择或自定义 APN 接入点，
 并一键完成拨号、断开与恢复原状。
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

    MISSING=""
    python3 -c "import tkinter" >/dev/null 2>&1 || MISSING="$MISSING python3-tk"
    command -v nmcli  >/dev/null 2>&1 || MISSING="$MISSING network-manager"
    command -v mmcli  >/dev/null 2>&1 || MISSING="$MISSING modemmanager"
    command -v pkexec >/dev/null 2>&1 || MISSING="$MISSING policykit-1"
    if [ -n "$MISSING" ]; then
        echo ""
        echo "----------------------------------------------------------------"
        echo " lte-dialer 依赖检查：以下组件当前不可用"
        echo "  $MISSING"
        echo " 程序已经装上，但拨号需要它们，请执行："
        echo "  sudo apt install -y $MISSING"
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

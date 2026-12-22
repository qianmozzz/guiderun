#!/data/data/com.termux/files/usr/bin/sh
# 跟跑助手 · Termux 一键准备并启动（Android 手机）
# 用法：
#   bash tools/termux-setup.sh
#   bash tools/termux-setup.sh --port 8766
set -e
PORT=8765
if [ "$1" = "--port" ] && [ -n "$2" ]; then PORT="$2"; fi

if ! command -v pkg >/dev/null 2>&1; then
  echo "这个脚本要在 Android 的 Termux 里运行。"
  exit 1
fi

pkg install -y python git tesseract

cd "$(dirname "$0")/.."

# 手机端只需 requests + Pillow；mss 只能在桌面 X11 用，跳过
python -m pip install --disable-pip-version-check requests Pillow gmssl websocket-client || true

echo "启动跟跑助手： http://127.0.0.1:${PORT}/  （用手机浏览器打开；关掉 Termux 会话即停）"
echo "提示：手机拿不到屏幕内容，自动续播(识屏OCR)不可用，节点暂停后点「已收集，继续」即可。"
exec python server_pc.py --port "$PORT" --no-browser

"""
Docker healthcheck ของ service web: เรียก /healthz ของ gunicorn ในคอนเทนเนอร์เอง

ส่ง Host เป็นโดเมนแรกใน ALLOWED_HOSTS (ไม่งั้น Django ตอบ 400)
ส่ง X-Forwarded-Proto: https เหมือนมาจาก Nginx (ไม่งั้นโดน redirect ไป https)
"""
import os
import sys
import urllib.error
import urllib.request

host = os.environ.get("ALLOWED_HOSTS", "").split(",")[0].strip().lstrip(".") or "localhost"
request = urllib.request.Request(
    "http://127.0.0.1:8000/healthz", headers={"Host": host, "X-Forwarded-Proto": "https"}
)
try:
    with urllib.request.urlopen(request, timeout=4) as resp:
        sys.exit(0 if resp.status == 200 else 1)
except (urllib.error.URLError, OSError) as exc:
    print(f"healthz failed: {exc}", file=sys.stderr)
    sys.exit(1)

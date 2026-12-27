#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! command -v pkg >/dev/null 2>&1; then
  echo "این اسکریپت باید داخل Termux اجرا شود."
  exit 1
fi

echo "[1/4] نصب ابزارهای لازم Termux..."
pkg update -y
pkg install -y python git clang make rust openssl libffi pkg-config

echo "[2/4] ساخت محیط Python و نصب وابستگی‌ها..."
python -m venv .venv-termux
source .venv-termux/bin/activate
python -m pip install --upgrade pip setuptools wheel
export CARGO_BUILD_JOBS=2
python -m pip install --prefer-binary -r backend/requirements-termux.txt

echo "[3/4] آماده‌سازی تنظیمات محلی..."
if [ ! -f .env.termux ]; then
  read -r -p "نام کاربری مدیر اصلی [mahdyar-admin]: " OWNER_USERNAME
  OWNER_USERNAME="${OWNER_USERNAME:-mahdyar-admin}"
  while true; do
    read -r -s -p "رمز اولیه مدیر (حداقل ۱۶ نویسه): " OWNER_PASSWORD
    echo
    if [ "${#OWNER_PASSWORD}" -lt 16 ]; then
      echo "رمز باید حداقل ۱۶ نویسه باشد."
      continue
    fi
    read -r -s -p "تکرار رمز: " OWNER_PASSWORD_CONFIRM
    echo
    if [ "$OWNER_PASSWORD" = "$OWNER_PASSWORD_CONFIRM" ]; then break; fi
    echo "دو رمز یکسان نیستند."
  done
  JWT_SECRET="$(openssl rand -hex 32)"
  {
    printf 'APP_ENV=development\n'
    printf 'DATABASE_URL=sqlite:///./mahdyar.db\n'
    printf 'JWT_SECRET=%s\n' "$JWT_SECRET"
    printf 'OWNER_USERNAME=%s\n' "$OWNER_USERNAME"
    printf 'OWNER_PASSWORD=%s\n' "$OWNER_PASSWORD"
    printf 'ACCESS_TOKEN_MINUTES=15\n'
    printf 'RATE_LIMIT_PER_MINUTE=120\n'
    printf 'LLM_BASE_URL=https://api.openai.com/v1\n'
    printf 'LLM_MODEL=gpt-4o-mini\n'
  } > .env.termux
  chmod 600 .env.termux
  unset OWNER_PASSWORD OWNER_PASSWORD_CONFIRM JWT_SECRET
else
  echo "تنظیمات قبلی .env.termux حفظ شد."
fi

echo "[4/4] آماده شد."
echo "برای اجرای سرور:"
echo "  bash scripts/termux-start.sh"
echo "آدرس محلی API: http://127.0.0.1:8000"
echo "مستندات API: http://127.0.0.1:8000/docs"

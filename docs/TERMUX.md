# اجرای محلی MAHDYAR در Termux

این راهنما برای اجرای آزمایشی روی همان گوشی اندرویدی است که APK روی آن نصب شده است. در این حالت API فقط روی loopback گوش می‌دهد و از شبکه محلی/اینترنت قابل دسترسی نیست.

## ۱. آماده‌سازی Termux

Termux را از منبع رسمی F-Droid یا GitHub نصب و سپس اجرا کنید:

```bash
pkg update && pkg upgrade -y
pkg install -y python git clang make libffi openssl
```

## ۲. دریافت سورس

```bash
git clone https://github.com/muhmet99/realityx-agent-network.git
cd realityx-agent-network/backend
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
pip install -r requirements.txt
```

اگر نصب یکی از وابستگی‌های بومی روی نسخه/معماری Termux شکست خورد، خطای کامل و خروجی `python --version` و `uname -m` را ثبت کنید؛ از نصب wheel یا فایل ناشناس استفاده نکنید.

## ۳. تنظیم امن اجرای محلی

هر بار پیش از اجرای سرور، متغیرهای زیر را در همان نشست Termux تنظیم کنید. رمز مالک و کلید JWT را در فایل پروژه یا Git ذخیره نکنید:

```bash
export APP_ENV=development
export DATABASE_URL="sqlite:///./mahdyar.db"
export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export OWNER_USERNAME="mahdyar-owner"
export OWNER_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(20))')"
printf 'نام کاربری مالک: %s\\nرمز اولیه مالک: %s\\n' "$OWNER_USERNAME" "$OWNER_PASSWORD"
```

رمز نمایش‌داده‌شده را در محل امنی نگهداری کنید. آن را برای دیگران ارسال نکنید. اگر حساب مالک قبلاً در دیتابیس ساخته شده باشد، تغییر متغیر `OWNER_PASSWORD` رمز حساب موجود را عوض نمی‌کند.

## ۴. اجرای دیتابیس و API

از پوشه `backend` اجرا کنید:

```bash
alembic upgrade head
uvicorn main:app --host 127.0.0.1 --port 8000
```

در اجرای نخست، اگر migration یا دستور `alembic` در نسخه فعلی مخزن موجود نبود، مرحله را متوقف کنید و خطای واقعی را بررسی کنید؛ دیتابیس را حذف نکنید. فایل `mahdyar.db` حاوی داده‌هاست و باید پیش از هر ارتقا نسخه پشتیبان داشته باشد.

برای بررسی سلامت، در نشست دوم Termux اجرا کنید:

```bash
curl http://127.0.0.1:8000/health
```

## ۵. اتصال APK

در تنظیمات برنامه، آدرس زیر را وارد کنید:

```
http://127.0.0.1:8000
```

چون API و APK روی یک گوشی اجرا می‌شوند، از `localhost` یا `127.0.0.1` استفاده کنید. در این راه‌اندازی، آدرس `0.0.0.0` را انتخاب نکنید و پورت ۸۰۰۰ را روی اینترنت یا Wi-Fi عمومی باز نکنید.

## ۶. پشتیبان‌گیری و خاموش‌کردن

برای پشتیبان‌گیری، ابتدا سرور را با Ctrl+C متوقف کنید و سپس در پوشه `backend` اجرا کنید:

```bash
cp mahdyar.db "mahdyar-backup-$(date +%Y%m%d-%H%M%S).db"
```

فایل پشتیبان را به محل امن دیگری منتقل کنید. بازیابی را فقط پس از توقف سرور و تهیه یک نسخه دیگر از دیتابیس انجام دهید. نسخه پشتیبان را در Git commit نکنید.

## محدودیت‌های اجرای محلی

- این روش برای آزمایش روی همان گوشی است؛ سایر شعب و گوشی‌ها به این loopback دسترسی ندارند.
- با توقف Termux، خاموش‌شدن گوشی، محدودیت باتری یا پاک‌شدن داده برنامه، سرویس محلی ممکن است متوقف شود.
- SQLite محلی جایگزین پایگاه داده مرکزی چندکاربره برای بهره‌برداری ۹ شعبه نیست.
- قبل از استفاده عملیاتی، بازیابی پشتیبان، مهاجرت دیتابیس، ورود نقش‌ها و سناریوهای مالی را آزمایش کنید.
- سرور خارجی، دامنه، HTTPS عمومی، SIP و سرویس پولی در این مرحله فعال نمی‌شوند.

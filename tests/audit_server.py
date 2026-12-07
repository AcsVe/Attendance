"""خادم تجريبي لفحص المظهر: قاعدة SQLite مؤقتة ببيانات عربية أو إنجليزية، ثم تشغيل التطبيق على منفذ محلي.

python tests/audit_server.py <مسار القاعدة> <ar|en> <المنفذ>
لا يقرأ قاعدة المدرسة ولا إعداداتها؛ كل البيانات هنا مصطنعة للفحص فقط.
"""
import os
import sys
from datetime import date, timedelta

DB, LANG, PORT = sys.argv[1], sys.argv[2], int(sys.argv[3])
for ext in ('', '-wal', '-shm'):
    if os.path.exists(DB + ext):
        os.remove(DB + ext)
os.environ['ATTENDANCE_DB_PATH'] = DB
os.environ.pop('BASE_URL', None)
for _k in ('LICENSE_FILE', 'LICENSE_ID'):
    os.environ.pop(_k, None)
# اشتراك قريب الانتهاء: يظهر تنبيه الاشتراك في لوحة التحكم فيشمله فحص المظهر واللغة
os.environ.update(LICENSE_UNTIL=(date.today() + timedelta(days=10)).isoformat(), LICENSE_CONTACT='0790000000')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db  # noqa: E402
db.init_db()
import app as A  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'ops'))
import demo_data  # noqa: E402
demo_data.seed(LANG)

from werkzeug.serving import make_server  # noqa: E402
print('ready', flush=True)
make_server('127.0.0.1', PORT, A.app, threaded=True).serve_forever()

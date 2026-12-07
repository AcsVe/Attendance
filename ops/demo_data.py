"""بيانات تجريبية مصطنعة للنظام: موظفون وحركات حضور وأذونات وأجهزة ومناوبة وشاشة عرض.

تُستعمل في فحص المظهر (tests/audit_server.py) وفي إنشاء النسخ التجريبية المؤقتة (ops/trial.py).
كل البيانات وهمية ولا تقرأ قاعدة المدرسة. تعمل على القاعدة التي يشير إليها ATTENDANCE_DB_PATH.

التشغيل المباشر (من مجلد النظام، بعد ضبط .env):  python ops/demo_data.py ar|en
"""
import os
import sys
from datetime import date, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def seed(lang='ar', emp_password='emp12345', display_token='audit-display-token-000001'):
    """يملأ القاعدة ببيانات تجريبية (عربية أو إنجليزية) ثم يشغّل التحليل الكامل."""
    import db
    import app as A
    from werkzeug.security import generate_password_hash
    AR = lang == 'ar'
    DEPTS = ['الإدارة', 'المعلمون', 'الحراسة'] if AR else ['Administration', 'Teachers', 'Security']
    NAMES = (['سامي خالد', 'ليلى أحمد', 'خالد يوسف', 'منى سالم', 'عمر حسن', 'هدى علي'] if AR
             else ['Sami Khaled', 'Laila Ahmad', 'Khaled Yousef', 'Mona Salem', 'Omar Hasan', 'Huda Ali'])
    TXT = (lambda a, e: a) if AR else (lambda a, e: e)

    conn = db.get_db()
    for i, n in enumerate(NAMES):
        conn.execute("INSERT INTO employees (name, dept, device_uid, job_title, phone, email) VALUES (?, ?, ?, ?, ?, ?)",
                     (n, DEPTS[i % 3], str(100 + i), TXT('معلم', 'Teacher'), f'07900000{i}', f'user{i}@school.jo'))
    start = date.today() - timedelta(days=20)
    for d in range(20):
        day = start + timedelta(days=d)
        if day.weekday() in (4, 5):
            continue
        for i, n in enumerate(NAMES):
            if (d + i) % 7 == 0:
                continue                                   # غياب
            tin = f'0{7 + (d + i) % 3}:{(d * 7 + i * 5) % 60:02d}'
            tout = f'1{4 + (d + i) % 2}:{(d * 3 + i) % 60:02d}'
            conn.execute("INSERT INTO punches (name, date, dept, time_in, time_out) VALUES (?, ?, ?, ?, ?)",
                         (n, day.isoformat(), DEPTS[i % 3], tin, tout))
    d0 = (start + timedelta(days=3)).isoformat()
    conn.execute("INSERT INTO dept_attendance_settings (dept, attendance_time, departure_time) VALUES (?, '07:30', '14:30')", (DEPTS[1],))
    conn.execute("INSERT INTO official_holidays (date, label) VALUES (?, ?)", ((start + timedelta(days=10)).isoformat(), TXT('عيد الاستقلال', 'Independence Day')))
    conn.execute("INSERT INTO late_permissions (name, date, minutes, label) VALUES (?, ?, 30, ?)", (NAMES[0], d0, TXT('مراجعة طبية', 'Medical visit')))
    conn.execute("INSERT INTO departure_permissions (name, date, departure_time, return_time, reason) VALUES (?, ?, '10:00', '11:00', ?)",
                 (NAMES[1], d0, TXT('مهمة رسمية', 'Official errand')))
    conn.execute("INSERT INTO manual_time_entries (name, date, time_in, time_out, reason) VALUES (?, ?, '07:30', '14:30', ?)",
                 (NAMES[2], d0, TXT('نسيان البصمة', 'Forgot to punch')))
    conn.execute("INSERT INTO date_exceptions (name, date, reason) VALUES (?, ?, ?)", (NAMES[3], d0, TXT('دورة تدريبية', 'Training course')))
    conn.execute("INSERT INTO absence_reasons (name, date, reason) VALUES (?, ?, ?)", (NAMES[4], d0, TXT('مرض', 'Sick')))
    conn.execute("INSERT INTO devices (name, ip, port, location) VALUES (?, '192.168.1.201', 4370, ?)", (TXT('جهاز المدخل', 'Entrance device'), TXT('المدخل الرئيسي', 'Main entrance')))
    conn.execute("INSERT INTO shifts (name, start_time, end_time, days) VALUES (?, '14:00', '22:00', '6,0,1,2,3,4')", (TXT('المسائية', 'Evening'),))
    conn.execute("INSERT INTO employee_shifts (name, shift_id, date_from, created_by) VALUES (?, 1, ?, 'admin')", (NAMES[5], start.isoformat()))
    # حساب تطبيق لموظف (لفحص /me) وشاشة عرض (لفحص /display)
    conn.execute("INSERT INTO employee_accounts (employee_id, username, password_hash) VALUES (1, 'emp1', ?)", (generate_password_hash(emp_password),))
    conn.execute("INSERT INTO displays (name, kind, token, config) VALUES (?, 'attendance', ?, '{}')", (TXT('شاشة الإدارة', 'Office screen'), display_token))
    conn.commit()
    A.run_full_analysis(conn)
    conn.commit()
    conn.close()

if __name__ == '__main__':
    sys.path.insert(0, BASE)
    sys.path.insert(0, os.path.join(BASE, 'ops'))
    from common import load_env
    load_env()
    import db
    db.init_db()
    seed(sys.argv[1] if len(sys.argv) > 1 else 'ar',
         os.environ.get('TRIAL_EMP_PASSWORD') or 'emp12345', os.environ.get('TRIAL_DISPLAY_TOKEN') or 'demo-display-token')
    print('demo data ready')

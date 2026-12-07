"""نسخ تجريبية مؤقتة من نظام الحضور والانصراف على الخادم (لينكس)، كل نسخة بقاعدتها ومنفذها ومديرها ومدتها.

    sudo python3 ops/trial.py install                    مرة واحدة: بيئة بايثون وخدمة systemd ومؤقّت الحذف اليومي
    sudo python3 ops/trial.py create school-a --days 7   نسخة جديدة ببيانات تجريبية (--lang en للإنجليزية)
    python3 ops/trial.py list                            النسخ الشغّالة وتاريخ انتهائها
    sudo python3 ops/trial.py extend school-a --days 3   تمديد المدة
    sudo python3 ops/trial.py delete school-a            حذف نسخة فوراً
    sudo python3 ops/trial.py purge                      حذف المنتهية (يشغّله المؤقّت يومياً)

كل نسخة: نسخة مستقلة من الكود (فلا يتداخل الشعار المرفوع ولا الإعدادات) في TRIALS_ROOT/<الاسم>، وقاعدة SQLite خاصة،
ومنفذ فارغ من 8300، ومدير واحد (admin) بكل الصلاحيات وكلمة مرور عشوائية، وبلا جدولة ولا بريد ولا أجهزة بصمة.
عند انتهاء المدة يتوقف الدخول (اشتراك LICENSE_UNTIL بلا مهلة)، وبعد يومين تُحذف النسخة كلها بقاعدتها.

متغيرات اختيارية في بيئة التشغيل:
    TRIALS_ROOT          مجلد النسخ (الافتراضي /opt/trials/attendance)
    TRIAL_URL            قالب العنوان المعروض، مثل https://{name}.trial.example.com  (الافتراضي http://127.0.0.1:{port})
    TRIAL_CONTACT        جهة التواصل الظاهرة في تنبيه الاشتراك
    TRIAL_USER           مستخدم النظام الذي تعمل به الخدمات (الافتراضي من يشغّل sudo)
"""
import argparse
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone

SOURCE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get('TRIALS_ROOT') or '/opt/trials/attendance'
VENV_PY = os.path.join(ROOT, '.venv', 'bin', 'python')
FIRST_PORT = 8300
KEEP_DAYS_AFTER = 2            # أيام تبقى فيها النسخة المنتهية قبل حذفها
NAME_RE = re.compile(r'^[a-z0-9][a-z0-9-]{1,30}$')
META = 'trial.json'
UNIT_DIR = '/etc/systemd/system'


def today():
    """التاريخ بتوقيت عمّان (UTC+3 طوال العام)."""
    return (datetime.now(timezone.utc) + timedelta(hours=3)).date()


def say(msg=''):
    print(msg, flush=True)


def fail(msg):
    say('ERROR: ' + msg)
    sys.exit(1)


def systemd_ready():
    return os.path.isfile(os.path.join(UNIT_DIR, 'attendance-trial@.service')) and shutil.which('systemctl') is not None


def sysctl(*args):
    return subprocess.run(['systemctl', *args], capture_output=True, text=True)


def python_exe():
    return VENV_PY if os.path.isfile(VENV_PY) else sys.executable


def service_user():
    return os.environ.get('TRIAL_USER') or os.environ.get('SUDO_USER') or 'root'


def chown_tree(path, user):
    if user == 'root' or os.geteuid() != 0:
        return
    for dirpath, dirs, files in os.walk(path):
        for n in dirs + files:
            try:
                shutil.chown(os.path.join(dirpath, n), user=user)
            except (OSError, LookupError):
                pass
    shutil.chown(path, user=user)


def trial_dirs():
    if not os.path.isdir(ROOT):
        return []
    return sorted(d for d in os.listdir(ROOT) if os.path.isfile(os.path.join(ROOT, d, META)))


def read_meta(name):
    with open(os.path.join(ROOT, name, META), encoding='utf-8') as f:
        return json.load(f)


def write_meta(name, meta):
    path = os.path.join(ROOT, name, META)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.chmod(path, 0o600)


def read_env(path):
    out = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                k, v = line.rstrip('\n').split('=', 1)
                out[k] = v
    return out


def write_env(path, values):
    with open(path, 'w', encoding='utf-8') as f:
        for k, v in values.items():
            f.write(f'{k}={v}\n')
    os.chmod(path, 0o600)


def port_free(port):
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', port)) != 0


def next_port():
    used = set()
    for n in trial_dirs():
        try:
            used.add(int(read_meta(n)['port']))
        except (KeyError, ValueError, OSError):
            pass
    port = FIRST_PORT
    while port in used or not port_free(port):
        port += 1
    return port


def copy_code(dest):
    """نسخة نظيفة من الكود المتتبَّع في git (بلا بيانات ولا سجلات ولا إعدادات)."""
    os.makedirs(dest)
    if os.path.isdir(os.path.join(SOURCE, '.git')):
        tree = subprocess.run(['git', '-C', SOURCE, 'write-tree'], capture_output=True, text=True, check=True).stdout.strip()
        tar = subprocess.Popen(['git', '-C', SOURCE, 'archive', tree], stdout=subprocess.PIPE)
        subprocess.run(['tar', '-x', '-C', dest], stdin=tar.stdout, check=True)
        tar.wait()
        return
    skip = shutil.ignore_patterns('.git', 'data', 'logs', '.env', '__pycache__', '*.db', '*.pem', 'backups')
    shutil.copytree(SOURCE, dest, ignore=skip, dirs_exist_ok=True)


def saved_domain():
    try:
        with open(os.path.join(ROOT, 'domain'), encoding='utf-8') as f:
            return f.read().strip()
    except OSError:
        return ''


def url_for(name, port):
    domain = saved_domain()
    default = ('https://{name}.' + domain) if domain else 'http://127.0.0.1:{port}'
    return (os.environ.get('TRIAL_URL') or default).format(name=name, port=port)


def cmd_create(a):
    name = a.name.lower()
    if not NAME_RE.match(name):
        fail('name must be 2-31 characters: lowercase letters, digits and hyphens')
    if not 1 <= a.days <= 60:
        fail('days must be between 1 and 60')
    dest = os.path.join(ROOT, name)
    if os.path.exists(dest):
        fail(f'trial "{name}" already exists (use delete first)')
    os.makedirs(ROOT, exist_ok=True)
    port = next_port()
    until = today() + timedelta(days=a.days)
    admin_pw, emp_pw = secrets.token_urlsafe(9), secrets.token_urlsafe(6)
    copy_code(dest)
    os.makedirs(os.path.join(dest, 'data'), exist_ok=True)
    write_env(os.path.join(dest, '.env'), {
        'PORT': port, 'HOST': '127.0.0.1',
        'DATA_DIR': os.path.join(dest, 'data'),
        'SECRET_KEY': secrets.token_hex(32),
        'ATTENDANCE_ADMIN_PASSWORD': admin_pw,
        'LICENSE_UNTIL': until.isoformat(), 'LICENSE_GRACE_DAYS': 0, 'LICENSE_WARN_DAYS': a.days,
        'LICENSE_CONTACT': os.environ.get('TRIAL_CONTACT') or '',
        'DISABLE_SCHEDULER': 1,                     # لا سحب من أجهزة ولا بريد في النسخة التجريبية
        'TRIAL_EMP_PASSWORD': emp_pw, 'TRIAL_DISPLAY_TOKEN': secrets.token_hex(12),
    })
    if a.demo:
        r = subprocess.run([python_exe(), os.path.join(dest, 'ops', 'demo_data.py'), a.lang], cwd=dest, capture_output=True, text=True)
        if r.returncode != 0:
            shutil.rmtree(dest, ignore_errors=True)
            fail('could not create the demo data:\n' + (r.stderr or r.stdout)[-1500:])
    write_meta(name, {'name': name, 'port': port, 'created': today().isoformat(), 'until': until.isoformat(),
                      'lang': a.lang, 'user': 'admin', 'demo': bool(a.demo)})
    chown_tree(dest, service_user())
    started = False
    if a.no_service:
        pass
    elif systemd_ready():
        sysctl('enable', '--now', f'attendance-trial@{name}')
        started = True
    say()
    say('=' * 56)
    say(f'  Trial "{name}" created')
    say(f'  URL        : {url_for(name, port)}')
    say(f'  Username   : admin   (all permissions)')
    say(f'  Password   : {admin_pw}')
    if a.demo:
        say(f'  Staff app  : emp1 / {emp_pw}   (on /me)')
    say(f'  Valid until: {until.isoformat()}  (deleted {KEEP_DAYS_AFTER} days later)')
    if not started:
        say(f'  Not started: run  cd {dest} && {python_exe()} serve.py')
    say('=' * 56)


def cmd_list(_a):
    names = trial_dirs()
    if not names:
        say('No trials.')
        return
    say(f'{"NAME":<20}{"PORT":<7}{"UNTIL":<12}{"LEFT":<8}STATE')
    for n in names:
        try:
            m = read_meta(n)
            left = (date.fromisoformat(m['until']) - today()).days
        except (OSError, KeyError, ValueError):
            say(f'{n:<20}(unreadable)')
            continue
        state = 'running' if not port_free(int(m['port'])) else 'stopped'
        if left < 0:
            state += ', expired'
        say(f'{n:<20}{m["port"]:<7}{m["until"]:<12}{left:<8}{state}')


def remove(name):
    dest = os.path.join(ROOT, name)
    if systemd_ready():
        sysctl('disable', '--now', f'attendance-trial@{name}')
    shutil.rmtree(dest, ignore_errors=True)


def cmd_delete(a):
    if not os.path.isfile(os.path.join(ROOT, a.name, META)):
        fail(f'no trial named "{a.name}"')
    remove(a.name)
    say(f'Deleted trial "{a.name}" with its database.')


def cmd_extend(a):
    if not os.path.isfile(os.path.join(ROOT, a.name, META)):
        fail(f'no trial named "{a.name}"')
    m = read_meta(a.name)
    until = max(date.fromisoformat(m['until']), today()) + timedelta(days=a.days)
    m['until'] = until.isoformat()
    write_meta(a.name, m)
    envp = os.path.join(ROOT, a.name, '.env')
    env = read_env(envp)
    env['LICENSE_UNTIL'] = until.isoformat()
    write_env(envp, env)
    if systemd_ready():
        sysctl('restart', f'attendance-trial@{a.name}')
    say(f'Trial "{a.name}" now valid until {until.isoformat()}.')


def cmd_purge(_a):
    gone = []
    for n in trial_dirs():
        try:
            until = date.fromisoformat(read_meta(n)['until'])
        except (OSError, KeyError, ValueError):
            continue
        if today() > until + timedelta(days=KEEP_DAYS_AFTER):
            remove(n)
            gone.append(n)
    say('Purged: ' + (', '.join(gone) if gone else 'nothing'))


UNIT = f"""[Unit]
Description=Attendance trial %i
After=network.target

[Service]
User={{user}}
WorkingDirectory={ROOT}/%i
ExecStart={VENV_PY} serve.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
"""
ROUTER_UNIT = f"""[Unit]
Description=Attendance trials router
After=network.target

[Service]
User={{user}}
Environment=TRIALS_ROOT={ROOT}
ExecStart={VENV_PY} {os.path.join(SOURCE, 'ops', 'trial_router.py')}
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
"""
PURGE_UNIT = f"""[Unit]
Description=Delete expired Attendance trials

[Service]
Type=oneshot
Environment=TRIALS_ROOT={ROOT}
ExecStart={VENV_PY} {os.path.join(SOURCE, 'ops', 'trial.py')} purge
"""
PURGE_TIMER = """[Unit]
Description=Daily purge of expired Attendance trials

[Timer]
OnCalendar=*-*-* 03:30:00
Persistent=true

[Install]
WantedBy=timers.target
"""


def cmd_install(_a):
    if os.geteuid() != 0:
        fail('run with sudo')
    os.makedirs(ROOT, exist_ok=True)
    if not os.path.isfile(VENV_PY):
        say('Creating the Python environment (a few minutes)...')
        subprocess.run([sys.executable, '-m', 'venv', os.path.join(ROOT, '.venv')], check=True)
    # pyodbc وpywin32 لويندوز فقط، وتُستثنيان تلقائياً بشرط المنصة في requirements.txt
    subprocess.run([VENV_PY, '-m', 'pip', 'install', '-q', '-r', os.path.join(SOURCE, 'requirements.txt')], check=True)
    with open(os.path.join(UNIT_DIR, 'attendance-trial@.service'), 'w') as f:
        f.write(UNIT.format(user=service_user()))
    with open(os.path.join(UNIT_DIR, 'attendance-trial-purge.service'), 'w') as f:
        f.write(PURGE_UNIT)
    with open(os.path.join(UNIT_DIR, 'attendance-trial-purge.timer'), 'w') as f:
        f.write(PURGE_TIMER)
    with open(os.path.join(UNIT_DIR, 'attendance-trial-router.service'), 'w') as f:
        f.write(ROUTER_UNIT.format(user=service_user()))
    if getattr(_a, 'domain', None):
        with open(os.path.join(ROOT, 'domain'), 'w', encoding='utf-8') as f:
            f.write(_a.domain.strip().lstrip('.'))
    sysctl('daemon-reload')
    sysctl('enable', '--now', 'attendance-trial-purge.timer')
    sysctl('enable', '--now', 'attendance-trial-router.service')
    sysctl('restart', 'attendance-trial-router.service')
    chown_tree(ROOT, service_user())
    say('Installed. Create a trial with:  sudo python3 ops/trial.py create <name> --days 7')


def main():
    p = argparse.ArgumentParser(description='Temporary Attendance trials')
    sub = p.add_subparsers(dest='cmd', required=True)
    i = sub.add_parser('install')
    i.add_argument('--domain', help='public domain, e.g. edjo.win (links become https://<name>.<domain>)')
    i.set_defaults(fn=cmd_install)
    c = sub.add_parser('create')
    c.add_argument('name')
    c.add_argument('--days', type=int, default=7)
    c.add_argument('--lang', choices=['ar', 'en'], default='ar')
    c.add_argument('--demo', action='store_true', help='fill with sample employees and records (default: empty, admin only)')
    c.add_argument('--no-service', action='store_true', help='do not start a systemd service')
    c.set_defaults(fn=cmd_create)
    sub.add_parser('list').set_defaults(fn=cmd_list)
    e = sub.add_parser('extend')
    e.add_argument('name')
    e.add_argument('--days', type=int, default=7)
    e.set_defaults(fn=cmd_extend)
    d = sub.add_parser('delete')
    d.add_argument('name')
    d.set_defaults(fn=cmd_delete)
    sub.add_parser('purge').set_defaults(fn=cmd_purge)
    a = p.parse_args()
    a.fn(a)


if __name__ == '__main__':
    main()

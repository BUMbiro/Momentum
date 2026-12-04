import psycopg
from config.settings import DATABASES

cfg = DATABASES['default']
base = {
    'host': cfg['HOST'], 'port': cfg['PORT'], 'user': cfg['USER'],
    'password': cfg['PASSWORD'], 'connect_timeout': 5,
}

def try_connect(dbname):
    try:
        with psycopg.connect(dbname=dbname, **base) as conn:
            version = conn.execute('SELECT version()').fetchone()[0]
        print(f'  [OK]   {dbname}: подключение есть')
        return True
    except psycopg.Error as exc:
        print(f'  [FAIL] {dbname}: {exc}')
        return False

server_ok = try_connect('postgres')
if server_ok:
    try_connect(cfg["NAME"])

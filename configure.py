import getpass
import json
import secrets
from pathlib import Path

path = Path(__file__).resolve().parent / 'local_config.json'
if path.exists():
    print('local_config.json mevcut. Ayarları değiştirmek için dosyayı düzenleyin.')
else:
    data = {'secret_key':secrets.token_urlsafe(64), 'database':input('Veritabani adi [apartman_yonetim]: ').strip() or 'apartman_yonetim', 'db_user':input('PostgreSQL kullanicisi [apartman_app]: ').strip() or 'apartman_app', 'db_password':getpass.getpass('PostgreSQL parolasi: '), 'db_host':'127.0.0.1', 'db_port':input('PostgreSQL portu [5432]: ').strip() or '5432'}
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Yerel ayarlar kaydedildi. Bu dosyayi paylasmayin.')

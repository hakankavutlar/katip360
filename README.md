# Apartman Yönetim V0.3 — Daire ve Sakin Yönetimi

V0.2 veritabanı ve yetkilendirme altyapısı temel alınmıştır. Python 3.10+ ve PostgreSQL (yerel) gerekir. Windows için:

## Mevcut V0.2 kurulumunu güncelleme

1. Sunucuyu Ctrl+C ile durdurun. Proje klasörünü ve PostgreSQL veritabanını yedekleyin (pgAdmin Backup).
2. ZIP içindeki ApartmanYonetim klasörünü mevcut ApartmanYonetim klasörüyle birleştirin; eşleşen kaynak dosyalarının üzerine yazın. Mevcut `.venv` ve `local_config.json` korunmalıdır; ZIP bunları içermez.
3. `guncelle.bat` çalıştırın. Başarılı olursa `baslat.bat` çalıştırın. İlk kurulum komutunu yeniden çalıştırmayın.
4. Daire Sakinleri > Yeni daire veya mevcut bir dairenin detayından Kişi ata seçeneklerini deneyin.

Yeni migration mevcut kayıtları silmez; iki iletişim alanı ve bir oturum durumu alanı ekler. Eski kayıtlarda kiracı yok ve malik varsa, malik oturuyor varsayılır; detay ekranından boş olarak değiştirilebilir. Yeni daireler boş başlar. Her dairede bir malik ve bir kiracı aynı anda desteklenir; hisseli mülkiyet, geleceğe planlı atama ve aynı gün devir henüz desteklenmez. Bitiş günü ilişkiye dahildir. Eski kaydın son gününden sonraki bir tarihte yeni ilişki başlatılabilir. Kişinin iletişim bilgileri tüm ilişkilerinde ortaktır. Oturum durumu günceldir, tarihçesi ayrıca tutulmaz. Borç, ödeme ve sütun özelleştirmesi sonraki sürümlerdedir.

## 1. PostgreSQL kurulumu (bir defa)

- https://www.postgresql.org/download/windows/ adresinden desteklenen PostgreSQL sürümünü kur. PostgreSQL sunucusu ve pgAdmin seçili olsun. Varsayılan port 5432. Kurulumdaki `postgres` yönetici parolasını sakla.
- pgAdmin'de yerel sunucuya bağlan. Login/Group Roles altında `apartman_app` adlı kullanıcı oluştur (Login: Yes, Superuser: No, parola belirle). Databases altında `apartman_yonetim` adlı veritabanı oluştur, Owner olarak `apartman_app` seç.
- Alternatif: postgres hesabıyla Query Tool'da, aşağıdaki iki sorguyu ayrı ayrı çalıştır. `KENDI_GUCLU_PAROLAN` yerine kendi veritabanı parolanı yaz. Parolanın içinde tek tırnak varsa SQL'de iki tek tırnakla kaçır. CREATE DATABASE işlemi transaction içinde olmamalı.

```sql
CREATE ROLE apartman_app LOGIN PASSWORD 'KENDI_GUCLU_PAROLAN';
CREATE DATABASE apartman_yonetim OWNER apartman_app;
```

## 2. Projeyi başlat

ZIP'i yeni klasöre çıkar, V0.1'i silme. `kurulum.bat` dosyasına çift tıkla. Python bağımlılıkları kurulur, yerel veritabanı bilgileri sorulur, tablolar migration ile oluşturulur. Ardından apartman adı, yönetici kullanıcı adı ve parola sorulur. İstersen 8 temsili daire eklenir. PostgreSQL parolası ile web giriş parolası farklı olmalıdır. Parola yazarken ekranda karakter görünmemesi normaldir.

`baslat.bat` çalıştır ve http://127.0.0.1:8000 adresinde oluşturduğun yönetici ile giriş yap. Sıradan kullanıcı girişleri şifreli hash olarak tutulur. PostgreSQL bağlantısı çalışmazsa proje SQLite'a sessizce geçmez. `local_config.json` yerel ayarları ve veritabanı parolasını içerir: paylaşma, Git'e ekleme. Yanlış yazdıysan dosyayı yerelde düzelt, sonra kurulumu tekrar çalıştır. İlk kurulum bir kez yapılır; sonrasında sadece `baslat.bat`.

## 3. Yetki kontrolü

- manager: apartmanın verilerini görüntüler, daire ekler, kişi atar, ilişkileri bitirir ve iletişim bilgilerini düzenler.
- viewer: sadece görüntüler, düzenleme URL'si ve POST isteği sunucu tarafında engellenir.
- Apartman yetkisi olmayan oturum açmış kullanıcı 403 alır. Birden çok apartmana yetkili kişi sol menüden geçiş yapabilir.
- Üyelik yetkisi her istekte kontrol edilir. Siteye ait kayıtlar aktif site ile filtrelenir.
- Yerel terminalde yeni yetki verilebilir (örnek site ID 1; ilk kurulumda gösterilen gerçek ID'yi kullan):

```bat
.venv\Scripts\python.exe manage.py yetki_ekle 1 gozlemci viewer
```

Bu komut kullanıcı yoksa parola sorarak oluşturur; varsa üyeliğini ekler/günceller. Sunucu kabuğuna erişimi olan geliştiriciye yöneliktir. Web'den kullanıcı ekleme ekranı sonraki sürümde yapılacak. Daire ekleme artık Daire Sakinleri ekranındadır.

## 4. Veritabanı

Django'nun auth_user, auth ve sessions tablolarına ek olarak:
- pages_site: apartman/site
- pages_membership: kullanıcı-apartman ve rol
- pages_apartment: apartmana ait daire; numara apartman içinde tekil
- pages_person: apartmana ait kişi
- pages_occupancy: kişi-daire bağlantısı, malik/kiracı, başlangıç/bitiş tarihleri

Blok, borç, ödeme ve gider tabloları henüz yok. Daire düzenleme kişi bilgilerinin düzeltilmesidir; kiracı değişimi için ilişkiyi bitirip yeni kişi atayın. V0.1'deki temsili borçlar aktarılmadı; finans kartları boş gösterilir. Eski demo oturumları aktarılmaz. Yeni gerçek daire ve kişi kayıtları web arayüzünden oluşturulabilir. Kişi-daire ilişkisinin aynı siteye ait olması model doğrulamasında ve sorgularda kontrol edilir; ileride yazma ekranları eklenirken tüm yazma yollarında bu kural zorunlu tutulmalı.

## 5. Kontroller

```bat
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe manage.py test
```

Testler PostgreSQL'de geçici test veritabanı oluşturur; uygulama rolüne gerekiyorsa pgAdmin'de geçici CREATEDB yetkisi verip test sonunda geri al. Alternatif olarak yalnızca otomatik test için (CMD):

```bat
set APP_TEST_SQLITE=1
.venv\Scripts\python.exe manage.py test
set APP_TEST_SQLITE=
```

SQLite testi PostgreSQL entegrasyon testi yerine geçmez. Geliştirme sunucusu yalnızca 127.0.0.1 adresinde çalışır. Canlı yayın öncesinde DEBUG kapatılmalı, HTTPS, gizli anahtar yönetimi, giriş hız sınırı, yedekleme, KVKK değerlendirmesi ve güvenlik testleri eklenmelidir.

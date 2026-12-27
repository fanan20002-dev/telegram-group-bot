# بوت إدارة قروبات تيليجرام

## المتطلبات
- Python 3.11+
- Token من BotFather
- البوت مضاف كمشرف في القروب مع صلاحيات حذف الرسائل وتقييد/حظر الأعضاء.

## متغيرات البيئة
ضع في الاستضافة:
- `BOT_TOKEN` = توكن البوت
- `OWNER_ID` = رقم حساب المالك في تيليجرام

اختياري:
- `BOOTSTRAP_CODE` = رمز مؤقت إذا أردت تجهيز المالك بطريقة آمنة.
- `FARM_MINI_APP_SHORT_NAME` = الاسم المختصر لتطبيق مزرعتي المسجّل مسبقًا في BotFather، بعنوان الويب `/farm/` على خادم البوت. بدون هذا الإعداد يفتح رابط المشاركة زر «افتح مزرعتي» في الخاص، ويظل الضيف في مزرعته الخاصة، دون دخول القروب أو ميزاته المشتركة.

- `GAME_MINI_APP_SHORT_NAME` = الاسم المختصر لتطبيق الانضمام المسجّل في BotFather. اضبط عنوان ذلك التطبيق على `/game-join/` في نفس نطاق البوت. عند عدم ضبطه، يفتح رابط الدعوة المحادثة مع البوت وزر فتح الجولة، وينضم المدعو عند فتحها.

لا تضع التوكن داخل الكود ولا ترسله لأي شخص.

## تشغيل محلي
```bash
pip install -r requirements.txt
python bot.py
```

## أوامر أساسية
/start
/panel
/id
/idgroup
/addmanager رقم_المستخدم
/delmanager رقم_المستخدم
/managers
/ban (بالرد على رسالة)
/kick (بالرد)
/mute (بالرد)
/unmute (بالرد)
/del (بالرد)
/pin (بالرد)
/alerts

الحماية:
/locklinks /unlocklinks
/lockphoto /unlockphoto
/lockvideo /unlockvideo
/lockaudio /unlockaudio
/lockfile /unlockfile

ملاحظة: هذه نسخة بداية قابلة للتوسعة. قاعدة SQLite مناسبة للتجربة، لكن التخزين المحلي في بعض الاستضافات المجانية قد يكون مؤقتًا.

### Owner database backups

The owner-only backup button saves a private server snapshot when outbound encryption
has not been configured. It does **not** send an unencrypted database over Telegram.
Up to three manual local snapshots are retained independently from pre-start snapshots.
Local disk snapshots are not a substitute for off-site recovery.

To enable encrypted delivery, provision an owner RSA certificate in PEM format,
test decryption yourself, and set only its public certificate as
`BACKUP_RECIPIENT_CERT_PEM` in the Render environment. Keep the corresponding private
key offline, never in the repository, Render, or Telegram. The server uses OpenSSL CMS
AES-256-GCM and the public certificate. To decrypt on a trusted machine:

```sh
openssl cms -decrypt -binary -inform DER -in madar-backup.db.cms \
  -recip owner-cert.pem -inkey owner-private.key -out restored.db
sqlite3 restored.db 'PRAGMA integrity_check;'
```

Do not overwrite the live database to test restoration. Use a separate directory
and verify a recovery copy first.

# Ubuntu Server ภายในผ่าน HTTPS ด้วย IP

ใช้ Ubuntu x86-64, Docker Engine พร้อม Compose v2 และ Python 3.10 ขึ้นไป กำหนด IP คงที่แทน 192.168.1.10 ในตัวอย่าง จำกัด TCP 443 และ SSH ให้เข้าถึงได้จาก LAN/VPN ที่อนุญาตเท่านั้น ตรวจ firewall ของ Docker ด้วย ไม่ต้องเปิดพอร์ต API หรือฐานข้อมูล

## 1. เตรียมข้อมูลบน Windows

หยุดการเขียนจาก Web, API, CLI และ MCP แบบ stdio ก่อน สร้างไฟล์ในพื้นที่ส่วนตัวที่เข้ารหัสบน NTFS และเก็บต้นฉบับไว้จนตรวจรับเสร็จ เปลี่ยนชื่อไฟล์ทุกครั้งที่สำรองใหม่

```powershell
$server = "ops@192.168.1.10"
$archive = Join-Path $HOME 'zdwiki-v110.zdwiki.zip'
.venv/Scripts/python.exe deploy/vault.py backup $archive --directory knowledge
.venv/Scripts/python.exe deploy/vault.py verify $archive
Get-FileHash -Algorithm SHA256 $archive
ssh $server 'mkdir -p ~/zdwiki-import && chmod 700 ~/zdwiki-import'
scp $archive .\zdwiki-deploy.tar.gz "${server}:zdwiki-import/"
```

ใช้ไฟล์ zdwiki-deploy.tar.gz จาก artifact ชื่อ zdwiki-deployment ของ tag v1.1.1 ตรวจ SSH fingerprint ก่อนส่งข้อมูล อย่าส่ง ZIP ขึ้น GitHub ไฟล์นี้ไม่ได้เข้ารหัสในตัว

## 2. เตรียม Ubuntu เครื่องใหม่

รันด้วยบัญชีที่ใช้ Docker ได้ ใช้โฟลเดอร์ใหม่และตรวจ SHA-256 ให้ตรงกับ Windows ก่อนเริ่ม

```bash
cd ~/zdwiki-import
sha256sum zdwiki-v110.zdwiki.zip
sudo install -d -m 700 -o "$(id -u)" -g "$(id -g)" /opt/zdwiki
cd /opt/zdwiki
tar -xzf ~/zdwiki-import/zdwiki-deploy.tar.gz
python3 deploy/vault.py verify ~/zdwiki-import/zdwiki-v110.zdwiki.zip
IP=192.168.1.10
cat image-digests.txt
cat > deploy/.env <<EOF
API_IMAGE=$(grep '^ghcr.io/zdoem/zdwiki-api@sha256:' image-digests.txt)
WEB_IMAGE=$(grep '^ghcr.io/zdoem/zdwiki-web@sha256:' image-digests.txt)
CADDY_CONFIG=Caddyfile.ip
SITE_ADDRESS=$IP
PUBLIC_URL=https://$IP
ALLOWED_HOSTS=$IP
BIND_ADDRESS=$IP
COOKIE_SECURE=true
HTTP_PORT=80
HTTPS_PORT=443
EOF
python3 deploy/manage_tokens.py --name owner --role admin --kind human
python3 deploy/manage_tokens.py --name codex --role write
python3 deploy/manage_tokens.py --name antigravity --role write
chmod 755 deploy/secrets
touch deploy/secrets/gemini_api_key
sudo chown 10001:10001 deploy/secrets/gemini_api_key
sudo chmod 600 deploy/secrets/gemini_api_key
```

ถ้า GHCR เป็น private ใช้ docker login ghcr.io -u YOUR_GITHUB_USER และป้อน PAT classic ที่มี read:packages เมื่อระบบถาม อย่าเก็บ PAT ใน .env หากไม่ใช้ Gemini ให้คงไฟล์ key ว่างไว้

## 3. กู้คืนก่อนเริ่ม API ครั้งแรก

```bash
cd /opt/zdwiki
export COMPOSE_PROJECT_NAME=zdwiki
export COMPOSE_FILE=deploy/compose.deploy.yml
docker compose --env-file deploy/.env config --quiet &&
docker compose --env-file deploy/.env pull &&
python3 deploy/vault.py restore ~/zdwiki-import/zdwiki-v110.zdwiki.zip --project zdwiki &&
docker compose --env-file deploy/.env up -d --wait --wait-timeout 240
```

หากขั้นตอนไหนล้มเหลวให้ตรวจสอบก่อนทำต่อ ห้ามลบ volume เดิมเพื่อแก้ปัญหาการกู้คืนทับข้อมูล ห้ามใช้ down -v บน production

## 4. ตรวจ HTTPS และเชื่อมต่อ

```bash
docker compose --env-file deploy/.env ps
docker compose --env-file deploy/.env logs --tail 30 api
docker compose --env-file deploy/.env cp gateway:/data/caddy/pki/authorities/local/root.crt ~/zdwiki-import/zdwiki-root.crt
sha256sum ~/zdwiki-import/zdwiki-root.crt
curl --fail --cacert ~/zdwiki-import/zdwiki-root.crt "https://$IP/ready"
```

ส่งเฉพาะใบรับรองสาธารณะ zdwiki-root.crt ผ่าน SSH ตรวจ fingerprint กับเครื่องแม่ข่ายก่อนตั้งค่า trust บนเครื่องลูกข่าย ห้ามแจก private key ของ CA ต้องรักษา volume caddy_data ไว้ หากองค์กรมี CA ให้ประสานผู้ดูแลก่อนติดตั้ง root ใหม่ ห้ามปิดการตรวจ TLS

เปิด https://192.168.1.10/auth/login ด้วย owner.token ใช้ https://192.168.1.10/mcp กับ Codex และ Antigravity ตาม README.md แยก token ของแต่ละเครื่องและเก็บเป็นความลับ ตรวจจำนวน objects เทียบต้นทาง ค้นหาข้อมูลที่ทราบและทดสอบเขียนผ่าน agent ก่อนเลิกใช้เครื่องเดิม ถ้า client ไม่รองรับ CA ภายในให้แก้ trust store ของ client ก่อนเปิดใช้งาน

สำรอง vault ตาม README.md และสำรอง deploy/.env, deploy/secrets, image-digests.txt และข้อมูล CA แยกไว้ในพื้นที่เข้ารหัส หากต้องย้อนกลับให้หยุดการเขียนที่เครื่องใหม่และตรวจข้อมูลที่เพิ่มหลังย้ายก่อนสลับกลับ

# Context Graph: Live events และ 3D

หน้า Context Graph Explorer ในคอนโซลเปิดด้วยมุมมอง **3D ลูกโลก** ลากเมาส์เพื่อหมุน ใช้ล้อเมาส์ซูม หรือคลิกโหนดเพื่อดูรายละเอียด เลือก **2D** ที่แถบด้านบนเมื่อต้องการดูผัง

พิมพ์คำในช่อง **ค้นหาในคลังความรู้** แล้วกด Enter เพื่อดูเหตุการณ์ค้นหาจริงพร้อมเส้นไปยังรายการที่พบ ช่อง **Focus a specific node** ใช้กรองรายชื่อโหนดบนหน้า

- โหมด Live แสดงเหตุการณ์เริ่มเขียน บันทึก/index สำเร็จ หรือล้มเหลว (`knowledge_write_started`, `knowledge_saved`, `knowledge_write_failed`) แยกจากการค้นหาและ MCP (`search_completed`, `mcp_called`)
- จุดเหตุการณ์เชื่อมกับ ID ที่ operation นั้นเข้าถึง ไม่ใช้ความสัมพันธ์ในคลังแทน execution trace
- 2D มี Play/Pause, ความเร็ว 0.5×/1×/2× และติดตามเหตุการณ์อัตโนมัติ ปิดการติดตามได้เพื่อรักษามุมมองที่กำลังอ่าน
- บนลูกโลก ขีดม่วงแสดงทิศทางความสัมพันธ์บนเส้นตัวอย่าง เมื่อเลือกโหนดจะแสดงบนเส้นที่เชื่อมกับโหนดนั้น ปิดได้ที่ **แสดงการไหลของความสัมพันธ์** เหตุการณ์สดใช้จุดฟ้าและจุดเคลื่อนที่สีเหลือง
- 3D ลากหมุน X/Y, ปรับ X/Y/Z ด้วย slider, ซูมด้วยล้อเมาส์หรือ slider, Auto rotate และ Reset 3D view; คลิก node หรือกด Enter เพื่อดูรายละเอียด
- 3D เป็น perspective projection บน SVG ไม่ใช่ WebGL/OpenGL renderer ตำแหน่ง/ระยะทางเป็นการจัดวาง ไม่ใช่ค่าทางธุรกิจ
- Reduce Motion ปิด animation อัตโนมัติ แต่ยังดูเหตุการณ์และควบคุมมุมมองด้วยตนเองได้

## Transport และขอบเขต

### สถานะการเขียนจริง

- จุดเขียว **Live** หมายถึงเชื่อมต่อ feed ได้ ไม่ได้หมายความว่ากำลังเขียน
- ดินสอสีเหลือง **กำลังบันทึก…** มาจาก write attempt จริงที่ยังไม่จบ พร้อมจำนวนงานที่ทำพร้อมกัน รองรับ Reduce Motion
- เครื่องหมายถูกสีเขียวแสดงเมื่อ canonical save และ derived work ของ attempt นั้นสำเร็จ; สีแดงแสดงเมื่อเกิด exception และแยกกรณี Markdown บันทึกแล้วแต่ index/ขั้นตอนถัดไปล้มเหลว ไม่ควรสั่งเขียนซ้ำโดยไม่ตรวจ revision
- Snapshot `writes` เป็นสถานะล่าสุดต่อ `operation_id` ไม่ replay เหตุการณ์เริ่มเพื่อสร้างดินสอย้อนหลัง งานเร็วกว่ารอบ polling จะแสดงเพียงผลสำเร็จ/ล้มเหลว
- ผลจบแสดงไม่เกิน 8 วินาทีจากเวลาบันทึกเหตุการณ์ฝั่ง server; ประวัติเหตุการณ์ยังอยู่ใน feed ตามขอบเขตเดิม
- หาก poll ล้มเหลวหรือไม่ได้รับ snapshot สดใน 5 วินาที ดินสอหยุดและแสดง **ยังยืนยันผลการบันทึกไม่ได้**. Attempt ที่ไม่มี terminal เกิน 120 วินาทีเป็น unknown ไม่เดาว่าสำเร็จหรือล้มเหลว (เช่น process ถูกฆ่า)
- ครอบคลุม LearningService (REST/CLI/MCP และ approval canonical writes), raw/source ingestion หลัง validation/duplicate check และ source compilation metadata ใน adapters จริง. Upload/parsing ก่อนเริ่ม persistence, proposal drafts และการแก้ไฟล์ภายนอกไม่ใช่ canonical write status นี้; duplicate ingestion และการปฏิเสธก่อนเขียนไม่สร้างดินสอ
- Ingestion ที่เป็น async HTTP route ส่งงาน sync ไป thread pool เพื่อให้ feed ยังตอบขณะกำลังเขียน. Telemetry เป็น best effort และไม่บรรจุ exception text, raw text หรือ credentials

`GET /api/graph/events` ใช้สิทธิ์อ่านเดียวกับ REST API; localhost ใช้ local session เดิม ส่วน IP/domain ใช้การยืนยันตัวตนเดิม ไม่มี endpoint สาธารณะใหม่

ครั้งแรกคืน cursor ปัจจุบันโดยไม่ replay ประวัติ พร้อม snapshot งานที่กำลังทำและผลที่เพิ่งจบ จากนั้น client poll ทุก 1 วินาทีด้วย `?after=<cursor>`; คืนครั้งละไม่เกิน 100 events และ `Cache-Control: no-store` เมื่อ DB ถูกรีเซ็ตจน cursor สูงกว่า index ปัจจุบัน ส่ง `reset=true`. Snapshot สรุปจาก telemetry 1000 รายการล่าสุด จึงไม่ใช่ durable job queue หรือ audit trail

เก็บ 1000 events ล่าสุดใน `activities` ของ derived SQLite จึงเชื่อมเหตุการณ์ข้าม REST, remote MCP และ stdio MCP ที่ใช้ DB path เดียวกันได้ ไม่ใช่ durable audit log และไม่ใช่ข้อมูล canonical ที่ rebuild กลับจาก Markdown ได้ การสร้าง DB ใหม่ล้าง telemetry นี้ได้โดยไม่กระทบองค์ความรู้

Payload เก็บชนิดเหตุการณ์ ช่องทาง ผลสำเร็จ/ผิดพลาด ชื่อ tool ที่รู้จัก และ object IDs ไม่เก็บคำค้น arguments เนื้อหาบทความ หรือ credentials. Telemetry ล้มเหลวไม่ทำให้ operation หลักล้มเหลว

กราฟแสดง 3 events ล่าสุด นาน 8 วินาทีนับจากรับ event และไม่เกิน 20 IDs ต่อ event; feed ในหน้าเก็บ 20 รายการล่าสุด. MCP ที่ไม่มี knowledge IDs ยังปรากฏเป็น event โดยไม่มีเส้นเชื่อม. Remote requests ที่ถูก middleware ปฏิเสธก่อนเรียก tool ไม่สร้าง event

ไม่ได้ครอบคลุม MCP discovery/resource reads, การแก้ Markdown ด้วย editor ภายนอก หรือการส่งข้อมูลระหว่างบริการที่ไม่ได้ผ่านจุด instrumentation นี้. หน่วงจริงขึ้นกับ polling และเวลาตอบสนอง ไม่ใช่การสตรีมทุกเฟรมจาก server

## Verification

เพิ่ม regression: `apps/api/tests/test_write_lifecycle.py` ตรวจขณะ repository write ถูกกั้นจริง, late subscriber, concurrent attempts, canonical/index failures, duplicate ingestion, stale attempt และ telemetry failure. `LiveWriteStatus.test.tsx` ตรวจสี/ดินสอ/expiry/connection loss และยืนยันว่า search/MCP/start history ไม่สร้างสถานะกำลังเขียนเอง

Backend: `python -m pytest apps/api/tests/test_live_graph.py apps/api/tests/test_remote_mcp.py apps/api/tests/test_thai_search.py apps/api/tests/test_local_web_auth.py -q`

Frontend (ใน apps/web): `npm test` และ `node node_modules/typescript/bin/tsc --noEmit`

Browser: เปิดกราฟก่อนทำ save/search/MCP จริง ตรวจ event ID ตรงกับ feed, เส้น/particles เคลื่อน, Pause หยุด, expiry หาย, หมุน/ซูม/Reset ยังทำงาน ตรวจทั้งกราฟ global และ focused เพราะ event target อาจอยู่นอกกราฟเดิม

## Hydration และเครื่องมือแปลภาษา

Next.js 15.5.29 เคยสร้าง `<div hidden>` ไว้ต้น `<body>` สำหรับ streaming metadata เมื่อเครื่องมือแปลภาษาแทรก `div.translate-tooltip-mtz` ไว้ข้างหน้า React จับคู่ tooltip กับ element ของ Next.js แล้วเกิด hydration mismatch แอปใช้ metadata คงที่ จึงตั้ง `htmlLimitedBots: /.*/` ให้ Next.js ส่ง metadata ใน `<head>` ตั้งแต่แรกสำหรับทุกเบราว์เซอร์

ตรวจซ้ำได้โดยใช้สำเนา HTTP response ของหน้าแรกในสภาพแวดล้อมทดสอบ แทรก tooltip ที่มี class ตามข้างต้นเป็นลูกตัวแรกของ body ก่อนโหลด JavaScript แล้วเปิดในเบราว์เซอร์ เมื่อ Dashboard พร้อม ให้ตรวจว่าไม่มี hydration error, ปุ่มใน tooltip ยังรับคลิก และเปิด Context Graph ได้

/**
 * AI MORSE SMART LOCK – N01 – Bộ ghi dữ liệu Google Sheets
 * Node-RED gửi dữ liệu (POST JSON) vào đây → ghi vào các tab của Sheet này, ảnh lưu vào Google Drive.
 *
 * Cài: Sheet → Tiện ích mở rộng → Apps Script → dán file này → Lưu
 *      → Triển khai → Tùy chọn triển khai mới → Ứng dụng web
 *        Thực thi với tư cách: Tôi · Người có quyền truy cập: Bất kỳ ai → Triển khai → copy URL (…/exec)
 */
const TOKEN = 'n01-sheet-secret';            // phải trùng SHEET_TOKEN trong Node-RED
const SHEET_ID = '1YM9z0jlI5jkcJeapKPp6cGgPlAGYZsxPpvMTD0Cb5vQ';   // ID Google Sheet (đoạn giữa /d/ và /edit)
const TZ = 'Asia/Ho_Chi_Minh';
const FOLDER_NAME = 'AI Morse Lock - Anh chup';

const SHEETS = {
  SuKien:    ['Thời gian', 'Sự kiện', 'Nguồn', 'Giá trị', 'Mô tả', 'Thiết bị'],
  TrangThai: ['Cập nhật lúc', 'Khóa', 'Cửa', 'Có người', 'Vắng nhà', 'Sai', 'Sai tối đa',
              'Khóa tạm (s)', 'RSSI (dBm)', 'Uptime (s)', 'ESP32', 'AI'],
  AnhChup:   ['Thời gian', 'Lý do', 'Link ảnh (Drive)'],
  ThongKe:   ['Sự kiện', 'Tổng', 'Hôm nay'],
};
const STAT_TYPES = ['UNLOCK', 'LOCK', 'WRONG_CODE', 'LOCKOUT', 'FORCED_OPEN', 'INTRUDER',
                    'PRESENCE', 'DOOR_LEFT_OPEN', 'AUTH_FAIL', 'CODE_CHANGED'];

function doPost(e) {
  const lock = LockService.getScriptLock();
  lock.waitLock(15000);
  try {
    const d = JSON.parse(e.postData.contents);
    if (d.token !== TOKEN) return out_({ ok: false, err: 'sai token' });
    const ss = ss_();
    setup_(ss);
    const now = new Date();

    if (d.kind === 'event') {
      ss.getSheetByName('SuKien').appendRow([now, d.type || '', d.src || '',
        d.val === undefined || d.val === null ? '' : d.val, d.desc || '', d.device || '']);
    } else if (d.kind === 'state') {
      const s = d.state || {};
      ss.getSheetByName('TrangThai').getRange(2, 1, 1, 12).setValues([[
        now, s.lock || '', s.door || '', s.presence ? 'CÓ' : 'KHÔNG', s.away ? 'BẬT' : 'TẮT',
        s.fails || 0, s.maxFails || 3, s.lockout || 0, s.rssi || '', s.up || '', d.esp || '', d.ai || '']]);
    } else if (d.kind === 'snapshot') {
      const name = Utilities.formatDate(now, TZ, 'yyyyMMdd_HHmmss') + '_' + (d.reason || 'snap') + '.jpg';
      const blob = Utilities.newBlob(Utilities.base64Decode(d.jpg), 'image/jpeg', name);
      const file = folder_().createFile(blob);
      ss.getSheetByName('AnhChup').appendRow([now, d.reason || '', file.getUrl()]);
    } else {
      return out_({ ok: false, err: 'kind khong hop le' });
    }
    return out_({ ok: true });
  } catch (err) {
    return out_({ ok: false, err: String(err) });
  } finally {
    lock.releaseLock();
  }
}

/** GET ?token=...&limit=30 → 30 sự kiện gần nhất + thống kê hôm nay (Node-RED nạp lại khi khởi động). */
function doGet(e) {
  const p = (e && e.parameter) || {};
  if (p.token !== TOKEN) return out_({ ok: true, msg: 'AI Morse Lock logger dang chay' });
  const ss = ss_();
  setup_(ss);
  const sh = ss.getSheetByName('SuKien');
  const n = sh.getLastRow() - 1;
  const k = Math.min(n, Number(p.limit || 30));
  const rows = k > 0 ? sh.getRange(sh.getLastRow() - k + 1, 1, k, 4).getValues().reverse() : [];
  const events = rows.map(r => ({
    ts: Utilities.formatDate(new Date(r[0]), TZ, 'dd/MM HH:mm:ss'), type: r[1], src: r[2], val: r[3] }));
  const today = Utilities.formatDate(new Date(), TZ, 'yyyy-MM-dd');
  const stats = {};
  if (n > 0) {
    sh.getRange(2, 1, n, 2).getValues().forEach(r => {
      if (Utilities.formatDate(new Date(r[0]), TZ, 'yyyy-MM-dd') === today) stats[r[1]] = (stats[r[1]] || 0) + 1;
    });
  }
  return out_({ ok: true, events: events, stats: stats });
}

/** Chạy tay 1 lần trong Apps Script (nút ▶ Chạy) để tạo sẵn các tab và cấp quyền. */
function caiDat() {
  const ss = ss_();
  setup_(ss);
  folder_();
  Logger.log('XONG: da tao cac tab trong "' + ss.getName() + '": ' + ss.getSheets().map(s => s.getName()).join(', '));
}

/** Lấy đúng Sheet: script gắn trong Sheet thì dùng luôn, script tạo riêng thì mở theo SHEET_ID. */
function ss_() {
  return SpreadsheetApp.getActiveSpreadsheet() || SpreadsheetApp.openById(SHEET_ID);
}

function setup_(ss) {
  if (ss.getSpreadsheetTimeZone() !== TZ) ss.setSpreadsheetTimeZone(TZ);
  Object.keys(SHEETS).forEach(name => {
    if (ss.getSheetByName(name)) return;
    const head = SHEETS[name];
    const sh = ss.insertSheet(name);
    sh.getRange(1, 1, 1, head.length).setValues([head])
      .setFontWeight('bold').setBackground('#005baa').setFontColor('#ffffff');
    sh.setFrozenRows(1);
    if (name === 'SuKien' || name === 'AnhChup') sh.getRange('A:A').setNumberFormat('dd/MM/yyyy HH:mm:ss');
    if (name === 'TrangThai') sh.getRange('A2').setNumberFormat('dd/MM/yyyy HH:mm:ss');
    if (name === 'ThongKe') {
      STAT_TYPES.forEach((t, i) => {
        const r = i + 2;
        sh.getRange(r, 1).setValue(t);
        // Apps Script luon dung cu phap en-US (dau phay)
        sh.getRange(r, 2).setFormula('=COUNTIF(SuKien!B:B,A' + r + ')');
        sh.getRange(r, 3).setFormula('=COUNTIFS(SuKien!B:B,A' + r + ',SuKien!A:A,">="&TODAY())');
      });
    }
  });
  const def = ss.getSheetByName('Sheet1') || ss.getSheetByName('Trang tính1');
  if (def && ss.getSheets().length > 1 && def.getLastRow() === 0) ss.deleteSheet(def);
}

function folder_() {
  const it = DriveApp.getFoldersByName(FOLDER_NAME);
  return it.hasNext() ? it.next() : DriveApp.createFolder(FOLDER_NAME);
}

function out_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

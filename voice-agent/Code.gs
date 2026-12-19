// Code.gs - receives rows from the clinic server and saves them in this Google Sheet
const SECRET = 'PASTE-A-LONG-RANDOM-SECRET';          // the same value as SHEET_SECRET on the server
const STAFF_EMAIL = 'clinic-email@example.com';         // who gets an email for each appointment request

function doPost(e) {
  const d = JSON.parse(e.postData.contents || '{}');
  if (d.secret !== SECRET) return reply({ ok: false });
  const ss = SpreadsheetApp.getActive();
  const now = Utilities.formatDate(new Date(), 'Asia/Kolkata', 'yyyy-MM-dd HH:mm:ss');
  if (d.type === 'turn') {
    ss.getSheetByName('Conversations').appendRow([now, d.session, d.channel, d.lang, d.question, d.answer,
      d.slides, d.wants_booking, d.seconds, d.model].map(safe));
  } else if (d.type === 'appointment') {
    ss.getSheetByName('Appointments').appendRow([now, d.name, d.phone, d.treatment, d.date, d.time,
      d.notes, d.lang, d.session, 'New', '', ''].map(safe));
    if (STAFF_EMAIL.indexOf('@') > 0) {
      MailApp.sendEmail(STAFF_EMAIL, 'New appointment request: ' + d.name,
        d.name + ' (' + d.phone + ') asked about ' + (d.treatment || 'a consultation') +
        '. Preferred: ' + (d.date || 'any day') + ', ' + (d.time || 'any time') + '. Open the Appointments tab to confirm.');
    }
  } else if (d.type === 'skin') {
    let link = '';
    if (d.image_b64) {
      const folder = getFolder('Skin analysis photos');
      const file = folder.createFile(Utilities.newBlob(Utilities.base64Decode(d.image_b64), 'image/jpeg', d.code + '.jpg'));
      link = file.getUrl();                       // private to the clinic's Google account
    }
    ss.getSheetByName('Skin analyses').appendRow([now, d.code, d.name, d.phone, d.age, d.skin_type, d.concerns,
      d.needs_doctor, d.doctor_summary, d.history, d.products, link, 'New', ''].map(safe));
    if (STAFF_EMAIL.indexOf('@') > 0) {
      MailApp.sendEmail(STAFF_EMAIL, 'Skin analysis shared: ' + (d.name || d.code),
        (d.name || 'A patient') + ' (' + (d.phone || 'no phone') + ') shared a skin analysis, code ' + d.code +
        '. Skin type: ' + d.skin_type + '. ' + (d.needs_doctor ? 'Flagged for doctor review. ' : '') +
        'Open the Skin analyses tab to review.');
    }
  }
  return reply({ ok: true });
}

function getFolder(name) {
  const it = DriveApp.getFoldersByName(name);
  return it.hasNext() ? it.next() : DriveApp.createFolder(name);
}

// Stop text that starts with = + - @ from being run as a spreadsheet formula
function safe(v) {
  const s = v === undefined || v === null ? '' : String(v);
  return /^[=+\-@]/.test(s) ? "'" + s : s;
}

function reply(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

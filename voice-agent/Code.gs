// Code.gs - saves the clinic's appointment requests, conversations and skin & hair analyses in this Google Sheet.
// Paste into Extensions > Apps Script, set the two values below, then Deploy > New deployment > Web app
// (Execute as: Me, Who has access: Anyone). Tabs and headings are created automatically on first use.
const SECRET = 'PASTE-A-LONG-RANDOM-SECRET';          // the same value as SHEET_SECRET on the server
const STAFF_EMAIL = 'clinic-email@example.com';         // who gets an email for each request

const TABS = {
  'Appointments': ['Time', 'Reference', 'Visit type', 'Patient name', 'Patient age', 'Booked for', 'Booked by',
    'Contact mobile', 'Treatment or concern', 'Previous visit', 'Preferred date', 'Preferred time', 'Notes',
    'Source', 'Status', 'Handled by', 'Staff notes'],
  'Conversations': ['Time', 'Session', 'Channel', 'Language', 'Question', 'Answer', 'Slides shown', 'Wants to book',
    'Seconds', 'Model'],
  'Skin & hair analyses': ['Time', 'Report code', 'Area', 'Name', 'Mobile', 'Age', 'Result', 'Concerns',
    'Needs doctor', 'Doctor summary', 'History', 'Products', 'Photo links', 'Status', 'Staff notes']
};

function doPost(e) {
  let d = {};
  try { d = JSON.parse(e.postData.contents || '{}'); } catch (err) { return reply({ ok: false }); }
  const fromServer = d.secret === SECRET;
  const now = Utilities.formatDate(new Date(), 'Asia/Kolkata', 'yyyy-MM-dd HH:mm:ss');

  // Appointment requests may come straight from the website (no secret), so they are checked and limited.
  if (d.type === 'appointment') {
    const phone = String(d.phone || '').replace(/\D/g, '').slice(-10);
    if (!/^[6-9]\d{9}$/.test(phone) || String(d.patient_name || '').trim().length < 2) return reply({ ok: false });
    const cache = CacheService.getScriptCache(), key = 'appt-' + phone, n = Number(cache.get(key) || 0);
    if (!fromServer && n >= 3) return reply({ ok: false, error: 'limit' });
    cache.put(key, String(n + 1), 3600);
    const ref = String(d.ref || ('AP-' + Math.random().toString(36).slice(2, 7).toUpperCase())).slice(0, 12);
    tab('Appointments').appendRow([now, ref, d.visit_type, d.patient_name, d.patient_age, d.booked_for, d.booked_by,
      '+91 ' + phone, d.treatment, d.previous_visit, d.date, d.time, d.notes, d.source || 'Website',
      'New', '', ''].map(safe));
    mail('New ' + (d.visit_type || 'appointment') + ' request: ' + d.patient_name,
      d.patient_name + (d.booked_for && d.booked_for !== 'Myself' ? ' (booked by ' + d.booked_by + ', ' + d.booked_for + ')' : '') +
      ', mobile +91 ' + phone + '. ' + (d.visit_type || '') + ' for ' + (d.treatment || 'a consultation') +
      '. Preferred: ' + (d.date || 'any day') + ', ' + (d.time || 'any time') + '. Reference ' + ref +
      '. Open the Appointments tab to confirm.');
    return reply({ ok: true, ref: ref });
  }

  if (!fromServer) return reply({ ok: false });

  if (d.type === 'turn') {
    tab('Conversations').appendRow([now, d.session, d.channel, d.lang, d.question, d.answer, d.slides,
      d.wants_booking, d.seconds, d.model].map(safe));
  } else if (d.type === 'analysis') {
    const links = (d.images || []).map(function (b64, i) {
      const file = folder('Skin and hair analysis photos').createFile(
        Utilities.newBlob(Utilities.base64Decode(b64), 'image/jpeg', d.code + '-' + (i + 1) + '.jpg'));
      return file.getUrl();                        // private to the clinic's Google account
    });
    tab('Skin & hair analyses').appendRow([now, d.code, d.area, d.name, d.phone, d.age, d.result, d.concerns,
      d.needs_doctor, d.doctor_summary, d.history, d.products, links.join('\n'), 'New', ''].map(safe));
    mail((d.area === 'hair' ? 'Hair' : 'Skin') + ' analysis shared: ' + (d.name || d.code),
      (d.name || 'A patient') + ' (' + (d.phone || 'no mobile') + ') shared a ' + d.area + ' analysis, code ' + d.code +
      '. ' + d.result + '. ' + (d.needs_doctor ? 'Flagged for doctor review. ' : '') + 'Open the Skin & hair analyses tab.');
  }
  return reply({ ok: true });
}

function tab(name) {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(TABS[name]);
    sh.setFrozenRows(1);
    sh.getRange(1, 1, 1, TABS[name].length).setFontWeight('bold');
  }
  return sh;
}

function folder(name) {
  const it = DriveApp.getFoldersByName(name);
  return it.hasNext() ? it.next() : DriveApp.createFolder(name);
}

function mail(subject, body) {
  if (STAFF_EMAIL.indexOf('@') > 0) MailApp.sendEmail(STAFF_EMAIL, subject, body);
}

// Stop text that starts with = + - @ from being run as a spreadsheet formula
function safe(v) {
  const s = v === undefined || v === null ? '' : String(v).slice(0, 2000);
  return /^[=+\-@]/.test(s) ? "'" + s : s;
}

function reply(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

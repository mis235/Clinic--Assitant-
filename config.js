// Clinic settings shared by the website pages.
// server: the clinic's AI server address once it is online, e.g. "https://clinic-voice.onrender.com".
//         Turns on Skin & Hair Analysis and the full AI assistant for every patient.
// sheet:  the Google Apps Script web app address (ends in /exec). Appointment requests are then saved
//         straight into the clinic's Appointments sheet and emailed to the clinic.
window.CLINIC_CONFIG = { server: "", sheet: "" };

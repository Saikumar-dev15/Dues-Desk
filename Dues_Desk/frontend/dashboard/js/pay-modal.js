// "Payment details" dialog shared by Manage and Account: your UPI id and/or a bank account.
// Shell.openPayment(onSaved) opens it; onSaved(settings) runs after a successful save.
(() => {
  'use strict';
  const { t, $, esc, api, toast } = Shell;

  const QR = {
    en: ['Upload your PhonePe scanner (photo or screenshot)', 'Remove scanner', 'Could not upload that image.'],
    hi: ['अपना PhonePe स्कैनर अपलोड करें (फ़ोटो या स्क्रीनशॉट)', 'स्कैनर हटाएँ', 'यह तस्वीर अपलोड नहीं हो सकी।'],
    te: ['మీ PhonePe స్కానర్ అప్‌లోడ్ చేయండి (ఫోటో లేదా స్క్రీన్‌షాట్)', 'స్కానర్ తొలగించు', 'ఈ చిత్రం అప్‌లోడ్ కాలేదు.'],
    ta: ['உங்கள் PhonePe ஸ்கேனரைப் பதிவேற்றவும் (புகைப்படம் அல்லது ஸ்கிரீன்ஷாட்)', 'ஸ்கேனரை நீக்கு', 'இந்தப் படத்தைப் பதிவேற்ற முடியவில்லை.'],
    kn: ['ನಿಮ್ಮ PhonePe ಸ್ಕ್ಯಾನರ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ (ಫೋಟೋ ಅಥವಾ ಸ್ಕ್ರೀನ್‌ಶಾಟ್)', 'ಸ್ಕ್ಯಾನರ್ ತೆಗೆದುಹಾಕಿ', 'ಈ ಚಿತ್ರವನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಲಾಗಲಿಲ್ಲ.'],
  };
  async function shrink(file) {   // phone photos are large: make a small JPEG that still scans
    const img = await createImageBitmap(file), k = Math.min(1, 1200 / Math.max(img.width, img.height));
    const c = document.createElement('canvas'); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
    const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
    return new Promise((done) => c.toBlob(done, 'image/jpeg', 0.9));
  }

  Shell.openPayment = (onSaved) => {
    const Q = QR[I18N.lang] || QR.en;
    const cur = Shell.settings || { upi: '' };
    let m = $('#payModal');
    if (!m) { m = document.createElement('div'); m.id = 'payModal'; m.className = 'modal'; m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-labelledby', 'pmTitle'); document.body.appendChild(m); }
    m.innerHTML = `<form class="modal-card" style="max-height:90vh;overflow:auto" id="pmForm" novalidate>
      <h3 id="pmTitle">${t('pm_title')}</h3>
      <label>${t('pm_upi')}<input class="inp" name="upi" maxlength="60" autocomplete="off" placeholder="name@bank" value="${esc(cur.upi)}"></label>
      <label>${Q[0]}<input class="inp" type="file" name="qr" accept="image/*"></label>
      ${cur.qr ? `<div>${Shell.qrImg(cur.qr)}<button type="button" class="btn outline" id="pmQrDel">${Q[1]}</button></div>` : ''}
      <p class="hint">${t('pm_bank_hint')}</p>
      <div class="row2"><label>${t('pm_bank')}<input class="inp" name="bank" maxlength="40" autocomplete="off"></label>
        <label>${t('pm_holder')}<input class="inp" name="holder" maxlength="60" autocomplete="off"></label></div>
      <div class="row2"><label>${t('pm_number')}<input class="inp" name="number" inputmode="numeric" maxlength="24" autocomplete="off"></label>
        <label>${t('pm_ifsc')}<input class="inp" name="ifsc" maxlength="11" autocomplete="off" style="text-transform:uppercase"></label></div>
      <p class="err" id="pmErr" hidden></p>
      <div class="modal-actions"><button type="button" class="btn outline" id="pmCancel">${t('inv_cancel')}</button><button class="btn dark" type="submit">${t('pm_save')}</button></div>
    </form>`;
    m.hidden = false; m.querySelector('[name=upi]').focus();
    const close = () => { m.hidden = true; m.innerHTML = ''; document.removeEventListener('keydown', esc_); };
    const esc_ = (e) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', esc_);
    m.onclick = async (e) => {
      if (e.target.closest('#pmQrDel')) {
        const r = await api('/api/settings/qr', { method: 'DELETE' });
        Shell.setSettings(r); close(); if (onSaved) onSaved(r); return;
      }
      if (e.target === m || e.target.closest('#pmCancel')) close(); };
    m.onsubmit = async (e) => {
      e.preventDefault();
      const f = new FormData(e.target), btn = e.target.querySelector('[type=submit]'), err = $('#pmErr');
      btn.disabled = true;
      try {
        const pic = f.get('qr');
        if (pic && pic.size) {
          try {
            const form = new FormData(); form.append('file', await shrink(pic), 'scanner.jpg');
            Shell.setSettings(await api('/api/settings/qr', { method: 'POST', form }));
          } catch { err.textContent = Q[2]; err.hidden = false; btn.disabled = false; return; }
        }
        const r = await api('/api/settings/payment', { method: 'POST', body: { upi: f.get('upi'), bank: { bank: f.get('bank'), holder: f.get('holder'), number: f.get('number'), ifsc: f.get('ifsc') } } });
        Shell.setSettings(r); close(); toast(t('pm_saved')); if (onSaved) onSaved(r);
      } catch (x) {
        err.textContent = t({ bad_upi: 'pm_e_upi', bad_bank: 'pm_e_bank', bad_ifsc: 'pm_e_ifsc', exists: 'pm_e_exists', too_many: 'pm_e_many' }[x.code] || 'inv_err'); err.hidden = false; btn.disabled = false;
      }
    };
  };
})();

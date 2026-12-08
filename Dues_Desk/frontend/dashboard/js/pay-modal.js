// "Payment details" dialog shared by Manage and Account: your UPI id and/or a bank account.
// Shell.openPayment(onSaved) opens it; onSaved(settings) runs after a successful save.
(() => {
  'use strict';
  const { t, $, esc, api, toast } = Shell;

  Shell.openPayment = (onSaved) => {
    const cur = Shell.settings || { upi: '' };
    let m = $('#payModal');
    if (!m) { m = document.createElement('div'); m.id = 'payModal'; m.className = 'modal'; m.setAttribute('role', 'dialog'); m.setAttribute('aria-modal', 'true'); m.setAttribute('aria-labelledby', 'pmTitle'); document.body.appendChild(m); }
    m.innerHTML = `<form class="modal-card" id="pmForm" novalidate>
      <h3 id="pmTitle">${t('pm_title')}</h3>
      <label>${t('pm_upi')}<input class="inp" name="upi" maxlength="60" autocomplete="off" placeholder="name@bank" value="${esc(cur.upi)}"></label>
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
    m.onclick = (e) => { if (e.target === m || e.target.closest('#pmCancel')) close(); };
    m.onsubmit = async (e) => {
      e.preventDefault();
      const f = new FormData(e.target), btn = e.target.querySelector('[type=submit]'), err = $('#pmErr');
      btn.disabled = true;
      try {
        const r = await api('/api/settings/payment', { method: 'POST', body: { upi: f.get('upi'), bank: { bank: f.get('bank'), holder: f.get('holder'), number: f.get('number'), ifsc: f.get('ifsc') } } });
        Shell.setSettings(r); close(); toast(t('pm_saved')); if (onSaved) onSaved(r);
      } catch (x) {
        err.textContent = t({ bad_upi: 'pm_e_upi', bad_bank: 'pm_e_bank', bad_ifsc: 'pm_e_ifsc', exists: 'pm_e_exists', too_many: 'pm_e_many' }[x.code] || 'inv_err'); err.hidden = false; btn.disabled = false;
      }
    };
  };
})();

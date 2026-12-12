// Words for the WhatsApp delivery (Messages, Contacts and Invoices pages). Load it AFTER i18n-new.js so it can
// refine a few older texts (the Contacts phone label, the Messages subtitle, the first Dues Desk notification).
I18N.add({
  en: {
    // ---- older texts, now true because messages really reach WhatsApp ----
    msg_sub: 'Talk to your buyers. Reminders and messages reach their WhatsApp, and their replies appear here.',
    sys_tip: 'Every buyer you have a due for gets a chat here. Add their WhatsApp number in Contacts and your reminders and messages reach their phone.',
    ct_f_phone: 'WhatsApp number (optional)',
    ct_bad: 'Check the name, the WhatsApp number (like +91 98765 43210) and the UPI ID (like shop@bank).',

    // ---- contacts ----
    wa_phone_hint: 'With country code, like +91 98765 43210. Reminders and chats reach the buyer on WhatsApp.',
    wa_consent: 'Add only buyers who agreed to get WhatsApp messages from you.',
    ct_no_wa: 'No WhatsApp number yet',
    ct_wa_on: 'On WhatsApp',

    // ---- chat header, banners, ticks ----
    wa_chip: 'WhatsApp · {phone}',
    wa_chip_demo: 'Test mode · {phone}',
    wa_open_until: 'You can reply freely until {time}',
    wa_banner_nophone: 'Add {name}’s WhatsApp number so your messages reach their phone.',
    wa_banner_nophone_btn: 'Add number',
    wa_banner_closed: 'WhatsApp allows free messages only within 24 hours of the buyer’s last reply. Send a payment reminder now. Once they reply, you can chat freely.',
    wa_banner_off: 'WhatsApp is not connected yet, so messages stay inside Dues Desk.',
    wa_banner_demo: 'Test mode: nothing is sent to a real phone.',
    wa_ph_closed: 'Send a reminder to start the chat',
    wa_sent: 'Sent', wa_delivered: 'Delivered', wa_read: 'Read', wa_failed: 'Not delivered',
    wa_failed_hint: 'Not delivered. {reason}',
    wa_quick: 'Quick reply',
    wa_new_reply: 'New reply from {name}',
    wa_view: 'View',

    // ---- toasts after a reminder ----
    wa_reminded: 'Reminder sent to {buyer} on WhatsApp',
    wa_reminded_demo: 'Test mode: reminder for {buyer} saved. It was not sent to a phone.',
    wa_reminded_nophone: 'Reminder saved in {buyer}’s chat. Add their WhatsApp number to deliver it to their phone.',

    // ---- why something could not be sent ----
    wa_err_window_closed: 'The 24-hour window is closed. Send a payment reminder first; once the buyer replies you can chat freely.',
    wa_err_rate_limited: 'Too many messages to this buyer for now. Please try again later.',
    wa_err_not_on_whatsapp: 'This number does not seem to be on WhatsApp. Check the number in Contacts.',
    wa_err_recipient_not_allowed: 'WhatsApp test numbers can only message people added in Meta’s “To” list.',
    wa_err_throttled: 'WhatsApp is limiting messages to this buyer right now. Try again in a while.',
    wa_err_billing: 'WhatsApp could not charge the account for this message. Check the payment method in Meta Business.',
    wa_err_bad_token: 'The WhatsApp access token has expired. Create a new one in Meta and update .env.',
    wa_err_template_missing: 'The reminder template is not approved yet. Run scripts/whatsapp_setup.py and wait for Meta’s approval.',
    wa_err_template_params: 'The reminder text could not be filled in. Check the shop name and phone number in Account.',
    wa_err_template_blocked: 'Meta blocked this reminder template. Check its status in WhatsApp Manager.',
    wa_err_template_paused: 'Meta paused this reminder template because of low quality. Check WhatsApp Manager.',
    wa_err_file_type: 'WhatsApp accepts PDF, Word, Excel, PowerPoint, text, JPG and PNG files.',
    wa_err_no_phone: 'Add the buyer’s WhatsApp number in Contacts first.',
    wa_err_network: 'Could not reach WhatsApp. Check the internet connection and try again.',
    wa_err_wa_error: 'WhatsApp did not accept the message. Details are in the server log.',
    wa_err_off: 'WhatsApp is not connected yet.',

    // ---- notifications in the Dues Desk chat ----
    note_wa_paid: '{buyer} says the payment is already made. Check your bank or UPI, then mark the invoice as paid.',
    note_wa_time: '{buyer} needs more time. Open the chat to reply.',
    note_wa_today: '{buyer} says they will pay today.',
    note_wa_failed: 'A message to {buyer} was not delivered on WhatsApp. Open the chat to see why.',
  },
  hi: {
    msg_sub: 'अपने ग्राहकों से बात करें। आपके reminder और संदेश उनके WhatsApp पर पहुँचते हैं, और उनके जवाब यहीं दिखते हैं।',
    sys_tip: 'जिस भी ग्राहक का बकाया है, उसकी चैट यहाँ बन जाती है। संपर्क में उनका WhatsApp नंबर जोड़ें, फिर आपके reminder और संदेश उनके फ़ोन पर पहुँचेंगे।',
    ct_f_phone: 'WhatsApp नंबर (वैकल्पिक)',
    ct_bad: 'नाम, WhatsApp नंबर (जैसे +91 98765 43210) और UPI ID (जैसे shop@bank) जाँचें।',

    wa_phone_hint: 'देश कोड के साथ, जैसे +91 98765 43210। Reminder और चैट ग्राहक के WhatsApp पर पहुँचते हैं।',
    wa_consent: 'सिर्फ़ उन्हीं ग्राहकों को जोड़ें जिन्होंने आपके WhatsApp संदेश पाने के लिए हाँ कहा है।',
    ct_no_wa: 'अभी WhatsApp नंबर नहीं है',
    ct_wa_on: 'WhatsApp पर',

    wa_chip: 'WhatsApp · {phone}',
    wa_chip_demo: 'टेस्ट मोड · {phone}',
    wa_open_until: '{time} तक आप खुलकर जवाब दे सकते हैं',
    wa_banner_nophone: '{name} का WhatsApp नंबर जोड़ें ताकि आपके संदेश उनके फ़ोन पर पहुँचें।',
    wa_banner_nophone_btn: 'नंबर जोड़ें',
    wa_banner_closed: 'WhatsApp ग्राहक के आखिरी जवाब के 24 घंटे के अंदर ही सीधा संदेश भेजने देता है। अभी भुगतान का reminder भेजें। ग्राहक के जवाब देते ही आप खुलकर बात कर पाएँगे।',
    wa_banner_off: 'WhatsApp अभी जुड़ा नहीं है, इसलिए संदेश सिर्फ़ Dues Desk के अंदर रहते हैं।',
    wa_banner_demo: 'टेस्ट मोड: कुछ भी असली फ़ोन पर नहीं जाता।',
    wa_ph_closed: 'बात शुरू करने के लिए reminder भेजें',
    wa_sent: 'भेजा गया', wa_delivered: 'पहुँच गया', wa_read: 'पढ़ लिया', wa_failed: 'नहीं पहुँचा',
    wa_failed_hint: 'नहीं पहुँचा। {reason}',
    wa_quick: 'क्विक रिप्लाई',
    wa_new_reply: '{name} का नया जवाब',
    wa_view: 'देखें',

    wa_reminded: '{buyer} को WhatsApp पर reminder भेजा गया',
    wa_reminded_demo: 'टेस्ट मोड: {buyer} का reminder सेव हुआ। यह किसी फ़ोन पर नहीं भेजा गया।',
    wa_reminded_nophone: 'Reminder {buyer} की चैट में सेव हुआ। फ़ोन पर पहुँचाने के लिए उनका WhatsApp नंबर जोड़ें।',

    wa_err_window_closed: '24 घंटे की सीमा खत्म हो चुकी है। पहले भुगतान का reminder भेजें; ग्राहक के जवाब देते ही आप खुलकर बात कर पाएँगे।',
    wa_err_rate_limited: 'अभी इस ग्राहक को बहुत ज़्यादा संदेश हो गए हैं। कुछ देर बाद फिर कोशिश करें।',
    wa_err_not_on_whatsapp: 'यह नंबर WhatsApp पर नहीं लगता। संपर्क में नंबर जाँचें।',
    wa_err_recipient_not_allowed: 'WhatsApp टेस्ट नंबर सिर्फ़ Meta की “To” सूची में जोड़े गए लोगों को संदेश भेज सकता है।',
    wa_err_throttled: 'WhatsApp अभी इस ग्राहक को संदेश भेजने पर रोक लगा रहा है। थोड़ी देर बाद कोशिश करें।',
    wa_err_billing: 'WhatsApp इस संदेश के लिए खाते से पैसे नहीं काट सका। Meta Business में भुगतान का तरीका जाँचें।',
    wa_err_bad_token: 'WhatsApp का access token खत्म हो गया है। Meta में नया बनाकर .env में बदलें।',
    wa_err_template_missing: 'Reminder का template अभी मंज़ूर नहीं हुआ है। scripts/whatsapp_setup.py चलाएँ और Meta की मंज़ूरी का इंतज़ार करें।',
    wa_err_template_params: 'Reminder का टेक्स्ट भरा नहीं जा सका। अकाउंट में दुकान का नाम और फ़ोन नंबर जाँचें।',
    wa_err_template_blocked: 'Meta ने यह reminder template रोक दिया है। WhatsApp Manager में उसकी स्थिति देखें।',
    wa_err_template_paused: 'कम क्वालिटी के कारण Meta ने यह reminder template रोक दिया है। WhatsApp Manager देखें।',
    wa_err_file_type: 'WhatsApp PDF, Word, Excel, PowerPoint, टेक्स्ट, JPG और PNG फ़ाइलें लेता है।',
    wa_err_no_phone: 'पहले संपर्क में ग्राहक का WhatsApp नंबर जोड़ें।',
    wa_err_network: 'WhatsApp तक पहुँच नहीं हो सकी। इंटरनेट जाँचकर फिर कोशिश करें।',
    wa_err_wa_error: 'WhatsApp ने संदेश नहीं लिया। ब्योरा सर्वर के लॉग में है।',
    wa_err_off: 'WhatsApp अभी जुड़ा नहीं है।',

    note_wa_paid: '{buyer} कहते हैं कि भुगतान हो चुका है। अपना बैंक या UPI जाँचें, फिर इनवॉइस को चुकाया हुआ चिह्नित करें।',
    note_wa_time: '{buyer} को थोड़ा और समय चाहिए। जवाब देने के लिए चैट खोलें।',
    note_wa_today: '{buyer} कहते हैं कि वे आज भुगतान करेंगे।',
    note_wa_failed: '{buyer} को भेजा गया संदेश WhatsApp पर नहीं पहुँचा। कारण देखने के लिए चैट खोलें।',
  },
});

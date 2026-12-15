"""Telugu (te), Tamil (ta) and Kannada (kn) for the voice assistant and reminders.

How these languages work in the voice engine
--------------------------------------------
* The assistant SPEAKS and WRITES in the user's language: every prompt, the due summary, the reminder text, dates.
* It UNDERSTANDS through English: the rule-based parser in app.py (amounts, dates, yes/no, tones) is Hindi/English.
  - Microphone: Sarvam speech-to-text runs in "translate" mode for these languages (speak Telugu, the engine gets English).
  - Buttons / suggestion chips: the exact words below are mapped back to English commands (see CANON / canonical()).
  - Typed native-script sentences: app.py translates them with Sarvam Translate first (needs SARVAM_API_KEY).
  - Digits typed in Telugu / Tamil / Kannada numerals work everywhere (app.norm turns them into 0-9).
Edit the wording here; nothing else needs to change.
"""
import re

SOUTH = ('te', 'ta', 'kn')
NAMES = {'te': 'తెలుగు', 'ta': 'தமிழ்', 'kn': 'ಕನ್ನಡ'}

WD = {
    'te': ['ఆదివారం', 'సోమవారం', 'మంగళవారం', 'బుధవారం', 'గురువారం', 'శుక్రవారం', 'శనివారం'],
    'ta': ['ஞாயிறு', 'திங்கள்', 'செவ்வாய்', 'புதன்', 'வியாழன்', 'வெள்ளி', 'சனி'],
    'kn': ['ಭಾನುವಾರ', 'ಸೋಮವಾರ', 'ಮಂಗಳವಾರ', 'ಬುಧವಾರ', 'ಗುರುವಾರ', 'ಶುಕ್ರವಾರ', 'ಶನಿವಾರ'],
}
MO = {
    'te': ['జనవరి', 'ఫిబ్రవరి', 'మార్చి', 'ఏప్రిల్', 'మే', 'జూన్', 'జూలై', 'ఆగస్టు', 'సెప్టెంబర్', 'అక్టోబర్', 'నవంబర్', 'డిసెంబర్'],
    'ta': ['ஜனவரி', 'பிப்ரவரி', 'மார்ச்', 'ஏப்ரல்', 'மே', 'ஜூன்', 'ஜூலை', 'ஆகஸ்ட்', 'செப்டம்பர்', 'அக்டோபர்', 'நவம்பர்', 'டிசம்பர்'],
    'kn': ['ಜನವರಿ', 'ಫೆಬ್ರವರಿ', 'ಮಾರ್ಚ್', 'ಏಪ್ರಿಲ್', 'ಮೇ', 'ಜೂನ್', 'ಜುಲೈ', 'ಆಗಸ್ಟ್', 'ಸೆಪ್ಟೆಂಬರ್', 'ಅಕ್ಟೋಬರ್', 'ನವೆಂಬರ್', 'ಡಿಸೆಂಬರ್'],
}
MO['kn'][6] = 'ಜುಲೈ'

# native digits -> 0-9 (app.norm uses this table)
DIGITS = str.maketrans('౦౧౨౩౪౫౬౭౮౯௦௧௨௩௪௫௬௭௮௯೦೧೨೩೪೫೬೭೮೯', '0123456789' * 3)

# words with a plain meaning, as the user may type them (month names; the parser lower-cases and ignores nothing else)
MONTH_WORDS = {m: ' '.join(MO[l][m - 1] for l in SOUTH) for m in range(1, 13)}

T = {
    'te': {
        'rupees': 'రూపాయలు', 'overdue': 'ఆలస్యం, ', 'none': 'ఇంకా బకాయిలు లేవు.',
        'summary': '{n} బకాయిలు ఉన్నాయి, మొత్తం {total} రూపాయలు.',
        'nolate': 'ఆలస్యమైనవి ఏవీ లేవు. తదుపరి వాగ్దానం: ',
        'suggest': 'ముందుగా {b} కి రిమైండర్ పంపండి. {amount} రూపాయలు, {days} రోజులు ఆలస్యం. {tone} టోన్ సరిపోతుంది.',
        'tone': {'gentle': 'జెంటిల్', 'firm': 'ఫర్మ్', 'final': 'ఫైనల్'},
        'show_all': 'నా అన్ని బకాయిలు చూపించు', 'show_one': '{b} ను చూపించు', 'remind_first': 'ముందుగా ఎవరికి రిమైండర్ పంపాలి?',
        'add_new': 'కొత్త బకాయి జోడించు', 'start_over': 'మొదటినుంచి చేయండి',
        'tomorrow': 'రేపు', 'in7': '7 రోజుల్లో', 'next_mon': 'వచ్చే సోమవారం', 'eom': 'నెల చివర',
        'remind': {
            'gentle': 'నమస్తే {b} గారు, {amt} చెల్లింపు {when} నాటికి చేయాల్సి ఉందని గుర్తు చేస్తున్నాను. వీలైనప్పుడు కింద ఉన్న లింక్ ద్వారా చెల్లించండి. ధన్యవాదాలు!',
            'firm': '{b} గారు, {amt} చెల్లింపు ఇంకా పెండింగ్‌లో ఉంది. మీరు {when} నాటికి ఇస్తామన్నారు. దయచేసి ఈ రోజే చెల్లించండి.',
            'final': '{b} గారు, ఇది {amt} చెల్లింపుకు చివరి రిమైండర్. దయచేసి ఈ రోజే చెల్లించండి లేదా ఎప్పుడు చెల్లించగలరో తెలియజేయండి.'},
    },
    'ta': {
        'rupees': 'ரூபாய்', 'overdue': 'தாமதம், ', 'none': 'நிலுவைகள் எதுவும் இல்லை.',
        'summary': 'உங்களுக்கு {n} நிலுவைகள் உள்ளன, மொத்தம் {total} ரூபாய்.',
        'nolate': 'தாமதமானவை எதுவும் இல்லை. அடுத்த வாக்குறுதி: ',
        'suggest': 'முதலில் {b} க்கு நினைவூட்டல் அனுப்புங்கள். {amount} ரூபாய், {days} நாட்கள் தாமதம். {tone} தொனி பொருத்தமாக இருக்கும்.',
        'tone': {'gentle': 'ஜென்டில்', 'firm': 'ஃபர்ம்', 'final': 'ஃபைனல்'},
        'show_all': 'என் எல்லா நிலுவைகளையும் காட்டு', 'show_one': '{b} ஐக் காட்டு', 'remind_first': 'முதலில் யாருக்கு நினைவூட்டல் அனுப்ப வேண்டும்?',
        'add_new': 'புதிய நிலுவையைச் சேர்', 'start_over': 'முதலிலிருந்து தொடங்கு',
        'tomorrow': 'நாளை', 'in7': '7 நாட்களில்', 'next_mon': 'அடுத்த திங்கள்', 'eom': 'மாத இறுதி',
        'remind': {
            'gentle': 'வணக்கம் {b}, {amt} செலுத்த வேண்டிய தேதி {when} என்பதை நினைவூட்டுகிறேன். வசதியானபோது கீழே உள்ள இணைப்பு மூலம் செலுத்தவும். நன்றி!',
            'firm': '{b}, {amt} செலுத்த வேண்டியது இன்னும் நிலுவையில் உள்ளது. நீங்கள் {when}க்குள் தருவதாகச் சொன்னீர்கள். தயவுசெய்து இன்றே செலுத்துங்கள்.',
            'final': '{b}, இது {amt} தொகைக்கான இறுதி நினைவூட்டல். தயவுசெய்து இன்றே செலுத்துங்கள் அல்லது எப்போது செலுத்த முடியும் என்று தெரிவியுங்கள்.'},
    },
    'kn': {
        'rupees': 'ರೂಪಾಯಿ', 'overdue': 'ತಡವಾಗಿದೆ, ', 'none': 'ಇನ್ನೂ ಬಾಕಿಗಳಿಲ್ಲ.',
        'summary': 'ನಿಮಗೆ {n} ಬಾಕಿಗಳಿವೆ, ಒಟ್ಟು {total} ರೂಪಾಯಿ.',
        'nolate': 'ತಡವಾದವು ಏನೂ ಇಲ್ಲ. ಮುಂದಿನ ಭರವಸೆ: ',
        'suggest': 'ಮೊದಲು {b} ಅವರಿಗೆ ರಿಮೈಂಡರ್ ಕಳುಹಿಸಿ. {amount} ರೂಪಾಯಿ, {days} ದಿನ ತಡ. {tone} ಟೋನ್ ಸರಿಹೊಂದುತ್ತದೆ.',
        'tone': {'gentle': 'ಜೆಂಟಲ್', 'firm': 'ಫರ್ಮ್', 'final': 'ಫೈನಲ್'},
        'show_all': 'ನನ್ನ ಎಲ್ಲಾ ಬಾಕಿಗಳನ್ನು ತೋರಿಸು', 'show_one': '{b} ಅವರನ್ನು ತೋರಿಸು', 'remind_first': 'ಮೊದಲು ಯಾರಿಗೆ ರಿಮೈಂಡರ್ ಕಳುಹಿಸಬೇಕು?',
        'add_new': 'ಹೊಸ ಬಾಕಿ ಸೇರಿಸಿ', 'start_over': 'ಮೊದಲಿನಿಂದ ಪ್ರಾರಂಭಿಸಿ',
        'tomorrow': 'ನಾಳೆ', 'in7': '7 ದಿನಗಳಲ್ಲಿ', 'next_mon': 'ಮುಂದಿನ ಸೋಮವಾರ', 'eom': 'ತಿಂಗಳ ಕೊನೆ',
        'remind': {
            'gentle': 'ನಮಸ್ಕಾರ {b} ಅವರೇ, {amt} ಪಾವತಿಯ ಗಡುವು {when} ಆಗಿತ್ತು ಎಂದು ನೆನಪಿಸುತ್ತಿದ್ದೇನೆ. ಅನುಕೂಲವಾದಾಗ ಕೆಳಗಿನ ಲಿಂಕ್ ಮೂಲಕ ಪಾವತಿಸಿ. ಧನ್ಯವಾದಗಳು!',
            'firm': '{b} ಅವರೇ, {amt} ಪಾವತಿ ಇನ್ನೂ ಬಾಕಿ ಇದೆ. ನೀವು {when} ರಂದು ಕೊಡುತ್ತೇನೆ ಎಂದಿದ್ದಿರಿ. ದಯವಿಟ್ಟು ಇಂದೇ ಪಾವತಿಸಿ.',
            'final': '{b} ಅವರೇ, ಇದು {amt} ಪಾವತಿಯ ಕೊನೆಯ ರಿಮೈಂಡರ್. ದಯವಿಟ್ಟು ಇಂದೇ ಪಾವತಿಸಿ ಅಥವಾ ಯಾವಾಗ ಪಾವತಿಸಬಹುದು ಎಂದು ತಿಳಿಸಿ.'},
    },
}

# what each yes/no button says (the button itself sends yes/no, these are for typing and for the chips)
YESNO = {'te': ('అవును', 'కాదు'), 'ta': ('ஆம்', 'இல்லை'), 'kn': ('ಹೌದು', 'ಇಲ್ಲ')}

_PROMPTS = {
    'te': dict(
        greet='నమస్తే. కొత్త బకాయి జోడించాలా, లేక మీ బకాయిలు చూడాలా?', addHelp='చెప్పండి: ఎవరిది, ఎంత, ఎప్పటికి?',
        hintAdd='ఉదాహరణ: “రమేష్ ట్రేడర్స్ 40000 ఇవ్వాలి, బట్టలకు, డిసెంబర్ 20 న ఇస్తామన్నారు.”', hintAmount='ఉదాహరణ: 40000 లేదా నలభై వేలు',
        hintBuyer='ఉదాహరణ: రమేష్ ట్రేడర్స్', hintReason='ఉదాహరణ: బట్టలు, ప్యాకేజింగ్, విడిభాగాలు', hintDate='ఉదాహరణ: డిసెంబర్ 20, శుక్రవారం, రేపు, 7 రోజుల్లో',
        helpAmount='మొత్తం అర్థం కాలేదు. ఇలా చెప్పండి: నలభై వేలు.', helpDate='తేదీ అర్థం కాలేదు. ఇలా చెప్పండి: డిసెంబర్ 20, శుక్రవారం, లేదా 7 రోజుల్లో.',
        helpReason='దేనికో అర్థం కాలేదు. ఇలా చెప్పండి: బట్టలు.', giveup='సరే. మైక్ నొక్కి మాట్లాడండి, ఇక్కడినుంచే కొనసాగిస్తాను.',
        again='సరే, మొత్తం మళ్లీ చెప్పండి.', nudge='చెప్పండి, వింటున్నాను.', unclear='స్పష్టంగా వినపడలేదు, మళ్లీ చెప్పండి.', quiet='ఏమీ వినపడలేదు. మైక్ మళ్లీ నొక్కండి.',
        askAmount='ఎంత బకాయి ఉంది?', askBuyer='ఎవరు ఇవ్వాలి?', askReason='ఇది దేనికి?', askDate='ఎప్పటికి ఇస్తామన్నారు?', askDateAmb='ఈ రోజా, లేక వచ్చే వారమా?',
        saved='సేవ్ అయింది.', askRem='రిమైండర్ పంపమంటారా?', askTone='ఏ టోన్? జెంటిల్, ఫర్మ్ లేదా ఫైనల్?', askSend='ఇలా పంపనా?', sent='పంపాను.',
        reply='సోమవారం చెల్లిస్తాను.', ack='{b} {d} అన్నారు. ఆ రోజు సాయంత్రం మీకు గుర్తు చేస్తాను.', confirm='{line}. సేవ్ చేయనా?'),
    'ta': dict(
        greet='வணக்கம். புதிய நிலுவையைச் சேர்க்கவா, அல்லது உங்கள் நிலுவைகளைப் பார்க்கவா?', addHelp='சொல்லுங்கள்: யாரிடமிருந்து, எவ்வளவு, எப்போது வரை?',
        hintAdd='எடுத்துக்காட்டு: “ரமேஷ் டிரேடர்ஸ் 40000 தர வேண்டும், துணிக்காக, டிசம்பர் 20 அன்று தருவதாகச் சொன்னார்.”', hintAmount='எடுத்துக்காட்டு: 40000 அல்லது நாற்பதாயிரம்',
        hintBuyer='எடுத்துக்காட்டு: ரமேஷ் டிரேடர்ஸ்', hintReason='எடுத்துக்காட்டு: துணி, பேக்கேஜிங், பாகங்கள்', hintDate='எடுத்துக்காட்டு: டிசம்பர் 20, வெள்ளிக்கிழமை, நாளை, 7 நாட்களில்',
        helpAmount='தொகை புரியவில்லை. இப்படிச் சொல்லுங்கள்: நாற்பதாயிரம்.', helpDate='தேதி புரியவில்லை. இப்படிச் சொல்லுங்கள்: டிசம்பர் 20, வெள்ளிக்கிழமை, அல்லது 7 நாட்களில்.',
        helpReason='எதற்கு என்று புரியவில்லை. இப்படிச் சொல்லுங்கள்: துணி.', giveup='சரி. மைக்கை அழுத்திப் பேசுங்கள், இங்கிருந்தே தொடர்கிறேன்.',
        again='சரி, முழுவதையும் மீண்டும் சொல்லுங்கள்.', nudge='சொல்லுங்கள், கேட்டுக்கொண்டிருக்கிறேன்.', unclear='தெளிவாகக் கேட்கவில்லை, மீண்டும் சொல்லுங்கள்.', quiet='எதுவும் கேட்கவில்லை. மைக்கை மீண்டும் அழுத்துங்கள்.',
        askAmount='எவ்வளவு நிலுவை உள்ளது?', askBuyer='யார் தர வேண்டும்?', askReason='இது எதற்காக?', askDate='எப்போது வரை தருவதாகச் சொன்னார்கள்?', askDateAmb='இன்றா, அடுத்த வாரமா?',
        saved='சேமிக்கப்பட்டது.', askRem='நினைவூட்டல் அனுப்பவா?', askTone='எந்த தொனி? ஜென்டில், ஃபர்ம் அல்லது ஃபைனல்?', askSend='இப்படி அனுப்பவா?', sent='அனுப்பிவிட்டேன்.',
        reply='திங்கட்கிழமை செலுத்துகிறேன்.', ack='{b} {d} என்று சொன்னார். அன்று மாலை உங்களுக்கு நினைவூட்டுகிறேன்.', confirm='{line}. சேமிக்கவா?'),
    'kn': dict(
        greet='ನಮಸ್ಕಾರ. ಹೊಸ ಬಾಕಿ ಸೇರಿಸಬೇಕೇ, ಅಥವಾ ನಿಮ್ಮ ಬಾಕಿಗಳನ್ನು ನೋಡಬೇಕೇ?', addHelp='ಹೇಳಿ: ಯಾರದು, ಎಷ್ಟು, ಯಾವಾಗ ಒಳಗೆ?',
        hintAdd='ಉದಾಹರಣೆ: “ರಮೇಶ್ ಟ್ರೇಡರ್ಸ್ 40000 ಕೊಡಬೇಕು, ಬಟ್ಟೆಗೆ, ಡಿಸೆಂಬರ್ 20 ರಂದು ಕೊಡುತ್ತೇನೆ ಎಂದರು.”', hintAmount='ಉದಾಹರಣೆ: 40000 ಅಥವಾ ನಲವತ್ತು ಸಾವಿರ',
        hintBuyer='ಉದಾಹರಣೆ: ರಮೇಶ್ ಟ್ರೇಡರ್ಸ್', hintReason='ಉದಾಹರಣೆ: ಬಟ್ಟೆ, ಪ್ಯಾಕೇಜಿಂಗ್, ಬಿಡಿಭಾಗಗಳು', hintDate='ಉದಾಹರಣೆ: ಡಿಸೆಂಬರ್ 20, ಶುಕ್ರವಾರ, ನಾಳೆ, 7 ದಿನಗಳಲ್ಲಿ',
        helpAmount='ಮೊತ್ತ ಅರ್ಥವಾಗಲಿಲ್ಲ. ಹೀಗೆ ಹೇಳಿ: ನಲವತ್ತು ಸಾವಿರ.', helpDate='ದಿನಾಂಕ ಅರ್ಥವಾಗಲಿಲ್ಲ. ಹೀಗೆ ಹೇಳಿ: ಡಿಸೆಂಬರ್ 20, ಶುಕ್ರವಾರ, ಅಥವಾ 7 ದಿನಗಳಲ್ಲಿ.',
        helpReason='ಯಾವುದಕ್ಕೆ ಎಂದು ಅರ್ಥವಾಗಲಿಲ್ಲ. ಹೀಗೆ ಹೇಳಿ: ಬಟ್ಟೆ.', giveup='ಸರಿ. ಮೈಕ್ ಒತ್ತಿ ಮಾತನಾಡಿ, ಇಲ್ಲಿಂದಲೇ ಮುಂದುವರಿಸುತ್ತೇನೆ.',
        again='ಸರಿ, ಎಲ್ಲವನ್ನೂ ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ.', nudge='ಹೇಳಿ, ಕೇಳುತ್ತಿದ್ದೇನೆ.', unclear='ಸ್ಪಷ್ಟವಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ, ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ.', quiet='ಏನೂ ಕೇಳಿಸಲಿಲ್ಲ. ಮೈಕ್ ಮತ್ತೆ ಒತ್ತಿ.',
        askAmount='ಎಷ್ಟು ಬಾಕಿ ಇದೆ?', askBuyer='ಯಾರು ಕೊಡಬೇಕು?', askReason='ಇದು ಯಾವುದಕ್ಕೆ?', askDate='ಯಾವಾಗ ಒಳಗೆ ಕೊಡುತ್ತೇನೆ ಎಂದರು?', askDateAmb='ಇಂದೇ, ಅಥವಾ ಮುಂದಿನ ವಾರವೇ?',
        saved='ಉಳಿಸಲಾಗಿದೆ.', askRem='ರಿಮೈಂಡರ್ ಕಳುಹಿಸಲೇ?', askTone='ಯಾವ ಟೋನ್? ಜೆಂಟಲ್, ಫರ್ಮ್ ಅಥವಾ ಫೈನಲ್?', askSend='ಹೀಗೆ ಕಳುಹಿಸಲೇ?', sent='ಕಳುಹಿಸಿದ್ದೇನೆ.',
        reply='ಸೋಮವಾರ ಕೊಡುತ್ತೇನೆ.', ack='{b} {d} ಎಂದರು. ಆ ದಿನ ಸಂಜೆ ನಿಮಗೆ ನೆನಪಿಸುತ್ತೇನೆ.', confirm='{line}. ಉಳಿಸಲೇ?'),
}


def build_S(inr, fmt_date):
    """The same dictionary shape as app.S['hi'] / S['en'], for te / ta / kn."""
    out = {}
    for l in SOUTH:
        p, t = dict(_PROMPTS[l]), T[l]
        ack_t, conf_t = p.pop('ack'), p.pop('confirm')
        yes, no = YESNO[l]

        def ack(b, d, _t=ack_t):
            return _t.format(b=b, d=d)

        def confirm(d, lang, _t=conf_t, _l=l):
            line = f"{d['buyer']}, {inr(d['amount'])} {T[_l]['rupees']}, {(d['reason'] + ', ') if d['reason'] else ''}{fmt_date(d['date'], lang)}"
            return _t.format(line=line)

        out[l] = {'yes': yes, 'no': no, **p, 'replyEn': 'I will pay on Monday.', 'ack': ack, 'confirm': confirm}
    return out


def reminder(lang, tone, amt, when, buyer):
    return T[lang]['remind'][tone].format(b=buyer, amt=amt, when=when)


def due_line(lang, x, late, inr, date_str):
    t = T[lang]
    return f"{x['buyer']}, {inr(x['amount'])} {t['rupees']}, {(x['reason'] + ', ') if x.get('reason') else ''}{t['overdue'] if late else ''}{date_str}."


def summary_lines(lang, n, total_str):
    return T[lang]['summary'].format(n=n, total=total_str)


def suggest_line(lang, buyer, amount_str, days, tone):
    t = T[lang]
    return t['suggest'].format(b=buyer, amount=amount_str, days=days, tone=t['tone'][tone])


def chips(lang, top):
    t = T[lang]
    out = [t['show_all']]
    if top:
        out.append(t['show_one'].format(b=top))
    return out + [t['remind_first'], t['add_new']]


def date_chips(lang):
    t = T[lang]
    return [t['tomorrow'], t['in7'], t['next_mon'], t['eom']]


# ---- button / chip text -> the English command the parser understands ----
_EN = {'show_all': 'Show all dues', 'remind_first': 'Who should I remind first?', 'add_new': 'Add a new due', 'start_over': 'Start over',
       'tomorrow': 'Tomorrow', 'in7': 'In 7 days', 'next_mon': 'Next Monday', 'eom': 'End of month'}
CANON = {}
for _l in SOUTH:
    for _k, _v in _EN.items():
        CANON[(_l, T[_l][_k])] = _v
    CANON[(_l, YESNO[_l][0])] = 'yes'
    CANON[(_l, YESNO[_l][1])] = 'no'
_SHOW_ONE = {l: re.compile('^' + re.escape(T[l]['show_one']).replace(re.escape('{b}'), '(.+)') + '$') for l in SOUTH}


def canonical(lang, text):
    """'రేపు' -> 'Tomorrow', 'ಹೌದು' -> 'yes', '<name> ను చూపించు' -> 'Show <name>'. Anything else comes back unchanged."""
    if lang not in SOUTH or not text:
        return text
    s = text.strip()
    hit = CANON.get((lang, s))
    if hit:
        return hit
    m = _SHOW_ONE[lang].match(s)
    return f'Show {m.group(1)}' if m else text


INDIC = re.compile('[\u0C00-\u0C7F\u0B80-\u0BFF\u0C80-\u0CFF\u0900-\u097F]')


def has_native_script(text):
    return bool(INDIC.search(text or ''))

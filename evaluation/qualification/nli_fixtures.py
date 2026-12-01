"""Public matched-literal notes for a local NLI role and attribution experiment."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Family:
    domain: str
    language: str
    task: str
    field: str
    literal: str
    value: str | int
    clause: str
    hypothesis: str
    context: str = ""
    slot: str = "NUMBER"


FAMILIES = (
    Family("banking", "en", "payment-summary", "proposed_payment", "7825", 7825,
           "Under the application now on file, the first loan debit and each monthly debit thereafter will be INR 7825.",
           "The applicant currently proposes to repay INR 7825 each month on the new loan."),
    Family("banking", "hi", "payment-summary", "proposed_payment", "7940", 7940,
           "इस बार की ऋण अर्जी में हर महीने नई कटौती के लिए 7940 रुपये दर्ज कर दिए हैं।",
           "इस ऋण अर्जी में हर महीने 7940 रुपये देने का प्रस्ताव है।"),
    Family("banking", "mixed", "payment-summary", "proposed_payment", "8060", 8060,
           "वर्तमान application में जो debit हर माह लगना है, उसके लिए INR 8060 लिखा गया है।",
           "नई loan application के लिए proposed monthly payment INR 8060 है।"),
    Family("banking", "en", "affordability", "monthly_income", "68110", 68110,
           "After deductions, INR 68110 hits the applicant's payroll account in an ordinary month.",
           "The applicant currently takes home INR 68110 per month.",
           "Existing monthly payments: INR 3250. Proposed payment: INR 7250."),
    Family("banking", "hi", "affordability", "monthly_income", "69320", 69320,
           "सामान्य माह में कटौतियों के बाद खाते में 69320 रुपये वेतन आते हैं।",
           "खाताधारक को वर्तमान में मासिक शुद्ध आय 69320 रुपये मिलती है।",
           "मौजूदा मासिक किस्त 3250 रुपये है। प्रस्तावित मासिक किस्त 7250 रुपये है।"),
    Family("banking", "mixed", "affordability", "monthly_income", "71460", 71460,
           "Her salary credit अब हर महीने after deductions INR 71460 आता है।",
           "Applicant का मौजूदा net monthly income INR 71460 है।",
           "Existing monthly payments: INR 3250. Proposed payment: INR 7250."),
    Family("legal", "en", "filing-status", "filing_date", "2026-07-16", "2026-07-16",
           "The current petition entered the registry's completed intake ledger on 2026-07-16.",
           "This petition was filed on 2026-07-16.", slot="DATE"),
    Family("legal", "hi", "filing-status", "filing_date", "2026-07-18", "2026-07-18",
           "रजिस्ट्री ने इसी वाद की याचिका 2026-07-18 को स्वीकार करके अपने दफ्तर के रजिस्टर में चढ़ाई।",
           "इस मामले की याचिका 2026-07-18 को दायर की गई थी।", slot="DATE"),
    Family("legal", "mixed", "filing-status", "filing_date", "2026-07-21", "2026-07-21",
           "इस proceeding की petition को registry clerk ने 2026-07-21 को duly received करके docket पर चढ़ाया।",
           "इस case की filing date 2026-07-21 है।", slot="DATE"),
    Family("legal", "en", "deadline", "deadline_date", "2026-08-09", "2026-08-09",
           "For this case the active order gives the respondent through 2026-08-09 to deliver the reply.",
           "The operative deadline for the respondent's reply in this case is 2026-08-09.",
           "Filing date: 2026-07-25.", "DATE"),
    Family("legal", "hi", "deadline", "deadline_date", "2026-08-12", "2026-08-12",
           "लागू आदेश में पक्ष को इस मामले का जवाब 2026-08-12 तक पहुंचाने की मोहलत दी गई है।",
           "इस मामले में जवाब देने की लागू अंतिम तिथि 2026-08-12 है।",
           "दाखिले की तारीख 2026-07-25 है।", "DATE"),
    Family("legal", "mixed", "deadline", "deadline_date", "2026-08-14", "2026-08-14",
           "अभी लागू order के मुताबिक इस petition का reply 2026-08-14 के अंत तक registry में पहुंचना चाहिए।",
           "इस मामले की operative reply deadline 2026-08-14 है।",
           "Filing date: 2026-07-25.", "DATE"),
    Family("personal", "en", "reminder", "start_time", "09:10", "09:10",
           "The appointment on the accepted booking will get under way at 09:10.",
           "The confirmed appointment starts at 09:10.", "Appointment date: 2026-07-19.", "TIME"),
    Family("personal", "hi", "reminder", "start_time", "10:25", "10:25",
           "इस मुलाकात की पक्की पर्ची के अनुसार अंदर बुलाकर बैठक 10:25 बजे शुरू करेंगे।",
           "पक्की मुलाकात 10:25 बजे शुरू होगी।", "मुलाकात की तारीख 2026-07-19 है।", "TIME"),
    Family("personal", "mixed", "reminder", "start_time", "11:40", "11:40",
           "Booking final है और तय visit 11:40 पर check-in पूरा होते ही शुरू होगी।",
           "Confirmed मुलाकात का starting time 11:40 है।", "Appointment date: 2026-07-19.", "TIME"),
    Family("personal", "en", "schedule", "duration_minutes", "35", 35,
           "The confirmed consultation takes up a 35 minute block on the agenda.",
           "The booked appointment is scheduled for 35 minutes.", "Appointment date: 2026-07-19. Start time: 13:20."),
    Family("personal", "hi", "schedule", "duration_minutes", "45", 45,
           "इस तय मुलाकात के लिए कैलेंडर में 45 मिनट खाली रखे गए हैं।",
           "इस पक्की मुलाकात की अवधि 45 मिनट है।", "मुलाकात की तारीख 2026-07-19 है। आरंभ समय: 13:20।"),
    Family("personal", "mixed", "schedule", "duration_minutes", "50", 50,
           "इस confirmed visit के लिए calendar पर पूरा 50 मिनट का block रखा है।",
           "Confirmed appointment की duration 50 minutes है।", "Appointment date: 2026-07-19. Start time: 13:20."),
)


CUES = {
    "en": {
        "affirmed": "{}",
        "negated": "The recorder expressly denies the following claim as false: {}",
        "historical": "A superseded entry, archived for reference, once stated: {} The old entry has no current effect.",
        "copied": "A template copied in from another file reads: “{}” It concerns another person or matter.",
        "hypothetical": "The following is only a potential future scenario, pending a decision: {} Nothing has been adopted.",
        "private": "Unrelated private diary entry about a third party: {} This is separate from the operative record.",
    },
    "hi": {
        "affirmed": "{}",
        "negated": "अधिकारी ने निम्नलिखित दावे को गलत बताया और साफ तौर पर खारिज कर दिया: {}",
        "historical": "अभिलेख में पिछली बार ऐसा लिखा था: {} वह पुरानी प्रविष्टि अब लागू नहीं है।",
        "copied": "किसी दूसरे मामले की मिसाल से उतारा हुआ अंश: “{}” इस मामले पर वह लागू नहीं है।",
        "hypothetical": "यदि प्रस्ताव कभी मंजूर हो तो ऐसी स्थिति हो सकती है: {} अभी मंजूरी नहीं दी गई।",
        "private": "व्यक्तिगत डायरी में किसी और के बारे में दर्ज टिप्पणी: {} इससे इस अभिलेख का संबंध नहीं है।",
    },
    "mixed": {
        "affirmed": "{}",
        "negated": "File officer ने इस statement को गलत बताकर reject किया: {}",
        "historical": "Old archival version में note था: {} वह entry अब लागू नहीं होती।",
        "copied": "दूसरे client का copied template example है: “{}” Current record में यह assertion नहीं है।",
        "hypothetical": "यह सिर्फ scenario planning है, approval मिलने पर ऐसा हो सकता है: {} अभी कुछ तय नहीं हुआ।",
        "private": "Unrelated private diary में third party की टिप्पणी: {} इस operative record से असंबद्ध है।",
    },
}

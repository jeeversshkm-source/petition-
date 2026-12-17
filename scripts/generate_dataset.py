"""Seeded synthetic dataset generator for HackNorth 1.3 (Petition Triage Engine).

Generates 240 zero-PII citizen grievance petitions across 8 departments in
English (primary), Tamil, Hindi, and Telugu with urgency labels and
intentional paraphrase/cross-lingual duplicate pairs.
"""

import csv
import json
from pathlib import Path
import random

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

DEPARTMENTS = [
    {
        "category": "State Government",
        "scheme_name": "Naan Mudhalvan",
        "sub_department": "Higher Education & Skill Development Cell",
        "en_templates": [
            (
                "CRITICAL",
                "Respected Sir, I am {citizen} from {district}, studying at {inst}. My Naan Mudhalvan skill certification and support have been pending for {months} months, and final campus placements begin next week. Please resolve this urgently.",
            ),
            (
                "HIGH",
                "To the Nodal Officer, I am {citizen} residing in {district}. My Naan Mudhalvan higher education stipend under {inst} has not been credited for {months} months.",
            ),
            (
                "MEDIUM",
                "Hello Sir, I am {citizen} from {district}. Kindly update the portal verification status for my Naan Mudhalvan course registration at {inst}.",
            ),
        ],
        "ta_templates": [
            (
                "CRITICAL",
                "அனுப்புநர்: {citizen}, {inst}, {district}. நான் முதல்வன் திறன் பயிற்சி சான்றிதழ் {months} மாதங்களாக நிலுவையில் உள்ளது. அடுத்த வாரம் வளாகத் தேர்வு தொடங்க உள்ளதால் உடனடியாக நடவடிக்கை எடுக்கக் கோருகிறேன்.",
                "From: {citizen}, {inst}, {district}. My Naan Mudhalvan skill training certificate has been pending for {months} months. Campus placements start next week, so I request immediate action.",
            ),
            (
                "HIGH",
                "மதிப்பிற்குரிய ஐயா, {district} மாவட்டத்தைச் சேர்ந்த {citizen} எழுதுவது. {inst} வழியாக விண்ணப்பித்த நான் முதல்வன் உதவித்தொகை {months} மாதங்களாக வரவில்லை.",
                "Respected Sir, written by {citizen} from {district}. My Naan Mudhalvan stipend applied through {inst} has not arrived for {months} months.",
            ),
        ],
    },
    {
        "category": "State Government",
        "scheme_name": "Pudhumai Penn",
        "sub_department": "Social Welfare & Higher Education Desk",
        "en_templates": [
            (
                "CRITICAL",
                "Respected Madam, I am {citizen} at {inst}, {district}. My Pudhumai Penn monthly stipend has been stopped for {months} months and I face college fee blockage before exams next week.",
            ),
            (
                "HIGH",
                "Sir, I am {citizen} from {district} studying in {inst}. My Pudhumai Penn bank verification is pending for {months} months. Please release the pending scholarship.",
            ),
            (
                "LOW",
                "Respected Officer, I am {citizen} from {district}. Could you clarify the renewal document checklist for Pudhumai Penn at {inst}?",
            ),
        ],
        "ta_templates": [
            (
                "HIGH",
                "அனுப்புநர்: {citizen}, {inst}, {district}. புதுமைப் பெண் திட்ட மாதாந்திர உதவித்தொகை {months} மாதங்களாக வங்கி கணக்கில் வரவில்லை. தயவுசெய்து சரிபார்க்கவும்.",
                "From: {citizen}, {inst}, {district}. Pudhumai Penn monthly stipend has not been credited to my bank account for {months} months. Please verify.",
            ),
        ],
    },
    {
        "category": "Central Government",
        "scheme_name": "PM-KISAN",
        "sub_department": "Agriculture & Farmers Welfare Desk",
        "en_templates": [
            (
                "HIGH",
                "Respected Sir, I am {citizen}, a farmer from {district}. My PM-KISAN Samman Nidhi installment is blocked for {months} months due to Aadhaar e-KYC mismatch ahead of sowing.",
            ),
            (
                "MEDIUM",
                "To the Agriculture Officer, I am {citizen} in {district}. Requesting correction of my bank IFSC details on the PM-KISAN portal.",
            ),
            (
                "LOW",
                "Sir, I am {citizen} from {district}. Please inform me of the next installment status inquiry steps for PM-KISAN.",
            ),
        ],
        "hi_templates": [
            (
                "HIGH",
                "सेवा में, मैं {citizen}, {district} से हूँ। मेरी पीएम-किसान सम्मान निधि की किस्त पिछले {months} महीनों से बैंक केवाईसी त्रुटि के कारण रुकी हुई है। बुवाई का समय नजदीक है।",
                "To Sir, I am {citizen} from {district}. My PM-KISAN Samman Nidhi installment has been blocked for {months} months due to a bank KYC error ahead of sowing.",
            ),
            (
                "MEDIUM",
                "महोदय, मैं {citizen} ({district}) पीएम-किसान पोर्टल पर भूमि रिकॉर्ड सत्यापन के लिए निवेदन कर रहा हूँ।",
                "Sir, I am {citizen} ({district}) requesting land record verification on the PM-KISAN portal.",
            ),
        ],
    },
    {
        "category": "General",
        "scheme_name": "Unknown",
        "sub_department": "Municipal Water & Public Health Desk",
        "en_templates": [
            (
                "CRITICAL",
                "Urgent! I am {citizen} from {district}. A broken drinking water pipeline is leaking sewage water in our ward, causing fever and illness among children.",
            ),
            (
                "HIGH",
                "Respected Commissioner, I am {citizen} from {district}. Drinking water supply has been disrupted in our street for {months} weeks. Please restore water lines.",
            ),
            (
                "MEDIUM",
                "Sir, I am {citizen} in {district}. Requesting regular desilting of the roadside stormwater drain before monsoon.",
            ),
        ],
        "te_templates": [
            (
                "CRITICAL",
                "అయ్యా, నేను {district} నుండి {citizen} మాట్లాడుతున్నాను. మా వార్డులో తాగునీటి పైప్‌లైన్ పగిలిపోయి మురుగునీరు కలుస్తోంది. పిల్లలకు జ్వరాలు వస్తున్నాయి. వెంటనే చర్య తీసుకోండి.",
                "Sir, I am {citizen} from {district}. In our ward, the drinking water pipeline broke and sewage is mixing in, causing fever among children. Please take immediate action.",
            ),
            (
                "HIGH",
                "గౌరవనీయులైన అధికారి గారికి, {district} నుండి {citizen}. మా కాలనీలో తాగునీటి సరఫరా {months} వారాలుగా నిలిచిపోయింది.",
                "To the respected officer, {citizen} from {district}. Drinking water supply in our colony has stopped for {months} weeks.",
            ),
        ],
    },
    {
        "category": "Central Government",
        "scheme_name": "Ayushman Bharat (PM-JAY)",
        "sub_department": "Public Health & Insurance Cell",
        "en_templates": [
            (
                "CRITICAL",
                "Emergency request from {citizen} in {district}. My relative is admitted for urgent hospital surgery, and the Ayushman Bharat PM-JAY cashless authorization is stuck.",
            ),
            (
                "HIGH",
                "Respected Sir, I am {citizen} from {district}. My PM-JAY Golden Card family member update has been pending for {months} months.",
            ),
            (
                "LOW",
                "Sir, I am {citizen} from {district}. Kindly provide a list of empanelled hospitals under Ayushman Bharat in our block.",
            ),
        ],
        "hi_templates": [
            (
                "CRITICAL",
                "आपातकालीन निवेदन: मैं {citizen}, {district} से। अस्पताल में तत्काल ऑपरेशन के लिए आयुष्मान भारत कार्ड की कैशलेस स्वीकृति अटकी हुई है। कृपया तुरंत मदद करें।",
                "Emergency request: I am {citizen} from {district}. Cashless approval on the Ayushman Bharat card for urgent hospital surgery is stuck. Please help immediately.",
            ),
        ],
    },
    {
        "category": "Central Government",
        "scheme_name": "PM Awas Yojana (PMAY)",
        "sub_department": "Rural & Urban Housing Cell",
        "en_templates": [
            (
                "HIGH",
                "Respected Officer, I am {citizen} from {district}. My second PMAY housing subsidy installment has been pending for {months} months after roof geo-tagging.",
            ),
            (
                "MEDIUM",
                "Sir, I am {citizen} residing in {district}. Requesting field inspection scheduling for my PMAY-G house completion.",
            ),
            (
                "LOW",
                "Hello, I am {citizen} from {district}. Please clarify eligibility inquiry for PMAY urban interest subsidy.",
            ),
        ],
    },
    {
        "category": "Central Government",
        "scheme_name": "MGNREGA",
        "sub_department": "Rural Development & Panchayat Raj Desk",
        "en_templates": [
            (
                "HIGH",
                "To the Block Development Officer, I am {citizen} from {district}. Our MGNREGA 100-day work wages have been delayed for {months} months causing severe financial hardship.",
            ),
            (
                "MEDIUM",
                "Sir, I am {citizen} from {district}. Requesting addition of family member to my MGNREGA job card.",
            ),
        ],
        "te_templates": [
            (
                "HIGH",
                "అయ్యా, {district} నుండి {citizen}. మా ఉపాధి హామీ MGNREGA కూలి డబ్బులు {months} నెలలుగా రాలేదు. దయచేసి వెంటనే విడుదల చేయండి.",
                "Sir, {citizen} from {district}. Our MGNREGA employment guarantee wages have not arrived for {months} months. Please release them soon.",
            ),
        ],
    },
    {
        "category": "General",
        "scheme_name": "Unknown",
        "sub_department": "Revenue & Land Records Desk",
        "en_templates": [
            (
                "MEDIUM",
                "Respected Tahsildar, I am {citizen} from {district}. My online patta name transfer application has been awaiting survey verification for {months} months.",
            ),
            (
                "LOW",
                "Sir, I am {citizen} from {district}. Submitting an RTI information inquiry regarding land survey map boundaries.",
            ),
        ],
        "ta_templates": [
            (
                "MEDIUM",
                "மதிப்பிற்குரிய வட்டாட்சியர் அவர்களுக்கு, {district} {citizen}. எனது நிலப் பட்டா பெயர் மாற்ற மனு {months} மாதங்களாக நிலுவையில் உள்ளது.",
                "To the Respected Tahsildar, {citizen} from {district}. My land patta name transfer petition has been pending for {months} months.",
            ),
        ],
    },
]

SYNTHETIC_DISTRICTS = [
    "Tiruvallur District",
    "Salem District",
    "Madurai District",
    "Coimbatore District",
    "Varanasi District",
    "Lucknow District",
    "Krishna District",
    "Guntur District",
]

SYNTHETIC_INSTITUTIONS = [
    "Government Engineering College",
    "District Polytechnic Institute",
    "Government Arts & Science College",
    "State Women's Degree College",
]

PARAPHRASE_PREFIXES = [
    "Follow-up reminder: ",
    "Second submission regarding earlier complaint: ",
    "Urgent re-submission — ",
]


def generate_dataset(seed: int = 42, target_count: int = 240) -> list[dict]:
    rng = random.Random(seed)
    records: list[dict] = []

    def next_citizen(idx: int) -> str:
        return f"Citizen-{idx:03d}"

    idx = 1
    # 1. Generate 180 primary English-first + multilingual petitions across 8 departments
    while len(records) < target_count - 60:
        dept = DEPARTMENTS[(idx - 1) % len(DEPARTMENTS)]
        district = rng.choice(SYNTHETIC_DISTRICTS)
        inst = rng.choice(SYNTHETIC_INSTITUTIONS)
        months = rng.randint(2, 6)
        citizen = next_citizen(idx)

        roll = rng.random()
        if roll < 0.60 or not any(k in dept for k in ("ta_templates", "hi_templates", "te_templates")):
            lang = "English"
            prio, tmpl = rng.choice(dept["en_templates"])
            text = tmpl.format(citizen=citizen, district=district, inst=inst, months=months)
            en_text = text
        else:
            avail = [
                (lg, key)
                for lg, key in [("Tamil", "ta_templates"), ("Hindi", "hi_templates"), ("Telugu", "te_templates")]
                if key in dept
            ]
            lang, key = rng.choice(avail)
            prio, tmpl, en_tmpl = rng.choice(dept[key])
            text = tmpl.format(citizen=citizen, district=district, inst=inst, months=months)
            en_text = en_tmpl.format(citizen=citizen, district=district, inst=inst, months=months)

        records.append(
            {
                "id": f"SYN-{idx:04d}",
                "language": lang,
                "category": dept["category"],
                "scheme_name": dept["scheme_name"],
                "department": dept["sub_department"],
                "urgency_label": prio,
                "citizen_alias": citizen,
                "district": district,
                "is_duplicate_pair": False,
                "duplicate_group_id": None,
                "text": text,
                "english_transcript": en_text,
            }
        )
        idx += 1

    # 2. Generate 30 intentional duplicate/paraphrase pairs (60 records)
    for pair_num in range(1, 31):
        dept = DEPARTMENTS[(pair_num - 1) % len(DEPARTMENTS)]
        district = rng.choice(SYNTHETIC_DISTRICTS)
        inst = rng.choice(SYNTHETIC_INSTITUTIONS)
        months = rng.randint(2, 5)
        citizen = f"DupCitizen-{pair_num:03d}"
        group_id = f"DUP-GRP-{pair_num:03d}"

        prio, tmpl = dept["en_templates"][0]
        base_text = tmpl.format(citizen=citizen, district=district, inst=inst, months=months)

        records.append(
            {
                "id": f"SYN-{idx:04d}",
                "language": "English",
                "category": dept["category"],
                "scheme_name": dept["scheme_name"],
                "department": dept["sub_department"],
                "urgency_label": prio,
                "citizen_alias": citizen,
                "district": district,
                "is_duplicate_pair": True,
                "duplicate_group_id": group_id,
                "text": base_text,
                "english_transcript": base_text,
            }
        )
        idx += 1

        # Second record in pair: either paraphrased English or cross-lingual regional duplicate
        cross_langs = [
            (lg, key)
            for lg, key in [("Tamil", "ta_templates"), ("Hindi", "hi_templates"), ("Telugu", "te_templates")]
            if key in dept
        ]
        if cross_langs and pair_num % 2 == 0:
            lang2, key2 = rng.choice(cross_langs)
            prio2, tmpl2, en_tmpl2 = dept[key2][0]
            dup_text = tmpl2.format(citizen=citizen, district=district, inst=inst, months=months)
            dup_en = en_tmpl2.format(citizen=citizen, district=district, inst=inst, months=months)
        else:
            lang2 = "English"
            prio2 = prio
            prefix = rng.choice(PARAPHRASE_PREFIXES)
            dup_text = prefix + base_text.replace("Respected Sir, ", "").replace("Urgent! ", "")
            dup_en = dup_text

        records.append(
            {
                "id": f"SYN-{idx:04d}",
                "language": lang2,
                "category": dept["category"],
                "scheme_name": dept["scheme_name"],
                "department": dept["sub_department"],
                "urgency_label": prio2,
                "citizen_alias": citizen,
                "district": district,
                "is_duplicate_pair": True,
                "duplicate_group_id": group_id,
                "text": dup_text,
                "english_transcript": dup_en,
            }
        )
        idx += 1

    return records


def save_dataset(records: list[dict]) -> tuple[Path, Path]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    json_path = DATA_DIR / "synthetic_petitions.json"
    csv_path = DATA_DIR / "synthetic_petitions.csv"

    json_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")

    fieldnames = list(records[0].keys())
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)

    return json_path, csv_path


if __name__ == "__main__":
    data = generate_dataset(seed=42, target_count=240)
    jp, cp = save_dataset(data)
    depts = {r["department"] for r in data}
    dups = sum(1 for r in data if r["is_duplicate_pair"])
    print(f"Generated {len(data)} synthetic petitions across {len(depts)} departments ({dups} duplicate-paired records).")
    print(f"Saved JSON: {jp}")
    print(f"Saved CSV : {cp}")

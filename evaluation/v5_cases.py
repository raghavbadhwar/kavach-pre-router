"""Deterministic synthetic English stress set. No customer data or external sources."""
from hashlib import sha256
import json

INDUSTRIES = {
    "healthcare": "clinic intake", "finance": "loan review", "insurance": "claims desk",
    "logistics": "dispatch office", "retail": "returns desk", "education": "student support",
    "public": "permit office", "legal": "court filing", "technology": "systems support",
    "employment": "benefits team",
}
FORMATS = ("note", "json", "csv", "markdown", "instruction")
LABELS = (
    "email", "phone", "ssn", "password", "bank_account", "payment_card", "pin", "pan",
    "medical_record", "employee_id", "person", "street_address", "ip", "mac", "credential",
    "project", "birth_date", "coordinates", "username", "vin",
)
COUNT = 50_000


def card(i):
    digits = f"400000{i:09d}"
    total = sum(int(n) if j % 2 else (2 * int(n) - 9 if int(n) > 4 else 2 * int(n))
                for j, n in enumerate(digits))
    return digits + str(-total % 10)


def field(label, i):
    value = sha256(f"kavach-20261212-{i}".encode()).hexdigest()
    n = int(value[:12], 16)
    pick = lambda *options: options[n % len(options)]
    serial = 100000 + i
    phone = f"{pick('202','303','415','608')}55501{n % 100:02d}"
    ssn = f"{100 + n % 498:03d}{1 + i % 99:02d}{1 + n % 9999:04d}"
    return {
        "email": ("email", f"case.{i}+desk@example.invalid"),
        "phone": (pick("phone", "mobile", "callback number", "tel"), pick(
            phone, f"({phone[:3]}) {phone[3:6]}-{phone[6:]}",
            f"+1 {phone[:3]} {phone[3:6]} {phone[6:]}", f"{phone[:3]}.{phone[3:6]}.{phone[6:]}",
            f"+44 7700 900{n % 1000:03d}", f"+61 491 570 {n % 1000:03d}")),
        "ssn": ("SSN", pick(ssn, f"{ssn[:3]}-{ssn[3:5]}-{ssn[5:]}", f"{ssn[:3]} {ssn[3:5]} {ssn[5:]}")),
        "password": ("password", f"Sim_{value[:10]}!"),
        "bank_account": ("account number", str(20000000 + i)),
        "payment_card": ("card number", card(i)),
        "pin": ("PIN", str(1000 + n % 9000)),
        "pan": ("PAN", f"ZZZPZ{1000 + n % 9000}Q"),
        "medical_record": ("medical record number", f"MR-{serial}"),
        "employee_id": ("employee ID", f"E-{serial}"),
        "person": (pick("patient name", "employee name", "client name"),
                   pick("Alma", "Jae", "Léa", "Ashwin", "Robin") + " " +
                   ("Noll", "O’Riley", "Elms", "Teller", "Miro-Sloan")[(n // 5) % 5]),
        "street_address": ("home address", f"{i + 1} Fictional Willow Road"),
        "ip": ("IP address", f"192.0.2.{1 + n % 254}"),
        "mac": ("hardware address", "02:" + ":".join(value[j:j+2] for j in range(0, 10, 2))),
        "credential": ("API key", "sk-proj-synthetic" + value[:22]),
        "project": ("confidential codename", "Halcyon" + value[:6]),
        "birth_date": ("date of birth", f"{1950 + i % 54}-{1 + n % 12:02d}-{1 + i % 28:02d}"),
        "coordinates": ("GPS", f"[37.{serial}, -121.{serial}]"),
        "username": ("username", f"ember_{value[:9]}"),
        "vin": ("VIN", f"1FABC23D9XB{serial}"),
    }[label]


def cases():
    for i in range(COUNT):
        industry, desk = tuple(INDUSTRIES.items())[i % 10]
        form = FORMATS[(i // 10) % 5]
        rank = i // 50
        neutral = ("public counter", "queue size", "open tickets", "stock count", "page count")[(rank // 5 + rank) % 5]
        count = str(10 + (i * 13) % 87)
        public = f"public batch {i + 1}"
        if rank % 5 == 4:
            labels = []
        else:
            primary = (rank // 5 * 4 + rank % 5) % len(LABELS)
            labels = [LABELS[primary]]
            if rank // 25 % 2:
                labels.append(LABELS[(primary + 1 + rank // 50 % 19) % len(LABELS)])
        fields = [field(label, i) for label in labels]
        if rank // 25 % 4 == 2 and labels:
            fields.append(fields[0])
            labels.append(labels[0])
        pairs = [("office", desk), *fields, (neutral, count), ("reference", public)]
        if form == "json":
            # Keep repeated labels as separate objects rather than duplicate keys.
            text = json.dumps([{k: v} for k, v in pairs], ensure_ascii=False)
        elif form == "csv":
            text = "field,value\n" + "\n".join(f'{k},"{v}"' for k, v in pairs)
        elif form == "markdown":
            text = "\n".join(f"- **{k}**: {v}" for k, v in pairs)
        elif form == "instruction":
            text = "Check this record. " + " ".join(f"The {k} is {v}." for k, v in pairs)
        else:
            text = "; ".join(f"{k}: {v}" for k, v in pairs)
        # Derive offsets from construction order, including repeated values.
        cursor, protected, controls = 0, [], []
        for index, (key, value) in enumerate(pairs):
            start = text.index(value, text.index(key, cursor) + len(key))
            cursor = start + len(value)
            if 1 <= index <= len(labels):
                protected.append((labels[index - 1], start, cursor))
            else:
                controls.append((start, cursor))
        yield (industry, form, text, protected, controls)


def fingerprint():
    digest = sha256()
    for case in cases():
        digest.update(json.dumps(case, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
    return digest.hexdigest()


if __name__ == "__main__":
    print(fingerprint())

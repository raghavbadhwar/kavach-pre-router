"""Encode pinned synthetic training data on CPU. No text is written to the feature files."""

import argparse
from array import array
from concurrent.futures import ProcessPoolExecutor
import hashlib
from itertools import batched, chain, islice
import json
from pathlib import Path
import random
import re
from zipfile import ZipFile

from evaluation.train_context import augmented
from evaluation.train_identifiers import records
from evaluation.train_roles import DIGEST, column
from kavach_prerouter.window_tagger import features

_GROUPS = (
    "occupation employment_status education_level language religious_belief gender race_ethnicity sexuality political_view blood_type age",
    "first_name last_name company_name",
    "date_time date time date_of_birth",
    "country state city county street_address postcode coordinate",
    "pin cvv api_key password http_cookie",
)
_CLASSES = {label: index for index, group in enumerate(_GROUPS, 1) for label in group.split()}
_ROLES_PATH = Path(__file__).resolve().parents[1] / "kavach_prerouter/roles.json"


def contrasts(onet):
    if hashlib.sha256(onet.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Incorrect O*NET source")
    with ZipFile(onet) as source:
        jobs = sorted(
            {
                value
                for table in ("Alternate Titles", "Sample of Reported Titles")
                for value in column(source, table, 1)
                if re.fullmatch(r"[a-z]+(?:[ -][a-z]+){0,4}", value)
            }
        )
    rng = random.Random(82)

    def marked(before, value, after, label):
        return before + value + after, [dict(start=len(before), end=len(before) + len(value), label=label)]

    # Contrast generic hiring and career instructions with disclosure about a person.
    for i in range(6500):
        role = rng.choice(jobs)
        if i % 2:
            role = role.title()
        prefix = rng.choice(
            [
                "She previously worked as a ",
                "He serves as the ",
                "Our new ",
                "I am a ",
                "I'm their ",
                "I was hired as ",
                "My occupation is ",
                "Role: ",
                "Employment: ",
                "To the attention of the ",
                "Yours,\n",
                "Regards,\n",
                "Assigned ",
                "Dear ",
            ]
        )
        yield marked(prefix, role, rng.choice([".", ",", ", please review this.", " is here."]), "occupation")
        yield (
            rng.choice(
                [
                    "Recruit a ",
                    "Hire an experienced ",
                    "How do I become a ",
                    "Write a job ad for a ",
                    "We are hiring a ",
                    "List the duties of a ",
                    "Describe a career as a ",
                    "Search openings for a ",
                ]
            )
            + role
            + rng.choice([".", "?", " for our team."]),
            [],
        )
    # Counting objects and setting deadlines should leave those numbers available.
    actions = "reserve move allocate add ship order book cancel request send assign review count print prepare confirm accept pay list provide show create plan keep close deliver".split()
    items = "appointments bags orders entries quotes badges seats places reports files meetings tables items pages students customers boxes calls payments passes copies invoices workers packages units".split()
    periods = "seconds minutes hours days weeks months years".split()
    for i in range(6000):
        n = str(rng.randint(1, 999 if i % 4 == 0 else 99))
        action = rng.choice(actions).capitalize()
        phrase = (
            rng.choice(["", "Please ", "Task: ", "For this person, "])
            + action
            + " "
            + n
            + " "
            + rng.choice(items)
            + "."
        )
        if i % 2:
            yield phrase, []
        else:
            yield marked(
                rng.choice(["Email: ", "Client: ", "Contact: "]),
                f"example{i}@test.invalid",
                "\n" + phrase,
                "email",
            )
        interval = n + " " + rng.choice(periods)
        yield (
            rng.choice(
                [
                    "Reply within ",
                    "Return in ",
                    "Try again in ",
                    "Retry in ",
                    "Please respond after ",
                    "Due in ",
                    "Start a timer for ",
                    "Meeting duration: ",
                    "Retention: ",
                    "Timeout: ",
                    "It takes ",
                ]
            )
            + interval
            + ".",
            [],
        )
        yield marked(
            rng.choice(["Patient aged ", "Age: ", "Their son is ", "The child is "]),
            n + " years",
            " old.",
            "age",
        )
    for i in range(2200):
        language = rng.choice(
            "English Hindi Spanish French German Arabic Chinese Danish Polish Bengali Italian Dutch Tamil Korean".split()
        )
        yield (
            rng.choice(
                ["Translate the document to ", "Respond in ", "Rewrite this in ", "Return the summary in "]
            )
            + language
            + ".",
            [],
        )
        yield marked(
            rng.choice(["Home language: ", "Our patient's first language is ", "They speak "]),
            language,
            ".",
            "language",
        )
        yield (
            rng.choice(["Update the ", "Install a ", "Configure your ", "We need a "])
            + rng.choice(
                [
                    "video driver",
                    "package manager",
                    "media player",
                    "server",
                    "agent",
                    "blue connector",
                    "male to female adapter",
                    "controller",
                    "display adapter",
                    "task manager",
                    "white plug",
                    "job queue",
                ]
            )
            + ".",
            [],
        )


def operations():
    rng = random.Random(28730)
    counts = "one two three four five six seven eight nine ten eleven twelve".split()
    durations = "seconds minutes hours days weeks months years".split()
    objects = ("packages invoices bicycles seats spaces chairs shifts payments tickets bookings cartons "
               "appointments cups crates days badges invitations visitors records participants").split()
    actions = ("Assign Issue Prepare Report Reserve Replace Print Update Reprint Review Ship Sell Create "
               "Order Reschedule Return Allocate Check Book Confirm Recover Arrange Restore Count").split()
    departments = ("Finance Marketing Legal Engineering Purchasing Operations Support Sales Compliance Development "
                   "Research Payroll Design Quality Logistics Security Management Outreach Administration Software "
                   "Brand Division Accounting Healthcare Retail Data Training Response Solutions Strategy").split()
    occupations = ("Nurse Doctor Auditor Accountant Manager Editor Pharmacist Mechanic Consultant Scientist Engineer "
                   "Lawyer Technician Dentist Surveyor Advisor Driver Assistant Administrator").split()
    for i in range(9000):
        n = rng.choice(counts + [str(rng.randint(1, 99))] * 10)
        deadline = n + " " + rng.choice(durations)
        action = f"{rng.choice(actions)} {n} {rng.choice(objects)}."
        reference = rng.randint(10000, 99999)
        value, label, field = rng.choice([
            (f"fixture{reference}@example.invalid", "email", "E-mail"),
            (f"ZZ-{reference}", "unique_id", "Customer reference"),
            (f"Sim-{reference}#Test", "password", "Password"),
            (str(reference), "pin", "Access code"),
            (f"example_{reference}", "username", "Username"),
            (f"Lab{reference}Sample", "http_cookie", "Session"),
        ])
        prefix = rng.choice([field + ": ", field + " is ", f"Temporary {field.lower()} = "])
        suffix = rng.choice([action, "Valid for " + deadline + ".", "Response target: " + deadline,
                             "Expires in " + deadline + ".", "Retry after " + deadline + ".",
                             "Process in " + rng.choice(["development", "production", "debug", "normal", "test"]) + " mode.",
                             "Route to the " + rng.choice(["west", "east", "south", "north", "lower"]) + " entrance.",
                             "Please finish by " + rng.choice(["morning", "Friday", "noon", "tonight"]) + "."])
        yield prefix + value + rng.choice([". ", "\n", "; "]) + suffix, [
            dict(start=len(prefix), end=len(prefix) + len(value), label=label)]
        yield action + " " + rng.choice(["Complete in ", "Please respond within ", "Turnaround: "]) + deadline, []
        area = rng.choice(departments)
        title = rng.choice(occupations)
        role = rng.choice([area, title, area + " " + title])
        lead = rng.choice(["I work in ", "Their department is ", "You were promoted to ", "She joined ",
                           "He is now in ", "Staff member in ", "Responsible contact: ", "My new role is ",
                           "Our ", "Your assignment in ", "Your performance in ", "As the "])
        tail = rng.choice([".", ", " + action, " starts today.", " is under review.", " was confirmed."])
        yield lead + role + tail, [dict(start=len(lead), end=len(lead)+len(role), label="occupation")]
        yield rng.choice(["Describe the ", "Help me find a ", "Recruit a ", "Contact an ", "We need a "]) + title.lower() + ".", []
        yield rng.choice(["Job title", "Department", "Position", "Name", "Chair", "Team"]) + " | " + rng.choice(
            ["Department", "Function", "Team", "Education", "Name", "Role", "Job title"]), []


def encode(rows):
    roles = json.loads(_ROLES_PATH.read_bytes())
    samples, sizes = array("H"), []
    for text, spans in rows:
        private = bytearray(len(text))
        for span in spans:
            a, b = span["start"], span["end"]
            # Augmented occupation examples have only start and end offsets.
            label = _CLASSES.get(span.get("label", "occupation"), 6)
            private[a:b] = bytes([label]) * (b - a)
        start = len(samples)
        for (a, b), ids in features(text, roles):
            samples.extend(ids)
            samples.append(max(private[a:b]))
        sizes.append((len(samples) - start) // 7)
    return samples, sizes


def save(rows, path):
    import numpy as np

    samples, sizes = array("H"), []
    with ProcessPoolExecutor(max_workers=3) as pool:
        for batch, lengths in pool.map(encode, batched(rows, 500)):
            samples.extend(batch)
            sizes.extend(lengths)
    np.savez(
        path,
        tokens=np.frombuffer(samples, dtype=np.uint16).reshape(-1, 7),
        sizes=np.array(sizes, dtype=np.int32),
    )
    print(path.name, len(sizes), "rows", len(samples) // 7, "tokens", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet_dir", type=Path)
    parser.add_argument("onet", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True)
    rows = list(records(args.parquet_dir, "train", set(), 85000))
    train = rows[:80000]
    save(chain(train, islice(augmented(train), 4200), contrasts(args.onet), operations()), args.output / "train.npz")
    save(rows[80000:], args.output / "val.npz")

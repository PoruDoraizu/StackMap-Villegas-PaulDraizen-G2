from django.core.management.base import BaseCommand
from django.db import transaction

from catalog.models import Course, CourseOutcome, CredentialIssuer, Program

PROGRAM = {
    "code": "BSIT",
    "name": "Bachelor of Science in Information Technology",
    "description": "Sample degree program for the STACKMAP prototype.",
}

COURSES = [
    {
        "code": "IT 221", "title": "Networking 1", "units": 3,
        "outcomes": [
            "Explain the layers of the OSI and TCP/IP models and the role of common protocols.",
            "Design an IPv4 addressing and subnetting scheme for a small network.",
            "Configure and verify basic switch and router settings.",
        ],
    },
    {
        "code": "IT 314", "title": "Cloud Computing", "units": 3,
        "outcomes": [
            "Describe cloud service models (IaaS, PaaS, SaaS) and deployment models.",
            "Deploy and manage compute, storage and database services on a public cloud.",
            "Apply the shared responsibility model and basic cloud security controls.",
        ],
    },
    {
        "code": "IT 225", "title": "Data Analytics Fundamentals", "units": 3,
        "outcomes": [
            "Clean and prepare data sets for analysis using spreadsheets and SQL.",
            "Analyze data using descriptive statistics to answer business questions.",
            "Communicate findings through charts and dashboards.",
        ],
    },
    {
        "code": "IT 331", "title": "Information Assurance and Security", "units": 3,
        "outcomes": [
            "Identify common threats, vulnerabilities and attacks on information systems.",
            "Apply security controls for networks, endpoints and user accounts.",
            "Respond to and document a basic security incident.",
        ],
    },
]

ISSUERS = [
    ("Cisco Networking Academy", "INDUSTRY", "https://www.netacad.com/"),
    ("Amazon Web Services Training and Certification", "INDUSTRY", "https://aws.amazon.com/training/"),
    ("Google Career Certificates", "ONLINE", "https://grow.google/certificates/"),
    ("Microsoft Learn", "ONLINE", "https://learn.microsoft.com/"),
    ("TESDA", "GOVERNMENT", "https://www.tesda.gov.ph/"),
    ("DICT ICT Academy", "GOVERNMENT", "https://dict.gov.ph/"),
]


class Command(BaseCommand):
    help = "Load a sample BSIT program, courses with learning outcomes, and credential issuers."

    @transaction.atomic
    def handle(self, *args, **options):
        program, _ = Program.objects.get_or_create(code=PROGRAM["code"], defaults=PROGRAM)
        for data in COURSES:
            course, created = Course.objects.get_or_create(
                program=program, code=data["code"],
                defaults={"title": data["title"], "units": data["units"]},
            )
            for i, text in enumerate(data["outcomes"], start=1):
                CourseOutcome.objects.get_or_create(course=course, code=f"CLO{i}", defaults={"description": text})
            self.stdout.write(f"{'Created' if created else 'Kept'} {course}")

        for name, issuer_type, website in ISSUERS:
            CredentialIssuer.objects.get_or_create(
                name=name, defaults={"issuer_type": issuer_type, "website": website}
            )
        self.stdout.write(self.style.SUCCESS(
            f"Catalog ready: {Program.objects.count()} program(s), {Course.objects.count()} course(s), "
            f"{CredentialIssuer.objects.count()} issuer(s)."
        ))

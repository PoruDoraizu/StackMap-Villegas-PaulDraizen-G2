"""Sample microcredentials and equivalency requests for the demo accounts.

Creates one request in every status so the deployed site shows the whole workflow:
APPROVED (IT 221), UNDER_REVIEW with partial coverage (IT 314), SUBMITTED (IT 225) and
DENIED with a recommendation (IT 331). Safe to run again: existing samples are skipped.
Run seed_catalog and seed_demo_users first.
"""

import datetime

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from catalog.models import Course, CredentialIssuer
from equivalency.models import EquivalencyRequest, OutcomeMapping, RequestActivity
from equivalency.services import describe_mapping, log
from microcredentials.models import CredentialOutcome, Microcredential

Status = EquivalencyRequest.Status
Action = RequestActivity.Action
FULL, PARTIAL, MINIMAL = (OutcomeMapping.Level.FULL, OutcomeMapping.Level.PARTIAL, OutcomeMapping.Level.MINIMAL)

SAMPLES = [
    {
        "title": "CCNA: Introduction to Networks", "issuer": "Cisco Networking Academy",
        "number": "CNA-2026-004512", "completed": datetime.date(2026, 5, 20), "hours": 70,
        "url": "https://www.netacad.com/", "course": "IT 221",
        "outcomes": [
            "Explain how the OSI and TCP/IP models describe network communication.",
            "Calculate and apply an IPv4 subnetting scheme for a small network.",
            "Configure initial settings on Cisco switches and routers.",
        ],
        "justification": "The CCNA Introduction to Networks course covers the OSI model, IPv4 subnetting "
                         "and basic device configuration, which are the three outcomes of IT 221.",
        "status": Status.APPROVED,
        "mappings": [(0, "CLO1", FULL), (1, "CLO2", FULL), (2, "CLO3", PARTIAL)],
        "remarks": "All three course outcomes are covered. The lab work on switches is shorter than in "
                   "IT 221, so CLO3 is partial, but it is enough for credit.",
        "recommendation": "",
    },
    {
        "title": "AWS Certified Cloud Practitioner", "issuer": "Amazon Web Services Training and Certification",
        "number": "AWS-CCP-77310", "completed": datetime.date(2026, 3, 14), "hours": 40,
        "url": "https://aws.amazon.com/certification/", "course": "IT 314",
        "outcomes": [
            "Describe cloud concepts, service models and deployment models.",
            "Explain the AWS shared responsibility model and core security services.",
            "Identify AWS pricing models and support plans.",
        ],
        "justification": "The Cloud Practitioner certification covers cloud service and deployment models "
                         "and the shared responsibility model taught in IT 314.",
        "status": Status.UNDER_REVIEW,
        "mappings": [(0, "CLO1", FULL), (1, "CLO3", PARTIAL)],
    },
    {
        "title": "Google Data Analytics Professional Certificate", "issuer": "Google Career Certificates",
        "number": "GDA-2026-55821", "completed": datetime.date(2026, 7, 2), "hours": 180,
        "url": "https://grow.google/certificates/data-analytics/", "course": "IT 225",
        "outcomes": [
            "Clean and transform data using spreadsheets and SQL.",
            "Analyze data to answer business questions.",
            "Create visualizations and dashboards to share findings.",
        ],
        "justification": "The certificate's courses on data cleaning, analysis and visualization match "
                         "the outcomes of IT 225 Data Analytics Fundamentals.",
        "status": Status.SUBMITTED,
        "mappings": [],
    },
    {
        "title": "Introduction to Cybersecurity", "issuer": "Cisco Networking Academy",
        "number": "", "completed": datetime.date(2026, 2, 8), "hours": 15,
        "url": "https://www.netacad.com/", "course": "IT 331",
        "outcomes": [
            "Describe common cyber threats and attacks.",
            "Explain how to protect personal data and devices.",
        ],
        "justification": "The course introduces cyber threats and personal data protection, which relate "
                         "to the security topics of IT 331.",
        "status": Status.DENIED,
        "mappings": [(0, "CLO1", PARTIAL), (1, "CLO2", MINIMAL)],
        "remarks": "This 15-hour introduction covers threats only at an awareness level and does not "
                   "include incident response (CLO3).",
        "recommendation": "Complete Cisco's Cybersecurity Essentials or CyberOps Associate and submit a new request.",
    },
]


def sample_pdf(title):
    """A small, valid one-page PDF used as the sample evidence file."""
    text = f"Sample certificate - {title}".replace("(", "[").replace(")", "]")
    stream = f"BT /F1 16 Tf 60 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


class Command(BaseCommand):
    help = "Create sample microcredentials and equivalency requests (one per status) for student_demo."

    def handle(self, *args, **options):
        try:
            student = User.objects.get(username="student_demo")
            evaluator = User.objects.get(username="evaluator_demo")
        except User.DoesNotExist:
            raise CommandError("Run seed_demo_users first.")
        for sample in SAMPLES:
            if student.microcredentials.filter(title=sample["title"]).exists():
                self.stdout.write(f"Skipped {sample['title']} (already there)")
                continue
            try:
                req = self.create(sample, student, evaluator)
            except (Course.DoesNotExist, CredentialIssuer.DoesNotExist):
                raise CommandError("Run seed_catalog first.")
            self.stdout.write(self.style.SUCCESS(f"Created {req.reference}: {sample['title']} → "
                                                 f"{sample['course']} ({req.get_status_display()})"))

    @transaction.atomic
    def create(self, sample, student, evaluator):
        course = Course.objects.get(code=sample["course"], program__code="BSIT")
        credential = Microcredential(
            student=student, issuer=CredentialIssuer.objects.get(name=sample["issuer"]),
            title=sample["title"], credential_number=sample["number"],
            completion_date=sample["completed"], learning_hours=sample["hours"],
            verification_url=sample["url"],
        )
        filename = sample["title"].split(":")[0].lower().replace(" ", "-") + "-certificate.pdf"
        credential.evidence.save(filename, ContentFile(sample_pdf(sample["title"])), save=False)
        credential.save()
        outcomes = [
            CredentialOutcome.objects.create(microcredential=credential, description=text)
            for text in sample["outcomes"]
        ]

        req = EquivalencyRequest.objects.create(
            student=student, microcredential=credential, course=course,
            justification=sample["justification"],
        )
        log(req, student, Action.SUBMITTED, to_status=Status.SUBMITTED, details=f"{credential.title} for {course.code}")
        if sample["status"] == Status.SUBMITTED:
            return req

        req.status, req.evaluator, req.review_started_at = Status.UNDER_REVIEW, evaluator, timezone.now()
        req.save()
        log(req, evaluator, Action.REVIEW_STARTED, from_status=Status.SUBMITTED, to_status=Status.UNDER_REVIEW)
        for index, clo_code, level in sample["mappings"]:
            mapping = OutcomeMapping.objects.create(
                request=req, credential_outcome=outcomes[index],
                course_outcome=course.outcomes.get(code=clo_code), level=level, mapped_by=evaluator,
            )
            log(req, evaluator, Action.MAPPING_ADDED, details=describe_mapping(mapping))
        if sample["status"] == Status.UNDER_REVIEW:
            return req

        if sample["status"] == Status.APPROVED and req.uncovered_outcomes():
            raise CommandError(f"Sample for {course.code} does not cover every outcome.")
        req.status = sample["status"]
        req.decision_remarks, req.recommendation = sample["remarks"], sample["recommendation"]
        req.decided_at = timezone.now()
        req.save()
        log(req, evaluator, Action.DECIDED, from_status=Status.UNDER_REVIEW, to_status=req.status,
            details=req.decision_remarks)
        return req
